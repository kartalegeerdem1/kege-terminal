"""Tek kullanıcılı kimlik doğrulama: Argon2 parola özeti, sunucu tarafı oturum, HttpOnly çerez, CSRF (çift gönderim)."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, WebSocket
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import AuthSession, LoginAttempt, User
from app.db.session import get_db, sessionmaker

SESSION_COOKIE = "kege_session"
CSRF_COOKIE = "kege_csrf"
CSRF_HEADER = "x-csrf-token"
MAX_FAILED = 5
WINDOW_MIN = 15

_ph = PasswordHasher()


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(h: str, pw: str) -> bool:
    try:
        return _ph.verify(h, pw)
    except (VerifyMismatchError, InvalidHashError):
        return False


def validate_password_strength(pw: str) -> str | None:
    if len(pw) < 12:
        return "Parola en az 12 karakter olmalı"
    if pw.lower() == pw or pw.upper() == pw or not any(ch.isdigit() for ch in pw):
        return "Parola büyük harf, küçük harf ve rakam içermeli"
    return None


def _token_hash(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


def client_ip(request: Request) -> str:
    # İstemci X-Forwarded-For başlığını uydurabilir. Yalnızca güvenilen vekil arkasında,
    # vekilin eklediği SON değer kullanılır (Caddy bu değeri gerçek istemci IP'si olarak yazar).
    fwd = request.headers.get("x-forwarded-for")
    if fwd and get_settings().trust_proxy_headers:
        return fwd.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


async def too_many_attempts(db: AsyncSession, ip: str) -> bool:
    since = datetime.now(timezone.utc) - timedelta(minutes=WINDOW_MIN)
    n = (await db.execute(select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.ip == ip, LoginAttempt.success.is_(False), LoginAttempt.at >= since))).scalar_one()
    return n >= MAX_FAILED


async def create_session(db: AsyncSession, user: User, user_agent: str | None) -> tuple[str, str]:
    tok = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    ttl = get_settings().session_ttl_hours
    db.add(AuthSession(id=_token_hash(tok), user_id=user.id, csrf_token=csrf,
                       expires_at=datetime.now(timezone.utc) + timedelta(hours=ttl), user_agent=(user_agent or "")[:250]))
    user.last_login_at = datetime.now(timezone.utc)
    # süresi dolmuş oturumları temizle
    await db.execute(delete(AuthSession).where(AuthSession.expires_at < datetime.now(timezone.utc)))
    await db.commit()
    return tok, csrf


async def session_from_token(db: AsyncSession, tok: str | None) -> tuple[AuthSession, User] | None:
    if not tok:
        return None
    s = await db.get(AuthSession, _token_hash(tok))
    if s is None or s.expires_at < datetime.now(timezone.utc):
        return None
    u = await db.get(User, s.user_id)
    return (s, u) if u else None


async def require_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    res = await session_from_token(db, request.cookies.get(SESSION_COOKIE))
    if res is None:
        raise HTTPException(401, "Oturum gerekli")
    sess, user = res
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        hdr = request.headers.get(CSRF_HEADER, "")
        if not hdr or not hmac.compare_digest(hdr, sess.csrf_token):
            raise HTTPException(403, "CSRF doğrulaması başarısız")
    request.state.session = sess
    return user


async def ws_user(ws: WebSocket) -> User | None:
    origin = ws.headers.get("origin")
    cfg = get_settings()
    allowed = set(cfg.cors_list) | {cfg.app_base_url.rstrip("/")}
    if origin and origin.rstrip("/") not in allowed:
        return None
    async with sessionmaker()() as db:
        res = await session_from_token(db, ws.cookies.get(SESSION_COOKIE))
        return res[1] if res else None


def set_auth_cookies(response, tok: str, csrf: str) -> None:
    cfg = get_settings()
    max_age = cfg.session_ttl_hours * 3600
    response.set_cookie(SESSION_COOKIE, tok, max_age=max_age, httponly=True, secure=cfg.cookie_secure, samesite="strict", path="/")
    response.set_cookie(CSRF_COOKIE, csrf, max_age=max_age, httponly=False, secure=cfg.cookie_secure, samesite="strict", path="/")


def clear_auth_cookies(response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
