import copy

import numpy as np

from app.analysis.frame import build_frame
from app.db.settings_store import DEFAULT_SETTINGS
from app.market.candles import aggregate_series
from app.market.types import Candle
from app.signals.base import MarketView


def mk_candles(closes, start=1_764_547_200_000, vol=1000.0, vols=None, wick=0.0005, opens=None, highs=None, lows=None, tbr=0.5):
    out = []
    prev = closes[0]
    for k, c in enumerate(closes):
        o = opens[k] if opens is not None else prev
        h = highs[k] if highs is not None else max(o, c) * (1 + wick)
        l = lows[k] if lows is not None else min(o, c) * (1 - wick)
        q = vols[k] if vols is not None else vol
        t = tbr[k] if isinstance(tbr, (list, np.ndarray)) else tbr
        out.append(Candle(start + k * 60_000, o, h, l, c, q / c, q, 10, q * t / c, q * t, True))
        prev = c
    return out


def arrays(cs):
    return {
        "t": np.array([c.open_time for c in cs], dtype=np.int64), "o": np.array([c.open for c in cs]),
        "h": np.array([c.high for c in cs]), "l": np.array([c.low for c in cs]), "c": np.array([c.close for c in cs]),
        "v": np.array([c.volume for c in cs]), "q": np.array([c.quote_volume for c in cs]), "tbq": np.array([c.taker_buy_quote for c in cs]),
    }


def frames_for(m1):
    fr = {"1m": build_frame("1m", arrays(m1))}
    for tf in ("3m", "5m", "15m", "1h"):
        fr[tf] = build_frame(tf, arrays(aggregate_series(m1, tf)))
    return fr


def view(m1, i=None, frames=None, **kw):
    fr = frames or frames_for(m1)
    st = copy.deepcopy(DEFAULT_SETTINGS)
    st.update(kw.pop("settings", {}))
    i = len(m1) - 1 if i is None else i
    return MarketView("TESTUSDT", fr, i, st, **kw)
