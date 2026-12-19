import io
import os
import zipfile
from pathlib import Path

import pytest

FIX = Path(__file__).parent / "fixtures"


def load_fixture(name: str):
    from app.backtest.data import parse_archive_csv
    with zipfile.ZipFile(FIX / name) as z:
        return parse_archive_csv(z.read(z.namelist()[0]).decode())


@pytest.fixture
def btc_1m():
    return load_fixture("BTCUSDT-1m-2026-11-30.zip") + load_fixture("BTCUSDT-1m-2026-12-01.zip")


@pytest.fixture
async def db(tmp_path, monkeypatch):
    """Her test için ayrı SQLite veritabanı (Alembic geçişleriyle)."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")
    from app.config import get_settings
    get_settings.cache_clear()
    from app.db import session
    await session.reset_engine()
    from app.db.migrate import upgrade_head
    await upgrade_head()
    yield session.sessionmaker()
    await session.reset_engine()
    get_settings.cache_clear()
