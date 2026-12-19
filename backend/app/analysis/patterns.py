"""Mum formasyonları. Her fonksiyon tek bir kapanmış mum (ve gerekiyorsa önceki mum) kullanır."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class C:
    o: float
    h: float
    l: float
    c: float

    @property
    def rng(self) -> float:
        return max(self.h - self.l, 1e-12)

    @property
    def body(self) -> float:
        return abs(self.c - self.o)

    @property
    def upper(self) -> float:
        return self.h - max(self.o, self.c)

    @property
    def lower(self) -> float:
        return min(self.o, self.c) - self.l

    @property
    def bull(self) -> bool:
        return self.c > self.o

    @property
    def bear(self) -> bool:
        return self.c < self.o


def body_ratio(x: C) -> float:
    return x.body / x.rng


def doji(x: C) -> bool:
    return body_ratio(x) <= 0.1


def hammer(x: C) -> bool:
    return x.lower >= 2 * x.body and x.upper <= 0.25 * x.rng and body_ratio(x) < 0.4


def shooting_star(x: C) -> bool:
    return x.upper >= 2 * x.body and x.lower <= 0.25 * x.rng and body_ratio(x) < 0.4


def pin_bar(x: C) -> str | None:
    if x.lower >= 0.6 * x.rng:
        return "BULL"
    if x.upper >= 0.6 * x.rng:
        return "BEAR"
    return None


def bullish_engulfing(prev: C, x: C) -> bool:
    return prev.bear and x.bull and x.c >= prev.o and x.o <= prev.c and x.body > prev.body


def bearish_engulfing(prev: C, x: C) -> bool:
    return prev.bull and x.bear and x.c <= prev.o and x.o >= prev.c and x.body > prev.body


def inside_bar(prev: C, x: C) -> bool:
    return x.h <= prev.h and x.l >= prev.l


def outside_bar(prev: C, x: C) -> bool:
    return x.h > prev.h and x.l < prev.l


def strong_momentum(x: C, atr_value: float) -> str | None:
    if atr_value > 0 and x.body >= 1.2 * atr_value and body_ratio(x) >= 0.7:
        return "BULL" if x.bull else "BEAR"
    return None


def wick_rejection(x: C, side: str) -> bool:
    """side='LOW': alt fitil reddi (alıcılar), 'HIGH': üst fitil reddi."""
    if side == "LOW":
        return x.lower >= 0.5 * x.rng and x.c > x.l + 0.5 * x.rng
    return x.upper >= 0.5 * x.rng and x.c < x.h - 0.5 * x.rng


def detect_all(prev: C | None, x: C, atr_value: float) -> list[str]:
    out = []
    if doji(x):
        out.append("Doji")
    if hammer(x):
        out.append("Çekiç")
    if shooting_star(x):
        out.append("Kayan yıldız")
    pb = pin_bar(x)
    if pb:
        out.append("Pin bar (yükseliş)" if pb == "BULL" else "Pin bar (düşüş)")
    sm = strong_momentum(x, atr_value)
    if sm:
        out.append("Güçlü yükseliş mumu" if sm == "BULL" else "Güçlü düşüş mumu")
    if prev is not None:
        if bullish_engulfing(prev, x):
            out.append("Yutan boğa")
        if bearish_engulfing(prev, x):
            out.append("Yutan ayı")
        if inside_bar(prev, x):
            out.append("İç çubuk")
        if outside_bar(prev, x):
            out.append("Dış çubuk")
    return out
