"""Sembol başına canlı piyasa durumu (bellekte, sınırlı)."""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field

from app.market.candles import SymbolCandles
from app.market.orderbook import LocalOrderBook
from app.market.types import BookTicker


@dataclass
class FlowBucket:
    sec: int
    buy_q: float = 0.0
    sell_q: float = 0.0


@dataclass
class SymbolState:
    symbol: str
    candles: SymbolCandles
    book: LocalOrderBook
    ticker: BookTicker | None = None
    mark_price: float | None = None
    index_price: float | None = None
    funding_rate: float | None = None
    next_funding_ms: int | None = None
    mark_ms: int | None = None
    last_price: float | None = None
    last_trade_ms: int | None = None
    last_agg_id: int = -1
    change_24h_pct: float | None = None
    quote_volume_24h: float | None = None
    oi: float | None = None
    oi_hist: deque = field(default_factory=lambda: deque(maxlen=48))  # (ms, oi)
    flow: deque = field(default_factory=lambda: deque(maxlen=900))  # 1 sn kovaları, 15 dk
    warm: bool = False
    warm_error: str | None = None
    added_ms: int = field(default_factory=lambda: int(time.time() * 1000))
    analysis: dict = field(default_factory=dict)

    def on_agg_trade(self, d: dict) -> bool:
        a = int(d["a"])
        if a <= self.last_agg_id:
            return False  # yinelenen
        self.last_agg_id = a
        p, q, t = float(d["p"]), float(d["q"]), int(d["T"])
        self.last_price = p
        self.last_trade_ms = t
        sec = t // 1000
        if not self.flow or self.flow[-1].sec < sec:
            self.flow.append(FlowBucket(sec))
        b = self.flow[-1] if self.flow[-1].sec == sec else next((x for x in reversed(self.flow) if x.sec == sec), None)
        if b is None:
            return True  # çok geç gelen olay: akış istatistiğine katma
        if d["m"]:  # alıcı piyasa yapıcı => agresif satış
            b.sell_q += p * q
        else:
            b.buy_q += p * q
        return True

    def flow_imbalance(self, seconds: int = 60, now_ms: int | None = None) -> tuple[float | None, float, float]:
        now_s = (now_ms or int(time.time() * 1000)) // 1000
        buy = sell = 0.0
        for b in reversed(self.flow):
            if now_s - b.sec >= seconds:
                break
            buy += b.buy_q
            sell += b.sell_q
        tot = buy + sell
        return ((buy - sell) / tot if tot > 0 else None), buy, sell

    def data_age_ms(self, now_ms: int | None = None) -> int | None:
        now = now_ms or int(time.time() * 1000)
        ts = [x for x in (self.ticker.recv_ms if self.ticker else None, self.candles.last_update_ms or None) if x]
        return now - max(ts) if ts else None

    def oi_change_pct(self, minutes: int = 15) -> float | None:
        if len(self.oi_hist) < 2:
            return None
        now_ms, now_oi = self.oi_hist[-1]
        past = [x for x in self.oi_hist if now_ms - x[0] >= minutes * 60_000]
        if not past:
            return None
        _, p = past[-1]
        return (now_oi / p - 1) * 100 if p else None
