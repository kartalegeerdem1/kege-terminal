import asyncio
import json

import httpx
import pytest
import respx

from app.market import binance_ws
from app.market.binance_rest import BinanceRest, BinanceUnavailable, kline_weight
from app.market.binance_ws import RoutedStream, backoff_delay
from app.market.ratelimit import WeightLimiter
from app.market.state import SymbolState
from app.market.candles import SymbolCandles
from app.market.orderbook import LocalOrderBook
from app.market.types import BookTicker
from app.market.universe import rank_universe


class FakeWS:
    def __init__(self, msgs, then_close=True):
        self.msgs = list(msgs)
        self.sent = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def recv(self):
        if self.msgs:
            return self.msgs.pop(0)
        await asyncio.sleep(10)

    async def send(self, m):
        self.sent.append(json.loads(m))

    async def close(self):
        pass


def test_backoff_is_bounded_with_jitter():
    import random
    r = random.Random(1)
    ds = [backoff_delay(k, base=1, cap=60, rng=r) for k in range(12)]
    assert all(0.1 <= d <= 60.1 for d in ds)
    assert len(set(round(d, 3) for d in ds)) > 5


async def test_ws_reconnects_after_failure_and_delivers_messages(monkeypatch):
    monkeypatch.setattr(binance_ws, "backoff_delay", lambda *a, **k: 0.01)
    attempts = {"n": 0}
    got = []
    urls = []
    msg = json.dumps({"stream": "btcusdt@aggTrade", "data": {"E": 1, "a": 1}})

    def fake_connect(url, **kw):
        urls.append(url)
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise OSError("ağ hatası")
        return FakeWS([msg, msg])

    rs = RoutedStream("market", "wss://fstream.binance.com/market", lambda s, d, t: got.append(s),
                      connect_fn=fake_connect, silence_timeout_s=0.2)
    rs.set_streams({"btcusdt@aggTrade", "btcusdt@kline_1m"})
    rs.start()
    await asyncio.sleep(1.0)
    await rs.stop()
    assert attempts["n"] >= 2 and rs.stats.reconnects >= 1
    assert got[:2] == ["btcusdt@aggTrade", "btcusdt@aggTrade"]
    assert urls[0] == "wss://fstream.binance.com/market/stream?streams=btcusdt@aggTrade/btcusdt@kline_1m"


async def test_ws_silence_triggers_reconnect_and_planned_renewal(monkeypatch):
    monkeypatch.setattr(binance_ws, "backoff_delay", lambda *a, **k: 0.01)
    n = {"c": 0}

    def fake_connect(url, **kw):
        n["c"] += 1
        return FakeWS([json.dumps({"stream": "x", "data": {}})])

    rs = RoutedStream("public", "wss://x/public", lambda *a: None, connect_fn=fake_connect, silence_timeout_s=0.05, renew_after_s=0.0)
    rs.set_streams({"x"})
    rs.start()
    await asyncio.sleep(0.5)
    await rs.stop()
    assert n["c"] >= 3


async def test_ws_live_subscription_changes_are_sent(monkeypatch):
    ws = FakeWS([json.dumps({"stream": "a", "data": {}})] * 3)
    rs = RoutedStream("m", "wss://x/market", lambda *a: None, connect_fn=lambda u, **k: ws, silence_timeout_s=5)
    rs.set_streams({"a"})
    rs.start()
    await asyncio.sleep(0.1)
    rs.set_streams({"a", "b"})
    await asyncio.sleep(1.6)
    await rs.stop()
    assert any(m["method"] == "SUBSCRIBE" and m["params"] == ["b"] for m in ws.sent)


async def test_bounded_queue_drops_oldest():
    rs = RoutedStream("m", "wss://x", lambda *a: None, queue_size=2)
    for k in range(5):
        rs._enqueue(json.dumps({"stream": "s", "data": {"k": k}}))
    assert rs.stats.dropped == 3 and rs._queue.qsize() == 2


@respx.mock
async def test_rest_geo_restriction_reported_honestly():
    respx.get("https://fapi.binance.com/fapi/v1/time").mock(return_value=httpx.Response(451, json={"code": 0, "msg": "restricted"}))
    r = BinanceRest("https://fapi.binance.com", WeightLimiter(1200))
    with pytest.raises(BinanceUnavailable) as e:
        await r.server_time()
    assert e.value.status == 451 and r.restricted
    await r.close()


@respx.mock
async def test_rest_rate_limit_backoff_and_clock_sync():
    route = respx.get("https://fapi.binance.com/fapi/v1/time")
    route.side_effect = [httpx.Response(429, headers={"Retry-After": "0"}), httpx.Response(200, json={"serverTime": 10**13},
                                                                                         headers={"X-MBX-USED-WEIGHT-1M": "42"})]
    lim = WeightLimiter(1200)
    r = BinanceRest("https://fapi.binance.com", lim)
    st = await r.server_time()
    assert st == 10**13 and route.call_count == 2 and lim.used >= 42
    assert abs(r.now_ms() - 10**13) < 5000
    await r.close()


def test_weight_limiter_blocks_over_budget():
    t = [0.0]
    lim = WeightLimiter(10, clock=lambda: t[0])
    lim._events.append((0.0, 10))
    assert lim.wait_time(1) > 0
    t[0] = 61
    assert lim.wait_time(1) == 0
    assert kline_weight(1500) == 10 and kline_weight(99) == 1


def test_data_freshness_and_duplicate_trades():
    st = SymbolState("BTCUSDT", SymbolCandles("BTCUSDT"), LocalOrderBook("BTCUSDT"))
    assert st.data_age_ms(1000) is None
    st.ticker = BookTicker(1, 1, 2, 1, 0, 1000)
    assert st.data_age_ms(7000) == 6000
    assert st.on_agg_trade({"a": 5, "p": "10", "q": "1", "T": 1_000, "m": False})
    assert not st.on_agg_trade({"a": 5, "p": "10", "q": "1", "T": 1_000, "m": False})
    st.on_agg_trade({"a": 6, "p": "10", "q": "3", "T": 1_500, "m": True})
    imb, buy, sell = st.flow_imbalance(60, 2_000)
    assert buy == 10 and sell == 30 and imb == pytest.approx(-0.5)


def test_universe_filters_and_always_includes():
    now = 2_000_000_000_000
    def sym(s, base, **kw):
        d = {"symbol": s, "baseAsset": base, "quoteAsset": "USDT", "contractType": "PERPETUAL", "status": "TRADING",
             "onboardDate": 0, "underlyingType": "COIN", "underlyingSubType": [], "filters": []}
        d.update(kw)
        return d
    info = {"symbols": [sym("BTCUSDT", "BTC"), sym("ETHUSDT", "ETH"), sym("SOLUSDT", "SOL"), sym("DOTUSDT", "DOT"),
                        sym("USDCUSDT", "USDC"), sym("TSLAUSDT", "TSLA", underlyingType="EQUITY"),
                        sym("XAUUSDT", "XAU", underlyingSubType=["Commodity"]), sym("OLDUSDT", "OLD", status="SETTLING"),
                        sym("NEWUSDT", "NEW", onboardDate=now - 3600_000), sym("BTCUSDT_250328", "BTC", contractType="CURRENT_QUARTER"),
                        sym("AAAUSDT", "AAA"), sym("BBBUSDT", "BBB")]}
    tick = [{"symbol": s["symbol"], "quoteVolume": str(v)} for s, v in zip(info["symbols"], [9e9, 8e9, 1e9, 5e7, 9e9, 9e9, 9e9, 9e9, 9e9, 9e9, 3e8, 1e6])]
    chosen, excl = rank_universe(info, tick, now, size=10)
    assert chosen[:4] == ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOTUSDT"] and "AAAUSDT" in chosen
    for bad in ("USDCUSDT", "TSLAUSDT", "XAUUSDT", "OLDUSDT", "NEWUSDT", "BTCUSDT_250328", "BBBUSDT"):
        assert bad not in chosen and bad in excl


async def test_discovery_cap_holds_under_concurrency(monkeypatch):
    """Canlı testnet koşusunda bulunan hata: eşzamanlı keşif doğrulamaları 10 sembol sınırını aşıyordu."""
    import asyncio
    from app.config import get_settings
    from app.services import scanner as sc_mod
    sc = sc_mod.Scanner(get_settings())
    sc.settings = {"max_spread_bps": 8}

    async def depth(sym, limit):
        await asyncio.sleep(0.01)
        return {"bids": [["100", "1"]], "asks": [["100.01", "1"]]}

    async def warm(sym):
        await asyncio.sleep(0.01)

    monkeypatch.setattr(sc.rest, "depth", depth)
    monkeypatch.setattr(sc, "_warm", warm)
    monkeypatch.setattr(sc, "_apply_streams", lambda: None)
    for i in range(25):
        sc.discovery[f"S{i}USDT"] = {"validated": False}
    await asyncio.gather(*(sc._validate_discovery(f"S{i}USDT") for i in range(25)))
    assert sum(1 for d in sc.discovery.values() if d.get("validated")) == sc_mod.MAX_DISCOVERY
    assert len(sc.symbols) == sc_mod.MAX_DISCOVERY
