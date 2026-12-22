"""Kalıcı kullanıcı ayarları (veritabanında JSON)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Setting

from app.defaults import DEFAULT_SETTINGS, _merge  # noqa: F401  (geriye dönük uyumluluk)


async def load_settings(db: AsyncSession) -> dict[str, Any]:
    row = await db.get(Setting, "user")
    return _merge(DEFAULT_SETTINGS, row.value if row else {})


async def save_settings(db: AsyncSession, patch: dict[str, Any]) -> dict[str, Any]:
    row = await db.get(Setting, "user")
    current = row.value if row else {}
    merged = _merge(current, patch)
    if row:
        row.value = merged
    else:
        db.add(Setting(key="user", value=merged))
    await db.commit()
    return _merge(DEFAULT_SETTINGS, merged)
