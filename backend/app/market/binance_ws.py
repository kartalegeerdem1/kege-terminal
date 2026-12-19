"""Binance USDⓈ-M Futures yönlendirilmiş (routed) WebSocket istemcisi.

Belgelere göre (developers.binance.com, 2026):
- /public  : bookTicker, depth (yüksek frekans)
- /market  : kline, aggTrade, markPrice, ticker, miniTicker
- Birleşik akış: wss://fstream.binance.com/<route>/stream?streams=a/b/c, olaylar {"stream":..,"data":..}
- Bağlantı başına en fazla 1024 akış, bağlantı 24 saat geçerli,
  sunucu 3 dk'da bir ping gönderir (10 dk içinde pong gelmezse kopar),
  gelen mesaj sınırı saniyede 10.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

log = logging.getLogger(__name__)

MAX_STREAMS_PER_CONN = 1000
RENEW_AFTER_S = 23 * 3600  # 24 saat sınırından önce planlı yenileme
SILENCE_TIMEOUT_S = 30.0
MAX_CONTROL_MSG_PER_S = 4  # sınır 10; pay bırak


def backoff_delay(attempt: int, base: float = 1.0, cap: float = 60.0, rng: random.Random | None = None) -> float:
    """Tam jitter'lı üstel geri çekilme: U(0, min(cap, base*2^attempt))."""
    r = rng or random
    return r.uniform(0, min(cap, base * (2 ** attempt))) + 0.1


@dataclass
class ConnStats:
    connected: bool = False
    connects: int = 0
    reconnects: int = 0
    renewals: int = 0
    messages: int = 0
    dropped: int = 0
    last_message_ms: int | None = None
    connected_since_ms: int | None = None
    last_error: str | None = None
    restricted: bool = False
    streams: int = 0
    latency_ms: list[float] = field(default_factory=list)

    def to_dict(self) -> dict:
        lat = sorted(self.latency_ms[-500:])
        return {
            "connected": self.connected, "connects": self.connects, "reconnects": self.reconnects,
            "renewals": self.renewals, "messages": self.messages, "dropped": self.dropped,
            "last_message_ms": self.last_message_ms, "connected_since_ms": self.connected_since_ms,
            "last_error": self.last_error, "restricted": self.restricted, "streams": self.streams,
            "latency_p50_ms": lat[len(lat) // 2] if lat else None,
            "latency_p95_ms": lat[int(len(lat) * 0.95)] if lat else None,
        }


Handler = Callable[[str, dict, int], Awaitable[None] | None]


class RoutedStream:
    """Tek bir route (/market veya /public) için kendi kendini onaran birleşik akış bağlantısı."""

    def __init__(self, name: str, route_url: str, handler: Handler, *, connect_fn=connect,
                 queue_size: int = 20_000, renew_after_s: float = RENEW_AFTER_S,
                 silence_timeout_s: float = SILENCE_TIMEOUT_S) -> None:
        self.name = name
        self.route_url = route_url.rstrip("/")
        self.handler = handler
        self._connect = connect_fn
        self.streams: set[str] = set()
        self.stats = ConnStats()
        self._queue: asyncio.Queue[tuple[str, dict, int]] = asyncio.Queue(maxsize=queue_size)
        self._stop = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        self._ws: ClientConnection | None = None
        self._pending_sub: set[str] = set()
        self._pending_unsub: set[str] = set()
        self._msg_id = 0
        self.renew_after_s = renew_after_s
        self.silence_timeout_s = silence_timeout_s
        self._reconnect_now = asyncio.Event()

    def url_for(self, streams: set[str]) -> str:
        return f"{self.route_url}/stream?streams=" + "/".join(sorted(streams))

    def set_streams(self, streams: set[str]) -> None:
        streams = set(list(sorted(streams))[:MAX_STREAMS_PER_CONN])
        add, rem = streams - self.streams, self.streams - streams
        self.streams = streams
        self.stats.streams = len(streams)
        self._pending_sub |= add
        self._pending_sub -= rem
        self._pending_unsub |= rem
        self._pending_unsub -= add

    def start(self) -> None:
        self._stop.clear()
        self._tasks = [asyncio.create_task(self._run(), name=f"ws-{self.name}"),
                       asyncio.create_task(self._consume(), name=f"ws-consume-{self.name}")]

    async def stop(self) -> None:
        self._stop.set()
        self._reconnect_now.set()
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []
        self.stats.connected = False

    def force_reconnect(self) -> None:
        self._reconnect_now.set()

    async def _consume(self) -> None:
        while True:
            stream, data, recv_ms = await self._queue.get()
            try:
                res = self.handler(stream, data, recv_ms)
                if asyncio.iscoroutine(res):
                    await res
            except Exception:  # bir olay hatası akışı durdurmamalı
                log.exception("WS işleyici hatası (%s)", stream)

    def _enqueue(self, raw: str | bytes) -> None:
        recv_ms = int(time.time() * 1000)
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        if "stream" not in msg or "data" not in msg:
            return  # abonelik yanıtları vb.
        self.stats.messages += 1
        self.stats.last_message_ms = recv_ms
        data = msg["data"]
        ev = data.get("E") if isinstance(data, dict) else None
        if isinstance(ev, int):
            self.stats.latency_ms.append(max(0.0, recv_ms - ev))
            if len(self.stats.latency_ms) > 2000:
                del self.stats.latency_ms[:1000]
        try:
            self._queue.put_nowait((msg["stream"], data, recv_ms))
        except asyncio.QueueFull:
            # Sınırlı kuyruk: en eskiyi at, düşen sayısını raporla
            self.stats.dropped += 1
            try:
                self._queue.get_nowait()
                self._queue.put_nowait((msg["stream"], data, recv_ms))
            except Exception:
                pass

    async def _send_control(self, ws: ClientConnection) -> None:
        """Bekleyen SUBSCRIBE/UNSUBSCRIBE mesajlarını hız sınırına uyarak gönder."""
        for method, pending in (("UNSUBSCRIBE", self._pending_unsub), ("SUBSCRIBE", self._pending_sub)):
            while pending:
                batch = [pending.pop() for _ in range(min(100, len(pending)))]
                self._msg_id += 1
                await ws.send(json.dumps({"method": method, "params": batch, "id": self._msg_id}))
                await asyncio.sleep(1 / MAX_CONTROL_MSG_PER_S)

    async def _session(self, attempt_holder: list[int]) -> None:
        url = self.url_for(self.streams)
        self._pending_sub.clear()
        self._pending_unsub.clear()
        async with self._connect(url, ping_interval=60, ping_timeout=60, max_queue=2048, max_size=2**22, open_timeout=10) as ws:
            self._ws = ws
            self.stats.connected = True
            self.stats.connects += 1
            self.stats.connected_since_ms = int(time.time() * 1000)
            self.stats.last_error = None
            self.stats.restricted = False
            opened = time.monotonic()
            got_first = False
            last_msg = time.monotonic()
            self._reconnect_now.clear()
            while not self._stop.is_set():
                if self._pending_sub or self._pending_unsub:
                    await self._send_control(ws)
                if time.monotonic() - opened > self.renew_after_s:
                    self.stats.renewals += 1
                    log.info("%s: planlı 24s yenileme", self.name)
                    return
                if self._reconnect_now.is_set():
                    return
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=min(1.0, self.silence_timeout_s))
                except asyncio.TimeoutError:
                    if self.streams and time.monotonic() - last_msg > self.silence_timeout_s:
                        self.stats.last_error = "Veri gelmiyor; yeniden bağlanılıyor"
                        log.warning("%s: %ss sessizlik", self.name, self.silence_timeout_s)
                        return
                    continue
                last_msg = time.monotonic()
                if not got_first:
                    got_first = True
                    attempt_holder[0] = 0
                self._enqueue(raw)

    async def _run(self) -> None:
        attempt = [0]
        while not self._stop.is_set():
            if not self.streams:
                await asyncio.sleep(1)
                continue
            try:
                await self._session(attempt)
            except asyncio.CancelledError:
                raise
            except ConnectionClosed as e:
                self.stats.last_error = f"Bağlantı kapandı: {e.rcvd.code if e.rcvd else '?'}"
            except Exception as e:  # ağ, el sıkışma, 451 vb.
                msg = str(e)
                if "451" in msg or "403" in msg:
                    self.stats.restricted = True
                    self.stats.last_error = "Binance bu konumdan erişimi kısıtlıyor (HTTP 451/403)"
                else:
                    self.stats.last_error = f"{type(e).__name__}: {msg[:160]}"
            finally:
                self.stats.connected = False
                self._ws = None
            if self._stop.is_set():
                break
            self.stats.reconnects += 1
            delay = backoff_delay(attempt[0], cap=300 if self.stats.restricted else 60)
            attempt[0] += 1
            log.info("%s yeniden bağlanıyor (%.1fs): %s", self.name, delay, self.stats.last_error)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass
