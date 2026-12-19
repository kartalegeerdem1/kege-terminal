from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from app.analysis.frame import Frame


class State(str, Enum):
    WATCHING = "WATCHING"
    SETUP_DETECTED = "SETUP_DETECTED"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    CONFIRMED = "CONFIRMED"
    ALERTED = "ALERTED"
    INVALIDATED = "INVALIDATED"
    EXPIRED = "EXPIRED"
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"


ACTIVE_STATES = {State.SETUP_DETECTED, State.AWAITING_CONFIRMATION}
TRACKING_STATES = {State.CONFIRMED, State.ALERTED}

REASONS_TR: dict[str, str] = {
    "STALE_DATA": "Veri güncel değil",
    "MISSING_CANDLES": "Eksik mum verisi",
    "NOT_WARM": "Yetersiz geçmiş veri (ısınma tamamlanmadı)",
    "BOOK_UNRELIABLE": "Emir defteri güvenilir değil",
    "SPREAD_TOO_HIGH": "Spread çok yüksek",
    "LOW_LIQUIDITY": "Yetersiz likidite",
    "CONFLICT": "Piyasa yönü çelişkili",
    "EXPIRED": "Kurulum süresi doldu",
    "INVALIDATED": "Teknik yapı bozuldu",
    "MOVED_TOO_FAR": "Hareket kaçtı",
    "COSTS_DOMINATE": "Maliyetler potansiyel hareketi aşıyor",
    "SINGLE_SPIKE": "Tek mumluk teyitsiz sıçrama",
    "DUPLICATE": "Yinelenen sinyal",
    "LOW_VOLUME": "Yetersiz hacim",
    "NOT_CONFIRMED": "Kırılım teyit edilmedi",
    "LOW_RR": "Risk/getiri oranı yetersiz",
    "LOW_SCORE": "Teknik kalite eşiğin altında",
    "SIGNAL_TOO_OLD": "Sinyal bildirim için çok eski",
    "MONITOR_STOPPED": "İzleme durduruldu",
}


@dataclass
class MarketView:
    symbol: str
    frames: dict[str, Frame]
    i: int  # 1m çerçevesinde değerlendirilen (kapanmış) mumun indeksi
    settings: dict[str, Any]
    mode: str = "LIVE"  # LIVE | DEMO | BACKTEST
    bid: float | None = None
    ask: float | None = None
    data_age_ms: int | None = None
    book: dict | None = None  # BookMetrics.to_dict()
    slippage_bps: float | None = None  # ölçülen (defterden) tek yön kayma
    flow_imbalance_60s: float | None = None
    oi_change_15m: float | None = None
    funding_rate: float | None = None
    next_funding_ms: int | None = None
    context: dict = field(default_factory=dict)
    relative: dict = field(default_factory=dict)
    missing_1m: int = 0
    warm: bool = True

    @property
    def m1(self) -> Frame:
        return self.frames["1m"]

    @property
    def close_ms(self) -> int:
        return int(self.m1.t[self.i]) + 60_000

    def htf_index(self, tf: str) -> int:
        f = self.frames.get(tf)
        return -1 if f is None or len(f) == 0 else f.index_at_close(self.close_ms)

    @property
    def price(self) -> float:
        if self.bid and self.ask:
            return (self.bid + self.ask) / 2
        return float(self.m1.c[self.i])

    @property
    def atr1(self) -> float:
        return self.m1.val("atr", self.i)


@dataclass
class Setup:
    symbol: str
    strategy: str
    version: str
    direction: str  # LONG | SHORT
    level: float  # tetik seviyesi (kırılım/retest/süpürme seviyesi)
    invalidation: float
    setup_bar_ms: int  # kurulumu tetikleyen kapanmış 1m mumun açılış zamanı
    max_bars: int  # teyit için beklenecek en fazla mum
    evidence: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    bars_waited: int = 0
    state: State = State.SETUP_DETECTED
    db_id: int | None = None

    @property
    def key(self) -> str:
        return f"{self.symbol}:{self.strategy}:{self.direction}:{self.setup_bar_ms}"

    @property
    def sign(self) -> int:
        return 1 if self.direction == "LONG" else -1


@dataclass
class Decision:
    action: str  # "wait" | "confirm" | "invalidate" | "expire"
    evidence: list[str] = field(default_factory=list)
    reason: str | None = None
