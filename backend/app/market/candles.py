"""Mum yönetimi: 1m akışından UTC hizalı 3m/5m/15m/1h mumları üretir.

Kurallar:
- Yalnızca kapanmış (x=true) 1m mumlar kalıcı tamponlara girer.
- Daha yüksek zaman dilimi mumu, kovadaki tüm 1m mumlar kapandığında kapanır.
- Eksik 1m mum varsa kova "eksik" sayılır ve onarım (REST) istenir.
- Yinelenen ve sırası bozuk olaylar yok sayılır/yerine konur (idempotent).
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import numpy as np

from app.market.types import TIMEFRAMES, Candle

MAX_CANDLES = 720
HIGHER_TFS = ("3m", "5m", "15m", "1h")
M1 = TIMEFRAMES["1m"]


def bucket_start(ts_ms: int, tf: str) -> int:
    size = TIMEFRAMES[tf]
    return ts_ms - (ts_ms % size)


def aggregate(candles: list[Candle], tf: str) -> Candle:
    """Bir kovadaki 1m mumlarından tek mum üretir (Binance ile aynı tanım)."""
    cs = sorted(candles, key=lambda c: c.open_time)
    return Candle(
        open_time=bucket_start(cs[0].open_time, tf),
        open=cs[0].open,
        high=max(c.high for c in cs),
        low=min(c.low for c in cs),
        close=cs[-1].close,
        volume=sum(c.volume for c in cs),
        quote_volume=sum(c.quote_volume for c in cs),
        trades=sum(c.trades for c in cs),
        taker_buy_base=sum(c.taker_buy_base for c in cs),
        taker_buy_quote=sum(c.taker_buy_quote for c in cs),
        closed=all(c.closed for c in cs),
    )


def aggregate_series(m1: list[Candle], tf: str, require_complete: bool = True) -> list[Candle]:
    per = TIMEFRAMES[tf] // M1
    buckets: dict[int, list[Candle]] = {}
    for c in m1:
        buckets.setdefault(bucket_start(c.open_time, tf), []).append(c)
    out = []
    for b in sorted(buckets):
        cs = buckets[b]
        if require_complete and len({c.open_time for c in cs}) != per:
            continue
        out.append(aggregate(cs, tf))
    return out


@dataclass
class CloseResult:
    closed_tfs: list[str] = field(default_factory=list)
    gap_from: int | None = None  # eksik 1m aralığının başı (ms)
    gap_to: int | None = None
    duplicate: bool = False
    out_of_order: bool = False


class SymbolCandles:
    def __init__(self, symbol: str, maxlen: int = MAX_CANDLES) -> None:
        self.symbol = symbol
        self.series: dict[str, deque[Candle]] = {tf: deque(maxlen=maxlen) for tf in TIMEFRAMES}
        self.live: dict[str, Candle | None] = {tf: None for tf in TIMEFRAMES}
        self._pending: dict[str, dict[int, Candle]] = {tf: {} for tf in HIGHER_TFS}  # kova -> 1m mumları
        self.last_update_ms: int = 0
        self.last_closed_ms: int = 0  # son kapanan 1m mumun açılış zamanı
        self.incomplete_buckets: set[tuple[str, int]] = set()

    # --- başlangıç ---
    def load_history(self, tf: str, candles: list[Candle], now_ms: int | None = None) -> None:
        dq = self.series[tf]
        dq.clear()
        size = TIMEFRAMES[tf]
        for c in sorted(candles, key=lambda c: c.open_time):
            if now_ms is not None and c.open_time + size > now_ms:
                self.live[tf] = Candle(**{**_asdict(c), "closed": False})
                continue  # henüz kapanmamış
            c.closed = True
            if dq and c.open_time <= dq[-1].open_time:
                continue
            dq.append(c)
        if tf == "1m" and dq:
            self.last_closed_ms = dq[-1].open_time

    def ready(self, tf: str, n: int) -> bool:
        return len(self.series[tf]) >= n

    # --- canlı güncelleme ---
    def on_kline(self, c: Candle, recv_ms: int) -> CloseResult:
        res = CloseResult()
        self.last_update_ms = recv_ms
        if not c.closed:
            if c.open_time >= self.last_closed_ms:
                self.live["1m"] = c
                self._update_live_higher(c)
            return res
        dq = self.series["1m"]
        if dq and c.open_time <= dq[-1].open_time:
            # yineleme veya geç gelen olay: aynı mumu değiştir, sırayı bozma
            if c.open_time == dq[-1].open_time:
                dq[-1] = c
                res.duplicate = True
            else:
                res.out_of_order = True
                for i in range(len(dq) - 1, -1, -1):
                    if dq[i].open_time == c.open_time:
                        dq[i] = c
                        res.duplicate = True
                        break
            return res
        if dq and c.open_time - dq[-1].open_time > M1:
            res.gap_from = dq[-1].open_time + M1
            res.gap_to = c.open_time - M1
        dq.append(c)
        self.last_closed_ms = c.open_time
        self.live["1m"] = None
        res.closed_tfs.append("1m")
        res.closed_tfs.extend(self._feed_higher(c))
        return res

    def insert_recovered(self, candles: list[Candle]) -> list[str]:
        """REST ile kurtarılan 1m mumları yerleştir ve etkilenen kovaları kapat."""
        dq = self.series["1m"]
        existing = {c.open_time for c in dq}
        merged = sorted([*dq, *[c for c in candles if c.open_time not in existing and c.closed]], key=lambda c: c.open_time)
        dq.clear()
        dq.extend(merged[-dq.maxlen:] if dq.maxlen else merged)
        closed: list[str] = []
        for c in sorted(candles, key=lambda c: c.open_time):
            closed.extend(self._feed_higher(c))
        return closed

    def _update_live_higher(self, c: Candle) -> None:
        for tf in HIGHER_TFS:
            b = bucket_start(c.open_time, tf)
            parts = [x for t, x in self._pending[tf].items() if bucket_start(t, tf) == b]
            live = aggregate([*parts, c], tf)
            live.closed = False
            self.live[tf] = live

    def _feed_higher(self, c: Candle) -> list[str]:
        closed = []
        for tf in HIGHER_TFS:
            size = TIMEFRAMES[tf]
            per = size // M1
            b = bucket_start(c.open_time, tf)
            pend = self._pending[tf]
            pend[c.open_time] = c
            # tamamlanmış kovayı kontrol et: kovanın son dakikası geldiyse kapat
            if c.open_time == b + size - M1:
                parts = [x for t, x in pend.items() if bucket_start(t, tf) == b]
                dq = self.series[tf]
                if len(parts) == per:
                    agg = aggregate(parts, tf)
                    if not dq or agg.open_time > dq[-1].open_time:
                        dq.append(agg)
                    elif agg.open_time == dq[-1].open_time:
                        dq[-1] = agg
                    self.incomplete_buckets.discard((tf, b))
                    closed.append(tf)
                else:
                    self.incomplete_buckets.add((tf, b))
                for t in [t for t in pend if bucket_start(t, tf) <= b]:
                    del pend[t]
                self.live[tf] = None
            # eski kovaları temizle (bellek sınırı)
            if len(pend) > per * 3:
                for t in sorted(pend)[: len(pend) - per * 2]:
                    del pend[t]
        return closed

    def set_native(self, tf: str, c: Candle) -> None:
        """Eksik kova için REST'ten alınan yerel (native) mumu yerleştir."""
        dq = self.series[tf]
        items = {x.open_time: x for x in dq}
        items[c.open_time] = c
        dq.clear()
        dq.extend(sorted(items.values(), key=lambda x: x.open_time)[-(dq.maxlen or 10**9):])
        self.incomplete_buckets.discard((tf, c.open_time))

    # --- analiz için diziler ---
    def arrays(self, tf: str, n: int | None = None) -> dict[str, np.ndarray]:
        cs = list(self.series[tf])
        if n:
            cs = cs[-n:]
        if not cs:
            z = np.array([], dtype=float)
            return {k: z for k in ("t", "o", "h", "l", "c", "v", "q", "tbq")}
        return {
            "t": np.array([c.open_time for c in cs], dtype=np.int64),
            "o": np.array([c.open for c in cs]), "h": np.array([c.high for c in cs]),
            "l": np.array([c.low for c in cs]), "c": np.array([c.close for c in cs]),
            "v": np.array([c.volume for c in cs]), "q": np.array([c.quote_volume for c in cs]),
            "tbq": np.array([c.taker_buy_quote for c in cs]),
        }

    def missing_1m(self, lookback: int = 300) -> list[int]:
        cs = list(self.series["1m"])[-lookback:]
        out = []
        for a, b in zip(cs, cs[1:]):
            t = a.open_time + M1
            while t < b.open_time:
                out.append(t)
                t += M1
        return out


def _asdict(c: Candle) -> dict:
    return {s: getattr(c, s) for s in Candle.__slots__}
