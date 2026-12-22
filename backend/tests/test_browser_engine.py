"""Tarayıcı sürümünün Python motoru (Pyodide'de çalışan katman): gerçek Binance verisiyle uçtan uca."""
import json

from app.browser.engine import BrowserEngine
from app.market.candles import aggregate_series
from tests.conftest import load_fixture


def _rows(cs):
    return [[c.open_time, c.open, c.high, c.low, c.close, c.volume, c.open_time + 59_999, c.quote_volume, c.trades,
             c.taker_buy_base, c.taker_buy_quote, "0"] for c in cs]


def _ws(c):
    return json.dumps({"t": c.open_time, "o": c.open, "h": c.high, "l": c.low, "c": c.close, "v": c.volume,
                       "q": c.quote_volume, "n": c.trades, "V": c.taker_buy_base, "Q": c.taker_buy_quote, "x": True})


def _run(m1, n_hist, n_live, settings=None):
    eng = BrowserEngine(json.dumps(settings or {"score_threshold": 0, "min_net_rr": 0}))
    hist = m1[:n_hist]
    now = hist[-1].open_time + 60_000
    eng.load_history("BTCUSDT", "1m", json.dumps(_rows(hist)), now)
    for tf in ("3m", "5m", "15m", "1h"):
        r = json.loads(eng.load_history("BTCUSDT", tf, json.dumps(_rows(aggregate_series(hist, tf))), now))
    events, summaries = [], []
    for c in m1[n_hist:n_hist + n_live]:
        res = json.loads(eng.on_kline("BTCUSDT", _ws(c), c.open_time + 60_100))
        assert res["closed"] and res["gap"] is None
        mid = c.close
        out = json.loads(eng.analyze("BTCUSDT", json.dumps({
            "bid": mid - 0.05, "ask": mid + 0.05, "quote_ms": c.open_time + 60_050, "now_ms": c.open_time + 60_200,
            "depth": {"bids": [[str(mid - 0.05 - k), "5"] for k in range(20)], "asks": [[str(mid + 0.05 + k), "5"] for k in range(20)],
                      "u": 1, "E": c.open_time + 60_100}})))
        assert out["ok"]
        events += out["events"]
        summaries.append(out["summary"])
    return r, events, summaries


def test_browser_engine_end_to_end_on_real_data(btc_1m):
    r, events, summaries = _run(btc_1m, 1440, 400)
    assert not r["warm"]  # 2 günlük veri: 1h için 210 mum yok -> sinyaller NOT_WARM ile reddedilmeli
    assert all(any(x["code"] == "NOT_WARM" for x in e["reasons"]) for e in events if e["kind"] == "rejected")
    kinds = {e["kind"] for e in events}
    assert "detected" in kinds and kinds & {"confirmed", "rejected"}
    for e in events:
        if e["kind"] in ("confirmed", "rejected"):
            assert 0 <= e["score"] <= 100 and e["risk"]["entry_price"] > 0
            json.dumps(e)  # tamamen JSON
    s = summaries[-1]
    assert s["trend_5m"] in ("UP", "DOWN", "NEUTRAL") and s["close"] > 0


def test_browser_engine_is_causal(btc_1m):
    """Aynı geçmişle daha kısa koşu, uzun koşunun ilk kısmıyla birebir aynı olayları üretir (geleceğe bakmaz)."""
    _, short, _ = _run(btc_1m, 1440, 150)
    _, long, _ = _run(btc_1m, 1440, 300)
    assert [(e["kind"], e["key"], e.get("score")) for e in long[:len(short)]] == [(e["kind"], e["key"], e.get("score")) for e in short]


def test_browser_engine_detects_gap(btc_1m):
    eng = BrowserEngine()
    hist = btc_1m[:1440]
    eng.load_history("BTCUSDT", "1m", json.dumps(_rows(hist)), hist[-1].open_time + 60_000)
    c = btc_1m[1443]
    res = json.loads(eng.on_kline("BTCUSDT", _ws(c), c.open_time + 60_100))
    assert res["gap"] == [btc_1m[1440].open_time, btc_1m[1442].open_time]
    assert json.loads(eng.insert_recovered("BTCUSDT", json.dumps(_rows(btc_1m[1440:1443])))) is not None


def test_zero_thresholds_do_not_crash(btc_1m):
    """Ayarlarda asgari derinlik / spread 0 girilirse puanlama sıfıra bölmemeli (sunucu API'si de 0'a izin verir)."""
    _, events, _ = _run(btc_1m, 1440, 200, {"score_threshold": 0, "min_net_rr": 0, "min_depth_usdt": 0, "max_spread_bps": 0})
    assert any(e["kind"] in ("confirmed", "rejected") for e in events)
