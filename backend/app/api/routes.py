from __future__ import annotations

import asyncio
import csv
import io
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, desc, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.context import REGIME_TR
from app.api import backtest_jobs
from app.auth.security import (
    clear_auth_cookies, client_ip, create_session, require_user, session_from_token, set_auth_cookies,
    too_many_attempts, verify_password, ws_user, SESSION_COOKIE,
)
from app.config import get_settings
from app.db.models import (
    AuthSession, BacktestRun, LoginAttempt, Notification, PaperAccount, PaperPosition, PushSubscription, Signal,
    SignalEvent, SystemEvent, User,
)
from app.db.session import get_db
from app.db.settings_store import load_settings, save_settings
from app.market.types import TIMEFRAMES
from app.services import scanner as scanner_mod
from app.services.hub import hub
from app.signals.base import REASONS_TR
from app.signals.strategies import all_strategies

router = APIRouter(prefix="/api")
# Binance'te Çince karakterli semboller de vardır (ör. 币安人生USDT)
SYMBOL_RE = r"^[A-Z0-9\u3400-\u4dbf\u4e00-\u9fff]{2,24}$"


def sc():
    s = scanner_mod.scanner
    if s is None:
        raise HTTPException(503, "Tarayıcı başlatılmadı")
    return s


# ------------------------------------------------------------------ kimlik
class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


@router.post("/auth/login")
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    ip = client_ip(request)
    if await too_many_attempts(db, ip):
        raise HTTPException(429, "Çok fazla başarısız deneme. 15 dakika sonra tekrar deneyin.")
    user = (await db.execute(select(User).where(User.username == body.username))).scalar_one_or_none()
    ok = user is not None and verify_password(user.password_hash, body.password)
    db.add(LoginAttempt(ip=ip, success=ok))
    await db.commit()
    if not ok:
        await asyncio.sleep(0.5)
        raise HTTPException(401, "Kullanıcı adı veya parola hatalı")
    tok, csrf = await create_session(db, user, request.headers.get("user-agent"))
    set_auth_cookies(response, tok, csrf)
    return {"username": user.username, "csrf": csrf}


@router.post("/auth/logout")
async def logout(request: Request, response: Response, user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    await db.delete(await db.get(AuthSession, request.state.session.id))
    await db.commit()
    clear_auth_cookies(response)
    return {"ok": True}


@router.get("/auth/me")
async def me(request: Request, db: AsyncSession = Depends(get_db)):
    res = await session_from_token(db, request.cookies.get(SESSION_COOKIE))
    has_admin = (await db.execute(select(func.count()).select_from(User))).scalar_one() > 0
    if res is None:
        return {"authenticated": False, "admin_exists": has_admin}
    return {"authenticated": True, "username": res[1].username, "csrf": res[0].csrf_token, "admin_exists": True}


# ------------------------------------------------------------------ genel bakış ve piyasa
def _sig_out(r: Signal, brief: bool = False) -> dict:
    d = {c.name: getattr(r, c.name) for c in Signal.__table__.columns}
    st = all_strategies().get(r.strategy)
    d["strategy_name"] = st.name if st else r.strategy
    if brief:
        for k in ("score_components", "context"):
            d.pop(k, None)
    return d


@router.get("/overview")
async def overview(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    s = sc()
    rows = {r["symbol"]: r for r in s.market_rows()}
    latest = (await db.execute(select(Signal).where(Signal.mode == s.signal_mode, Signal.state.in_(["CONFIRMED", "ALERTED", "COMPLETED"]))
                               .order_by(desc(Signal.confirmed_at)).limit(8))).scalars().all()
    paper = await _paper_today(db, s.signal_mode)
    h = s.health()
    return {
        "mode": s.mode, "signal_mode": s.signal_mode, "status": s.status, "status_reason": s.status_reason,
        "monitoring": s.running, "btc": rows.get("BTCUSDT"), "eth": rows.get("ETHUSDT"),
        "context": {**s.context, "regime_tr": REGIME_TR.get(s.context.get("regime"), None),
                    "flags_tr": [REGIME_TR.get(f, f) for f in s.context.get("flags", [])]},
        "monitored": len(s.symbols), "warm": h["warm_symbols"], "active_setups": len(s.engine.active),
        "latest_signals": [_sig_out(r, True) for r in latest], "last_update_ms": h["last_update_ms"],
        "paper_today": paper, "ws": {k: v["connected"] for k, v in h["ws"].items()},
        "discovery": s.discovery,
    }


@router.get("/market")
async def market(user: User = Depends(require_user)):
    s = sc()
    return {"mode": s.mode, "rows": s.market_rows(), "context": s.context}


@router.get("/market/{symbol}")
async def market_symbol(symbol: str, user: User = Depends(require_user)):
    s = sc()
    st = s.symbols.get(symbol.upper())
    if st is None:
        raise HTTPException(404, "Sembol izlenmiyor")
    n = int(time.time() * 1000)
    book = st.book.metrics(n, 10_000)
    fi, buy, sell = st.flow_imbalance(60, n)
    fi5, buy5, sell5 = st.flow_imbalance(300, n)
    setups = [{"strategy": x.strategy, "direction": x.direction, "level": x.level, "invalidation": x.invalidation,
               "state": x.state.value, "bars_waited": x.bars_waited, "evidence": x.evidence, "setup_bar_ms": x.setup_bar_ms}
              for x in s.engine.active_for(st.symbol)]
    return {
        "symbol": st.symbol, "analysis": st.analysis, "setups": setups,
        "ticker": st.ticker.__dict__ if st.ticker and hasattr(st.ticker, "__dict__") else (
            {"bid": st.ticker.bid, "ask": st.ticker.ask, "bid_qty": st.ticker.bid_qty, "ask_qty": st.ticker.ask_qty,
             "spread_bps": st.ticker.spread_bps, "recv_ms": st.ticker.recv_ms} if st.ticker else None),
        "book": book.to_dict(), "liquidity_drop_10s_pct": st.book.liquidity_drop(),
        "slippage_bps": {str(nv): {"buy": st.book.slippage_bps("BUY", nv), "sell": st.book.slippage_bps("SELL", nv)} for nv in (1_000, 10_000, 100_000)},
        "flow": {"imbalance_60s": fi, "buy_60s": buy, "sell_60s": sell, "imbalance_5m": fi5, "buy_5m": buy5, "sell_5m": sell5},
        "funding_rate": st.funding_rate, "next_funding_ms": st.next_funding_ms, "mark_price": st.mark_price,
        "oi": st.oi, "oi_chg_15m": st.oi_change_pct(15), "warm": st.warm, "warm_error": st.warm_error,
        "data_age_ms": st.data_age_ms(n), "mode": s.mode,
    }


@router.get("/candles/{symbol}")
async def candles(symbol: str, tf: Literal["1m", "3m", "5m", "15m", "1h"] = "1m", limit: int = Query(500, le=720),
                  user: User = Depends(require_user)):
    s = sc()
    st = s.symbols.get(symbol.upper())
    if st is None:
        raise HTTPException(404, "Sembol izlenmiyor")
    from app.analysis import indicators as I
    cs = list(st.candles.series[tf])[-limit:]
    live = st.candles.live.get(tf)
    a = st.candles.arrays(tf, limit)
    ov = {}
    if len(a["c"]):
        ov = {"ema9": I.ema(a["c"], 9), "ema21": I.ema(a["c"], 21), "ema50": I.ema(a["c"], 50), "ema200": I.ema(a["c"], 200),
              "vwap": I.vwap(a["t"], a["h"], a["l"], a["c"], a["v"])}
        ov = {k: [None if v != v else round(float(v), 10) for v in arr] for k, arr in ov.items()}
    from app.analysis.structure import find_swings
    sw = find_swings(a["h"], a["l"], 3) if len(a["c"]) else []
    return {"symbol": st.symbol, "tf": tf, "candles": [c.to_dict() for c in cs], "live": live.to_dict() if live else None,
            "overlays": ov, "swings": [{"t": int(a["t"][x.index]), "price": x.price, "kind": x.kind, "confirmed_t": int(a["t"][min(x.confirmed_at, len(a['t']) - 1)])} for x in sw[-40:]],
            "mode": s.mode}


@router.get("/orderbook/{symbol}")
async def orderbook(symbol: str, levels: int = Query(20, le=100), user: User = Depends(require_user)):
    st = sc().symbols.get(symbol.upper())
    if st is None:
        raise HTTPException(404, "Sembol izlenmiyor")
    if not st.book.synced:
        return {"available": False, "reason": "Emir defteri senkronize değil"}
    bids, asks = st.book.sorted_levels()
    return {"available": True, "bids": bids[:levels], "asks": asks[:levels], "last_update_id": st.book.last_update_id}


# ------------------------------------------------------------------ sinyaller
TABS = {
    "developing": ["SETUP_DETECTED", "AWAITING_CONFIRMATION"], "confirmed": ["CONFIRMED", "ALERTED"],
    "invalidated": ["INVALIDATED"], "expired": ["EXPIRED"], "completed": ["COMPLETED"], "rejected": ["REJECTED"],
}


@router.get("/signals")
async def signals(tab: str = "confirmed", symbol: str | None = None, limit: int = Query(100, le=500), offset: int = 0,
                  user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    s = sc()
    states = TABS.get(tab)
    if states is None:
        raise HTTPException(400, "Geçersiz sekme")
    q = select(Signal).where(Signal.mode == s.signal_mode, Signal.state.in_(states))
    if symbol:
        q = q.where(Signal.symbol == symbol.upper())
    rows = (await db.execute(q.order_by(desc(Signal.updated_at)).limit(limit).offset(offset))).scalars().all()
    counts = {}
    for k, st in TABS.items():
        counts[k] = (await db.execute(select(func.count()).select_from(Signal).where(Signal.mode == s.signal_mode, Signal.state.in_(st)))).scalar_one()
    return {"items": [_sig_out(r) for r in rows], "counts": counts, "mode": s.signal_mode}


@router.get("/signals/{sid}")
async def signal_detail(sid: int, user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    r = await db.get(Signal, sid)
    if r is None:
        raise HTTPException(404, "Bulunamadı")
    evs = (await db.execute(select(SignalEvent).where(SignalEvent.signal_id == sid).order_by(SignalEvent.at))).scalars().all()
    notes = (await db.execute(select(Notification).where(Notification.signal_id == sid))).scalars().all()
    return {**_sig_out(r), "events": [{"from": e.from_state, "to": e.to_state, "note": e.note, "at": e.at} for e in evs],
            "notifications": [{"channel": n.channel, "status": n.status, "error": n.error, "sent_at": n.sent_at, "latency_ms": n.latency_ms} for n in notes]}


@router.get("/signals-stats")
async def signal_stats(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    """İleriye dönük (canlı) test istatistikleri — geriye dönük testten AYRI tutulur."""
    s = sc()
    rows = (await db.execute(select(Signal).where(Signal.mode == s.signal_mode, Signal.state.in_(["COMPLETED", "INVALIDATED"]),
                                                  Signal.confirmed_at.is_not(None)))).scalars().all()
    from app.backtest.metrics import summarize
    trades = []
    for r in rows:
        o = r.outcome or {}
        h = (o.get("returns_pct") or {}).get("10")
        if h is None:
            continue
        cost = (r.risk or {}).get("total_cost_pct") or 0
        trades.append({"net_pct": h - cost, "gross_pct": h, "holding_min": 10, "mfe_pct": o.get("mfe_pct", 0),
                       "mae_pct": o.get("mae_pct", 0), "strategy": r.strategy, "score": r.score})
    by = {}
    for t in trades:
        by.setdefault(t["strategy"], []).append(t)
    return {"mode": s.signal_mode, "basis": "10 dk ufku, gerçekleştirilebilir fiyat, tahmini maliyetler düşülmüş",
            "summary": summarize(trades), "by_strategy": {k: summarize(v) for k, v in by.items()}}


@router.get("/strategies")
async def strategies(user: User = Depends(require_user)):
    return {"items": [s.info() for s in all_strategies().values()], "reasons": REASONS_TR}


# ------------------------------------------------------------------ ayarlar
class SettingsPatch(BaseModel):
    universe_size: int | None = Field(None, ge=10, le=100)
    watchlist: list[str] | None = None
    favorites: list[str] | None = None
    min_quote_volume_24h: float | None = Field(None, ge=0)
    max_spread_bps: float | None = Field(None, gt=0, le=100)
    min_depth_usdt: float | None = Field(None, ge=0)
    score_threshold: float | None = Field(None, ge=0, le=100)
    alert_threshold: float | None = Field(None, ge=0, le=100)
    score_weights: dict[str, float] | None = None
    strategies: dict[str, bool] | None = None
    max_data_age_s: float | None = Field(None, ge=1, le=60)
    alert_expiry_s: int | None = Field(None, ge=15, le=900)
    max_move_since_confirm_atr: float | None = Field(None, gt=0, le=5)
    max_chase_atr: float | None = Field(None, gt=0, le=10)
    min_net_rr: float | None = Field(None, ge=0, le=10)
    fees: dict[str, float] | None = None
    slippage_bps: float | None = Field(None, ge=0, le=100)
    notifications: dict[str, Any] | None = None
    paper: dict[str, Any] | None = None
    timezone: str | None = None
    demo_speed: float | None = Field(None, ge=1, le=60)

    @field_validator("watchlist", "favorites")
    @classmethod
    def _syms(cls, v):
        if v is None:
            return v
        import re
        out = [x.strip().upper() for x in v if x.strip()]
        for x in out:
            if not re.match(SYMBOL_RE, x):
                raise ValueError(f"Geçersiz sembol: {x}")
        return list(dict.fromkeys(out))[:100]

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v):
        if v is None:
            return v
        from zoneinfo import ZoneInfo
        ZoneInfo(v)
        return v

    @field_validator("paper")
    @classmethod
    def _paper(cls, v):
        if v is None:
            return v
        lev = float(v.get("leverage", 1.0))
        if lev not in (1.0, 2.0):
            raise ValueError("Simülasyon kaldıracı yalnızca 1x veya 2x olabilir")
        if not (0 < float(v.get("margin_pct", 10)) <= 100):
            raise ValueError("Marj yüzdesi 0-100 arası olmalı")
        return v

    @field_validator("score_weights")
    @classmethod
    def _w(cls, v):
        if v is None:
            return v
        allowed = {"structure", "volume", "mtf", "orderflow", "context", "liquidity", "risk_reward"}
        if set(v) - allowed or any(x < 0 for x in v.values()) or sum(v.values()) <= 0:
            raise ValueError("Geçersiz ağırlıklar")
        return v


@router.get("/settings")
async def get_settings_api(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    cfg = get_settings()
    st = await load_settings(db)
    s = scanner_mod.scanner
    return {"settings": st, "mode": (s.mode if s else st.get("mode")) or cfg.default_mode,
            "telegram_configured": cfg.telegram_configured, "telegram_chat_id_set": bool(cfg.telegram_chat_id),
            "webpush_configured": cfg.webpush_configured, "vapid_public_key": cfg.vapid_public_key,
            "excluded": (s.excluded if s else {})}


@router.put("/settings")
async def put_settings(patch: SettingsPatch, user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    data = patch.model_dump(exclude_none=True)
    new = await save_settings(db, data)
    if scanner_mod.scanner:
        await scanner_mod.scanner.reload_settings()
    return {"settings": new}


class MonitorIn(BaseModel):
    action: Literal["start", "stop"]
    duration_hours: float | None = Field(None, gt=0, le=24 * 30)  # None = sürekli


@router.post("/monitor")
async def monitor(body: MonitorIn, user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    if body.action == "stop":
        new = await save_settings(db, {"monitoring": {"running": False, "until": None}})
    else:
        until = (datetime.now(timezone.utc) + timedelta(hours=body.duration_hours)).isoformat() if body.duration_hours else None
        new = await save_settings(db, {"monitoring": {"running": True, "until": until}})
    if scanner_mod.scanner:
        await scanner_mod.scanner.reload_settings()
    return {"monitoring": new["monitoring"]}


class ModeIn(BaseModel):
    mode: Literal["DEMO", "LIVE_MARKET_DATA", "PAPER_TRADING"]


@router.post("/mode")
async def set_mode(body: ModeIn, user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    patch: dict = {"mode": body.mode}
    if body.mode == "PAPER_TRADING":
        patch["paper"] = {"enabled": True}
    new = await save_settings(db, patch)
    if scanner_mod.scanner:
        await scanner_mod.scanner.reload_settings()
    return {"mode": new["mode"]}


# ------------------------------------------------------------------ bildirimler
@router.get("/notifications")
async def notifications(limit: int = Query(50, le=200), user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Notification).order_by(desc(Notification.created_at)).limit(limit))).scalars().all()
    return {"items": [{"id": n.id, "kind": n.kind, "channel": n.channel, "status": n.status, "title": n.title, "body": n.body if n.channel != "telegram" else None,
                       "error": n.error, "read": n.read, "created_at": n.created_at, "sent_at": n.sent_at, "latency_ms": n.latency_ms,
                       "signal_id": n.signal_id} for n in rows]}


@router.post("/notifications/read")
async def notifications_read(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    await db.execute(update(Notification).values(read=True))
    await db.commit()
    return {"ok": True}


class TestNotifyIn(BaseModel):
    channel: Literal["telegram", "webpush", "inapp"]


@router.post("/notifications/test")
async def notifications_test(body: TestNotifyIn, user: User = Depends(require_user)):
    s = sc()
    uid = f"test:{time.time_ns()}"
    text_ = "KEGE TERMINAL\n\nBu bir test bildirimidir. Piyasa verisi veya sinyal içermez."
    prefs = {"telegram": body.channel == "telegram", "webpush": body.channel == "webpush", "inapp": body.channel == "inapp"}
    res = await s.notifier.notify(uid=uid, kind="TEST", signal_id=None, title="KEGE TERMINAL • Test", body_html=text_,
                                  body_text=text_, prefs=prefs, url="/ayarlar")
    last_err = s.notifier.stats.get("last_error")
    return {"result": res.get(body.channel), "error": last_err if res.get(body.channel) != "SENT" else None}


@router.get("/push/vapid")
async def push_vapid(user: User = Depends(require_user)):
    cfg = get_settings()
    return {"public_key": cfg.vapid_public_key, "configured": cfg.webpush_configured}


class PushSubIn(BaseModel):
    endpoint: str = Field(max_length=2000)
    keys: dict[str, str]

    @field_validator("endpoint")
    @classmethod
    def _https(cls, v):
        if not v.startswith("https://"):
            raise ValueError("Geçersiz uç nokta")
        return v


@router.post("/push/subscribe")
async def push_subscribe(body: PushSubIn, request: Request, user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    ex = (await db.execute(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))).scalar_one_or_none()
    if ex:
        ex.keys = body.keys
    else:
        db.add(PushSubscription(endpoint=body.endpoint, keys=body.keys, user_agent=request.headers.get("user-agent", "")[:250]))
    await db.commit()
    return {"ok": True}


@router.post("/push/unsubscribe")
async def push_unsubscribe(body: PushSubIn, user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    ex = (await db.execute(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))).scalar_one_or_none()
    if ex:
        await db.delete(ex)
        await db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ sanal portföy
async def _paper_today(db: AsyncSession, mode: str) -> dict:
    acc = (await db.execute(select(PaperAccount).where(PaperAccount.mode == mode))).scalar_one_or_none()
    if acc is None:
        return {"balance": None, "pnl_today": 0, "trades_today": 0}
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = (await db.execute(select(PaperPosition).where(PaperPosition.account_id == acc.id, PaperPosition.status == "CLOSED",
                                                         PaperPosition.closed_at >= start))).scalars().all()
    return {"balance": acc.balance, "starting_balance": acc.starting_balance, "pnl_today": sum(r.net_pnl or 0 for r in rows),
            "trades_today": len(rows), "wins_today": sum(1 for r in rows if (r.net_pnl or 0) > 0)}


def _pos_out(p: PaperPosition) -> dict:
    return {c.name: getattr(p, c.name) for c in PaperPosition.__table__.columns}


@router.get("/paper")
async def paper(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    s = sc()
    acc = await s.paper.account(s.signal_mode, s.settings.get("paper", {}).get("starting_balance", 10_000))
    rows = (await db.execute(select(PaperPosition).where(PaperPosition.account_id == acc.id).order_by(desc(PaperPosition.opened_at)).limit(1000))).scalars().all()
    closed = sorted([r for r in rows if r.status == "CLOSED"], key=lambda r: r.closed_at)
    eq, peak, curve = acc.starting_balance, acc.starting_balance, []
    for r in closed:
        eq += r.net_pnl or 0
        peak = max(peak, eq)
        curve.append({"t": r.closed_at, "equity": round(eq, 2), "drawdown_pct": round((eq / peak - 1) * 100, 3)})
    by = {}
    for r in closed:
        b = by.setdefault(r.strategy, {"count": 0, "net": 0.0, "net_2x": 0.0, "wins": 0})
        b["count"] += 1
        b["net"] += r.net_pnl or 0
        b["net_2x"] += r.pnl_2x or 0
        b["wins"] += (r.net_pnl or 0) > 0
    open_ = []
    for r in rows:
        if r.status != "OPEN":
            continue
        d = _pos_out(r)
        q = s._quote(r.symbol)
        if q:
            sign = 1 if r.direction == "LONG" else -1
            mark = q[0] if sign > 0 else q[1]
            d["mark"] = mark
            d["unrealized"] = (mark - r.entry_price) * r.quantity * sign
        open_.append(d)
    return {
        "mode": s.signal_mode, "account": {"balance": acc.balance, "starting_balance": acc.starting_balance, "reset_at": acc.reset_at},
        "open": open_, "closed": [_pos_out(r) for r in reversed(closed)][:300], "equity": curve, "by_strategy": by,
        "totals": {"net": sum(r.net_pnl or 0 for r in closed), "net_2x": sum(r.pnl_2x or 0 for r in closed),
                   "fees": sum(r.fees or 0 for r in closed), "slippage": sum(r.slippage_cost or 0 for r in closed),
                   "count": len(closed), "wins": sum(1 for r in closed if (r.net_pnl or 0) > 0),
                   "max_drawdown_pct": min([c["drawdown_pct"] for c in curve] + [0])},
        "disclaimer": "Sanal sermaye; gerçek işlem yapılmaz, borsa hesabına bağlanılmaz.",
    }


@router.post("/paper/reset")
async def paper_reset(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    s = sc()
    acc = (await db.execute(select(PaperAccount).where(PaperAccount.mode == s.signal_mode))).scalar_one_or_none()
    if acc:
        start = s.settings["paper"].get("starting_balance", 10_000)
        await db.execute(update(PaperPosition).where(PaperPosition.account_id == acc.id, PaperPosition.status == "OPEN")
                         .values(status="CLOSED", exit_reason="RESET", closed_at=datetime.now(timezone.utc), net_pnl=0, gross_pnl=0))
        acc.balance = start
        acc.starting_balance = start
        acc.reset_at = datetime.now(timezone.utc)
        await db.commit()
        s.paper.open.clear()
    return {"ok": True}


# ------------------------------------------------------------------ geriye dönük test
class BacktestIn(BaseModel):
    symbols: list[str] = Field(min_length=1, max_length=5)
    strategies: list[Literal["A", "B", "C", "D", "E", "F"]] = Field(default_factory=lambda: list("ABCDEF"))
    start: date
    end: date
    holding_min: int = Field(10, ge=1, le=60)
    capital: float = Field(10_000, gt=0)
    margin_pct: float = Field(10, gt=0, le=100)
    taker_pct: float = Field(0.05, ge=0, le=1)
    slippage_bps: float = Field(2.0, ge=0, le=100)
    spread_bps: float = Field(1.0, ge=0, le=100)
    score_threshold: float = Field(70, ge=0, le=100)
    min_net_rr: float = Field(1.0, ge=0, le=10)
    optimize_threshold: bool = False

    @field_validator("symbols")
    @classmethod
    def _s(cls, v):
        import re
        v = [x.strip().upper() for x in v]
        for x in v:
            if not re.match(SYMBOL_RE, x):
                raise ValueError("Geçersiz sembol")
        return v


@router.post("/backtest")
async def backtest_create(body: BacktestIn, user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    if body.end < body.start or (body.end - body.start).days > 185:
        raise HTTPException(400, "Tarih aralığı 1–186 gün olmalı")
    if body.end >= datetime.now(timezone.utc).date():
        raise HTTPException(400, "Bitiş tarihi dünden ileri olamaz (yalnızca tamamlanmış günler)")
    params = body.model_dump(mode="json")
    r = BacktestRun(status="QUEUED", params=params, message="Sırada")
    db.add(r)
    await db.commit()
    s = scanner_mod.scanner
    asyncio.create_task(backtest_jobs.run_job(r.id, params, s.rest if s else None))
    return {"id": r.id}


@router.get("/backtest")
async def backtest_list(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(BacktestRun).order_by(desc(BacktestRun.created_at)).limit(50))).scalars().all()
    return {"items": [{"id": r.id, "status": r.status, "params": r.params, "progress": r.progress, "message": r.message,
                       "created_at": r.created_at, "finished_at": r.finished_at,
                       "summary": (r.results or {}).get("summary")} for r in rows]}


@router.get("/backtest/{rid}")
async def backtest_get(rid: int, user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    r = await db.get(BacktestRun, rid)
    if r is None:
        raise HTTPException(404, "Bulunamadı")
    return {"id": r.id, "status": r.status, "params": r.params, "progress": r.progress, "message": r.message, "results": r.results,
            "created_at": r.created_at, "finished_at": r.finished_at}


@router.get("/backtest/{rid}/csv")
async def backtest_csv(rid: int, user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    r = await db.get(BacktestRun, rid)
    if r is None or not r.results:
        raise HTTPException(404, "Sonuç yok")
    buf = io.StringIO()
    w = csv.writer(buf)
    cols = ["symbol", "strategy", "direction", "score", "confirm_ms", "entry_ms", "exit_ms", "entry", "exit", "gross_pct", "net_pct",
            "reason", "ambiguous", "holding_min", "mfe_pct", "mae_pct"]
    w.writerow(cols)
    for t in r.results.get("trades", []):
        w.writerow([t.get(c) for c in cols])
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=backtest_{rid}.csv"})


# ------------------------------------------------------------------ sistem
@router.get("/system")
async def system(user: User = Depends(require_user), db: AsyncSession = Depends(get_db)):
    t0 = time.perf_counter()
    db_ok = True
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    db_ms = (time.perf_counter() - t0) * 1000
    evs = (await db.execute(select(SystemEvent).order_by(desc(SystemEvent.at)).limit(30))).scalars().all()
    s = scanner_mod.scanner
    return {"db": {"ok": db_ok, "latency_ms": db_ms, "kind": "sqlite" if get_settings().is_sqlite else "postgresql"},
            "scanner": s.health() if s else None,
            "events": [{"level": e.level, "component": e.component, "message": e.message, "at": e.at} for e in evs]}


@router.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    user = await ws_user(ws)
    if user is None:
        await ws.close(code=4401)
        return
    await ws.accept()
    q = hub.register()
    try:
        s = scanner_mod.scanner
        if s:
            await ws.send_json({"type": "hello", "mode": s.mode, "signal_mode": s.signal_mode, "status": s.status})
        while True:
            try:
                msg = await asyncio.wait_for(q.get(), timeout=25)
                await ws.send_text(msg)
            except asyncio.TimeoutError:
                await ws.send_json({"type": "ping", "t": int(time.time() * 1000)})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        hub.unregister(q)
