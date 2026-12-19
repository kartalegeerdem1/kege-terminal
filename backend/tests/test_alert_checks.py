"""Bildirim göndermeden hemen önce yapılan kontroller (spec §11): veri yaşı, süre aşımı,
geçersizleşme, kaçan hareket, maliyet-ayarlı R/G ve tekrar engeli. Gerçek mesaj gönderilmez."""
import time
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.db.models import Notification, Signal
from app.db.settings_store import DEFAULT_SETTINGS
from app.market.candles import SymbolCandles
from app.market.orderbook import LocalOrderBook
from app.market.state import SymbolState
from app.market.types import BookTicker
from app.services.scanner import Scanner



def _risk(entry=100.05, inv=99.0, target=103.0):
    return {"entry_price": entry, "obstacle": target, "atr": 0.5, "slippage_bps_one_way": 2,
            "obstacle_label": "Direnç", "net_rr": 2.0, "costs_dominate": False}


async def _setup(db, *, confirmed_ago_s=5, quote_age_ms=200, bid=100.0, ask=100.05, observed=100.05):
    from app.config import get_settings
    sc = Scanner(get_settings())
    sc.mode = "LIVE_MARKET_DATA"
    import copy
    sc.settings = copy.deepcopy(DEFAULT_SETTINGS)
    sc.settings["notifications"]["telegram"] = False
    sc.settings["notifications"]["webpush"] = False
    st = SymbolState("BTCUSDT", SymbolCandles("BTCUSDT"), LocalOrderBook("BTCUSDT"))
    now = int(time.time() * 1000)
    st.ticker = BookTicker(bid, 1.0, ask, 1.0, now - quote_age_ms, now - quote_age_ms)
    sc.symbols["BTCUSDT"] = st
    from app.db.models import utcnow as _now
    key = f"BTCUSDT:A:LONG:{now}"
    async with db() as s:
        row = Signal(uid=f"LIVE:{key}", mode="LIVE", symbol="BTCUSDT", strategy="A", strategy_version="A-1",
                     direction="LONG", state="CONFIRMED", score=88, score_components={}, evidence=[],
                     rejection_reasons=[], levels={"level": 99.8, "invalidation": 99.0, "target": 103.0},
                     risk=_risk(), context={}, observed_price=observed,
                     created_at=_now(), updated_at=_now(), confirmed_at=_now() - timedelta(seconds=confirmed_ago_s))
        s.add(row)
        await s.commit()
        sid = row.id
    sc.tracked[sid] = {"symbol": "BTCUSDT", "direction": "LONG", "atr": 0.5}
    return sc, sid, key


async def _state(db, sid):
    async with db() as s:
        r = await s.get(Signal, sid)
        return r.state, [x["code"] for x in (r.rejection_reasons or [])]


async def test_valid_signal_is_alerted_inapp_only(db):
    sc, sid, key = await _setup(db)
    await sc._alert(sid, key, "Kırılım")
    state, reasons = await _state(db, sid)
    assert state == "ALERTED", reasons
    async with db() as s:
        notes = (await s.execute(select(Notification))).scalars().all()
    assert [n.channel for n in notes] == ["inapp"]


@pytest.mark.parametrize("kw,code", [
    ({"quote_age_ms": 8000}, "STALE_DATA"),
    ({"confirmed_ago_s": 120}, "SIGNAL_TOO_OLD"),
    ({"bid": 98.9, "ask": 98.95}, "INVALIDATED"),
    ({"bid": 100.6, "ask": 100.65, "observed": 100.05}, "MOVED_TOO_FAR"),
])
async def test_presend_rejections(db, kw, code):
    sc, sid, key = await _setup(db, **kw)
    await sc._alert(sid, key, "Kırılım")
    state, reasons = await _state(db, sid)
    assert state == "REJECTED"
    assert code in reasons
    async with db() as s:
        assert (await s.execute(select(Notification))).scalars().all() == []


async def test_duplicate_within_cooldown(db):
    sc, sid, key = await _setup(db)
    sc._last_alert[("BTCUSDT", "LONG")] = time.time() - 60  # 1 dk önce aynı yön uyarısı
    await sc._alert(sid, key, "Kırılım")
    state, reasons = await _state(db, sid)
    assert state == "REJECTED" and "DUPLICATE" in reasons
