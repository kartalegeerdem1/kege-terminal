"""Sinyal durum makinesi (saf; veritabanı ve ağ bağımsız). Canlı tarayıcı ve geriye dönük test aynı motoru kullanır.

WATCHING -> SETUP_DETECTED -> AWAITING_CONFIRMATION -> CONFIRMED -> ALERTED -> COMPLETED
                                     |                    |            |
                                     +-> INVALIDATED      +-> REJECTED +-> INVALIDATED (geçersizlik seviyesi)
                                     +-> EXPIRED
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.signals.base import MarketView, Setup, State
from app.signals.scoring import evaluate
from app.signals.strategies import Strategy


@dataclass
class EngineEvent:
    kind: str  # detected | invalidated | expired | confirmed | rejected
    setup: Setup
    evaluation: dict | None = None
    reason: str | None = None
    evidence: list[str] = field(default_factory=list)


class SignalEngine:
    def __init__(self, strategies: dict[str, Strategy], horizon_min: int = 10, assumed_spread_bps: float = 1.0) -> None:
        self.strategies = strategies
        self.active: dict[str, Setup] = {}
        self.horizon_min = horizon_min
        self.assumed_spread_bps = assumed_spread_bps

    def active_for(self, symbol: str) -> list[Setup]:
        return [s for s in self.active.values() if s.symbol == symbol]

    def on_bar(self, v: MarketView, enabled: dict[str, bool] | None = None) -> list[EngineEvent]:
        events: list[EngineEvent] = []
        bar_ms = int(v.m1.t[v.i])
        # 1) Mevcut kurulumları ilerlet
        for key, s in list(self.active.items()):
            if s.symbol != v.symbol or bar_ms <= s.setup_bar_ms:
                continue
            strat = self.strategies.get(s.strategy)
            if strat is None:
                del self.active[key]
                continue
            s.bars_waited += 1
            s.state = State.AWAITING_CONFIRMATION
            d = strat.update(s, v)
            if d.action == "wait":
                continue
            del self.active[key]
            if d.action == "invalidate":
                s.state = State.INVALIDATED
                events.append(EngineEvent("invalidated", s, reason=d.reason or "INVALIDATED"))
            elif d.action == "expire":
                s.state = State.EXPIRED
                events.append(EngineEvent("expired", s, reason=d.reason or "EXPIRED"))
            elif d.action == "confirm":
                s.evidence.extend(d.evidence)
                ev = evaluate(s, v, self.horizon_min, self.assumed_spread_bps)
                if ev["reasons"]:
                    s.state = State.REJECTED
                    events.append(EngineEvent("rejected", s, ev, ev["reasons"][0], d.evidence))
                else:
                    s.state = State.CONFIRMED
                    events.append(EngineEvent("confirmed", s, ev, None, d.evidence))
        # 2) Yeni kurulumlar
        busy = {(s.strategy, s.direction) for s in self.active.values() if s.symbol == v.symbol}
        for code, strat in self.strategies.items():
            if enabled is not None and not enabled.get(code, True):
                continue
            for s in strat.detect(v):
                if (s.strategy, s.direction) in busy:
                    continue
                s.state = State.SETUP_DETECTED
                self.active[s.key] = s
                busy.add((s.strategy, s.direction))
                events.append(EngineEvent("detected", s))
        return events

    def drop_symbol(self, symbol: str) -> list[Setup]:
        gone = [s for s in self.active.values() if s.symbol == symbol]
        for s in gone:
            del self.active[s.key]
        return gone
