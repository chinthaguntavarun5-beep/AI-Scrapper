"""
Work-queue client (B-5). Wraps the exact CLAIM/REAP protocol from
schema.md §4 -- two SEPARATE atomic statements, never fused (the database
agent measured the fused version losing its partial index). Every write is
autocommit (isolation_level=None, set in src/storage/db.py) so each
statement is its own short write transaction (schema.md §8).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from src.storage.db import now_iso
from src.storage.seen_urls import normalize_url


@dataclass
class WorkItem:
    id: int
    url: str
    normalized_url: str
    source_name: str
    payload: str | None
    attempts: int


def enqueue(
    conn: sqlite3.Connection,
    *,
    vertical: str,
    source_name: str,
    url: str,
    priority: int = 0,
    payload: str | None = None,
    run_id: str | None = None,
) -> None:
    """Idempotent enqueue -- schema.md §4.3, verbatim."""
    conn.execute(
        """
        INSERT INTO work_queue (vertical, source_name, url, normalized_url, priority, payload, run_id)
        VALUES (?,?,?,?,?,?,?)
        ON CONFLICT (vertical, normalized_url) DO NOTHING
        """,
        (vertical, source_name, url, normalize_url(url), priority, payload, run_id),
    )


def enqueue_many(conn: sqlite3.Connection, items: list[dict]) -> int:
    """Batch enqueue in one explicit transaction (schema.md §8 guidance), bounded to ~1000 rows/call."""
    n = 0
    conn.execute("BEGIN")
    try:
        for it in items:
            conn.execute(
                """
                INSERT INTO work_queue (vertical, source_name, url, normalized_url, priority, payload, run_id)
                VALUES (?,?,?,?,?,?,?)
                ON CONFLICT (vertical, normalized_url) DO NOTHING
                """,
                (
                    it["vertical"], it["source_name"], it["url"], normalize_url(it["url"]),
                    it.get("priority", 0), it.get("payload"), it.get("run_id"),
                ),
            )
            n += 1
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return n


def claim(conn: sqlite3.Connection, *, vertical: str, owner: str, lease_seconds: int = 300) -> WorkItem | None:
    """schema.md §4.4 CLAIM -- one atomic statement. Never split into SELECT then UPDATE."""
    cur = conn.execute(
        """
        UPDATE work_queue
           SET state        = 'in_progress',
               lease_owner  = ?,
               last_lease_owner = ?,
               leased_until = strftime('%Y-%m-%dT%H:%M:%fZ','now', ?),
               attempts     = attempts + 1,
               updated_at   = strftime('%Y-%m-%dT%H:%M:%fZ','now')
         WHERE id = (
             SELECT id FROM work_queue
              WHERE state = 'pending'
                AND vertical = ?
                AND attempts < max_attempts
              ORDER BY priority DESC, enqueued_at
              LIMIT 1)
        RETURNING id, url, normalized_url, source_name, payload, attempts
        """,
        (owner, owner, f"{lease_seconds:+d} seconds", vertical),
    )
    row = cur.fetchone()
    if row is None:
        return None
    return WorkItem(id=row[0], url=row[1], normalized_url=row[2], source_name=row[3], payload=row[4], attempts=row[5])


def reap(conn: sqlite3.Connection) -> int:
    """schema.md §4.5 REAP -- one atomic statement. Returns rows affected."""
    cur = conn.execute(
        """
        UPDATE work_queue
           SET state = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'pending' END,
               lease_owner = NULL,
               leased_until = NULL,
               completed_at = CASE WHEN attempts >= max_attempts
                                  THEN strftime('%Y-%m-%dT%H:%M:%fZ','now') ELSE completed_at END,
               last_error = COALESCE(last_error, 'lease expired; worker presumed dead'),
               updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
         WHERE state = 'in_progress'
           AND leased_until < strftime('%Y-%m-%dT%H:%M:%fZ','now')
        """
    )
    return cur.rowcount


def complete(conn: sqlite3.Connection, *, item_id: int, owner: str) -> bool:
    cur = conn.execute(
        """
        UPDATE work_queue
           SET state='done', lease_owner=NULL, leased_until=NULL,
               completed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),
               updated_at  =strftime('%Y-%m-%dT%H:%M:%fZ','now')
         WHERE id = ? AND lease_owner = ?
        """,
        (item_id, owner),
    )
    return cur.rowcount == 1


def fail(conn: sqlite3.Connection, *, item_id: int, owner: str, error: str) -> bool:
    cur = conn.execute(
        """
        UPDATE work_queue
           SET state = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'pending' END,
               lease_owner=NULL, leased_until=NULL, last_error=?,
               completed_at = CASE WHEN attempts >= max_attempts
                                  THEN strftime('%Y-%m-%dT%H:%M:%fZ','now') ELSE completed_at END,
               updated_at   = strftime('%Y-%m-%dT%H:%M:%fZ','now')
         WHERE id = ? AND lease_owner = ?
        """,
        (error, item_id, owner),
    )
    return cur.rowcount == 1


def release(conn: sqlite3.Connection, *, item_id: int, owner: str) -> bool:
    """Voluntary release back to pending (schema.md §4.2 in_progress -> pending, worker-initiated)."""
    cur = conn.execute(
        """
        UPDATE work_queue
           SET state='pending', lease_owner=NULL, leased_until=NULL,
               updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
         WHERE id = ? AND lease_owner = ?
        """,
        (item_id, owner),
    )
    return cur.rowcount == 1


def queue_depth(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT vertical, state, n, n_lease_expired FROM work_queue_depth").fetchall()


def requeue_failed(conn: sqlite3.Connection, *, vertical: str | None = None, source_name: str | None = None) -> int:
    """Operator requeue: failed -> pending (the one legal operator transition, schema.md §4.2)."""
    q = "UPDATE work_queue SET state='pending', attempts=0, last_error=NULL, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE state='failed'"
    params: list = []
    if vertical:
        q += " AND vertical = ?"
        params.append(vertical)
    if source_name:
        q += " AND source_name = ?"
        params.append(source_name)
    cur = conn.execute(q, params)
    return cur.rowcount


def make_owner(worker_index: int) -> str:
    import os
    import socket

    return f"{socket.gethostname()}:{os.getpid()}:{worker_index}"
