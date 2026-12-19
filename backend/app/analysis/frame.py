"""Özellik çerçevesi (Frame): bir zaman dilimi için tüm gösterge dizileri bir kez, nedensel olarak hesaplanır.

Hem canlı tarayıcı (son ~720 mum) hem geriye dönük test (tüm geçmiş) aynı kodu kullanır.
Strateji kodu yalnızca `i` indeksine (kapanmış son mum) ve öncesine bakar.
Yüksek zaman dilimi değerleri, ancak o mum kapandıktan sonra (open_time + tf <= 1m mumun kapanışı) kullanılır.
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field

import numpy as np

from app.analysis import indicators as ind
from app.analysis.structure import Swing, find_swings
from app.market.types import TIMEFRAMES


@dataclass
class Frame:
    tf: str
    t: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    v: np.ndarray
    q: np.ndarray
    tbq: np.ndarray
    ind: dict[str, np.ndarray] = field(default_factory=dict)
    swings: list[Swing] = field(default_factory=list)
    _swing_conf: list[int] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.c)

    def val(self, name: str, i: int) -> float:
        a = self.ind.get(name)
        if a is None or i < 0 or i >= len(a):
            return float("nan")
        return float(a[i])

    def known_swings(self, i: int) -> list[Swing]:
        """i. mum kapandığında bilinen salınım noktaları (confirmed_at <= i)."""
        k = bisect.bisect_right(self._swing_conf, i)
        return self.swings[:k]

    def last_known_swing(self, i: int, kind: str) -> Swing | None:
        for s in reversed(self.known_swings(i)):
            if s.kind == kind:
                return s
        return None

    def index_at_close(self, close_ms: int) -> int:
        """1m mumunun kapanış anı itibarıyla bu zaman diliminde KAPANMIŞ son mumun indeksi (-1 = yok)."""
        size = TIMEFRAMES[self.tf]
        # mum j kapanmış sayılır: t[j] + size <= close_ms
        return int(np.searchsorted(self.t, close_ms - size, side="right")) - 1


def build_frame(tf: str, a: dict[str, np.ndarray], swing_k: int = 3) -> Frame:
    f = Frame(tf, a["t"], a["o"], a["h"], a["l"], a["c"], a["v"], a["q"], a["tbq"])
    n = len(f.c)
    if n == 0:
        return f
    c, h, l, q = f.c, f.h, f.l, f.q
    I = f.ind
    I["ema9"], I["ema21"], I["ema50"], I["ema200"] = ind.ema(c, 9), ind.ema(c, 21), ind.ema(c, 50), ind.ema(c, 200)
    I["atr"] = ind.atr(h, l, c, 14)
    I["atr_pct"] = I["atr"] / c * 100
    I["adx"], I["pdi"], I["mdi"] = ind.adx(h, l, c, 14)
    I["rsi"] = ind.rsi(c, 14)
    I["macd"], I["macd_signal"], I["macd_hist"] = ind.macd(c)
    I["bb_mid"], I["bb_up"], I["bb_lo"], I["bb_width"] = ind.bollinger(c, 20, 2.0)
    I["bb_width_rank"] = ind.percentile_rank(I["bb_width"], 120)
    I["vol_rank"] = ind.percentile_rank(I["atr_pct"], 120)
    I["rv"] = ind.relative_volume(q, 3, 20)
    I["vol_ma20"] = ind.sma(q, 20)
    I["vol_accel"] = ind.volume_acceleration(q, 5)
    I["obv"] = ind.obv(c, f.v)
    I["vwap"] = ind.vwap(f.t, h, l, c, f.v)
    I["momentum"] = ind.momentum(c, 10)
    I["roc"] = ind.roc(c, 10)
    I["rvol"] = ind.realized_vol(c, 30)
    buy, sell, delta = ind.taker_split(q, f.tbq)
    I["delta"] = delta
    I["cvd"] = np.cumsum(delta)
    q3 = ind.sma(q, 3) * 3
    b3 = ind.sma(f.tbq, 3) * 3
    with np.errstate(divide="ignore", invalid="ignore"):
        I["taker_buy_ratio3"] = np.where(q3 > 0, b3 / q3, np.nan)
    f.swings = find_swings(h, l, swing_k)
    f.swings.sort(key=lambda s: (s.confirmed_at, s.index))
    f._swing_conf = [s.confirmed_at for s in f.swings]
    return f


def trend_at(f: Frame, j: int) -> str:
    if j < 0:
        return "UNKNOWN"
    c, e21, e50 = f.c[j], f.val("ema21", j), f.val("ema50", j)
    if np.isnan(e21) or np.isnan(e50):
        return "UNKNOWN"
    if c > e21 > e50:
        return "UP"
    if c < e21 < e50:
        return "DOWN"
    return "NEUTRAL"


def structure_trend(f: Frame, i: int) -> str:
    """Son 4 bilinen salınım etiketinden HH/HL vs LH/LL çoğunluğu."""
    sw = f.known_swings(i)[-8:]
    last_h = last_l = None
    labels = []
    for s in sw:
        if s.kind == "H":
            if last_h is not None:
                labels.append("HH" if s.price > last_h else "LH")
            last_h = s.price
        else:
            if last_l is not None:
                labels.append("HL" if s.price > last_l else "LL")
            last_l = s.price
    labels = labels[-4:]
    up = sum(1 for x in labels if x in ("HH", "HL"))
    dn = sum(1 for x in labels if x in ("LH", "LL"))
    return "UP" if up >= 3 else "DOWN" if dn >= 3 else "RANGE"


def snapshot(f: Frame, i: int | None = None) -> dict:
    """Arayüz ve bağlam için bir zaman diliminin özet değerleri."""
    if len(f) == 0:
        return {"ready": False, "bars": 0}
    i = len(f) - 1 if i is None else i

    def g(name):
        v = f.val(name, i)
        return None if np.isnan(v) else round(v, 10)

    return {
        "ready": len(f) >= 200, "bars": len(f), "close": float(f.c[i]), "t": int(f.t[i]),
        **{k: g(k) for k in ("ema9", "ema21", "ema50", "ema200", "vwap", "adx", "pdi", "mdi", "rsi", "macd",
                              "macd_signal", "macd_hist", "momentum", "roc", "atr", "atr_pct", "bb_mid", "bb_up",
                              "bb_lo", "bb_width", "bb_width_rank", "vol_rank", "rv", "vol_ma20", "vol_accel",
                              "rvol", "taker_buy_ratio3")},
        "cvd_20": float(f.ind["delta"][max(0, i - 19):i + 1].sum()),
        "trend": trend_at(f, i),
        "structure_trend": structure_trend(f, i),
    }
