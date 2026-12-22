import pytest

from app.market.orderbook import LocalOrderBook, walk_book
from app.paper.accounting import entry_fill, exit_fill, position_pnl, scaled_pnl
from app.signals.risk import compute_risk, price_return


def test_price_return_long_short():
    assert price_return(100, 110, "LONG") == pytest.approx(0.10)
    assert price_return(100, 110, "SHORT") == pytest.approx(-0.10)


def test_risk_uses_executable_prices_and_no_double_spread():
    r = compute_risk("LONG", bid=99.99, ask=100.01, invalidation=99.5, obstacle=101.01, atr=0.3,
                     taker_pct=0.05, slippage_bps=2)
    assert r["entry_price"] == 100.01
    assert r["distance_to_invalidation_pct"] == pytest.approx((100.01 - 99.5) / 100.01 * 100, rel=1e-6)
    assert r["potential_move_pct"] == pytest.approx(1.0 / 100.01 * 100, rel=1e-6)
    # maliyet = 2*kayma + 2*komisyon; spread fiyatın içinde, tekrar eklenmez
    assert r["total_cost_pct"] == pytest.approx(0.04 + 0.10)
    assert r["slippage_pct_roundtrip"] == pytest.approx(0.04)
    assert r["gross_rr"] == pytest.approx(r["potential_move_pct"] / r["distance_to_invalidation_pct"], rel=1e-5)
    net = (r["potential_move_pct"] - 0.14) / (r["distance_to_invalidation_pct"] + 0.14)
    assert r["net_rr"] == pytest.approx(net, rel=1e-5)
    l1, l2 = r["loss_at_invalidation"]["1x"], r["loss_at_invalidation"]["2x"]
    assert l2["net_pct"] == pytest.approx(2 * l1["net_pct"], abs=1e-3)
    assert l1["net_pct"] < l1["gross_pct"] < 0


def test_short_risk_and_funding():
    r = compute_risk("SHORT", bid=50.0, ask=50.02, invalidation=50.5, obstacle=49.0, atr=0.2, taker_pct=0.05,
                     slippage_bps=1, funding_rate=-0.0005, next_funding_ms=1_000 + 5 * 60_000, now_ms=1_000, horizon_min=10)
    assert r["entry_price"] == 50.0 and r["funding_applies"]
    assert r["funding_pct"] == pytest.approx(0.05)  # kısa pozisyon negatif oranda öder
    r2 = compute_risk("LONG", 50.0, 50.02, 49.5, 51, 0.2, 0.05, 1, funding_rate=-0.0005, next_funding_ms=1_000 + 5 * 60_000, now_ms=1_000)
    assert r2["funding_pct"] == 0.0  # lehte fonlama maliyet sayılmaz


def test_costs_dominate_flag():
    r = compute_risk("LONG", 100, 100.01, 99, 100.1, 0.2, 0.05, 2)
    assert r["costs_dominate"]


def test_walk_book_slippage():
    asks = [(100.0, 1.0), (101.0, 1.0)]
    assert walk_book(asks, 50) == 0.0
    s = walk_book(asks, 150.5)
    avg = 150.5 / (1.0 + 50.5 / 101)
    assert s == pytest.approx((avg - 100) / 100 * 1e4)
    assert walk_book(asks, 1e9) is None  # derinlik yetmez: ölçüm yok


def test_orderbook_snapshot_sync_and_sequence():
    b = LocalOrderBook("X")
    b.on_diff({"E": 1, "U": 90, "u": 95, "pu": 89, "b": [["99", "1"]], "a": []})  # snapshot'tan eski: atılır
    b.on_diff({"E": 2, "U": 99, "u": 102, "pu": 95, "b": [["99.5", "2"]], "a": [["100.5", "1"]]})
    b.on_diff({"E": 3, "U": 103, "u": 105, "pu": 102, "b": [["99.5", "0"]], "a": []})
    ok = b.apply_snapshot({"lastUpdateId": 100, "bids": [["99", "3"], ["98", "1"]], "asks": [["100", "2"], ["101", "1"]]})
    assert ok and b.synced and b.last_update_id == 105
    assert 99.5 not in b.bids and b.asks[100.5] == 1
    # sıra bozulması -> yeniden senkronizasyon
    assert b.on_diff({"E": 4, "U": 107, "u": 108, "pu": 106, "b": [], "a": []}) is False
    assert not b.synced and b.needs_snapshot and b.resyncs == 1


def test_orderbook_snapshot_newer_than_buffer():
    """Canlı testnet koşusunda bulunan hata: snapshot tampondaki tüm olaylardan yeniyse, sonraki ilk olayın
    pu değeri snapshot kimliğine eşit değildir; Binance kuralı ilk olay için U <= lastUpdateId <= u'dur."""
    b = LocalOrderBook("X")
    b.on_diff({"E": 1, "U": 90, "u": 95, "pu": 89, "b": [], "a": []})
    assert b.apply_snapshot({"lastUpdateId": 100, "bids": [["99", "3"]], "asks": [["100", "2"]]})
    assert b.on_diff({"E": 2, "U": 96, "u": 99, "pu": 95, "b": [["98", "1"]], "a": []}) is True  # eski: atılır
    assert 98.0 not in b.bids
    assert b.on_diff({"E": 3, "U": 99, "u": 104, "pu": 99, "b": [["99", "5"]], "a": []}) is True  # ilk geçerli olay
    assert b.synced and b.last_update_id == 104 and b.bids[99.0] == 5 and b.resyncs == 0
    assert b.on_diff({"E": 4, "U": 105, "u": 106, "pu": 104, "b": [], "a": []}) is True
    # snapshot'tan sonra boşluk: ilk olay snapshot'ı kapsamıyorsa yeniden senkron
    c = LocalOrderBook("Y")
    c.apply_snapshot({"lastUpdateId": 100, "bids": [["99", "3"]], "asks": [["100", "2"]]})
    assert c.on_diff({"E": 5, "U": 102, "u": 110, "pu": 101, "b": [], "a": []}) is False
    assert c.needs_snapshot and c.resyncs == 1


def test_orderbook_metrics_bands_and_unavailable():
    b = LocalOrderBook("X")
    b.apply_snapshot({"lastUpdateId": 1, "bids": [["99.95", "10"], ["99.8", "10"]], "asks": [["100.05", "10"], ["100.2", "10"]]})
    b.last_event_ms = 10_000
    m = b.metrics(now_ms=10_500)
    assert m.available and m.spread_bps == pytest.approx(10.0)
    assert m.bid_depth["0.1"] == pytest.approx(999.5) and m.imbalance["0.1"] == pytest.approx((999.5 - 1000.5) / 2000, abs=1e-9)
    assert m.bid_depth["0.5"] is None  # defter %0.5 bandını kapsamıyor: uydurma yok
    assert not b.metrics(now_ms=60_000).available  # eski veri


def test_paper_accounting_long_and_short():
    f = entry_fill("LONG", 99.99, 100.01, 1000, 2)
    assert f.price == pytest.approx(100.01 * 1.0002)
    qty = 1000 / f.price
    x = exit_fill("LONG", 101.0, 101.02, 1000, 2)
    r = position_pnl("LONG", f.price, x.price, qty, 0.05)
    assert r["gross"] == pytest.approx((x.price - f.price) * qty)
    assert r["fees"] == pytest.approx((f.price * qty + x.price * qty) * 0.0005)
    assert r["net"] == pytest.approx(r["gross"] - r["fees"])
    s = position_pnl("SHORT", 100, 95, 2, 0.0)
    assert s["gross"] == 10 and s["return_pct"] == 5
    assert scaled_pnl(0.01, 1000, 2) == pytest.approx(2 * scaled_pnl(0.01, 1000, 1))
