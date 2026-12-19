import numpy as np

from app.analysis.frame import build_frame
from app.analysis.patterns import C, bearish_engulfing, bullish_engulfing, detect_all, doji, hammer, inside_bar, outside_bar, pin_bar, shooting_star, wick_rejection
from app.analysis.structure import analyze_structure, classify_swings, find_swings, is_sweep, prior_range, swings_known_at
from tests.helpers import arrays, mk_candles


def zigzag(n_waves=6, up=True):
    pts = []
    base = 100.0
    for k in range(n_waves):
        hi = base + 5 + (k * 2 if up else -k * 2)
        lo = base + (k * 2 if up else -k * 2)
        pts += list(np.linspace(lo, hi, 6)) + list(np.linspace(hi, lo + (1 if up else -1), 6))
    return np.array(pts)


def test_swings_require_confirmation_candles():
    c = zigzag()
    h, l = c + 0.1, c - 0.1
    sw = find_swings(h, l, 3)
    assert sw and all(s.confirmed_at == s.index + 3 for s in sw)
    first = sw[0]
    assert first not in swings_known_at(sw, first.confirmed_at - 1)
    assert first in swings_known_at(sw, first.confirmed_at)


def test_hh_hl_uptrend_and_ll_lh_downtrend():
    for up, want in ((True, "UP"), (False, "DOWN")):
        c = zigzag(up=up)
        st = analyze_structure(c + 0.1, c - 0.1, c, 1.0)
        assert st.trend == want, (up, st.labels)
    labels = [lab for _, lab in classify_swings(find_swings(zigzag() + .1, zigzag() - .1, 3))]
    assert "HH" in labels and "HL" in labels


def test_break_of_structure_and_choch():
    c = list(zigzag(up=True))
    c += [c[-1] + k for k in range(1, 15)]  # son tepeyi kır
    c = np.array(c)
    st = analyze_structure(c + .1, c - .1, c, 1.0)
    assert st.bos == "UP"
    d = list(zigzag(up=False))
    d += [d[-1] + k for k in range(1, 20)]
    d = np.array(d)
    st2 = analyze_structure(d + .1, d - .1, d, 1.0)
    assert st2.choch == "UP" or st2.trend != "DOWN"


def test_prior_range_excludes_breakout_candle():
    h = np.array([1, 2, 3, 10.0])
    l = np.array([0, 1, 2, 9.0])
    assert prior_range(h, l, 3, 3) == (3.0, 0.0)


def test_sweep_and_consolidation():
    assert is_sweep(10, 8.9, 9.5, 9.0, "LOW") and not is_sweep(10, 8.9, 8.95, 9.0, "LOW")
    assert is_sweep(11.2, 10, 10.5, 11.0, "HIGH")
    c = np.full(40, 100.0) + np.sin(np.arange(40)) * 0.1
    st = analyze_structure(c + 0.05, c - 0.05, c, 0.2)
    assert st.in_consolidation


def test_support_resistance_zones():
    c = zigzag()
    st = analyze_structure(c + .1, c - .1, c, 1.0)
    assert st.supports or st.resistances
    for z in st.supports:
        assert z["mid"] < c[-1]


def test_candlestick_patterns():
    assert doji(C(10, 11, 9, 10.05))
    assert hammer(C(10, 10.3, 8, 10.2)) and pin_bar(C(10, 10.3, 8, 10.2)) == "BULL"
    assert shooting_star(C(10, 12, 9.9, 9.95))
    assert bullish_engulfing(C(10, 10.1, 9, 9.2), C(9.1, 10.5, 9, 10.4))
    assert bearish_engulfing(C(9, 10.1, 8.9, 10), C(10.2, 10.3, 8.5, 8.8))
    assert inside_bar(C(10, 12, 8, 11), C(10, 11, 9, 10.5)) and outside_bar(C(10, 11, 9, 10.5), C(10, 12, 8, 11))
    assert wick_rejection(C(10, 10.2, 8, 10.1), "LOW")
    assert "Güçlü yükseliş mumu" in detect_all(None, C(10, 12.1, 9.95, 12), 1.0)
