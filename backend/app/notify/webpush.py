"""Web Push (VAPID) gönderici. pywebpush senkron olduğu için iş parçacığında çalıştırılır."""
from __future__ import annotations

import asyncio
import json

from pywebpush import WebPushException, webpush


class WebPushSender:
    def __init__(self, private_key: str, subject: str) -> None:
        self._key = private_key
        self.subject = subject

    def _send(self, sub: dict, payload: dict) -> int:
        resp = webpush(subscription_info=sub, data=json.dumps(payload, ensure_ascii=False),
                       vapid_private_key=self._key, vapid_claims={"sub": self.subject}, ttl=120, timeout=10)
        return getattr(resp, "status_code", 201)

    async def send(self, sub: dict, payload: dict) -> tuple[bool, str | None, bool]:
        """(başarılı, hata, abonelik_geçersiz)"""
        try:
            await asyncio.to_thread(self._send, sub, payload)
            return True, None, False
        except WebPushException as e:
            code = getattr(e.response, "status_code", None)
            return False, f"WebPush {code}: {str(e)[:150]}", code in (404, 410)
        except Exception as e:  # ağ hataları
            return False, f"WebPush hatası: {type(e).__name__}", False
