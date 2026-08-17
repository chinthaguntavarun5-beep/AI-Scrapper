"""quarantine repository (B-3 / D-8). Rows can never be deleted (enforced by trigger)."""
from __future__ import annotations

import json
import sqlite3

from src.storage.db import now_iso

REASONS = (
    "source_url_gate", "freshness_24h", "duplicate", "schema_validation",
    "pricing_rule_missing", "other",
)


def quarantine_record(
    conn: sqlite3.Connection,
    *,
    reason: str,
    detail: str,
    intended_record_type: str | None,
    attempted_url: str | None,
    vertical: str,
    source_name: str | None,
    payload: dict,
    raw_document_id: int | None = None,
    run_id: str | None = None,
) -> int:
    assert reason in REASONS, f"unknown quarantine reason {reason!r}"
    cur = conn.execute(
        """
        INSERT INTO quarantine (
            reason, detail, intended_record_type, attempted_url, vertical,
            source_name, payload, raw_document_id, run_id, quarantined_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?)
        RETURNING id
        """,
        (
            reason, detail, intended_record_type, attempted_url, vertical,
            source_name, json.dumps(payload, default=str), raw_document_id, run_id, now_iso(),
        ),
    )
    return cur.fetchone()[0]
