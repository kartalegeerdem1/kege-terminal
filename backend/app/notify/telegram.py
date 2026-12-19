"""Telegram Bot API gönderici. Kimlik bilgileri yalnızca ortam değişkenlerinden okunur."""
from __future__ import annotations

import httpx


class TelegramError(Exception):
    pass


class TelegramSender:
    def __init__(self, token: str, chat_id: str, client: httpx.AsyncClient | None = None) -> None:
        self._token = token
        self.chat_id = chat_id
        self._client = client or httpx.AsyncClient(timeout=10)

    async def send(self, text: str, html_mode: bool = True) -> dict:
        payload = {"chat_id": self.chat_id, "text": text[:4096], "disable_web_page_preview": True}
        if html_mode:
            payload["parse_mode"] = "HTML"
        try:
            r = await self._client.post(f"https://api.telegram.org/bot{self._token}/sendMessage", json=payload)
        except httpx.HTTPError as e:
            raise TelegramError(f"Telegram'a ulaşılamadı: {type(e).__name__}") from None
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code != 200 or not data.get("ok"):
            raise TelegramError(f"Telegram hatası {r.status_code}: {data.get('description', '')[:200]}")
        return data

    async def close(self) -> None:
        await self._client.aclose()
