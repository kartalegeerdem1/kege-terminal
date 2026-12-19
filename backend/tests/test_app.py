"""Veritabanı kalıcılığı, kimlik doğrulama, bildirim biçimi/idempotency ve sanal portföy entegrasyonu."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.db.models import Notification, PaperAccount, PaperPosition, Signal, User
from app.notify.formatter import signal_message
from app.notify.service import NotificationService, idempotency_key


SIG = {
    "id": 7, "uid": "LIVE:BTCUSDT:A:LONG:1", "symbol": "BTCUSDT", "direction": "LONG", "strategy": "A",
    "strategy_name": "Hacim teyitli kırılım", "score": 86.4, "observed_price": 100123.5,
    "confirmed_at": datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc), "expires_at": datetime(2026, 12, 1, 10, 1, 30, tzinfo=timezone.utc),
    "evidence": ["Önceki 20 mumun zirvesi kırıldı", "Hacim oranı 2.10x", "Taker alış oranı %61"],
    "levels": {"rel_volume": 2.1}, "context": {"regime": "BULLISH", "flags": []}, "score_components": {"_conflicts": []},
    "risk": {"invalidation": 99800.0, "distance_to_invalidation_pct": 0.32, "obstacle": 100600.0, "obstacle_label": "15m direnç",
             "spread_pct": 0.001, "net_rr": 1.4, "total_cost_pct": 0.14, "potential_move_pct": 0.48,
             "loss_at_invalidation": {"1x": {"net_pct": -0.46}, "2x": {"net_pct": -0.92}}},
}


def test_turkish_notification_format():
    title, body = signal_message(SIG, datetime(2026, 12, 1, 10, 0, 2, tzinfo=timezone.utc), "https://kege.example", html_mode=False)
    assert "KEGE TERMINAL" in body and "Parite: BTCUSDT" in body and "Teknik kalite: 86/100 (olasılık değildir)" in body
    assert "Teyit zamanı: 01.12.2026 13:00:00" in body  # Europe/Istanbul
    assert "1x: %-0,46" in body and "2x: %-0,92" in body
    assert "Piyasa durumu: Yükseliş" in body and "Bu kısa vadeli ve belirsiz bir teknik gözlemdir." in body
    assert "https://kege.example/grafik/BTCUSDT?sinyal=7" in body
    _, html = signal_message({**SIG, "evidence": ["<script>"]}, datetime.now(timezone.utc), "https://x", html_mode=True)
    assert "<script>" not in html and "&lt;script&gt;" in html


class FakeTelegram:
    def __init__(self):
        self.sent = []

    async def send(self, text, html_mode=True):
        self.sent.append(text)
        return {"ok": True}


async def test_notification_idempotency_survives_restart(db):
    from app.config import get_settings
    tg = FakeTelegram()
    svc = NotificationService(get_settings(), telegram=tg)
    prefs = {"telegram": True, "webpush": False, "inapp": True}
    r1 = await svc.notify(uid="LIVE:X:1", kind="SIGNAL", signal_id=None, title="t", body_html="b", body_text="b", prefs=prefs)
    assert r1 == {"inapp": "SENT", "telegram": "SENT"} and len(tg.sent) == 1
    svc2 = NotificationService(get_settings(), telegram=tg)  # "yeniden başlatma"
    r2 = await svc2.notify(uid="LIVE:X:1", kind="SIGNAL", signal_id=None, title="t", body_html="b", body_text="b", prefs=prefs)
    assert r2 == {"inapp": "DUPLICATE", "telegram": "DUPLICATE"} and len(tg.sent) == 1
    async with db() as s:
        assert (await s.execute(select(func.count()).select_from(Notification))).scalar_one() == 2
    assert idempotency_key("SIGNAL", "telegram", "a") != idempotency_key("SIGNAL", "webpush", "a")


async def test_unconfigured_telegram_is_skipped_not_faked(db):
    from app.config import get_settings
    svc = NotificationService(get_settings())
    assert svc.telegram is None
    r = await svc.notify(uid="u2", kind="SIGNAL", signal_id=None, title="t", body_html="b", body_text="b",
                         prefs={"telegram": True, "webpush": True, "inapp": False})
    assert r == {"telegram": "SKIPPED", "webpush": "SKIPPED"}


async def test_signal_persistence_across_sessions(db):
    async with db() as s:
        s.add(Signal(uid="LIVE:k", mode="LIVE", symbol="ETHUSDT", strategy="A", strategy_version="1.0.0", direction="SHORT",
                     state="CONFIRMED", score=77.0, rejection_reasons=[{"code": "LOW_RR", "text": "Risk/getiri oranı yetersiz"}]))
        await s.commit()
    async with db() as s:
        r = (await s.execute(select(Signal).where(Signal.uid == "LIVE:k"))).scalar_one()
        assert r.score == 77.0 and r.rejection_reasons[0]["text"] == "Risk/getiri oranı yetersiz"
        assert r.created_at.tzinfo is not None  # UTC saklanır


async def test_paper_engine_open_and_close(db):
    from app.db.settings_store import DEFAULT_SETTINGS
    from app.paper.engine import PaperEngine
    import copy
    st = copy.deepcopy(DEFAULT_SETTINGS)
    st["paper"]["latency_ms"] = 0
    quote = {"BTCUSDT": (100.0, 100.02, 10)}
    pe = PaperEngine(lambda s: quote.get(s))
    sig = {"id": None, "symbol": "BTCUSDT", "direction": "LONG", "strategy": "A", "score": 90,
           "risk": {"invalidation": 99.0, "obstacle": 101.0}}
    pos = await pe.on_signal("LIVE", sig, st)
    assert pos and pos.margin == pytest.approx(1000) and pos.notional == pytest.approx(1000)
    assert await pe.on_signal("LIVE", sig, st) is None  # aynı sembolde ikinci pozisyon yok
    await pe.on_tick("BTCUSDT", 101.05, 101.07, datetime.now(timezone.utc), st)
    async with db() as s:
        p = (await s.execute(select(PaperPosition))).scalar_one()
        acc = (await s.execute(select(PaperAccount))).scalar_one()
    assert p.status == "CLOSED" and p.exit_reason == "TARGET" and p.net_pnl < p.gross_pnl
    assert acc.balance == pytest.approx(10_000 + p.net_pnl)
    assert p.pnl_2x == pytest.approx(2 * p.net_pnl, rel=1e-9)


async def test_paper_time_exit(db):
    from app.db.settings_store import DEFAULT_SETTINGS
    from app.paper.engine import PaperEngine
    import copy
    st = copy.deepcopy(DEFAULT_SETTINGS)
    st["paper"]["latency_ms"] = 0
    pe = PaperEngine(lambda s: (50.0, 50.01, 5))
    pos = await pe.on_signal("DEMO", {"id": None, "symbol": "X", "direction": "SHORT", "strategy": "E", "score": 80,
                                      "risk": {"invalidation": 51.0, "obstacle": 48.0}}, st)
    await pe.on_tick("X", 50.0, 50.01, pos.deadline_at + timedelta(seconds=1), st)
    async with db() as s:
        p = (await s.execute(select(PaperPosition))).scalar_one()
    assert p.exit_reason == "TIME_EXIT" and p.net_pnl < 0  # yalnızca maliyetler


async def test_paper_funding_applied_when_crossed(db):
    """Açık pozisyon fonlama anını geçerse: pozitif oranda LONG öder (net K/Z düşer)."""
    from app.db.settings_store import DEFAULT_SETTINGS
    from app.paper.engine import PaperEngine
    import copy
    st = copy.deepcopy(DEFAULT_SETTINGS)
    st["paper"]["latency_ms"] = 0
    pe = PaperEngine(lambda s: (100.0, 100.0, 5))
    pos = await pe.on_signal("LIVE", {"id": None, "symbol": "Y", "direction": "LONG", "strategy": "A", "score": 90,
                                      "risk": {"invalidation": 99.0, "obstacle": 105.0}}, st)
    t0 = pos.opened_at
    t_f = int((t0 + timedelta(minutes=2)).timestamp() * 1000)
    await pe.on_tick("Y", 100.0, 100.0, t0 + timedelta(seconds=30), st, (0.001, t_f))
    await pe.on_tick("Y", 100.0, 100.0, t0 + timedelta(minutes=3), st, (0.0005, t_f + 8 * 3600_000))
    await pe.on_tick("Y", 100.0, 100.0, pos.deadline_at + timedelta(seconds=1), st, (0.0005, t_f + 8 * 3600_000))
    async with db() as s:
        p = (await s.execute(select(PaperPosition))).scalar_one()
    assert p.funding_cost == pytest.approx(p.quantity * 100.0 * 0.001)  # yalnızca geçilen fonlama anı, o anki oranla
    assert p.net_pnl == pytest.approx(p.gross_pnl - p.fees - p.funding_cost)


@pytest.fixture
async def client(db, monkeypatch):
    monkeypatch.setenv("SCANNER_ENABLED", "false")
    from app.config import get_settings
    get_settings.cache_clear()
    from app.auth.security import hash_password
    async with db() as s:
        s.add(User(username="admin", password_hash=hash_password("TestParola123")))
        await s.commit()
    from app.main import create_app
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def test_auth_flow_csrf_and_rate_limit(client):
    assert (await client.get("/api/settings")).status_code == 401
    r = await client.post("/api/auth/login", json={"username": "admin", "password": "yanlis"})
    assert r.status_code == 401
    r = await client.post("/api/auth/login", json={"username": "admin", "password": "TestParola123"})
    assert r.status_code == 200
    assert "httponly" in r.headers["set-cookie"].lower()
    csrf = r.json()["csrf"]
    assert (await client.get("/api/settings")).status_code == 200
    assert (await client.put("/api/settings", json={"universe_size": 30})).status_code == 403
    r = await client.put("/api/settings", json={"universe_size": 30}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200 and r.json()["settings"]["universe_size"] == 30
    assert (await client.put("/api/settings", json={"universe_size": 500}, headers={"X-CSRF-Token": csrf})).status_code == 422
    assert (await client.put("/api/settings", json={"paper": {"leverage": 10}}, headers={"X-CSRF-Token": csrf})).status_code == 422
    r = await client.get("/api/settings")
    assert "telegram_bot_token" not in r.text and r.json()["settings"]["universe_size"] == 30
    await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    client.cookies.clear()
    for _ in range(5):
        await client.post("/api/auth/login", json={"username": "admin", "password": "x"})
    r = await client.post("/api/auth/login", json={"username": "admin", "password": "TestParola123"})
    assert r.status_code == 429


async def test_no_trading_endpoints_exist(client):
    from app.main import create_app
    paths = [getattr(r, "path", "") for r in create_app().routes]
    for p in paths:
        assert not any(w in p.lower() for w in ("order", "trade", "withdraw", "balance", "apikey"))


def test_password_strength():
    from app.auth.security import validate_password_strength
    assert validate_password_strength("kisa")
    assert validate_password_strength("tumkucukharf123")
    assert validate_password_strength("GucluParola2026") is None
