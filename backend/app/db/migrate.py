"""Alembic geçişlerini programatik çalıştırma."""
from __future__ import annotations

import asyncio
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.config import BASE_DIR, get_settings


def alembic_config() -> Config:
    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url)
    cfg.attributes["skip_logging"] = True
    return cfg


async def upgrade_head() -> None:
    await asyncio.to_thread(command.upgrade, alembic_config(), "head")
