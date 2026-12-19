import numpy as np
import pandas as pd
import pytest

from app.analysis import indicators as I


def test_sma_ema_reference():
    x = np.arange(1, 31, dtype=float)
    assert np.isnan(I.sma(x, 5)[3]) and I.sma(x, 5)[4] == 3.0
    e = I.ema(x, 5)
    # elle: seed = mean(1..5)=3, alpha=1/3
    exp = [3.0]
    for v in x[5:8]:
        exp.append(v / 3 + exp[-1] * 2 / 3)
    assert np.allclose(e[4:8], exp)


def test_rsi_wilder_known_values():
    # Wilder'ın klasik örneğine benzer: tamamen artan seri RSI=100, sabit seri 50
    up = np.arange(1, 40, dtype=float)
    assert I.rsi(up, 14)[-1] == pytest.approx(100.0)
    flat = np.full(40, 5.0)
    assert I.rsi(flat, 14)[-1] == pytest.approx(50.0)
    rng = np.random.default_rng(1)
    c = 100 + np.cumsum(rng.normal(0, 1, 300))
    r = I.rsi(c, 14)
    # pandas referans uygulaması (Wilder = ewm alpha 1/n, SMA tohumlu)
    d = np.diff(c)
    g, l = np.clip(d, 0, None), np.clip(-d, 0, None)
    ag, al = [g[:14].mean()], [l[:14].mean()]
    for k in range(14, len(d)):
        ag.append((ag[-1] * 13 + g[k]) / 14)
        al.append((al[-1] * 13 + l[k]) / 14)
    ref = 100 - 100 / (1 + np.array(ag) / np.array(al))
    assert np.allclose(r[14:], ref, atol=1e-9)
    assert ((r[14:] >= 0) & (r[14:] <= 100)).all()


def test_macd_relationship():
    c = 100 + np.cumsum(np.random.default_rng(2).normal(0, 1, 200))
    line, sig, hist = I.macd(c)
    assert np.allclose((I.ema(c, 12) - I.ema(c, 26))[30:], line[30:])
    assert np.allclose(hist[40:], (line - sig)[40:])


def test_atr_and_true_range():
    h = np.array([10, 12, 11, 15.0])
    l = np.array([8, 9, 9, 10.0])
    c = np.array([9, 11, 10, 14.0])
    tr = I.true_range(h, l, c)
    assert list(tr) == [2, 3, 2, 5]
    a = I.atr(h, l, c, 2)
    assert a[1] == 2.5 and a[2] == pytest.approx((2.5 + 2) / 2) and a[3] == pytest.approx((2.25 + 5) / 2)


def test_adx_trending_vs_choppy():
    n = 200
    t = np.arange(n, dtype=float)
    adx_tr, pdi, mdi = I.adx(t + 1, t - 1, t, 14)
    assert adx_tr[-1] > 50 and pdi[-1] > mdi[-1]
    z = np.where(np.arange(n) % 2 == 0, 100.0, 101.0)
    adx_ch, _, _ = I.adx(z + 0.5, z - 0.5, z, 14)
    assert adx_ch[-1] < 20


def test_bollinger_population_std():
    c = np.arange(1, 41, dtype=float)
    mid, up, lo, w = I.bollinger(c, 20, 2)
    win = c[-20:]
    assert mid[-1] == pytest.approx(win.mean())
    assert up[-1] == pytest.approx(win.mean() + 2 * win.std(ddof=0))


def test_vwap_resets_daily():
    t = np.array([0, 60_000, 86_400_000, 86_460_000])
    h = l = c = np.array([10.0, 20.0, 30.0, 40.0])
    v = np.array([1.0, 3.0, 1.0, 1.0])
    vw = I.vwap(t, h, l, c, v)
    assert vw[1] == pytest.approx((10 + 60) / 4) and vw[2] == 30 and vw[3] == 35


def test_relative_volume_definition():
    q = np.array([1.0] * 20 + [3.0, 3.0, 3.0])
    rv = I.relative_volume(q, 3, 20)
    assert rv[-1] == pytest.approx(3.0)
    assert np.isnan(rv[21])


def test_percentile_rank_uses_only_past():
    x = np.arange(200, dtype=float)
    r = I.percentile_rank(x, 120)
    assert r[150] == 100.0
    x2 = x.copy()
    x2[160:] = -1  # gelecek değişikliği geçmiş sırayı etkilememeli
    assert I.percentile_rank(x2, 120)[150] == r[150]


def test_obv_roc_momentum_cvd():
    c = np.array([1, 2, 1, 1, 3.0])
    v = np.array([10, 5, 4, 7, 1.0])
    assert list(I.obv(c, v)) == [0, 5, 1, 1, 2]
    assert I.momentum(c, 2)[-1] == 2.0 and I.roc(c, 2)[-1] == pytest.approx(200.0)
    q, tbq = np.array([10.0, 10]), np.array([7.0, 2])
    assert list(I.cvd(q, tbq)) == [4.0, -2.0]


def test_no_lookahead_all_indicators():
    """Herhangi bir göstergenin i. değeri, i'den sonraki verilerden etkilenmemeli."""
    rng = np.random.default_rng(3)
    c = 100 + np.cumsum(rng.normal(0, 1, 400))
    h, l = c + 1, c - 1
    v = rng.uniform(1, 2, 400)
    t = np.arange(400) * 60_000
    def compute(cc, hh, ll, vv):
        return [I.ema(cc, 21), I.rsi(cc), I.atr(hh, ll, cc), I.adx(hh, ll, cc)[0], I.bollinger(cc)[1],
                I.vwap(t, hh, ll, cc, vv), I.relative_volume(vv), I.realized_vol(cc), I.macd(cc)[1]]
    base = compute(c, h, l, v)
    c2, h2, l2, v2 = c.copy(), h.copy(), l.copy(), v.copy()
    c2[300:] *= 3; h2[300:] *= 3; l2[300:] *= 3; v2[300:] *= 9
    alt = compute(c2, h2, l2, v2)
    for a, b in zip(base, alt):
        assert np.allclose(a[:300], b[:300], equal_nan=True)
