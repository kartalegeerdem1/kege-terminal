import copy

import pytest

from app.backtest.engine import run_backtest, simulate_trade
from app.backtest.metrics import summarize, wilson
from tests.helpers import arrays, mk_candles
from app.analysis.frame import build_frame


PARAMS = {"strategies": list("ABCDEF"), "holding_min": 10, "capital": 10000, "margin_pct": 10, "taker_pct": 0.05,
          "slippage_bps": 2, "spread_bps": 1, "score_threshold": 0, "min_net_rr": 0.5}


def test_backtest_reproducible_on_real_binance_data(btc_1m):
    r1 = run_backtest({"BTCUSDT": btc_1m}, PARAMS)
    r2 = run_backtest({"BTCUSDT": copy.deepcopy(btc_1m)}, PARAMS)
    assert r1["summary"] == r2["summary"] and r1["all_signal_count"] == r2["all_signal_count"]
    assert r1["all_signal_count"] > 0
    for t in r1["trades"]:
        assert t["entry_ms"] >= t["confirm_ms"]  # teyitten önce giriş yok
        assert t["entry_ms"] == t["confirm_ms"]  # bir sonraki mumun açılışı
    seg = r1["segments"]
    assert set(seg) == {"train", "validation", "out_of_sample"}


def test_backtest_no_lookahead_future_change_does_not_alter_past_signals(btc_1m):
    r1 = run_backtest({"BTCUSDT": btc_1m}, PARAMS)
    cut = btc_1m[2000].open_time
    mod = copy.deepcopy(btc_1m)
    for c in mod[2000:]:
        c.close *= 1.2; c.high *= 1.2; c.low *= 1.2; c.open *= 1.2
    r2 = run_backtest({"BTCUSDT": mod}, PARAMS)
    # sonuçları (çıkışı) kesimden önce biten sinyaller aynı kalmalı
    a = [(t["confirm_ms"], t["strategy"], t["direction"], t["net_pct"]) for t in r1["trades"] if t["exit_ms"] < cut - 30 * 60_000]
    b = [(t["confirm_ms"], t["strategy"], t["direction"], t["net_pct"]) for t in r2["trades"] if t["exit_ms"] < cut - 30 * 60_000]
    assert a == b and len(a) > 0


def test_simulate_trade_fill_and_ambiguous_same_candle():
    closes = [100.0] * 20
    m1 = mk_candles(closes, wick=0.0)
    m1[11].high, m1[11].low = 102.0, 98.0  # aynı mumda hem hedef hem stop
    f = build_frame("1m", arrays(m1))
    t = simulate_trade(f, 9, "LONG", stop=99.0, target=101.0, hold=5, spread_bps=0, slip_bps=0, taker_pct=0)
    assert t["ambiguous"] and t["reason"] == "INVALIDATION" and t["gross_pct"] == pytest.approx(-1.0)
    assert t["entry_ms"] == m1[10].open_time  # i+1 açılışı


def test_simulate_trade_time_exit_and_costs():
    closes = [100.0] * 11 + [100.5] * 15
    m1 = mk_candles(closes, wick=0.0)
    f = build_frame("1m", arrays(m1))
    t = simulate_trade(f, 9, "LONG", stop=90, target=None, hold=10, spread_bps=2, slip_bps=1, taker_pct=0.05)
    assert t["reason"] == "TIME_EXIT" and t["holding_min"] == 10
    assert t["gross_pct"] == pytest.approx(0.5)
    assert t["net_pct"] < t["gross_pct"] - 0.1
    assert t["horizons"]["1"] == pytest.approx(0.0) and t["horizons"]["3"] == pytest.approx(0.5)


def test_metrics_and_wilson():
    lo, hi = wilson(5, 10)
    assert lo < 50 < hi
    s = summarize([{"net_pct": x, "gross_pct": x, "holding_min": 1, "mfe_pct": 0, "mae_pct": 0} for x in (1, -1, -1, 2)])
    assert s["wins"] == 2 and s["profit_factor"] == 1.5 and s["max_consecutive_losses"] == 2 and s["small_sample_warning"]
