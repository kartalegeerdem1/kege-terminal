import copy

from app.market.candles import SymbolCandles, aggregate_series, bucket_start
from app.market.types import Candle
from tests.conftest import load_fixture


def _key(c):
    return (c.open_time, round(c.open, 8), round(c.high, 8), round(c.low, 8), round(c.close, 8),
            round(c.volume, 6), round(c.quote_volume, 4), c.trades, round(c.taker_buy_base, 6), round(c.taker_buy_quote, 4))


def test_aggregation_matches_native_binance():
    """Gerçek Binance arşiv verisi: 1m'den üretilen 3m/5m/15m/1h mumlar yerel (native) mumlarla aynı olmalı."""
    m1 = load_fixture("BTCUSDT-1m-2026-12-01.zip")
    assert len(m1) == 1440
    for tf in ("3m", "5m", "15m", "1h"):
        native = load_fixture(f"BTCUSDT-{tf}-2026-12-01.zip")
        agg = aggregate_series(m1, tf)
        assert len(agg) == len(native)
        for a, n in zip(agg, native):
            ka, kn = _key(a), _key(n)
            assert ka[0] == kn[0] and ka[1:5] == kn[1:5], tf
            assert abs(a.volume - n.volume) < 1e-6 and abs(a.quote_volume - n.quote_volume) / n.quote_volume < 1e-9
            assert a.trades == n.trades


def test_utc_bucket_alignment():
    assert bucket_start(1764547260000, "5m") == 1764547200000  # 00:01 -> 00:00
    assert bucket_start(1764550799999, "1h") == 1764547200000


def test_live_stream_closes_higher_timeframes_and_ignores_incomplete():
    m1 = load_fixture("BTCUSDT-1m-2026-12-01.zip")
    sc = SymbolCandles("BTCUSDT")
    sc.load_history("1m", m1[:60])
    closed = []
    for c in m1[60:120]:
        live = copy.copy(c)
        live.closed = False
        r = sc.on_kline(live, 0)
        assert r.closed_tfs == []  # açık mum asla kapanmış sayılmaz
        assert sc.live["1m"] is live
        r = sc.on_kline(c, 0)
        closed.extend(r.closed_tfs)
    assert closed.count("1m") == 60
    assert closed.count("5m") == 12 and closed.count("15m") == 4 and closed.count("1h") == 1
    native5 = load_fixture("BTCUSDT-5m-2026-12-01.zip")
    got = list(sc.series["5m"])
    assert [x.open_time for x in got] == [x.open_time for x in native5[12:24]]
    assert all(abs(a.close - b.close) < 1e-9 and abs(a.high - b.high) < 1e-9 for a, b in zip(got, native5[12:24]))


def test_duplicate_and_out_of_order_events():
    m1 = load_fixture("BTCUSDT-1m-2026-12-01.zip")
    sc = SymbolCandles("X")
    for c in m1[:10]:
        sc.on_kline(c, 0)
    r = sc.on_kline(m1[9], 0)
    assert r.duplicate and not r.closed_tfs
    r = sc.on_kline(m1[5], 0)
    assert r.out_of_order and len(sc.series["1m"]) == 10


def test_gap_detection_and_recovery():
    m1 = load_fixture("BTCUSDT-1m-2026-12-01.zip")
    sc = SymbolCandles("X")
    for c in m1[:10]:
        sc.on_kline(c, 0)
    r = sc.on_kline(m1[13], 0)  # 10,11,12 eksik
    assert r.gap_from == m1[10].open_time and r.gap_to == m1[12].open_time
    assert sc.missing_1m() == [m1[10].open_time, m1[11].open_time, m1[12].open_time]
    sc.insert_recovered(m1[10:13])
    assert sc.missing_1m() == []
    assert [c.open_time for c in sc.series["1m"]] == [c.open_time for c in m1[:14]]


def test_incomplete_bucket_is_flagged_not_closed():
    m1 = load_fixture("BTCUSDT-1m-2026-12-01.zip")
    sc = SymbolCandles("X")
    seq = m1[:3] + m1[4:5]  # 5m kovasında 3. dakika eksik, son dakika (4) geldi
    for c in seq:
        sc.on_kline(c, 0)
    assert len(sc.series["5m"]) == 0
    assert ("5m", m1[0].open_time) in sc.incomplete_buckets
    native = load_fixture("BTCUSDT-5m-2026-12-01.zip")[0]
    sc.set_native("5m", native)
    assert sc.series["5m"][-1].close == native.close and not sc.incomplete_buckets - {("3m", m1[3].open_time)}


def test_history_load_excludes_open_candle():
    m1 = load_fixture("BTCUSDT-1m-2026-12-01.zip")
    sc = SymbolCandles("X")
    now = m1[99].open_time + 30_000  # son mum henüz kapanmadı
    sc.load_history("1m", m1[:100], now_ms=now)
    assert len(sc.series["1m"]) == 99 and sc.live["1m"].open_time == m1[99].open_time
