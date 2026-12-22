"""Tarayıcı orkestrasyonu: veri alımı, mum yönetimi, analiz, sinyal durum makinesi, bildirim ve sanal portföy.

Tarayıcı ön yüz bağlantılarından bağımsız çalışır ve lider kilidi ile tek örnek olarak çalıştırılır.
"""
from __future__ import annotations

import asyncio
import logging
import math
import random
import time
from datetime import datetime, timedelta, timezone

import numpy as np
from sqlalchemy import select, update

from app.analysis.context import market_context, relative_metrics
from app.analysis.frame import build_frame, snapshot
from app.config import Settings
from app.db.models import Signal, SignalEvent, SystemEvent
from app.db.session import get_engine, sessionmaker
from app.db.settings_store import load_settings
from app.market.binance_rest import BinanceRest, BinanceUnavailable
from app.market.binance_ws import RoutedStream
from app.market.candles import SymbolCandles, aggregate_series
from app.market.demo import DEMO_SYMBOLS, DemoSymbol
from app.market.orderbook import LocalOrderBook
from app.market.ratelimit import WeightLimiter
from app.market.state import SymbolState
from app.market.types import TIMEFRAMES, BookTicker, Candle
from app.market.universe import rank_universe
from app.notify.formatter import signal_message, state_message
from app.notify.service import NotificationService
from app.paper.engine import PaperEngine
from app.services.hub import hub
from app.services.lock import make_lock
from app.signals.base import REASONS_TR, MarketView, State
from app.signals.engine import EngineEvent, SignalEngine
from app.signals.risk import compute_risk
from app.signals.strategies import all_strategies

log = logging.getLogger(__name__)

HIST_LIMITS = {"1m": 720, "3m": 400, "5m": 400, "15m": 400, "1h": 400}
HORIZONS = (1, 3, 5, 10, 15, 30)


MAX_DISCOVERY = 10  # evren dışı keşifle eklenebilecek en fazla sembol


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def now_ms() -> int:
    return int(time.time() * 1000)


class Scanner:
    def __init__(self, cfg: Settings) -> None:
        self.cfg = cfg
        self.started_at = utcnow()
        self.is_leader = False
        self.lock = None
        self.mode = "LIVE_MARKET_DATA"
        self.running = False  # izleme etkin mi
        self.settings: dict = {}
        self.symbols: dict[str, SymbolState] = {}
        self.universe: list[str] = []
        self.discovery: dict[str, dict] = {}
        self.excluded: dict[str, str] = {}
        self.exchange_info: dict | None = None
        self.context: dict = {}
        self.strategies = all_strategies()
        self.engine = SignalEngine(self.strategies)
        self.rest = BinanceRest(cfg.binance_rest_url, WeightLimiter(cfg.rest_weight_budget_per_min))
        self.ws_market = RoutedStream("market", cfg.binance_ws_market_url, self._on_market)
        self.ws_public = RoutedStream("public", cfg.binance_ws_public_url, self._on_public)
        self.notifier = NotificationService(cfg)
        self.notifier.listeners.append(hub.broadcast)
        self.paper = PaperEngine(self._quote, hub.broadcast)
        self.tasks: list[asyncio.Task] = []
        self.tracked: dict[int, dict] = {}  # teyitli sinyallerin sonuç takibi
        self.db_ids: dict[str, int] = {}  # setup.key -> signals.id
        self.stats = {
            "eval_latency_ms": [], "evaluations": 0, "signals_confirmed": 0, "signals_rejected": 0,
            "gap_recoveries": 0, "missing_candles": 0, "last_universe_refresh": None, "warnings": [],
            "last_candle_close_ms": None, "native_fallbacks": 0,
        }
        self.status = "STOPPED"  # STOPPED | STARTING | RUNNING | DEGRADED | DISCONNECTED | STANDBY
        self.status_reason: str | None = None
        self._analysis_q: asyncio.Queue[str] = asyncio.Queue(maxsize=2000)
        self._ticker_arr: dict[str, dict] = {}
        self._disc_hist: dict[str, list[tuple[int, float, float]]] = {}
        self._demo: dict[str, DemoSymbol] = {}
        self._demo_clock = 0
        self._stop = asyncio.Event()
        self._last_alert: dict[tuple[str, str], float] = {}
        self._live_score: dict[str, float] = {}

    # ------------------------------------------------------------------ yaşam döngüsü
    async def start(self) -> None:
        self.lock = make_lock(self.cfg, get_engine())
        self.is_leader = await self.lock.acquire()
        if not self.is_leader:
            self.status = "STANDBY"
            self.status_reason = "Başka bir tarayıcı örneği lider kilidini tutuyor; bu örnek yalnızca API sunar."
            log.warning(self.status_reason)
            return
        async with sessionmaker()() as db:
            self.settings = await load_settings(db)
        self.mode = self.settings.get("mode") or self.cfg.default_mode
        mon = self.settings.get("monitoring", {})
        self.running = bool(mon.get("running", True))
        self.tasks.append(asyncio.create_task(self._supervisor(), name="scanner-supervisor"))

    async def stop(self) -> None:
        self._stop.set()
        await self._stop_feeds()
        for t in self.tasks:
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks = []
        if self.lock and self.is_leader:
            await self.lock.release()
        await self.rest.close()

    async def reload_settings(self) -> None:
        async with sessionmaker()() as db:
            new = await load_settings(db)
        old_mode, old_size, old_speed = self.mode, self.settings.get("universe_size"), self.settings.get("demo_speed")
        self.settings = new
        self.mode = new.get("mode") or self.cfg.default_mode
        self.running = bool(new.get("monitoring", {}).get("running", True))
        if self.mode != old_mode or new.get("universe_size") != old_size or (self.mode == "DEMO" and new.get("demo_speed") != old_speed):
            self._restart_requested = True

    @property
    def signal_mode(self) -> str:
        if self.mode == "DEMO":
            return "DEMO"
        return "TESTNET" if self.cfg.is_testnet else "LIVE"

    async def _supervisor(self) -> None:
        """Mod değişikliklerini, zamanlı oturumları ve yeniden başlatmaları yönetir."""
        self._restart_requested = False
        active_mode = None
        while not self._stop.is_set():
            try:
                until = self.settings.get("monitoring", {}).get("until")
                if self.running and until and utcnow() >= datetime.fromisoformat(until):
                    from app.db.settings_store import save_settings
                    async with sessionmaker()() as db:
                        self.settings = await save_settings(db, {"monitoring": {"running": False, "until": None}})
                    self.running = False
                    await self._event("INFO", "scanner", "Zamanlı izleme oturumu sona erdi")
                want = self.mode if self.running else None
                if want != active_mode or self._restart_requested:
                    self._restart_requested = False
                    await self._stop_feeds()
                    active_mode = want
                    if want is None:
                        self.status = "STOPPED"
                        self.status_reason = "İzleme kullanıcı tarafından durduruldu"
                    else:
                        await self._start_feeds()
                await asyncio.sleep(2)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Supervisor hatası")
                await asyncio.sleep(5)

    async def _start_feeds(self) -> None:
        self.status = "STARTING"
        self.status_reason = None
        self.symbols.clear()
        self.discovery.clear()
        self._disc_hist.clear()
        self.engine = SignalEngine(self.strategies, self.settings.get("horizon_minutes", 10))
        self.tracked.clear()
        await self.paper.load_open(self.signal_mode)
        loops = [self._analysis_loop(), self._tick_loop()]
        if self.mode == "DEMO":
            loops.append(self._demo_loop())
        else:
            loops += [self._live_bootstrap(), self._universe_loop(), self._book_loop(), self._oi_loop(), self._health_loop()]
        self._feed_tasks = [asyncio.create_task(c) for c in loops]

    async def _stop_feeds(self) -> None:
        for t in getattr(self, "_feed_tasks", []):
            t.cancel()
        await asyncio.gather(*getattr(self, "_feed_tasks", []), return_exceptions=True)
        self._feed_tasks = []
        await self.ws_market.stop()
        await self.ws_public.stop()
        # bekleyen kurulumları kapat
        for s in list(self.engine.active.values()):
            await self._persist_state(s.key, State.EXPIRED, reasons=["MONITOR_STOPPED"])
        self.engine.active.clear()

    async def _event(self, level: str, comp: str, msg: str) -> None:
        log.log(logging.WARNING if level != "INFO" else logging.INFO, "[%s] %s", comp, msg)
        try:
            async with sessionmaker()() as db:
                db.add(SystemEvent(level=level, component=comp, message=msg[:2000]))
                await db.commit()
        except Exception:
            pass
        self.stats["warnings"] = ([{"at": utcnow().isoformat(), "level": level, "component": comp, "message": msg}] + self.stats["warnings"])[:50]

    # ------------------------------------------------------------------ canlı veri
    async def _live_bootstrap(self) -> None:
        delay = 1.0
        while True:
            try:
                await self.rest.server_time()
                self.exchange_info = await self.rest.exchange_info()
                await self._refresh_universe(initial=True)
                return
            except BinanceUnavailable as e:
                self.status = "DISCONNECTED"
                self.status_reason = str(e)
                await self._event("ERROR", "rest", f"Binance REST erişilemiyor: {e}")
                await asyncio.sleep(delay + random.uniform(0, delay))
                delay = min(delay * 2, 300)

    async def _refresh_universe(self, initial: bool = False) -> None:
        tickers = await self.rest.ticker_24h()
        for t in tickers:
            self._ticker_arr.setdefault(t["symbol"], {}).update({"P": t.get("priceChangePercent"), "q": t.get("quoteVolume"), "c": t.get("lastPrice")})
        size = int(min(100, max(10, self.settings.get("universe_size", 50))))
        always = list(dict.fromkeys(self.settings.get("always_include", []) + self.settings.get("watchlist", [])))
        chosen, excluded = rank_universe(self.exchange_info or {}, tickers, self.rest.now_ms(), size, always,
                                         self.settings.get("min_quote_volume_24h", 20e6))
        self.excluded = excluded
        chosen += [s for s in self.discovery if self.discovery[s].get("validated") and s not in chosen]
        new = [s for s in chosen if s not in self.symbols]
        gone = [s for s in self.symbols if s not in chosen]
        for s in gone:
            self.symbols.pop(s, None)
            for st in self.engine.drop_symbol(s):
                await self._persist_state(st.key, State.EXPIRED, reasons=["MONITOR_STOPPED"])
        for s in new:
            self.symbols[s] = SymbolState(s, SymbolCandles(s), LocalOrderBook(s))
            t = self._ticker_arr.get(s, {})
            self.symbols[s].quote_volume_24h = float(t.get("q") or 0)
            self.symbols[s].change_24h_pct = float(t.get("P") or 0)
        self.universe = chosen
        self.stats["last_universe_refresh"] = utcnow().isoformat()
        self._apply_streams()
        if not self.ws_market._tasks:
            self.ws_market.start()
            self.ws_public.start()
        await asyncio.gather(*(self._warm(s) for s in new))
        self.status, self.status_reason = "RUNNING", None
        await self._event("INFO", "universe", f"Evren güncellendi: {len(chosen)} sembol (+{len(new)} / -{len(gone)})")

    def _apply_streams(self) -> None:
        m, p = {"!markPrice@arr@1s", "!ticker@arr"}, set()
        for s in self.symbols:
            ls = s.lower()
            m |= {f"{ls}@kline_1m", f"{ls}@aggTrade"}
            p |= {f"{ls}@bookTicker", f"{ls}@depth@500ms"}
        self.ws_market.set_streams(m)
        self.ws_public.set_streams(p)

    async def _warm(self, sym: str) -> None:
        st = self.symbols.get(sym)
        if st is None:
            return
        try:
            nowv = self.rest.now_ms()
            for tf, lim in HIST_LIMITS.items():
                cs = await self.rest.klines(sym, tf, lim)
                st.candles.load_history(tf, cs, nowv)
            ok = all(st.candles.ready(tf, 210 if tf != "1m" else 300) for tf in TIMEFRAMES)
            st.warm = ok
            st.warm_error = None if ok else "Yetersiz geçmiş mum"
            try:
                oi = await self.rest.open_interest_hist(sym, "5m", 12)
                for r in oi:
                    st.oi_hist.append((int(r["timestamp"]), float(r["sumOpenInterest"])))
            except BinanceUnavailable:
                pass
            await self._enqueue_analysis(sym)
        except BinanceUnavailable as e:
            st.warm_error = str(e)

    async def _universe_loop(self) -> None:
        while True:
            await asyncio.sleep(15 * 60)
            try:
                await self.rest.server_time()
                await self._refresh_universe()
            except BinanceUnavailable as e:
                await self._event("WARN", "universe", f"Evren yenilenemedi: {e}")

    async def _on_market(self, stream: str, d, recv_ms: int) -> None:
        if stream.endswith("@kline_1m"):
            st = self.symbols.get(d["s"])
            if st is None:
                return
            c = Candle.from_ws(d["k"])
            res = st.candles.on_kline(c, recv_ms)
            st.last_price = c.close if st.last_price is None or not c.closed else st.last_price
            if res.gap_from is not None:
                self.stats["missing_candles"] += (res.gap_to - res.gap_from) // 60_000 + 1
                asyncio.create_task(self._recover_gap(st, res.gap_from, res.gap_to))
            if "1m" in res.closed_tfs:
                self.stats["last_candle_close_ms"] = c.open_time + 60_000
                await self._enqueue_analysis(st.symbol)
            if st.candles.incomplete_buckets:
                asyncio.create_task(self._fill_native(st))
        elif stream.endswith("@aggTrade"):
            st = self.symbols.get(d["s"])
            if st:
                st.on_agg_trade(d)
        elif stream.startswith("!markPrice"):
            for x in d:
                st = self.symbols.get(x["s"])
                if st:
                    st.mark_price, st.index_price = float(x["p"]), float(x.get("i") or 0) or None
                    st.funding_rate = float(x["r"]) if x.get("r") not in (None, "") else None
                    st.next_funding_ms = int(x["T"]) if x.get("T") else None
                    st.mark_ms = recv_ms
        elif stream == "!ticker@arr":
            for x in d:
                self._ticker_arr[x["s"]] = {"P": x.get("P"), "q": x.get("q"), "c": x.get("c"), "ms": recv_ms}
                st = self.symbols.get(x["s"])
                if st:
                    st.change_24h_pct = float(x["P"])
                    st.quote_volume_24h = float(x["q"])
            self._discovery_scan(recv_ms)

    async def _on_public(self, stream: str, d, recv_ms: int) -> None:
        if stream.endswith("@bookTicker"):
            st = self.symbols.get(d["s"])
            if st:
                u = int(d.get("u", 0))
                if st.ticker and getattr(st, "_bt_u", 0) >= u:
                    return  # yinelenen / sırası bozuk
                st._bt_u = u  # type: ignore[attr-defined]
                st.ticker = BookTicker(float(d["b"]), float(d["B"]), float(d["a"]), float(d["A"]), int(d.get("E") or recv_ms), recv_ms)
        elif "@depth" in stream:
            st = self.symbols.get(d["s"])
            if st:
                st.book.on_diff(d)

    async def _book_loop(self) -> None:
        """Senkron dışı emir defterleri için hız sınırlı snapshot alır."""
        while True:
            for sym, st in list(self.symbols.items()):
                if st.book.needs_snapshot and st.book.buffer:
                    try:
                        snap = await self.rest.depth(sym, 1000)
                        if not st.book.apply_snapshot(snap):
                            await asyncio.sleep(0.5)
                    except BinanceUnavailable:
                        await asyncio.sleep(5)
                    except Exception:
                        log.exception("Defter anlık görüntüsü uygulanamadı: %s", sym)
                        await asyncio.sleep(1)
            await asyncio.sleep(1)

    async def _oi_loop(self) -> None:
        """Açık pozisyon (OI): her sembol için ~2 dakikada bir (ağırlık 1)."""
        while True:
            syms = list(self.symbols)
            if not syms:  # evren henüz yüklenmedi: olay döngüsünü kilitlememek için bekle
                await asyncio.sleep(5)
                continue
            per = max(0.2, 120 / len(syms))
            for sym in syms:
                st = self.symbols.get(sym)
                if st is None:
                    continue
                try:
                    r = await self.rest.open_interest(sym)
                    st.oi = float(r["openInterest"])
                    st.oi_hist.append((int(r.get("time") or now_ms()), st.oi))
                except BinanceUnavailable:
                    pass
                except (KeyError, TypeError, ValueError):
                    log.warning("OI yanıtı beklenmedik biçimde: %s", sym)
                await asyncio.sleep(per)

    async def _health_loop(self) -> None:
        """Bayat veri, saat senkronu ve bağlantı sağlığı denetimi."""
        while True:
            await asyncio.sleep(10)
            n = now_ms()
            try:
                await self.rest.server_time()
            except BinanceUnavailable:
                pass
            ws_ok = self.ws_market.stats.connected and self.ws_public.stats.connected
            stale = [s for s, st in self.symbols.items() if (st.data_age_ms(n) or 1e12) > 15_000]
            if self.ws_market.stats.restricted or self.ws_public.stats.restricted or self.rest.restricted:
                self.status, self.status_reason = "DISCONNECTED", "Binance bu konumdan erişimi kısıtlıyor (HTTP 451). Kısıtlama aşılmaz; sunucuyu izinli bir bölgede çalıştırın."
            elif not ws_ok:
                self.status, self.status_reason = "DISCONNECTED", self.ws_market.stats.last_error or self.ws_public.stats.last_error or "WebSocket bağlı değil"
            elif stale and len(stale) > len(self.symbols) * 0.2:
                self.status, self.status_reason = "DEGRADED", f"{len(stale)} sembolde veri 15 sn'den eski"
            elif self.status in ("DEGRADED", "DISCONNECTED", "STARTING") and self.symbols:
                self.status, self.status_reason = "RUNNING", None

    async def _recover_gap(self, st: SymbolState, frm: int, to: int) -> None:
        try:
            cs = await self.rest.klines(st.symbol, "1m", min(1000, (to - frm) // 60_000 + 2), start=frm, end=to + 59_999)
            st.candles.insert_recovered([c for c in cs if frm <= c.open_time <= to])
            self.stats["gap_recoveries"] += 1
            await self._event("INFO", "candles", f"{st.symbol}: {len(cs)} eksik 1m mum REST ile kurtarıldı")
        except BinanceUnavailable as e:
            await self._event("WARN", "candles", f"{st.symbol}: eksik mum kurtarılamadı: {e}")

    async def _fill_native(self, st: SymbolState) -> None:
        for tf, b in list(st.candles.incomplete_buckets):
            try:
                cs = await self.rest.klines(st.symbol, tf, 2, start=b, end=b + TIMEFRAMES[tf] - 1)
                for c in cs:
                    if c.open_time == b:
                        st.candles.set_native(tf, c)
                        self.stats["native_fallbacks"] += 1
            except BinanceUnavailable:
                return

    # ------------------------------------------------------------------ keşif
    def _discovery_scan(self, recv_ms: int) -> None:
        """Evren dışı semboller için hafif tarama: 5 dk'lık fiyat değişimi ve hacim artışı."""
        if recv_ms - getattr(self, "_disc_last", 0) < 10_000:
            return
        self._disc_last = recv_ms
        info_ok = set()
        if self.exchange_info:
            from app.market.universe import eligible
            info_ok = {s for s, e in eligible(self.exchange_info, recv_ms).items() if e["ok"]}
        for sym, t in self._ticker_arr.items():
            if sym in self.symbols or sym not in info_ok or not t.get("c"):
                continue
            h = self._disc_hist.setdefault(sym, [])
            h.append((recv_ms, float(t["c"]), float(t.get("q") or 0)))
            while h and recv_ms - h[0][0] > 6 * 60_000:
                h.pop(0)
            if len(h) < 2 or recv_ms - h[0][0] < 4 * 60_000:
                continue
            ret = (h[-1][1] / h[0][1] - 1) * 100
            dq = h[-1][2] - h[0][2]
            avg5 = h[-1][2] / 288
            if (abs(ret) >= 2.0 or (avg5 > 0 and dq / avg5 >= 4)) and h[-1][2] >= self.settings.get("min_quote_volume_24h", 20e6) * 0.5:
                if sym not in self.discovery:
                    self.discovery[sym] = {"detected_at": utcnow().isoformat(), "ret_5m": round(ret, 2),
                                           "vol_mult": round(dq / avg5, 2) if avg5 else None, "validated": False, "status": "Isınma bekleniyor"}
                    asyncio.create_task(self._validate_discovery(sym))

    async def _validate_discovery(self, sym: str) -> None:
        d = self.discovery[sym]
        # Eşzamanlı doğrulamalar sınırı aşmasın: doğrulanmış + doğrulanmakta olanlar birlikte sayılır
        if len([x for x in self.discovery.values() if x.get("validated") or x.get("checking")]) >= MAX_DISCOVERY:
            d["status"] = "Keşif kapasitesi dolu"
            return
        d["checking"] = True
        try:
            snap = await self.rest.depth(sym, 100)
            bids, asks = snap["bids"], snap["asks"]
            bb, ba = float(bids[0][0]), float(asks[0][0])
            spread = (ba - bb) / ((ba + bb) / 2) * 1e4
            if spread > self.settings.get("max_spread_bps", 8):
                d["status"] = f"Reddedildi: spread {spread:.1f} bps"
                return
            d["validated"] = True
            d["status"] = "Doğrulandı; geçmiş veri yükleniyor"
            self.symbols[sym] = SymbolState(sym, SymbolCandles(sym), LocalOrderBook(sym))
            self.universe.append(sym)
            self._apply_streams()
            await self._warm(sym)
            d["status"] = "İzleniyor" if self.symbols[sym].warm else "Yetersiz geçmiş"
        except BinanceUnavailable as e:
            d["status"] = f"Doğrulanamadı: {e}"
        finally:
            d.pop("checking", None)

    # ------------------------------------------------------------------ demo
    async def _demo_loop(self) -> None:
        rng = np.random.default_rng(42)
        speed = float(self.settings.get("demo_speed", 1.0) or 1.0)
        start = now_ms() // 60_000 * 60_000
        for sym, p in DEMO_SYMBOLS.items():
            ds = DemoSymbol(sym, p, rng)
            self._demo[sym] = ds
            st = SymbolState(sym, SymbolCandles(sym), LocalOrderBook(sym))
            m1 = ds.history(start - 60_000, 18_000 + 600)
            for tf in TIMEFRAMES:
                series = m1 if tf == "1m" else aggregate_series(m1, tf)
                st.candles.load_history(tf, series[-HIST_LIMITS[tf]:])
            # Yüksek zaman dilimi kovalarını canlı akışa hazırla
            for c in m1[-60:]:
                st.candles._feed_higher(c)
            st.warm = True
            st.quote_volume_24h = sum(c.quote_volume for c in m1[-1440:])
            st.change_24h_pct = (m1[-1].close / m1[-1440].close - 1) * 100
            st.funding_rate = 0.0001
            st.next_funding_ms = (now_ms() // 28_800_000 + 1) * 28_800_000
            self.symbols[sym] = st
        self.universe = list(DEMO_SYMBOLS)
        self.status, self.status_reason = "RUNNING", "DEMO modu: sentetik veri (gerçek piyasa değil)"
        for s in self.symbols:
            await self._enqueue_analysis(s)
        t = start
        tick_s = 5 / speed
        while True:
            # bir dakikayı 12 adımda üret
            cs = {}
            for sym, ds in self._demo.items():
                o = ds.price
                steps = ds.minute(t)
                cs[sym] = (o, steps)
            for k in range(12):
                await asyncio.sleep(tick_s)
                rnow = now_ms()
                for sym, (o, steps) in cs.items():
                    ds, st = self._demo[sym], self.symbols[sym]
                    part = steps[: k + 1]
                    ps = [o] + [p for p, _ in part]
                    qv = sum(q for _, q in part)
                    bias = float(np.clip(0.5 + ds.drift * 300 + rng.normal(0, 0.04), 0.2, 0.8))
                    c = Candle(t, o, max(ps), min(ps), ps[-1], qv / ps[-1], qv, int(qv / 2000) + 1, qv * bias / ps[-1], qv * bias, k == 11)
                    ds.price = ps[-1]
                    snap = ds.book_snapshot()
                    st.book.buffer.clear()
                    st.book.apply_snapshot(snap)
                    st.book.last_event_ms = rnow
                    bb, ba = float(snap["bids"][0][0]), float(snap["asks"][0][0])
                    st.ticker = BookTicker(bb, 1.0, ba, 1.0, rnow, rnow)
                    st.mark_price = ps[-1]
                    st.last_price = ps[-1]
                    b = int(rnow // 1000)
                    from app.market.state import FlowBucket
                    st.flow.append(FlowBucket(b, qv / (k + 1) * bias, qv / (k + 1) * (1 - bias)))
                    res = st.candles.on_kline(c, rnow)
                    if "1m" in res.closed_tfs:
                        self.stats["last_candle_close_ms"] = t + 60_000
                        await self._enqueue_analysis(sym)
            t += 60_000
            self._demo_clock = t

    # ------------------------------------------------------------------ analiz
    async def _enqueue_analysis(self, sym: str) -> None:
        try:
            self._analysis_q.put_nowait(sym)
        except asyncio.QueueFull:
            pass

    async def _analysis_loop(self) -> None:
        while True:
            sym = await self._analysis_q.get()
            st = self.symbols.get(sym)
            if st is None or not st.candles.series["1m"]:
                continue
            t0 = time.perf_counter()
            try:
                await self._analyze(st)
            except Exception:
                log.exception("Analiz hatası: %s", sym)
            lat = (time.perf_counter() - t0) * 1000
            self.stats["eval_latency_ms"] = (self.stats["eval_latency_ms"] + [lat])[-500:]
            self.stats["evaluations"] += 1

    def _frames(self, st: SymbolState) -> dict:
        return {tf: build_frame(tf, st.candles.arrays(tf)) for tf in TIMEFRAMES}

    async def _analyze(self, st: SymbolState) -> None:
        frames = await asyncio.to_thread(self._frames, st)
        f1 = frames["1m"]
        if len(f1) < 50:
            return
        i = len(f1) - 1
        tfs = {tf: snapshot(f) for tf, f in frames.items() if len(f)}
        live_px = st.ticker.mid if st.ticker else st.last_price
        chg = {}
        for m in (1, 3, 5, 10, 15):
            chg[f"chg_{m}m"] = round((live_px / f1.c[-m] - 1) * 100, 4) if live_px and len(f1) >= m else None
        btc = self.symbols.get("BTCUSDT")
        eth = self.symbols.get("ETHUSDT")
        rel = relative_metrics(f1.c, btc.candles.arrays("1m", 200)["c"] if btc else None, eth.candles.arrays("1m", 200)["c"] if eth else None) if st.symbol not in ("BTCUSDT",) else {}
        st.analysis = {"tf": tfs, **chg, "relative": rel, "updated_ms": now_ms(),
                       "patterns": self._patterns(f1, i)}
        if st.symbol in ("BTCUSDT", "ETHUSDT") or not self.context:
            self.context = market_context(self.symbols, {s: x.analysis for s, x in self.symbols.items() if x.analysis})
        if not self.running:
            return
        n = now_ms()
        ps = self.settings.get("max_data_age_s", 5) * 1000
        book = st.book.metrics(n, max_age_ms=max(ps, 5000)) if (st.book.synced or self.mode != "DEMO") else None
        notional = 10_000.0 * self.settings["paper"]["margin_pct"] / 100
        slip = st.book.slippage_bps("BUY", notional) if book and book.available else None
        fi, _, _ = st.flow_imbalance(60, n)
        missing = len(st.candles.missing_1m(60))
        v = MarketView(
            symbol=st.symbol, frames=frames, i=i, settings=self.settings, mode=self.signal_mode,
            bid=st.ticker.bid if st.ticker else None, ask=st.ticker.ask if st.ticker else None,
            data_age_ms=st.data_age_ms(n), book=book.to_dict() if book else {"available": False, "reason": "Emir defteri yok"},
            slippage_bps=slip, flow_imbalance_60s=fi, oi_change_15m=st.oi_change_pct(15), funding_rate=st.funding_rate,
            next_funding_ms=st.next_funding_ms, context=self.context, relative=rel, missing_1m=missing, warm=st.warm,
        )
        events = self.engine.on_bar(v, self.settings.get("strategies"))
        for ev in events:
            await self._handle_event(ev, v, st)
        # bekleyen kurulumların durumunu kalıcılaştır
        for s in self.engine.active_for(st.symbol):
            if s.state == State.AWAITING_CONFIRMATION and s.meta.get("_pstate") != "AWAITING_CONFIRMATION":
                s.meta["_pstate"] = "AWAITING_CONFIRMATION"
                await self._persist_state(s.key, State.AWAITING_CONFIRMATION)
        lat_close = n - (int(f1.t[i]) + 60_000)
        st.analysis["close_to_eval_ms"] = lat_close
        hub.broadcast({"type": "analysis", "symbol": st.symbol, "close_to_eval_ms": lat_close})

    def _patterns(self, f, i) -> list[str]:
        from app.analysis.patterns import C, detect_all
        prev = C(f.o[i - 1], f.h[i - 1], f.l[i - 1], f.c[i - 1]) if i > 0 else None
        a = f.val("atr", i)
        return detect_all(prev, C(f.o[i], f.h[i], f.l[i], f.c[i]), a if math.isfinite(a) else 0)

    # ------------------------------------------------------------------ olaylar ve kalıcılık
    async def _handle_event(self, ev: EngineEvent, v: MarketView, st: SymbolState) -> None:
        s = ev.setup
        strat = self.strategies[s.strategy]
        if ev.kind == "detected":
            async with sessionmaker()() as db:
                row = Signal(uid=f"{self.signal_mode}:{s.key}", mode=self.signal_mode, symbol=s.symbol, strategy=s.strategy,
                             strategy_version=s.version, direction=s.direction, state=State.SETUP_DETECTED.value,
                             evidence=list(s.evidence), levels={"level": s.level, "invalidation": s.invalidation,
                                                                "rel_volume": v.m1.val("rv", v.i)},
                             observed_price=v.price, context={"regime": self.context.get("regime"), "flags": self.context.get("flags")})
                db.add(row)
                try:
                    await db.flush()
                    db.add(SignalEvent(signal_id=row.id, from_state=None, to_state=State.SETUP_DETECTED.value))
                    await db.commit()
                    self.db_ids[s.key] = row.id
                except Exception:
                    await db.rollback()  # aynı uid zaten var (yeniden başlatma sonrası)
            hub.broadcast({"type": "signal", "event": "detected", "symbol": s.symbol, "strategy": s.strategy, "direction": s.direction})
            return
        if ev.kind in ("invalidated", "expired"):
            await self._persist_state(s.key, State.INVALIDATED if ev.kind == "invalidated" else State.EXPIRED, reasons=[ev.reason] if ev.reason else [])
            return
        e = ev.evaluation or {}
        if e.get("score") is not None:
            self._live_score[s.symbol] = e["score"]
        comp = dict(e.get("components", {}))
        comp["_conflicts"] = e.get("conflicts", [])
        fields = dict(score=e.get("score"), score_components=comp, risk=e.get("risk", {}),
                      evidence=list(dict.fromkeys(s.evidence + e.get("evidence", []))), observed_price=e.get("observed_price"),
                      context={**{k: self.context.get(k) for k in ("regime", "flags", "conflicts", "btc_direction", "eth_direction", "breadth_up_pct")},
                               "relative": v.relative})
        if ev.kind == "rejected":
            self.stats["signals_rejected"] += 1
            await self._persist_state(s.key, State.REJECTED, reasons=e.get("reasons", []), **fields)
            hub.broadcast({"type": "signal", "event": "rejected", "symbol": s.symbol, "reasons": [REASONS_TR.get(r, r) for r in e.get("reasons", [])]})
            return
        # teyit edildi
        self.stats["signals_confirmed"] += 1
        now = utcnow()
        expires = now + timedelta(seconds=self.settings.get("alert_expiry_s", 90))
        sid = await self._persist_state(s.key, State.CONFIRMED, confirmed_at=now, expires_at=expires, **fields)
        hub.broadcast({"type": "signal", "event": "confirmed", "symbol": s.symbol, "score": e.get("score"), "direction": s.direction})
        if sid is None:
            return
        risk = e.get("risk", {})
        self.tracked[sid] = {"symbol": s.symbol, "direction": s.direction, "entry": risk.get("entry_price"),
                             "invalidation": s.invalidation, "obstacle": risk.get("obstacle"), "t0": time.time(),
                             "marks": {}, "mfe": 0.0, "mae": 0.0, "hit": None, "alerted": False, "atr": v.atr1,
                             "horizon": self.settings.get("horizon_minutes", 10), "done_state": False}
        if (e.get("score") or 0) >= self.settings.get("alert_threshold", 85):
            asyncio.create_task(self._alert(sid, s.key, strat.name))
        elif (e.get("score") or 0) >= self.settings["paper"].get("min_score", 70):
            asyncio.create_task(self._paper_open(sid))

    async def _persist_state(self, key: str, state: State, reasons: list[str] | None = None, **fields) -> int | None:
        uid = f"{self.signal_mode}:{key}"
        async with sessionmaker()() as db:
            row = (await db.execute(select(Signal).where(Signal.uid == uid))).scalar_one_or_none()
            if row is None:
                return None
            prev = row.state
            row.state = state.value
            if reasons is not None:
                row.rejection_reasons = [{"code": r, "text": REASONS_TR.get(r, r)} for r in reasons]
            for k, val in fields.items():
                setattr(row, k, val)
            if state in (State.INVALIDATED, State.EXPIRED, State.COMPLETED, State.REJECTED):
                row.closed_at = utcnow()
            db.add(SignalEvent(signal_id=row.id, from_state=prev, to_state=state.value,
                               note=", ".join(REASONS_TR.get(r, r) for r in (reasons or [])) or None))
            await db.commit()
            return row.id

    async def _signal_dict(self, sid: int) -> dict | None:
        async with sessionmaker()() as db:
            r = await db.get(Signal, sid)
            if r is None:
                return None
            return {c.name: getattr(r, c.name) for c in Signal.__table__.columns}

    # ------------------------------------------------------------------ bildirim
    async def _alert(self, sid: int, key: str, strategy_name: str) -> None:
        """Göndermeden hemen önce: geçerlilik, taze fiyat, veri yaşı, maliyet-ayarlı risk, kaçan hareket, tekrar kontrolü."""
        t0 = time.perf_counter()
        sig = await self._signal_dict(sid)
        if sig is None:
            return
        st = self.symbols.get(sig["symbol"])
        reasons = []
        n = now_ms()
        if st is None or st.ticker is None:
            reasons.append("STALE_DATA")
        else:
            age = n - st.ticker.recv_ms
            if age > self.settings["max_data_age_s"] * 1000:
                reasons.append("STALE_DATA")
        conf = sig.get("confirmed_at")
        if conf and (utcnow() - conf).total_seconds() > self.settings.get("alert_expiry_s", 90):
            reasons.append("SIGNAL_TOO_OLD")
        tr = self.tracked.get(sid, {})
        sign = 1 if sig["direction"] == "LONG" else -1
        fresh_risk = None
        if not reasons and st and st.ticker:
            bid, ask = st.ticker.bid, st.ticker.ask
            px = ask if sign > 0 else bid
            inv = sig["levels"]["invalidation"]
            if (px - inv) * sign <= 0:
                reasons.append("INVALIDATED")
            atr = tr.get("atr") or 0
            if atr and abs(px - (sig.get("observed_price") or px)) > self.settings["max_move_since_confirm_atr"] * atr:
                reasons.append("MOVED_TOO_FAR")
            r0 = sig.get("risk") or {}
            fresh_risk = compute_risk(sig["direction"], bid, ask, inv, r0.get("obstacle"), r0.get("atr"),
                                      self.settings["fees"]["taker_pct"], r0.get("slippage_bps_one_way", self.settings["slippage_bps"]),
                                      st.funding_rate, st.next_funding_ms, n, self.settings.get("horizon_minutes", 10), r0.get("obstacle_label"))
            if fresh_risk["net_rr"] is None or fresh_risk["net_rr"] < self.settings["min_net_rr"]:
                reasons.append("LOW_RR")
            if fresh_risk["costs_dominate"]:
                reasons.append("COSTS_DOMINATE")
        # aynı sembol+yönde aktif (tamamlanmamış) uyarı veya bekleme süresi
        k = (sig["symbol"], sig["direction"])
        cooldown = self.settings["notifications"].get("cooldown_min", 15) * 60
        active_same = any(t.get("alerted") and not t.get("done_state") and t["symbol"] == k[0] and t["direction"] == k[1]
                          for i2, t in self.tracked.items() if i2 != sid)
        if active_same or time.time() - self._last_alert.get(k, 0) < cooldown:
            reasons.append("DUPLICATE")
        if reasons:
            await self._persist_state(key, State.REJECTED, reasons=reasons)
            self.tracked.pop(sid, None)
            return
        checked = utcnow()
        fields = {"alerted_at": checked}
        if fresh_risk:
            fields["risk"] = fresh_risk
            fields["observed_price"] = fresh_risk["entry_price"]
        await self._persist_state(key, State.ALERTED, **fields)
        self._last_alert[k] = time.time()
        tr["alerted"] = True
        sig = await self._signal_dict(sid)
        sig["strategy_name"] = strategy_name
        sig["horizon_min"] = self.settings.get("horizon_minutes", 10)
        tz = self.settings.get("timezone", "Europe/Istanbul")
        title, body_html = signal_message(sig, checked, self.cfg.app_base_url, tz, True)
        _, body_text = signal_message(sig, checked, self.cfg.app_base_url, tz, False)
        if self.signal_mode == "DEMO":
            title = "[DEMO] " + title
            body_html = "⚠️ DEMO — SENTETİK VERİ, GERÇEK PİYASA DEĞİL\n\n" + body_html
            body_text = "DEMO — SENTETİK VERİ\n\n" + body_text
        elif self.signal_mode == "TESTNET":
            title = "[TESTNET] " + title
            body_html = "⚠️ BINANCE TEST AĞI — GERÇEK PİYASA FİYATI DEĞİL\n\n" + body_html
            body_text = "BINANCE TEST AĞI — GERÇEK PİYASA DEĞİL\n\n" + body_text
        prefs = dict(self.settings["notifications"])
        if self.signal_mode in ("DEMO", "TESTNET"):
            prefs["telegram"] = prefs.get("telegram") and self.settings.get("demo_telegram", False)
        await self.notifier.notify(uid=sig["uid"], kind="SIGNAL", signal_id=sid, title=title, body_html=body_html,
                                   body_text=body_text, prefs=prefs, url=f"/grafik/{sig['symbol']}?sinyal={sid}", t0=t0)
        await self._paper_open(sid)

    async def _paper_open(self, sid: int) -> None:
        sig = await self._signal_dict(sid)
        if sig:
            try:
                await self.paper.on_signal(self.signal_mode, sig, self.settings)
            except Exception:
                log.exception("Sanal portföy hatası")

    def _quote(self, symbol: str):
        st = self.symbols.get(symbol)
        if not st or not st.ticker:
            return None
        return st.ticker.bid, st.ticker.ask, now_ms() - st.ticker.recv_ms

    # ------------------------------------------------------------------ saniyelik döngü
    async def _tick_loop(self) -> None:
        while True:
            await asyncio.sleep(1)
            try:
                await self._track_outcomes()
                nowdt = utcnow()
                for sym, st in list(self.symbols.items()):
                    if st.ticker and self.paper.open:
                        await self.paper.on_tick(sym, st.ticker.bid, st.ticker.ask, nowdt, self.settings, (st.funding_rate, st.next_funding_ms))
                hub.broadcast({"type": "tick", "mode": self.mode, "signal_mode": self.signal_mode, "status": self.status, "rows": self.market_rows(compact=True)})
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Tick döngüsü hatası")

    async def _track_outcomes(self) -> None:
        t = time.time()
        for sid, tr in list(self.tracked.items()):
            st = self.symbols.get(tr["symbol"])
            if st is None or st.ticker is None or tr["entry"] is None:
                continue
            sign = 1 if tr["direction"] == "LONG" else -1
            px = st.ticker.bid if sign > 0 else st.ticker.ask  # gerçekleştirilebilir çıkış fiyatı
            ret = (px - tr["entry"]) / tr["entry"] * 100 * sign
            tr["mfe"], tr["mae"] = max(tr["mfe"], ret), min(tr["mae"], ret)
            el = (t - tr["t0"]) / 60
            if tr["hit"] is None:
                if (px - tr["invalidation"]) * sign <= 0:
                    tr["hit"] = ("INVALIDATION", round(el, 2))
                elif tr["obstacle"] is not None and (px - tr["obstacle"]) * sign >= 0:
                    tr["hit"] = ("TARGET", round(el, 2))
            for h in HORIZONS:
                if el >= h and str(h) not in tr["marks"]:
                    tr["marks"][str(h)] = round(ret, 4)
            outcome = {"returns_pct": tr["marks"], "mfe_pct": round(tr["mfe"], 4), "mae_pct": round(tr["mae"], 4),
                       "first_barrier": tr["hit"][0] if tr["hit"] else None, "barrier_min": tr["hit"][1] if tr["hit"] else None,
                       "entry_ref": tr["entry"], "basis": "gerçekleştirilebilir fiyat (bid/ask), maliyetsiz"}
            if not tr["done_state"] and (el >= tr["horizon"] or (tr["hit"] and tr["hit"][0] == "INVALIDATION")):
                tr["done_state"] = True
                state = State.INVALIDATED if tr["hit"] and tr["hit"][0] == "INVALIDATION" else State.COMPLETED
                key = await self._key_for(sid)
                if key:
                    await self._persist_state(key, state, outcome=outcome)
                if state == State.INVALIDATED and tr.get("alerted") and self.settings["notifications"].get("invalidation"):
                    sig = await self._signal_dict(sid)
                    ti, bo = state_message(sig, "INVALIDATED", self.settings.get("timezone"))
                    await self.notifier.notify(uid=sig["uid"], kind="INVALIDATED", signal_id=sid, title=ti, body_html=bo,
                                               body_text=bo, prefs=self.settings["notifications"])
            if el >= 30:
                async with sessionmaker()() as db:
                    await db.execute(update(Signal).where(Signal.id == sid).values(outcome=outcome))
                    await db.commit()
                self.tracked.pop(sid, None)

    async def _key_for(self, sid: int) -> str | None:
        async with sessionmaker()() as db:
            r = await db.get(Signal, sid)
            return r.uid.split(":", 1)[1] if r else None

    # ------------------------------------------------------------------ API görünümleri
    def market_rows(self, compact: bool = False) -> list[dict]:
        n = now_ms()
        rows = []
        best: dict[str, float] = {}
        for s in self.engine.active.values():
            best[s.symbol] = max(best.get(s.symbol, 0), 1)
        for sym, st in self.symbols.items():
            a = st.analysis or {}
            t1 = a.get("tf", {}).get("1m", {})
            t5 = a.get("tf", {}).get("5m", {})
            px = st.ticker.mid if st.ticker else st.last_price
            row = {
                "symbol": sym, "price": px, "bid": st.ticker.bid if st.ticker else None, "ask": st.ticker.ask if st.ticker else None,
                "chg_1m": a.get("chg_1m"), "chg_3m": a.get("chg_3m"), "chg_5m": a.get("chg_5m"),
                "chg_10m": a.get("chg_10m"), "chg_15m": a.get("chg_15m"), "chg_24h": st.change_24h_pct,
                "rel_volume": t1.get("rv"), "trend": t5.get("trend"), "rsi": t1.get("rsi"),
                "funding": st.funding_rate, "oi_chg_15m": st.oi_change_pct(15),
                "spread_bps": st.ticker.spread_bps if st.ticker else None,
                "score": self._live_score.get(sym),
                "active_setups": len(self.engine.active_for(sym)),
                "data_age_ms": st.data_age_ms(n), "warm": st.warm, "qv_24h": st.quote_volume_24h,
            }
            rows.append(row)
        return rows

    def health(self) -> dict:
        lat = sorted(self.stats["eval_latency_ms"])
        n = now_ms()
        stale = [s for s, st in self.symbols.items() if (st.data_age_ms(n) or 1e12) > 15_000]
        nl = sorted(self.notifier.stats["latency_ms"])
        return {
            "mode": self.mode, "signal_mode": self.signal_mode, "status": self.status, "status_reason": self.status_reason,
            "is_leader": self.is_leader, "monitoring": self.running, "monitoring_until": self.settings.get("monitoring", {}).get("until"),
            "uptime_s": (utcnow() - self.started_at).total_seconds(),
            "symbols": len(self.symbols), "warm_symbols": sum(1 for s in self.symbols.values() if s.warm),
            "stale_symbols": stale[:20], "stale_count": len(stale),
            "ws": {"market": self.ws_market.stats.to_dict(), "public": self.ws_public.stats.to_dict()},
            "rest": {"last_ok_ms": self.rest.last_ok_ms, "last_error": self.rest.last_error, "errors": self.rest.error_count,
                     "requests": self.rest.request_count, "weight_used_1m": self.rest.limiter.used, "restricted": self.rest.restricted,
                     "time_offset_ms": self.rest.time_offset_ms},
            "processing": {"eval_p50_ms": lat[len(lat) // 2] if lat else None, "eval_p95_ms": lat[int(len(lat) * .95)] if lat else None,
                           "evaluations": self.stats["evaluations"],
                           "last_candle_close_ms": self.stats["last_candle_close_ms"]},
            "candles": {"missing": self.stats["missing_candles"], "recoveries": self.stats["gap_recoveries"],
                        "native_fallbacks": self.stats["native_fallbacks"]},
            "books": {"synced": sum(1 for s in self.symbols.values() if s.book.synced),
                      "resyncs": sum(s.book.resyncs for s in self.symbols.values())},
            "notifications": {**{k: v for k, v in self.notifier.stats.items() if k != "latency_ms"},
                              "latency_p50_ms": nl[len(nl) // 2] if nl else None,
                              "telegram_configured": self.cfg.telegram_configured, "webpush_configured": self.cfg.webpush_configured},
            "signals": {"active_setups": len(self.engine.active), "tracked": len(self.tracked),
                        "confirmed": self.stats["signals_confirmed"], "rejected": self.stats["signals_rejected"]},
            "warnings": self.stats["warnings"][:20],
            "last_update_ms": max([st.candles.last_update_ms for st in self.symbols.values()] + [0]) or None,
        }


scanner: Scanner | None = None
