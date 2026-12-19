"""Bildirim servisi: kalıcı idempotency anahtarları ile tekrar gönderimi (yeniden başlatmalar dahil) önler."""
from __future__ import annotations

import hashlib
import logging
import time
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.config import Settings
from app.db.models import Notification, PushSubscription
from app.db.session import sessionmaker
from app.notify.telegram import TelegramError, TelegramSender
from app.notify.webpush import WebPushSender

log = logging.getLogger(__name__)


def idempotency_key(kind: str, channel: str, uid: str) -> str:
    return hashlib.sha256(f"{kind}|{channel}|{uid}".encode()).hexdigest()


class NotificationService:
    def __init__(self, cfg: Settings, telegram: TelegramSender | None = None, push: WebPushSender | None = None) -> None:
        self.cfg = cfg
        self.telegram = telegram
        if self.telegram is None and cfg.telegram_configured:
            self.telegram = TelegramSender(cfg.telegram_bot_token.get_secret_value(), cfg.telegram_chat_id)  # type: ignore[union-attr]
        self.push = push
        if self.push is None and cfg.webpush_configured:
            self.push = WebPushSender(cfg.vapid_private_key.get_secret_value(), cfg.vapid_subject)  # type: ignore[union-attr]
        self.stats = {"sent": 0, "failed": 0, "skipped_duplicate": 0, "last_sent_at": None, "last_error": None, "latency_ms": []}
        self.listeners: list = []  # uygulama içi yayın (WebSocket hub)

    async def _claim(self, key: str, signal_id: int | None, kind: str, channel: str, title: str, body: str) -> int | None:
        """Bildirimi PENDING olarak yazmayı dener; anahtar varsa (zaten gönderilmiş/deneniyor) None."""
        async with sessionmaker()() as db:
            n = Notification(idempotency_key=key, signal_id=signal_id, kind=kind, channel=channel,
                             status="PENDING", title=title, body=body)
            db.add(n)
            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
                return None
            return n.id

    async def _finish(self, nid: int, ok: bool, error: str | None, latency_ms: float | None, skipped: bool = False) -> None:
        async with sessionmaker()() as db:
            n = await db.get(Notification, nid)
            if n is None:
                return
            n.status = "SKIPPED" if skipped else ("SENT" if ok else "FAILED")
            n.error = error
            n.latency_ms = latency_ms
            if ok:
                n.sent_at = datetime.now(timezone.utc)
            await db.commit()

    async def notify(self, *, uid: str, kind: str, signal_id: int | None, title: str, body_html: str, body_text: str,
                     prefs: dict, url: str = "/", t0: float | None = None) -> dict:
        """Tüm etkin kanallara gönderir. Kanal başına sonuç döner."""
        results: dict[str, str] = {}
        t0 = t0 or time.perf_counter()
        channels = []
        if prefs.get("inapp", True):
            channels.append("inapp")
        if prefs.get("telegram", True):
            channels.append("telegram")
        if prefs.get("webpush", True):
            channels.append("webpush")
        for ch in channels:
            key = idempotency_key(kind, ch, uid)
            nid = await self._claim(key, signal_id, kind, ch, title, body_text if ch != "telegram" else body_html)
            if nid is None:
                self.stats["skipped_duplicate"] += 1
                results[ch] = "DUPLICATE"
                continue
            ok, err, skipped = True, None, False
            if ch == "inapp":
                for fn in self.listeners:
                    try:
                        fn({"type": "notification", "id": nid, "kind": kind, "title": title, "body": body_text,
                            "url": url, "sound": prefs.get("sound", False)})
                    except Exception:
                        pass
            elif ch == "telegram":
                if self.telegram is None:
                    ok, err, skipped = False, "Telegram yapılandırılmamış (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID)", True
                else:
                    try:
                        await self.telegram.send(body_html, html_mode=True)
                    except TelegramError as e:
                        ok, err = False, str(e)
            elif ch == "webpush":
                ok, err, skipped = await self._send_push({"title": title, "body": body_text[:300], "url": url, "tag": uid})
            lat = (time.perf_counter() - t0) * 1000
            await self._finish(nid, ok, err, lat, skipped)
            if ok:
                self.stats["sent"] += 1
                self.stats["last_sent_at"] = datetime.now(timezone.utc).isoformat()
                self.stats["latency_ms"] = (self.stats["latency_ms"] + [lat])[-200:]
            elif not skipped:
                self.stats["failed"] += 1
                self.stats["last_error"] = err
                log.warning("Bildirim gönderilemedi (%s): %s", ch, err)
            results[ch] = "SENT" if ok else ("SKIPPED" if skipped else "FAILED")
        return results

    async def _send_push(self, payload: dict) -> tuple[bool, str | None, bool]:
        if self.push is None:
            return False, "Web Push yapılandırılmamış (VAPID anahtarları)", True
        async with sessionmaker()() as db:
            subs = (await db.execute(select(PushSubscription))).scalars().all()
        if not subs:
            return False, "Kayıtlı push aboneliği yok", True
        any_ok, errors = False, []
        for s in subs:
            ok, err, gone = await self.push.send({"endpoint": s.endpoint, "keys": s.keys}, payload)
            any_ok |= ok
            if err:
                errors.append(err)
            if gone:
                async with sessionmaker()() as db:
                    await db.execute(delete(PushSubscription).where(PushSubscription.id == s.id))
                    await db.commit()
        return any_ok, ("; ".join(errors) if errors else None), False
