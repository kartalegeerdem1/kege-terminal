"""Geriye dönük test işleri: veri indirme async, hesaplama ayrı süreçte (canlı veri alımını engellemez)."""
from __future__ import annotations

import asyncio
import logging
import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timezone

from app.backtest.data import HistoricalData
from app.backtest.engine import run_backtest
from app.config import get_settings
from app.db.models import BacktestRun
from app.db.session import sessionmaker

log = logging.getLogger(__name__)
_pool: ProcessPoolExecutor | None = None
_running: set[int] = set()


def pool() -> ProcessPoolExecutor:
    global _pool
    if _pool is None:
        _pool = ProcessPoolExecutor(max_workers=1, mp_context=mp.get_context("spawn"))
    return _pool


def shutdown_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.shutdown(wait=False, cancel_futures=True)
        _pool = None


async def _update(rid: int, **kw) -> None:
    async with sessionmaker()() as db:
        r = await db.get(BacktestRun, rid)
        if r:
            for k, v in kw.items():
                setattr(r, k, v)
            await db.commit()


async def run_job(rid: int, params: dict, rest) -> None:
    if rid in _running:
        return
    _running.add(rid)
    cfg = get_settings()
    hd = HistoricalData(cfg.data_dir / "cache", rest, cfg.binance_archive_url)
    try:
        await _update(rid, status="RUNNING", progress=0.01, message="Geçmiş veri indiriliyor")
        start, end = date.fromisoformat(params["start"]), date.fromisoformat(params["end"])
        data = {}
        syms = params["symbols"]
        for k, s in enumerate(syms):
            def prog(x, k=k):
                asyncio.get_running_loop().create_task(_update(rid, progress=round(0.5 * (k + x) / len(syms), 3)))
            data[s] = await hd.range(s, start, end, prog)
        missing = [s for s, v in data.items() if len(v) < 400]
        if len(missing) == len(syms):
            await _update(rid, status="FAILED", message="Geçmiş veri alınamadı: " + "; ".join(hd.source_log[-5:]),
                          finished_at=datetime.now(timezone.utc))
            return
        await _update(rid, progress=0.5, message="Hesaplanıyor")
        loop = asyncio.get_running_loop()
        res = await loop.run_in_executor(pool(), run_backtest, data, params)
        res["data_sources"] = hd.source_log[-50:]
        res["candles"] = {s: len(v) for s, v in data.items()}
        await _update(rid, status="DONE", progress=1.0, message="Tamamlandı", results=res, finished_at=datetime.now(timezone.utc))
    except Exception as e:  # pragma: no cover
        log.exception("Backtest hatası")
        await _update(rid, status="FAILED", message=f"Hata: {type(e).__name__}: {e}", finished_at=datetime.now(timezone.utc))
    finally:
        _running.discard(rid)
        await hd.close()
