"""KEGE TERMINAL — FastAPI uygulaması. Gerçek emir/işlem uç noktası YOKTUR."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api import backtest_jobs
from app.api.routes import router
from app.config import get_settings
from app.db.session import get_engine
from app.logging_setup import setup_logging
from app.services import scanner as scanner_mod

log = logging.getLogger("kege")


async def init_db_if_sqlite() -> None:
    """Yerel SQLite geliştirmede şemayı Alembic ile günceller."""
    from app.db.migrate import upgrade_head
    await upgrade_head()


@asynccontextmanager
async def lifespan(app: FastAPI):
    cfg = get_settings()
    setup_logging(cfg.log_level)
    await init_db_if_sqlite()
    if cfg.scanner_enabled:
        scanner_mod.scanner = scanner_mod.Scanner(cfg)
        await scanner_mod.scanner.start()
    yield
    if scanner_mod.scanner:
        await scanner_mod.scanner.stop()
        scanner_mod.scanner = None
    backtest_jobs.shutdown_pool()
    await get_engine().dispose()


def create_app() -> FastAPI:
    cfg = get_settings()
    app = FastAPI(title="KEGE TERMINAL", lifespan=lifespan, docs_url=None if cfg.app_env == "production" else "/api/docs",
                  redoc_url=None, openapi_url=None if cfg.app_env == "production" else "/api/openapi.json")
    app.add_middleware(CORSMiddleware, allow_origins=cfg.cors_list, allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type", "X-CSRF-Token"])

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self' ws: wss:; font-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        if request.url.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    app.include_router(router)

    @app.get("/healthz")
    async def healthz():
        ok = True
        try:
            async with get_engine().connect() as c:
                await c.execute(text("SELECT 1"))
        except Exception:
            ok = False
        s = scanner_mod.scanner
        body = {"ok": ok, "scanner": s.status if s else "DISABLED"}
        return JSONResponse(body, status_code=200 if ok else 503)

    dist: Path = cfg.frontend_dist
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
        async def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"detail": "Bulunamadı"}, status_code=404)
            f = (dist / path).resolve()
            if path and f.is_file() and dist.resolve() in f.parents:
                headers = {"Cache-Control": "no-cache"} if path in ("sw.js", "manifest.webmanifest") else {}
                return FileResponse(f, headers=headers)
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})
    return app


app = create_app()
