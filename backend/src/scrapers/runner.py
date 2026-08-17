"""
Generic two-stage runner engine (B-6/B-7). Discovery workers only enqueue;
extraction workers only claim/process/complete-or-fail. Both stages are
independently runnable and independently scalable purely via config
(DISCOVERY_WORKERS / EXTRACTION_WORKERS). No blocking calls in the hot path;
stop_event is checked at every await boundary so a run can be killed cleanly.

This module owns none of the source-specific logic -- it is handed async
callables by each vertical's scraper module (src/scrapers/<vertical>.py).
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Awaitable, Callable

from src.observability.logger import get_logger, log_event
from src.queue.client import WorkItem, claim, make_owner, reap
from src.storage.db import get_connection

logger = get_logger("runner")

ExtractResult = str  # "done" | "failed" | "release"


@dataclass
class RunnerStats:
    discovered: int = 0
    extracted: int = 0
    failed: int = 0
    released: int = 0


class Runner:
    """
    Orchestrates N discovery workers + M extraction workers against the
    persisted work queue for one vertical. `db_path` is threaded through so
    each worker opens its OWN sqlite3.Connection (connections are not
    thread/async-task-shareable, schema.md §8 point 6).
    """

    def __init__(
        self,
        *,
        vertical: str,
        db_path: str,
        discovery_workers: int = 1,
        extraction_workers: int = 4,
        lease_seconds: int = 300,
        poll_interval: float = 1.0,
    ) -> None:
        self.vertical = vertical
        self.db_path = db_path
        self.discovery_workers = discovery_workers
        self.extraction_workers = extraction_workers
        self.lease_seconds = lease_seconds
        self.poll_interval = poll_interval
        self.stop_event = asyncio.Event()
        self.stats = RunnerStats()

    async def run_discovery(
        self,
        discover_fn: Callable[[], Awaitable[None]],
    ) -> None:
        """
        Runs exactly one discovery pass via `discover_fn`, which is
        responsible for calling src.queue.client.enqueue/enqueue_many itself
        (it owns pagination/checkpointing via scrape_state). Isolated so a
        raised exception here is logged and does not crash the process
        (NFR-8) -- callers running multiple sources loop over this per source.
        """
        try:
            await discover_fn()
        except Exception as exc:  # noqa: BLE001 -- isolate per-source failures
            log_event(logger, 40, "discovery_failed", vertical=self.vertical, error=str(exc))
            raise

    async def run_extraction(
        self,
        extract_fn: Callable[[WorkItem], Awaitable[ExtractResult]],
        *,
        max_idle_polls: int | None = None,
    ) -> None:
        """
        Runs `extraction_workers` concurrent asyncio tasks, each looping:
        claim -> (reap + claim again if empty) -> extract_fn -> complete/fail.
        `max_idle_polls` bounds the loop for tests / bounded CLI runs; None
        means run until stop_event is set.
        """
        tasks = [
            asyncio.create_task(self._extraction_worker(i, extract_fn, max_idle_polls))
            for i in range(self.extraction_workers)
        ]
        await asyncio.gather(*tasks)

    async def _extraction_worker(
        self, index: int, extract_fn: Callable[[WorkItem], Awaitable[ExtractResult]], max_idle_polls: int | None
    ) -> None:
        owner = make_owner(index)
        idle_polls = 0
        conn = get_connection(self.db_path)
        try:
            while not self.stop_event.is_set():
                item = claim(conn, vertical=self.vertical, owner=owner, lease_seconds=self.lease_seconds)
                if item is None:
                    reap(conn)
                    item = claim(conn, vertical=self.vertical, owner=owner, lease_seconds=self.lease_seconds)
                if item is None:
                    idle_polls += 1
                    if max_idle_polls is not None and idle_polls >= max_idle_polls:
                        return
                    await asyncio.sleep(self.poll_interval)
                    continue
                idle_polls = 0
                await self._process_one(conn, owner, item, extract_fn)
        finally:
            conn.close()

    async def _process_one(
        self, conn, owner: str, item: WorkItem, extract_fn: Callable[[WorkItem], Awaitable[ExtractResult]]
    ) -> None:
        from src.queue.client import complete, fail, release

        try:
            result = await extract_fn(item)
        except Exception as exc:  # noqa: BLE001 -- NFR-8: one item's failure never aborts the run
            log_event(logger, 40, "extraction_item_failed", vertical=self.vertical, url=item.url, error=str(exc))
            fail(conn, item_id=item.id, owner=owner, error=str(exc)[:2000])
            self.stats.failed += 1
            return

        if result == "done":
            complete(conn, item_id=item.id, owner=owner)
            self.stats.extracted += 1
        elif result == "release":
            release(conn, item_id=item.id, owner=owner)
            self.stats.released += 1
        else:
            fail(conn, item_id=item.id, owner=owner, error=f"extract_fn returned {result!r}")
            self.stats.failed += 1
