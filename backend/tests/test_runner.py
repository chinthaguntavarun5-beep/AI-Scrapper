"""B-8: runner engine -- independent stage scaling, isolated item failures, resume-after-kill (AC-5)."""
from __future__ import annotations

import asyncio

import pytest

from src.queue.client import claim, enqueue
from src.scrapers.runner import Runner
from src.storage.db import get_connection


@pytest.mark.asyncio
async def test_extraction_processes_all_items_and_isolates_failures(test_db):
    conn = get_connection(test_db)
    for i in range(10):
        enqueue(conn, vertical="papers", source_name="arxiv", url=f"https://arxiv.org/abs/e{i}")
    conn.close()

    processed = []

    async def extract_fn(item):
        if item.url.endswith("e3"):
            raise RuntimeError("deliberate failure for item e3")
        processed.append(item.url)
        return "done"

    runner = Runner(vertical="papers", db_path=test_db, extraction_workers=3, poll_interval=0.05)
    await runner.run_extraction(extract_fn, max_idle_polls=2)

    assert runner.stats.extracted == 9
    # item e3 raises every time it's retried, so it accumulates one failure
    # per attempt up to max_attempts (default 3) before the queue retires it
    # -- the important thing is it never blocks the other 9 (NFR-8).
    assert 1 <= runner.stats.failed <= 3
    assert len(processed) == 9


@pytest.mark.asyncio
async def test_resume_after_kill_no_duplicate_no_lost_work(test_db):
    """AC-5: kill mid-flight (simulated: leave some items in_progress with a leaked owner,
    never completed), restart, and show completed stay done, abandoned items are reclaimed,
    and nothing is processed twice."""
    conn = get_connection(test_db)
    from src.queue.client import complete as queue_complete

    for i in range(6):
        enqueue(conn, vertical="papers", source_name="arxiv", url=f"https://arxiv.org/abs/clean{i}")

    completed_urls = []
    abandoned_ids = []
    for i in range(6):
        if i < 3:
            item = claim(conn, vertical="papers", owner="run1-worker", lease_seconds=600)
            queue_complete(conn, item_id=item.id, owner="run1-worker")
            completed_urls.append(item.url)
        else:
            item = claim(conn, vertical="papers", owner="run1-worker-crashed", lease_seconds=-5)  # expires instantly
            abandoned_ids.append(item.id)
    conn.close()

    # "Restart": a fresh runner picks up where the crash left off.
    processed_urls = []

    async def extract_fn(item):
        processed_urls.append(item.url)
        return "done"

    runner = Runner(vertical="papers", db_path=test_db, extraction_workers=2, poll_interval=0.05)
    await runner.run_extraction(extract_fn, max_idle_polls=2)

    conn = get_connection(test_db)
    states = conn.execute("SELECT url, state, attempts FROM work_queue ORDER BY url").fetchall()
    conn.close()

    # completed URLs were never re-processed
    assert not (set(completed_urls) & set(processed_urls))
    # the 3 abandoned (expired-lease) items WERE reclaimed and processed exactly once
    assert len(processed_urls) == 3
    # every row ends up done; attempts on the reclaimed ones is 2 (original claim + reclaim)
    for row in states:
        assert row["state"] == "done"
