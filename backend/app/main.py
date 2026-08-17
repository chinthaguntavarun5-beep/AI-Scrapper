"""
B-40: FastAPI application skeleton. Binds to localhost only (see
`backend/run.py` / `app.config.API_SETTINGS`), no authentication -- run-
control endpoints trigger process execution and must never be exposed
publicly (NFR-22). Killing this process must not affect a running headless
pipeline (FR-85): every pipeline run lives in its own daemon thread with
its own event loop and its own sqlite connections, entirely independent of
uvicorn's loop and process lifecycle.
"""
from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.config.settings import SETTINGS
from src.queue.client import reap
from src.storage.db import get_connection, now_iso

from app.api.routes import (config as config_routes, entities, events, export, health, incidents,
                             llm, queue, quarantine, records, runs, sources)
from app.config import API_SETTINGS
from app.errors import AppError

logging.basicConfig(level=getattr(logging, API_SETTINGS.log_level.upper(), logging.INFO),
                     format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("aig.api")

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_ROOT.parent
MIGRATE_PY = PROJECT_ROOT / "db" / "migrate.py"


def _run_migrations() -> None:
    """Idempotent -- `db/migrate.py` is forward-only and safe to invoke on
    every startup (schema.md). Run as a subprocess (not import-and-call) so
    a migration failure can never partially mutate this process's already-
    imported `src.*` module state."""
    result = subprocess.run(
        [sys.executable, str(MIGRATE_PY), "--db", SETTINGS.db_path, "--seed"],
        cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0:
        log.error("startup migration failed (rc=%s): %s\n%s", result.returncode, result.stdout, result.stderr)
        raise RuntimeError(f"startup migration failed (rc={result.returncode})")
    log.info("startup migration: db up to date (%s)", SETTINGS.db_path)


def _reap_on_startup() -> None:
    """Crash recovery (B-40/B-41): expired work_queue leases -> pending/
    failed via the exact reap() protocol; any `run` row still 'running' is
    necessarily orphaned (this process, and therefore every in-memory
    run_manager handle, has just started fresh) -> failed, honestly."""
    conn = get_connection()
    try:
        n_leases = reap(conn)
        cur = conn.execute(
            "UPDATE run SET state='failed', ended_at=?, "
            "error='orphaned: server restarted while this run was in flight' "
            "WHERE state='running'",
            (now_iso(),),
        )
        n_runs = cur.rowcount
        log.info("startup reaper: %d expired lease(s) reclaimed, %d orphaned run(s) marked failed",
                  n_leases, n_runs)
    finally:
        conn.close()


def create_app() -> FastAPI:
    app = FastAPI(title="AI-Scrapper API", version="1.0.0")

    app.add_middleware(
        CORSMiddleware, allow_origins=API_SETTINGS.cors_origins, allow_methods=["*"], allow_headers=["*"],
    )

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content=exc.to_body())

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={
            "error": {"code": "validation_error", "message": "request validation failed",
                      "details": {"errors": exc.errors()}},
        })

    @app.on_event("startup")
    def on_startup():
        _run_migrations()
        _reap_on_startup()
        log.info("AI-Scrapper API starting; db=%s log=%s host=%s port=%s",
                  SETTINGS.db_path, SETTINGS.log_path, API_SETTINGS.host, API_SETTINGS.port)

    app.include_router(health.router)
    app.include_router(config_routes.router)
    app.include_router(sources.router)
    app.include_router(runs.router)
    app.include_router(events.router)
    app.include_router(queue.router)
    app.include_router(llm.router)
    app.include_router(records.router)
    app.include_router(entities.router)
    app.include_router(incidents.router)
    app.include_router(quarantine.router)
    app.include_router(export.router)

    return app


app = create_app()
