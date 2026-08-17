"""
source_url validation gate (B-17 / FR-1, FR-2, FR-48 -- INVARIANT).
Enforcement layer 2 of 3 (layer 1 is the SQL CHECK in schema.md, layer 3 is
the AC-3 test). Every record passes through here before persistence. A
record failing the gate is quarantined -- never persisted, never dropped.
"""
from __future__ import annotations

import sqlite3

from src.storage.quarantine import quarantine_record

_BAD_HOSTS = ("example.com", "example.org", "example.net", "localhost")


def check_url(url: str | None) -> tuple[bool, str]:
    """Mirrors the schema.md 3.1 CHECK constraints exactly, in Python, so a
    bad record never reaches the INSERT (and the DB CHECK is defense in depth)."""
    if not url:
        return False, "url is empty or null"
    if not (url.startswith("http://") or url.startswith("https://")):
        return False, "url does not start with http:// or https://"
    if len(url) < 11:
        return False, "url shorter than 11 chars"
    if " " in url:
        return False, "url contains whitespace"
    if any(h in url for h in _BAD_HOSTS):
        return False, "url points at a placeholder host (example.com/org/net, localhost)"
    return True, "ok"


def gate_record(
    conn: sqlite3.Connection,
    *,
    url: str | None,
    record_type: str,
    vertical: str,
    source_name: str | None,
    payload: dict,
    raw_document_id: int | None = None,
    run_id: str | None = None,
) -> bool:
    """
    Returns True if the record may proceed to persistence. On failure,
    writes to quarantine with reason='source_url_gate' and returns False --
    the caller MUST NOT insert into any record table when this returns False.
    """
    ok, detail = check_url(url)
    if ok:
        return True
    quarantine_record(
        conn,
        reason="source_url_gate",
        detail=detail,
        intended_record_type=record_type,
        attempted_url=url,
        vertical=vertical,
        source_name=source_name,
        payload=payload,
        raw_document_id=raw_document_id,
        run_id=run_id,
    )
    return False
