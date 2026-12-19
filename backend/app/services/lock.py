"""Tek yetkili tarayıcı için lider kilidi.

PostgreSQL: oturum düzeyinde pg_try_advisory_lock (bağlantı açık kaldıkça tutulur, süreç ölürse otomatik bırakılır).
SQLite / yerel: işletim sistemi dosya kilidi (fcntl/msvcrt) — süreç ölünce otomatik bırakılır.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

LOCK_ID = 0x4B454745  # "KEGE"


class FileLeaderLock:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._fh = None

    async def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.path, "a+")
        try:
            if sys.platform == "win32":  # pragma: no cover
                import msvcrt
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        fh.seek(0)
        fh.truncate()
        fh.write(str(os.getpid()))
        fh.flush()
        self._fh = fh
        return True

    async def release(self) -> None:
        if self._fh:
            try:
                if sys.platform != "win32":
                    import fcntl
                    fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
            finally:
                self._fh.close()
                self._fh = None


class PgAdvisoryLock:
    def __init__(self, engine) -> None:
        self.engine = engine
        self._conn = None

    async def acquire(self) -> bool:
        from sqlalchemy import text
        conn = await self.engine.connect()
        ok = (await conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_ID})).scalar()
        if not ok:
            await conn.close()
            return False
        self._conn = conn
        return True

    async def release(self) -> None:
        if self._conn is not None:
            from sqlalchemy import text
            try:
                await self._conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_ID})
            finally:
                await self._conn.close()
                self._conn = None


def make_lock(settings, engine):
    if settings.is_sqlite:
        return FileLeaderLock(settings.data_dir / "scanner.lock")
    return PgAdvisoryLock(engine)
