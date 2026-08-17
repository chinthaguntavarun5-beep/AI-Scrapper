"""
Cross-run deduplication helper (B-22 / FR-37, FR-38, AC-9). Thin wrapper
over src/storage/seen_urls.py's atomic claim, used identically by every
Phase II (news/jobs) source so re-running never re-emits.
"""
from __future__ import annotations

import sqlite3

from src.storage.seen_urls import claim_first_seen, mark_disposition, mark_emitted, normalize_url


def claim_or_skip(
    conn: sqlite3.Connection, *, vertical: str, url: str, source_name: str, record_type: str, run_id: str | None,
) -> bool:
    """Returns True if this call is the first-ever sighting (proceed); False if duplicate (skip + quarantine upstream)."""
    norm = normalize_url(url)
    seen_count = claim_first_seen(
        conn, vertical=vertical, normalized_url=norm, url=url, source_name=source_name,
        record_type=record_type, run_id=run_id,
    )
    if seen_count > 1:
        mark_disposition(conn, vertical=vertical, normalized_url=norm, disposition="dropped_stale")
        return False
    return True


def finalize_emitted(conn: sqlite3.Connection, *, vertical: str, url: str, content: str) -> bool:
    """Call after successful extraction. Returns False (duplicate content) if the content-hash claim collides."""
    import hashlib

    chash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    norm = normalize_url(url)
    return mark_emitted(conn, vertical=vertical, normalized_url=norm, content_hash=chash)
