"""B-8: queue lease semantics under concurrency, expiry/reclamation, attempt caps, idempotent enqueue."""
from __future__ import annotations

import sqlite3
import threading

import pytest

from src.queue.client import claim, complete, enqueue, fail, reap
from src.storage.db import get_connection


def test_idempotent_enqueue(test_db):
    c = get_connection(test_db)
    for _ in range(5):
        enqueue(c, vertical="papers", source_name="arxiv", url="https://arxiv.org/abs/1234.5678")
    n = c.execute("SELECT COUNT(*) FROM work_queue WHERE vertical='papers'").fetchone()[0]
    assert n == 1
    c.close()


def test_claim_then_complete(test_db):
    c = get_connection(test_db)
    enqueue(c, vertical="papers", source_name="arxiv", url="https://arxiv.org/abs/1")
    item = claim(c, vertical="papers", owner="host:1:0", lease_seconds=60)
    assert item is not None
    assert item.url == "https://arxiv.org/abs/1"
    row = c.execute("SELECT state, attempts FROM work_queue WHERE id=?", (item.id,)).fetchone()
    assert row["state"] == "in_progress" and row["attempts"] == 1

    ok = complete(c, item_id=item.id, owner="host:1:0")
    assert ok
    row = c.execute("SELECT state FROM work_queue WHERE id=?", (item.id,)).fetchone()
    assert row["state"] == "done"

    # a done row is never re-leased
    again = claim(c, vertical="papers", owner="host:1:1")
    assert again is None
    c.close()


def test_two_workers_never_get_same_url(test_db):
    """8 threads x 25 urls: each row claimed exactly once, zero double-takes."""
    c = get_connection(test_db)
    for i in range(25):
        enqueue(c, vertical="papers", source_name="arxiv", url=f"https://arxiv.org/abs/{i}")
    c.close()

    claimed_ids: list[int] = []
    lock = threading.Lock()

    def worker(idx: int):
        conn = get_connection(test_db)
        owner = f"host:{idx}:0"
        while True:
            item = claim(conn, vertical="papers", owner=owner, lease_seconds=60)
            if item is None:
                break
            with lock:
                claimed_ids.append(item.id)
            complete(conn, item_id=item.id, owner=owner)
        conn.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(claimed_ids) == 25
    assert len(set(claimed_ids)) == 25  # zero double-takes


def test_expired_lease_is_reclaimed_and_increments_attempts(test_db):
    c = get_connection(test_db)
    enqueue(c, vertical="papers", source_name="arxiv", url="https://arxiv.org/abs/expiring")
    item = claim(c, vertical="papers", owner="dead-worker", lease_seconds=-1)  # already expired
    assert item.attempts == 1

    n_reaped = reap(c)
    assert n_reaped == 1
    row = c.execute("SELECT state, attempts, lease_owner FROM work_queue WHERE id=?", (item.id,)).fetchone()
    assert row["state"] == "pending" and row["lease_owner"] is None

    item2 = claim(c, vertical="papers", owner="new-worker", lease_seconds=60)
    assert item2.id == item.id
    assert item2.attempts == 2  # reclaim increments attempts
    c.close()


def test_attempt_cap_retires_to_failed(test_db):
    c = get_connection(test_db)
    c.execute(
        "INSERT INTO work_queue (vertical, source_name, url, normalized_url, max_attempts) VALUES (?,?,?,?,?)",
        ("papers", "arxiv", "https://arxiv.org/abs/capped", "https://arxiv.org/abs/capped", 2),
    )
    owner = "worker-x"
    for _ in range(2):
        item = claim(c, vertical="papers", owner=owner, lease_seconds=60)
        fail(c, item_id=item.id, owner=owner, error="boom")
    row = c.execute("SELECT state, attempts FROM work_queue WHERE url=?", ("https://arxiv.org/abs/capped",)).fetchone()
    assert row["state"] == "failed"
    assert row["attempts"] == 2

    # a failed, exhausted row is never handed out again
    again = claim(c, vertical="papers", owner="another-worker", lease_seconds=60)
    assert again is None
    c.close()


def test_illegal_transitions_rejected(test_db):
    c = get_connection(test_db)
    enqueue(c, vertical="papers", source_name="arxiv", url="https://arxiv.org/abs/illegal")
    row = c.execute("SELECT id FROM work_queue WHERE url=?", ("https://arxiv.org/abs/illegal",)).fetchone()

    with pytest.raises(sqlite3.IntegrityError):
        c.execute("UPDATE work_queue SET state='done' WHERE id=?", (row["id"],))  # pending -> done illegal
    c.close()
