import copy

import numpy as np
import pytest

from app.signals.base import State
from app.signals.engine import SignalEngine
from app.signals.scoring import classify, evaluate, total_score
from app.signals.strategies import BreakoutStrategy, SqueezeStrategy, SweepStrategy, all_strategies
from tests.helpers import frames_for, mk_candles, view


def base_series(n=400, seed=7):
    rng = np.random.default_rng(seed)
    return list(100 + np.cumsum(rng.normal(0, 0.03, n)))


def breakout_series(confirm_vol=4000.0, confirm_close_delta=0.09, tbr_last=0.7):
    closes = base_series()
    rng_top = max(closes[-20:])
    closes.append(rng_top + 0.05)          # kırılım mumu (kapanış seviyenin üstünde)
    closes.append(rng_top + confirm_close_delta)  # teyit mumu
    vols = [1000.0] * (len(closes) - 3) + [confirm_vol] * 3
    tbr = [0.5] * (len(closes) - 3) + [tbr_last] * 3
    return mk_candles(closes, vols=vols, tbr=tbr, wick=0.0003)


def test_breakout_requires_second_candle():
    m1 = breakout_series()
    st = BreakoutStrategy()
    v_setup = view(m1, len(m1) - 2)
    setups = st.detect(v_setup)
    assert [s.direction for s in setups] == ["LONG"]
    # seviye, kırılım mumu hariç önceki 20 mumdan
    f = v_setup.m1
    i = v_setup.i
    assert setups[0].level == pytest.approx(f.h[i - 20:i].max())
    eng = SignalEngine({"A": st})
    evs = eng.on_bar(v_setup)
    assert [e.kind for e in evs] == ["detected"]  # tek mum: teyit yok
    evs = eng.on_bar(view(m1, len(m1) - 1, frames=v_setup.frames, data_age_ms=100, bid=m1[-1].close - 0.001, ask=m1[-1].close + 0.001))
    assert evs and evs[0].kind in ("confirmed", "rejected")
    assert evs[0].setup.bars_waited == 1


def test_breakout_invalidated_when_close_back_inside():
    m1 = breakout_series(confirm_close_delta=-0.2)
    st = BreakoutStrategy()
    eng = SignalEngine({"A": st})
    fr = frames_for(m1)
    eng.on_bar(view(m1, len(m1) - 2, frames=fr))
    evs = eng.on_bar(view(m1, len(m1) - 1, frames=fr))
    assert evs[0].kind == "invalidated" and evs[0].reason == "NOT_CONFIRMED"


def test_breakout_low_volume_expires():
    m1 = breakout_series(confirm_vol=1000.0)
    closes = [c.close for c in m1] + [m1[-1].close + 0.05, m1[-1].close + 0.08]
    m1 = mk_candles(closes, wick=0.0003)
    eng = SignalEngine({"A": BreakoutStrategy()})
    fr = frames_for(m1)
    kinds = []
    for i in range(len(m1) - 4, len(m1)):
        kinds += [(e.kind, e.reason) for e in eng.on_bar(view(m1, i, frames=fr))]
    assert ("expired", "LOW_VOLUME") in kinds


def test_no_duplicate_setups_for_same_strategy_direction():
    m1 = breakout_series()
    eng = SignalEngine({"A": BreakoutStrategy()})
    fr = frames_for(m1)
    v = view(m1, len(m1) - 2, frames=fr)
    eng.on_bar(v)
    assert len(eng.active) == 1
    eng.on_bar(v)  # aynı mum tekrar işlenirse yeni kurulum yok
    assert len(eng.active) == 1


def test_setup_level_uses_no_future_data():
    m1 = breakout_series()
    fr = frames_for(m1)
    s1 = BreakoutStrategy().detect(view(m1, len(m1) - 2, frames=fr))
    m2 = copy.deepcopy(m1)
    m2[-1].high *= 1.5; m2[-1].close *= 1.4
    s2 = BreakoutStrategy().detect(view(m2, len(m2) - 2))
    assert s1[0].level == s2[0].level and s1[0].invalidation == s2[0].invalidation


def test_mandatory_rejections_stale_spread_single_spike():
    m1 = breakout_series()
    fr = frames_for(m1)
    s = BreakoutStrategy().detect(view(m1, len(m1) - 2, frames=fr))[0]
    px = m1[-1].close
    ev = evaluate(s, view(m1, frames=fr, data_age_ms=60_000, bid=px * 0.99, ask=px * 1.01, book={"available": False}))
    assert {"STALE_DATA", "SPREAD_TOO_HIGH", "BOOK_UNRELIABLE"} <= set(ev["reasons"])
    # tek mumluk sıçrama: hacmin tamamı ve aralık tek mumda
    closes = base_series() + [102.5, 102.6]
    vols = [1000.0] * (len(closes) - 1) + [90000.0]
    spike = mk_candles(closes, vols=vols, wick=0.0003)
    s2 = BreakoutStrategy().detect(view(spike, len(spike) - 2))
    ev2 = evaluate(s2[0], view(spike, data_age_ms=100, bid=102.59, ask=102.61))
    assert "SINGLE_SPIKE" in ev2["reasons"] or "MOVED_TOO_FAR" in ev2["reasons"]


def test_missing_candles_and_not_warm_rejected():
    m1 = breakout_series()
    fr = frames_for(m1)
    s = BreakoutStrategy().detect(view(m1, len(m1) - 2, frames=fr))[0]
    ev = evaluate(s, view(m1, frames=fr, mode="BACKTEST", missing_1m=2, warm=False))
    assert "MISSING_CANDLES" in ev["reasons"] and "NOT_WARM" in ev["reasons"]


def test_score_is_bounded_and_weights_configurable():
    comp = {"structure": 1, "volume": 1, "mtf": 1, "orderflow": None, "context": None, "liquidity": 1, "risk_reward": 1}
    w = {"structure": 20, "volume": 20, "mtf": 15, "orderflow": 15, "context": 10, "liquidity": 10, "risk_reward": 10}
    assert total_score(comp, w) == 100.0
    comp["volume"] = 0
    assert 0 <= total_score(comp, w) < 100
    assert total_score(comp, {**w, "volume": 0}) == 100.0
    assert classify(90)[0] == "HIGH" and classify(72)[0] == "WATCHLIST" and classify(55)[0] == "DEVELOPING" and classify(10)[0] == "WEAK"


def test_sweep_strategy_detects_wick_through_swing_low():
    closes = base_series(300, seed=11)
    m1 = mk_candles(closes, wick=0.0002)
    fr = frames_for(m1)
    f = fr["1m"]
    sw = f.last_known_swing(len(m1) - 1, "L")
    assert sw is not None
    last = m1[-1]
    # süpürme mumu ekle
    sweep_low = sw.price - 0.2
    o = max(last.close, sw.price + 0.05)
    m1.append(type(last)(last.open_time + 60_000, o, o + 0.02, sweep_low, o + 0.01, 10, 1000, 10, 6, 600, True))
    v = view(m1)
    setups = SweepStrategy().detect(v)
    assert any(s.direction == "LONG" for s in setups) or v.m1.last_known_swing(v.i - 1, "L").price != sw.price


def test_all_strategies_have_definitions():
    for code, s in all_strategies().items():
        info = s.info()
        assert info["version"] and info["params"] and info["description"] and info["horizon_min"] == 10
        assert {"gereken", "tetik", "teyit", "gecersizlik", "red"} <= set(info["conditions"])
