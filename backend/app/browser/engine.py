"""Tarayıcı sürümü için analiz motoru (Pyodide içinde çalışır; ağ ve veritabanı bağımsız).

Sunucu sürümüyle AYNI modülleri kullanır: mum yöneticisi, göstergeler, yapı, bağlam, A–F stratejileri,
puan, zorunlu red koşulları ve risk hesabı. Veri alımı (Binance REST/WebSocket) tarayıcıdaki JavaScript'te yapılır;
JavaScript bu sınıfa yalnızca kapanmış mumları ve o anki fiyat/derinlik bilgisini verir. Tüm giriş/çıkış JSON metnidir.
"""
from __future__ import annotations

import json
import math
from typing import Any

import numpy as np

from app.analysis.context import market_context, relative_metrics
from app.analysis.frame import build_frame, snapshot
from app.analysis.patterns import C, detect_all
from app.defaults import DEFAULT_SETTINGS, _merge
from app.market.candles import SymbolCandles
from app.market.orderbook import LocalOrderBook
from app.market.types import TIMEFRAMES, Candle
from app.signals.base import REASONS_TR, MarketView
from app.signals.engine import SignalEngine
from app.signals.strategies import all_strategies

WARM_BARS = {"1m": 300, "3m": 210, "5m": 210, "15m": 210, "1h": 210}


def _clean(x: Any) -> Any:
    """numpy türlerini ve NaN/sonsuz değerleri JSON'a uygun hale getirir."""
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (np.floating, float)):
        f = float(x)
        return f if math.isfinite(f) else None
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


class _Sym:
    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        self.candles = SymbolCandles(symbol)
        self.book = LocalOrderBook(symbol)
        self.warm = False
        self.analysis: dict | None = None


class BrowserEngine:
    def __init__(self, settings_json: str = "{}") -> None:
        self.settings = _merge(DEFAULT_SETTINGS, json.loads(settings_json or "{}"))
        self.strategies = all_strategies()
        self.engine = SignalEngine(self.strategies, self.settings.get("horizon_minutes", 10))
        self.symbols: dict[str, _Sym] = {}
        self.context: dict = {}

    # --- ayarlar ve evren ---
    def set_settings(self, settings_json: str) -> None:
        self.settings = _merge(DEFAULT_SETTINGS, json.loads(settings_json))
        self.engine.horizon_min = self.settings.get("horizon_minutes", 10)

    def rank(self, info_json: str, tickers_json: str, now_ms: int) -> str:
        """Sunucu sürümüyle aynı evren seçimi (uygunluk filtreleri + 24s hacim sıralaması)."""
        from app.market.universe import rank_universe
        size = int(min(60, max(5, self.settings.get("universe_size", 30))))
        always = list(dict.fromkeys(self.settings.get("always_include", []) + self.settings.get("watchlist", [])))
        chosen, excluded = rank_universe(json.loads(info_json), json.loads(tickers_json), int(now_ms), size, always,
                                         self.settings.get("min_quote_volume_24h", 20e6))
        return json.dumps({"chosen": chosen, "excluded": len(excluded)})

    def drop(self, symbol: str) -> str:
        self.symbols.pop(symbol, None)
        gone = self.engine.drop_symbol(symbol)
        return json.dumps([s.key for s in gone])

    def load_history(self, symbol: str, tf: str, rows_json: str, now_ms: int) -> str:
        st = self.symbols.setdefault(symbol, _Sym(symbol))
        rows = json.loads(rows_json)
        st.candles.load_history(tf, [Candle.from_rest(r) for r in rows], int(now_ms))
        st.warm = all(st.candles.ready(t, WARM_BARS[t]) for t in TIMEFRAMES)
        return json.dumps({"warm": st.warm, "bars": {t: len(st.candles.series[t]) for t in TIMEFRAMES}})

    # --- canlı mumlar ---
    def on_kline(self, symbol: str, k_json: str, recv_ms: int) -> str:
        """WebSocket kline olayı (k nesnesi). Dönüş: kapanış var mı, eksik aralık var mı."""
        st = self.symbols.get(symbol)
        if st is None:
            return json.dumps({"closed": False})
        res = st.candles.on_kline(Candle.from_ws(json.loads(k_json)), int(recv_ms))
        gap = [res.gap_from, res.gap_to] if res.gap_from is not None else None
        incomplete = sorted({tf for tf, _ in st.candles.incomplete_buckets})
        return json.dumps({"closed": "1m" in res.closed_tfs, "gap": gap, "incomplete": incomplete,
                           "duplicate": res.duplicate})

    def insert_recovered(self, symbol: str, rows_json: str) -> str:
        st = self.symbols.get(symbol)
        if st is None:
            return "[]"
        return json.dumps(st.candles.insert_recovered([Candle.from_rest(r) for r in json.loads(rows_json)]))

    def incomplete(self, symbol: str) -> str:
        st = self.symbols.get(symbol)
        return json.dumps(sorted([[tf, b] for tf, b in st.candles.incomplete_buckets]) if st else [])

    def set_native(self, symbol: str, tf: str, row_json: str) -> None:
        st = self.symbols.get(symbol)
        if st is not None:
            st.candles.set_native(tf, Candle.from_rest(json.loads(row_json)))

    def candles(self, symbol: str, tf: str, n: int = 300) -> str:
        st = self.symbols.get(symbol)
        if st is None:
            return "[]"
        return json.dumps([c.to_dict() for c in list(st.candles.series[tf])[-int(n):]])

    # --- analiz ---
    def analyze(self, symbol: str, market_json: str) -> str:
        """Kapanan 1m mumdan sonra çağrılır. market: bid, ask, quote_ms, depth {bids, asks, u, E}, funding, next_funding, now_ms."""
        st = self.symbols.get(symbol)
        if st is None:
            return json.dumps({"ok": False})
        m = json.loads(market_json)
        now = int(m["now_ms"])
        frames = {tf: build_frame(tf, st.candles.arrays(tf)) for tf in TIMEFRAMES}
        f1 = frames["1m"]
        if len(f1) < 50:
            return json.dumps({"ok": False, "reason": "Yetersiz mum"})
        i = len(f1) - 1
        bid, ask = m.get("bid"), m.get("ask")
        live_px = (bid + ask) / 2 if bid and ask else float(f1.c[i])
        chg = {f"chg_{n}m": round((live_px / f1.c[-n] - 1) * 100, 4) if len(f1) >= n else None for n in (1, 3, 5, 15)}
        btc, eth = self.symbols.get("BTCUSDT"), self.symbols.get("ETHUSDT")
        rel = {} if symbol == "BTCUSDT" else relative_metrics(
            f1.c, btc.candles.arrays("1m", 200)["c"] if btc else None, eth.candles.arrays("1m", 200)["c"] if eth else None)
        prev = C(f1.o[i - 1], f1.h[i - 1], f1.l[i - 1], f1.c[i - 1]) if i > 0 else None
        a1 = f1.val("atr", i)
        st.analysis = {"tf": {tf: snapshot(f) for tf, f in frames.items() if len(f)}, **chg, "relative": rel,
                       "patterns": detect_all(prev, C(f1.o[i], f1.h[i], f1.l[i], f1.c[i]), a1 if math.isfinite(a1) else 0)}
        if symbol in ("BTCUSDT", "ETHUSDT") or not self.context:
            self.context = market_context(self.symbols, {s: x.analysis for s, x in self.symbols.items() if x.analysis})

        # Derinlik: Binance kısmi defter akışı (ilk 20 kademe). Kapsanmayan bantlar "ölçülemedi" olarak kalır.
        book = None
        slip = None
        d = m.get("depth")
        if d and d.get("bids") and d.get("asks"):
            st.book.apply_snapshot({"lastUpdateId": int(d.get("u") or 0), "bids": d["bids"], "asks": d["asks"]})
            st.book.last_event_ms = int(d.get("E") or now)
            bm = st.book.metrics(now, max_age_ms=int(self.settings["max_data_age_s"] * 1000))
            book = bm.to_dict()
            notional = self.settings["paper"]["starting_balance"] * self.settings["paper"]["margin_pct"] / 100
            slip = st.book.slippage_bps("BUY", notional) if bm.available else None
        else:
            book = {"available": False, "reason": "Emir defteri verisi yok"}
        quote_ms = m.get("quote_ms")
        v = MarketView(
            symbol=symbol, frames=frames, i=i, settings=self.settings, mode="LIVE",
            bid=bid, ask=ask, data_age_ms=(now - int(quote_ms)) if quote_ms else None, book=book,
            slippage_bps=slip, flow_imbalance_60s=None, oi_change_15m=None,
            funding_rate=m.get("funding"), next_funding_ms=m.get("next_funding"),
            context=self.context, relative=rel, missing_1m=len(st.candles.missing_1m(60)), warm=st.warm,
        )
        out_events = []
        for ev in self.engine.on_bar(v, self.settings.get("strategies")):
            s = ev.setup
            e = ev.evaluation or {}
            out_events.append({
                "kind": ev.kind, "key": s.key, "symbol": s.symbol, "strategy": s.strategy,
                "strategy_name": self.strategies[s.strategy].name, "version": s.version, "direction": s.direction,
                "level": s.level, "invalidation": s.invalidation, "setup_bar_ms": s.setup_bar_ms,
                "evidence": list(dict.fromkeys(list(s.evidence) + list(e.get("evidence", [])))),
                "reason": ev.reason, "reason_tr": REASONS_TR.get(ev.reason or "", ev.reason),
                "score": e.get("score"), "class_label": e.get("class_label"), "components": e.get("components"),
                "conflicts": e.get("conflicts"), "risk": e.get("risk"), "observed_price": e.get("observed_price"),
                "reasons": [{"code": r, "text": REASONS_TR.get(r, r)} for r in e.get("reasons", [])],
                "atr": v.atr1, "price": v.price,
            })
        a = st.analysis
        t = a["tf"]
        summary = {
            "symbol": symbol, "close": float(f1.c[i]), "t": int(f1.t[i]), "warm": st.warm,
            "chg_1m": a["chg_1m"], "chg_5m": a["chg_5m"], "chg_15m": a["chg_15m"],
            "trend_5m": t.get("5m", {}).get("trend"), "trend_15m": t.get("15m", {}).get("trend"), "trend_1h": t.get("1h", {}).get("trend"),
            "structure_1m": t.get("1m", {}).get("structure_trend"), "rsi_1m": t.get("1m", {}).get("rsi"),
            "rv_1m": t.get("1m", {}).get("rv"), "atr_pct_1m": t.get("1m", {}).get("atr_pct"),
            "adx_5m": t.get("5m", {}).get("adx"), "patterns": a["patterns"], "corr_btc": rel.get("corr_btc"),
            "rs_btc_15m": rel.get("rs_btc_15m"), "spread_bps": book.get("spread_bps") if book else None,
            "depth_05": (min(book["bid_depth"].get("0.5") or 0, book["ask_depth"].get("0.5") or 0) or None)
            if book and book.get("available") else None,
            "active": [{"strategy": s.strategy, "direction": s.direction, "state": s.state.value} for s in self.engine.active_for(symbol)],
        }
        return json.dumps(_clean({"ok": True, "events": out_events, "summary": summary, "context": self.context}))

    def fresh_risk(self, direction: str, bid: float, ask: float, invalidation: float, obstacle: float | None,
                   atr: float | None, slippage_bps: float | None, funding: float | None, next_funding: int | None,
                   now_ms: int, obstacle_label: str | None = None) -> str:
        """Gönderimden hemen önce taze alış/satış fiyatıyla maliyet sonrası risk (sunucudaki _alert ile aynı hesap)."""
        from app.signals.risk import compute_risk
        r = compute_risk(direction, float(bid), float(ask), float(invalidation), obstacle, atr,
                         self.settings["fees"]["taker_pct"],
                         slippage_bps if slippage_bps is not None else self.settings["slippage_bps"],
                         funding, next_funding, int(now_ms), self.settings.get("horizon_minutes", 10), obstacle_label)
        return json.dumps(_clean(r))

    def frames_for_chart(self, symbol: str, tf: str, n: int = 240) -> str:
        """Grafik için mumlar + EMA21/EMA50/VWAP (aynı gösterge kodu)."""
        st = self.symbols.get(symbol)
        if st is None:
            return json.dumps({"candles": []})
        f = build_frame(tf, st.candles.arrays(tf))
        k = max(0, len(f) - int(n))
        cs = list(st.candles.series[tf])[k:]

        def series(name):
            arr = f.ind.get(name)
            if arr is None:
                return []
            return [[int(f.t[j]), float(arr[j])] for j in range(k, len(f)) if np.isfinite(arr[j])]

        return json.dumps({"candles": [c.to_dict() for c in cs], "ema21": series("ema21"), "ema50": series("ema50"),
                           "vwap": series("vwap") if tf in ("1m", "3m", "5m", "15m") else []})
