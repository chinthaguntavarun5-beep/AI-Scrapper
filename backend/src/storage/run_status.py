"""run / source_status / run_source_stat / scrape_state repositories (B-3, D-4, D-12)."""
from __future__ import annotations

import json
import sqlite3

from src.storage.db import now_iso


def start_run(
    conn: sqlite3.Connection, *, run_id: str, phase: str, vertical: str | None, stage: str | None,
    trigger_source: str, config_snapshot: dict | None = None, host: str | None = None, pid: int | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO run (run_id, phase, vertical, stage, state, trigger_source, started_at, config_snapshot, host, pid)
        VALUES (?,?,?,?, 'running', ?, ?, ?, ?, ?)
        """,
        (run_id, phase, vertical, stage, trigger_source, now_iso(), json.dumps(config_snapshot or {}, default=str), host, pid),
    )


def end_run(conn: sqlite3.Connection, *, run_id: str, state: str, error: str | None = None) -> None:
    conn.execute(
        "UPDATE run SET state = ?, ended_at = ?, error = ? WHERE run_id = ?",
        (state, now_iso(), error, run_id),
    )


def ensure_source_status(conn: sqlite3.Connection, *, source_name: str, vertical: str) -> None:
    conn.execute(
        """
        INSERT INTO source_status (source_name, vertical, state, enabled, updated_at)
        VALUES (?, ?, 'idle', 1, ?)
        ON CONFLICT (source_name, vertical) DO NOTHING
        """,
        (source_name, vertical, now_iso()),
    )


def set_source_state(
    conn: sqlite3.Connection, *, source_name: str, vertical: str, state: str,
    last_run_id: str | None = None, last_error: str | None = None,
) -> None:
    now = now_iso()
    if state == "running":
        conn.execute(
            """
            UPDATE source_status SET state='running', last_run_id=?, last_run_at=?, updated_at=?
            WHERE source_name=? AND vertical=?
            """,
            (last_run_id, now, now, source_name, vertical),
        )
    elif state == "done":
        conn.execute(
            """
            UPDATE source_status SET state='done', last_run_id=?, last_run_at=?, last_success_at=?, updated_at=?
            WHERE source_name=? AND vertical=?
            """,
            (last_run_id, now, now, now, source_name, vertical),
        )
    elif state == "failed":
        conn.execute(
            """
            UPDATE source_status SET state='failed', last_run_id=?, last_run_at=?, last_error=?, last_error_at=?, updated_at=?
            WHERE source_name=? AND vertical=?
            """,
            (last_run_id, now, last_error or "unknown error", now, now, source_name, vertical),
        )
    elif state == "blocked":
        conn.execute(
            """
            UPDATE source_status SET state='blocked', last_run_id=?, last_run_at=?, last_error=?, last_error_at=?, updated_at=?
            WHERE source_name=? AND vertical=?
            """,
            (last_run_id, now, last_error or "blocked", now, now, source_name, vertical),
        )


def record_run_counters(
    conn: sqlite3.Connection, *, source_name: str, vertical: str,
    discovered: int = 0, extracted: int = 0, dropped_stale: int = 0, deduped: int = 0, quarantined: int = 0,
) -> None:
    conn.execute(
        """
        UPDATE source_status SET
            items_discovered = items_discovered + ?,
            items_extracted = items_extracted + ?,
            items_dropped_stale = items_dropped_stale + ?,
            items_deduped = items_deduped + ?,
            items_quarantined = items_quarantined + ?,
            last_run_items_discovered = ?,
            last_run_items_extracted = ?,
            last_run_items_dropped_stale = ?,
            last_run_items_deduped = ?,
            updated_at = ?
        WHERE source_name = ? AND vertical = ?
        """,
        (
            discovered, extracted, dropped_stale, deduped, quarantined,
            discovered, extracted, dropped_stale, deduped,
            now_iso(), source_name, vertical,
        ),
    )


def upsert_scrape_state(
    conn: sqlite3.Connection, *, vertical: str, source_name: str, stage: str, scope: str = "",
    status: str = "in_progress", cursor: str | None = None, page_number: int | None = None,
    last_item_url: str | None = None, items_seen: int | None = None, state_json: dict | None = None,
    run_id: str | None = None, error: str | None = None,
) -> None:
    now = now_iso()
    completed_at = now if status == "completed" else None
    conn.execute(
        """
        INSERT INTO scrape_state (
            vertical, source_name, stage, scope, status, cursor, page_number,
            last_item_url, items_seen, state_json, run_id, started_at, last_progress_at, completed_at, last_error
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT (vertical, source_name, stage, scope) DO UPDATE SET
            status = excluded.status,
            cursor = excluded.cursor,
            page_number = excluded.page_number,
            last_item_url = excluded.last_item_url,
            items_seen = excluded.items_seen,
            state_json = excluded.state_json,
            run_id = excluded.run_id,
            last_progress_at = excluded.last_progress_at,
            completed_at = excluded.completed_at,
            last_error = excluded.last_error
        """,
        (
            vertical, source_name, stage, scope, status, cursor, page_number,
            last_item_url, items_seen, json.dumps(state_json) if state_json else None,
            run_id, now, now, completed_at, error,
        ),
    )


def resume_state(conn: sqlite3.Connection, *, vertical: str, stage: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM scrape_state WHERE vertical = ? AND stage = ? AND status <> 'completed'",
        (vertical, stage),
    ).fetchall()
