"""
B-41: run manager -- start/stop each phase/vertical independently, with
run state visible at all times, WITHOUT ever blocking the uvicorn event
loop and WITHOUT touching `src/` (B-api is a consumer of `src.*`, never an
editor of it).

Architecture (frozen, per the orchestrator's brief):

  * Each triggered run gets its own daemon `threading.Thread`. That thread
    creates and owns a *brand new* asyncio event loop (`asyncio.run(...)`)
    -- uvicorn's own loop is never touched, so a slow/blocked pipeline run
    can never starve the HTTP server, and vice versa.
  * A `dict[run_id, threading.Event]` (`RunHandle.stop_event`) is the
    cross-thread stop signal. `POST /api/runs/{id}/stop` sets it from the
    uvicorn event loop's thread; a small watcher coroutine running *inside*
    the run's own loop polls it every 0.25s and, if set, cancels the
    in-flight `module.run(...)` task cooperatively.
  * Cancellation is safe here because every `work_queue` write in
    `src.queue.client` is a single synchronous `sqlite3.execute()` call --
    never itself an `await` point -- so `task.cancel()` can only take effect
    while the task is suspended at a genuine await (an HTTP call, a
    `asyncio.sleep`, a Playwright action), never mid-write. This is exactly
    the "don't cancel mid-write" requirement.
  * After cancellation (or a clean finish, or a crash), any `work_queue`
    rows this run's `run_id` still holds `in_progress` are released
    immediately -- mirroring `src.queue.client.reap()`'s own transition
    logic -- rather than waiting out the lease timeout. Only the `startups`
    vertical actually uses the persisted queue; the other four verticals
    fetch and write directly with no queue involvement.

Identifier note: each vertical's own `run()` coroutine generates its OWN
`run_id` internally (`src.storage.raw_documents.new_run_id()`) and never
accepts one as a parameter or returns it -- B-core was built and frozen
before this layer existed, and the invariant "app -> src, never src -> app"
means that boundary cannot be widened from here. This module therefore
briefly polls the `run` table right after starting the thread to discover
the `run_id` B-core actually used, and that -- not any API-invented id --
becomes the run's public identifier everywhere in this API. See
`_resolve_src_run_id`. If the row cannot be found within the timeout (very
unlikely -- the insert happens before the first `await`), the handle is
still queryable by its provisional id and the response says so honestly.
"""
from __future__ import annotations

import asyncio
import inspect
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from src.config.settings import SETTINGS
from src.observability.logger import get_logger, log_event
from src.storage.db import get_connection, now_iso
from src.storage.run_status import end_run

from app.errors import ConflictError, NotFoundError

logger = get_logger("api.run_manager")

VERTICAL_PHASE = {
    "papers": "phase1",
    "startups": "phase1",
    "products": "phase1",
    "news": "phase2",
    "jobs": "phase2",
}

# Whitelisted, per-vertical overridable kwargs -- never `db_path` (arbitrary
# file write) and never anything not already an accepted parameter of the
# vertical's own `run()` signature.
ALLOWED_OVERRIDES = {
    "papers": {"limit", "categories", "fetch_github_stars"},
    "startups": {"headless", "max_scroll_rounds", "target_count", "extraction_workers"},
    "products": {"futuretools_limit", "hf_spaces_limit"},
    "news": set(),
    "jobs": set(),
}

TERMINAL = {"completed", "failed", "stopped"}


def _load_modules():
    import src.scrapers.jobs as jobs_mod
    import src.scrapers.news as news_mod
    import src.scrapers.papers as papers_mod
    import src.scrapers.products as products_mod
    import src.scrapers.startups as startups_mod

    return {
        "papers": papers_mod,
        "startups": startups_mod,
        "products": products_mod,
        "news": news_mod,
        "jobs": jobs_mod,
    }


@dataclass
class RunHandle:
    api_run_id: str
    phase: str
    vertical: str
    trigger_source: str = "api"
    src_run_id: str | None = None
    status: str = "starting"  # starting|running|stopping|completed|failed|stopped
    error: str | None = None
    result: dict | None = None
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None
    stop_event: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.src_run_id or self.api_run_id,
            "api_run_id": self.api_run_id,
            "linked": self.src_run_id is not None,
            "phase": self.phase,
            "vertical": self.vertical,
            "status": self.status,
            "error": self.error,
            "result": self.result,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
        }


class RunManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_id: dict[str, RunHandle] = {}  # api_run_id and src_run_id both point here
        self._modules: dict | None = None

    def _modules_(self) -> dict:
        if self._modules is None:
            self._modules = _load_modules()
        return self._modules

    # ---- public API -------------------------------------------------

    def start(self, *, phase: str, vertical: str, config_overrides: dict | None = None) -> RunHandle:
        modules = self._modules_()
        if vertical not in modules:
            raise ConflictError(
                f"unknown vertical {vertical!r}; must be one of {sorted(modules)}",
                code="unknown_vertical", status_code=422,
            )
        expected_phase = VERTICAL_PHASE[vertical]
        if phase != expected_phase:
            raise ConflictError(
                f"vertical {vertical!r} belongs to phase {expected_phase!r}, not {phase!r}",
                code="phase_vertical_mismatch", status_code=422,
            )

        overrides = config_overrides or {}
        allowed = ALLOWED_OVERRIDES[vertical]
        unknown = set(overrides) - allowed
        if unknown:
            raise ConflictError(
                f"unsupported config_overrides for {vertical!r}: {sorted(unknown)}; "
                f"allowed: {sorted(allowed)}",
                code="unsupported_override", status_code=422,
            )

        module = modules[vertical]
        sig = inspect.signature(module.run)
        kwargs: dict[str, Any] = {}
        for k, v in overrides.items():
            if k == "categories" and isinstance(v, list):
                v = tuple(v)
            kwargs[k] = v
        # sanity-check against the real signature so a bad override fails
        # fast with a clear 422 instead of surfacing inside the run thread
        try:
            sig.bind_partial(**kwargs)
        except TypeError as exc:
            raise ConflictError(f"invalid config_overrides: {exc}", code="invalid_override", status_code=422)

        with self._lock:
            in_flight = [
                h for h in {id(h): h for h in self._by_id.values()}.values()
                if h.vertical == vertical and h.status not in TERMINAL
            ]
            if in_flight:
                raise ConflictError(
                    f"a run for vertical {vertical!r} is already in flight "
                    f"(status={in_flight[0].status})", code="run_in_flight",
                )
            handle = RunHandle(api_run_id=str(uuid.uuid4()), phase=phase, vertical=vertical)
            self._by_id[handle.api_run_id] = handle

        handle.thread = threading.Thread(
            target=self._thread_main, args=(handle, module, kwargs), daemon=True,
            name=f"run-{vertical}-{handle.api_run_id[:8]}",
        )
        handle.thread.start()

        self._resolve_src_run_id(handle, timeout_s=3.0)
        return handle

    def get(self, run_id: str) -> RunHandle:
        with self._lock:
            handle = self._by_id.get(run_id)
        if handle is not None:
            return handle
        # Not (or no longer) in memory -- fall back to the persisted `run`
        # row so history survives a server restart (NFR-22 / FR-85: the API
        # process is not the source of truth, the database is).
        row = self._db_row(run_id)
        if row is None:
            raise NotFoundError(f"no run {run_id!r}", code="run_not_found")
        return _handle_from_row(row)

    def list(self, *, phase: str | None = None, vertical: str | None = None,
              limit: int = 50) -> list[dict]:
        conn = get_connection()
        try:
            q = "SELECT * FROM run WHERE 1=1"
            params: list = []
            if phase:
                q += " AND phase = ?"
                params.append(phase)
            if vertical:
                q += " AND vertical = ?"
                params.append(vertical)
            q += " ORDER BY started_at DESC LIMIT ?"
            params.append(limit)
            rows = conn.execute(q, params).fetchall()
        finally:
            conn.close()
        out = []
        for row in rows:
            with self._lock:
                mem = self._by_id.get(row["run_id"])
            out.append(mem.to_dict() if mem is not None else _handle_from_row(row).to_dict())
        return out

    def stop(self, run_id: str) -> RunHandle:
        handle = self.get(run_id)
        if handle.status in TERMINAL:
            raise ConflictError(f"run {run_id!r} is already {handle.status}", code="run_not_running")
        handle.status = "stopping"
        handle.stop_event.set()
        log_event(logger, 20, "run_stop_requested", run_id=handle.src_run_id or handle.api_run_id,
                  vertical=handle.vertical)
        return handle

    # ---- internals ----------------------------------------------------

    def _db_row(self, run_id: str):
        conn = get_connection()
        try:
            return conn.execute("SELECT * FROM run WHERE run_id = ?", (run_id,)).fetchone()
        finally:
            conn.close()

    def _resolve_src_run_id(self, handle: RunHandle, *, timeout_s: float) -> None:
        """B-core generates its own run_id inside module.run(); the insert
        happens before the coroutine's first await, so this is normally near
        -instant. Polling (not blocking on the run itself) keeps the HTTP
        response fast."""
        deadline = time.time() + timeout_s
        conn = get_connection()
        try:
            while time.time() < deadline:
                row = conn.execute(
                    "SELECT run_id FROM run WHERE vertical = ? AND started_at >= ? "
                    "ORDER BY started_at DESC LIMIT 1",
                    (handle.vertical, _iso_minus(handle.started_at)),
                ).fetchone()
                if row is not None:
                    with self._lock:
                        handle.src_run_id = row["run_id"]
                        self._by_id[row["run_id"]] = handle
                    return
                time.sleep(0.02)
        finally:
            conn.close()
        log_event(logger, 30, "run_id_resolution_timeout", api_run_id=handle.api_run_id, vertical=handle.vertical)

    def _thread_main(self, handle: RunHandle, module, kwargs: dict) -> None:
        # NOTE: `handle.status` is deliberately NOT set to a terminal value
        # until AFTER `_finalize_db_row`/`_release_stranded_leases` below have
        # run. `GET /api/runs/{id}` returning a terminal status is the
        # contract's signal that queue cleanup is done (this is exactly what
        # `POST /api/runs/{id}/stop`'s "no stranded in_progress rows"
        # guarantee depends on) -- flipping status first would let a polling
        # client observe "stopped" a moment before the lease release actually
        # executes.
        handle.status = "running"
        final_status = "failed"
        result = None
        error = None
        try:
            outcome = asyncio.run(_supervise(handle, module, kwargs))
        except asyncio.CancelledError:
            outcome = {"stopped": True}
        except Exception as exc:  # noqa: BLE001 -- last-resort boundary, this thread must not crash silently
            error = str(exc)
            outcome = None
            log_event(logger, 40, "run_thread_failed", vertical=handle.vertical,
                      run_id=handle.src_run_id or handle.api_run_id, error=error)
        else:
            if outcome.get("stopped"):
                final_status = "stopped"
            else:
                final_status = "completed"
                result = outcome

        handle.ended_at = time.time()
        handle.error = error
        handle.result = result
        self._finalize_db_row(handle, final_status=final_status, error=error)
        self._release_stranded_leases(handle)
        # Cleanup is complete -- only now is the run observably terminal.
        handle.status = final_status

    def _finalize_db_row(self, handle: RunHandle, *, final_status: str, error: str | None) -> None:
        if not handle.src_run_id:
            return
        conn = get_connection()
        try:
            row = conn.execute("SELECT state FROM run WHERE run_id = ?", (handle.src_run_id,)).fetchone()
            if row is None or row["state"] != "running":
                return  # the scraper's own except-clause already finalized it (state='failed')
            end_run(conn, run_id=handle.src_run_id, state=final_status,
                    error=error if final_status == "failed" else ("stopped by operator" if final_status == "stopped" else None))
        finally:
            conn.close()

    def _release_stranded_leases(self, handle: RunHandle) -> None:
        """Only the `startups` vertical ever leases `work_queue` rows. Mirror
        `src.queue.client.reap()`'s own transition logic exactly, but scoped
        to this run_id and applied immediately rather than waiting for the
        lease to expire -- this is what makes `POST /api/runs/{id}/stop`
        verifiable without a multi-minute wait."""
        if not handle.src_run_id:
            return
        conn = get_connection()
        try:
            cur = conn.execute(
                """
                UPDATE work_queue
                   SET state = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'pending' END,
                       lease_owner = NULL,
                       leased_until = NULL,
                       completed_at = CASE WHEN attempts >= max_attempts
                                          THEN strftime('%Y-%m-%dT%H:%M:%fZ','now') ELSE completed_at END,
                       last_error = COALESCE(last_error, 'run stopped/ended by operator; lease released immediately'),
                       updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
                 WHERE run_id = ? AND state = 'in_progress'
                """,
                (handle.src_run_id,),
            )
            if cur.rowcount:
                log_event(logger, 20, "stranded_leases_released", run_id=handle.src_run_id, count=cur.rowcount)
        finally:
            conn.close()


async def _supervise(handle: RunHandle, module, kwargs: dict) -> dict:
    main_task = asyncio.ensure_future(module.run(**kwargs))
    while not main_task.done():
        if handle.stop_event.is_set():
            main_task.cancel()
            try:
                await main_task
            except asyncio.CancelledError:
                pass
            except Exception as exc:  # noqa: BLE001 -- the task may raise while unwinding; that's fine, we're stopping
                log_event(logger, 30, "run_cancel_unwind_error", vertical=handle.vertical, error=str(exc))
            return {"stopped": True}
        await asyncio.sleep(0.25)
    result = main_task.result()
    return result if isinstance(result, dict) else {"result": result}


def _iso_minus(epoch_seconds: float, slack_s: float = 2.0) -> str:
    from datetime import datetime, timezone

    dt = datetime.fromtimestamp(epoch_seconds - slack_s, tz=timezone.utc)
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _handle_from_row(row) -> RunHandle:
    from datetime import datetime

    def _epoch(iso: str | None) -> float | None:
        if not iso:
            return None
        try:
            return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None

    status_map = {"running": "running", "completed": "completed", "failed": "failed", "stopped": "stopped"}
    h = RunHandle(
        api_run_id=row["run_id"],
        phase=row["phase"],
        vertical=row["vertical"] or "",
        src_run_id=row["run_id"],
        status=status_map.get(row["state"], row["state"]),
        error=row["error"],
        started_at=_epoch(row["started_at"]) or time.time(),
        ended_at=_epoch(row["ended_at"]),
    )
    return h


RUN_MANAGER = RunManager()
