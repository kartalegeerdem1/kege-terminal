"""Piyasa yapısı: salınım noktaları, HH/HL/LH/LL, destek/direnç, BOS/CHoCH, süpürme, konsolidasyon.

Önemli: k-sol/k-sağ fraktal salınım noktası i, ancak i+k mumu kapandıktan sonra bilinir.
Bu nedenle her salınım noktası `confirmed_at` (=i+k) indeksini taşır ve analiz bir `upto`
indeksi için yalnızca confirmed_at <= upto olan noktaları kullanır (ileriye bakma yok).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class Swing:
    index: int
    confirmed_at: int
    price: float
    kind: str  # "H" | "L"


def find_swings(h: np.ndarray, l: np.ndarray, k: int = 3) -> list[Swing]:
    out: list[Swing] = []
    n = len(h)
    for i in range(k, n - k):
        hw, lw = h[i - k:i + k + 1], l[i - k:i + k + 1]
        if h[i] == hw.max() and np.argmax(hw) == k:
            out.append(Swing(i, i + k, float(h[i]), "H"))
        if l[i] == lw.min() and np.argmin(lw) == k:
            out.append(Swing(i, i + k, float(l[i]), "L"))
    return out


def swings_known_at(swings: list[Swing], upto: int) -> list[Swing]:
    return [s for s in swings if s.confirmed_at <= upto]


@dataclass
class StructureState:
    trend: str  # "UP" | "DOWN" | "RANGE"
    labels: list[str]  # son HH/HL/LH/LL etiketleri
    last_high: Swing | None
    last_low: Swing | None
    bos: str | None  # "UP" | "DOWN"
    choch: str | None
    supports: list[dict]
    resistances: list[dict]
    range_high: float | None
    range_low: float | None
    in_consolidation: bool

    def to_dict(self) -> dict:
        return {
            "trend": self.trend, "labels": self.labels,
            "last_high": self.last_high.price if self.last_high else None,
            "last_low": self.last_low.price if self.last_low else None,
            "bos": self.bos, "choch": self.choch,
            "supports": self.supports, "resistances": self.resistances,
            "range_high": self.range_high, "range_low": self.range_low,
            "in_consolidation": self.in_consolidation,
        }


def classify_swings(swings: list[Swing]) -> list[tuple[Swing, str]]:
    out = []
    last_h = last_l = None
    for s in swings:
        if s.kind == "H":
            lab = "HH" if last_h is None or s.price > last_h.price else "LH"
            last_h = s
        else:
            lab = "HL" if last_l is None or s.price > last_l.price else "LL"
            last_l = s
        out.append((s, lab))
    return out


def zones(swings: list[Swing], atr_value: float, price: float, max_zones: int = 4) -> tuple[list[dict], list[dict]]:
    """Salınım fiyatlarını ATR*0.35 tolerans ile kümeleyerek destek/direnç bölgeleri üretir."""
    if not swings or not np.isfinite(atr_value) or atr_value <= 0:
        return [], []
    tol = atr_value * 0.35
    clusters: list[dict] = []
    for s in sorted(swings, key=lambda s: s.price):
        if clusters and s.price - clusters[-1]["high"] <= tol:
            c = clusters[-1]
            c["high"] = max(c["high"], s.price)
            c["low"] = min(c["low"], s.price)
            c["touches"] += 1
            c["last_index"] = max(c["last_index"], s.index)
        else:
            clusters.append({"low": s.price, "high": s.price, "touches": 1, "last_index": s.index})
    for c in clusters:
        c["mid"] = (c["low"] + c["high"]) / 2
    sup = sorted([c for c in clusters if c["mid"] < price], key=lambda c: price - c["mid"])[:max_zones]
    res = sorted([c for c in clusters if c["mid"] > price], key=lambda c: c["mid"] - price)[:max_zones]
    return sup, res


def analyze_structure(h: np.ndarray, l: np.ndarray, c: np.ndarray, atr_value: float, k: int = 3,
                      upto: int | None = None, range_lookback: int = 20) -> StructureState:
    upto = len(c) - 1 if upto is None else upto
    all_sw = find_swings(h[: upto + 1], l[: upto + 1], k)
    sw = swings_known_at(all_sw, upto)
    labeled = classify_swings(sw)
    labels = [lab for _, lab in labeled][-4:]
    highs = [s for s in sw if s.kind == "H"]
    lows = [s for s in sw if s.kind == "L"]
    last_high = highs[-1] if highs else None
    last_low = lows[-1] if lows else None

    recent = labels[-4:]
    up = sum(1 for x in recent if x in ("HH", "HL"))
    dn = sum(1 for x in recent if x in ("LH", "LL"))
    trend = "UP" if up >= 3 else "DOWN" if dn >= 3 else "RANGE"

    close = float(c[upto])
    bos = choch = None
    if last_high and close > last_high.price:
        if trend == "UP":
            bos = "UP"
        elif trend == "DOWN":
            choch = "UP"
    if last_low and close < last_low.price:
        if trend == "DOWN":
            bos = "DOWN"
        elif trend == "UP":
            choch = "DOWN"

    sup, res = zones(sw[-30:], atr_value, close)
    lo = max(0, upto - range_lookback + 1)
    rh, rl = float(h[lo:upto + 1].max()), float(l[lo:upto + 1].min())
    in_cons = bool(np.isfinite(atr_value) and atr_value > 0 and (rh - rl) < 3.0 * atr_value)
    return StructureState(trend, labels, last_high, last_low, bos, choch, sup, res, rh, rl, in_cons)


def prior_range(h: np.ndarray, l: np.ndarray, end_exclusive: int, lookback: int = 20) -> tuple[float, float]:
    """`end_exclusive` indeksinden ÖNCEKİ `lookback` mumun en yüksek/en düşük değeri.
    Kırılım seviyesi böylece yalnızca kırılımdan önce bilinen veriyle tanımlanır."""
    lo = max(0, end_exclusive - lookback)
    return float(h[lo:end_exclusive].max()), float(l[lo:end_exclusive].min())


def is_sweep(h: float, l: float, c: float, level: float, side: str) -> bool:
    """Likidite süpürmesi: fitil seviyenin ötesine geçer, kapanış seviyenin içinde kalır."""
    if side == "LOW":
        return l < level and c > level
    return h > level and c < level
