"""
seen_urls repository (B-22 / D-5 / FR-37). Atomic first-see claim: exactly
the statements from schema.md §5.1, verbatim -- never check-then-insert.
"""
from __future__ import annotations

import sqlite3

from src.storage.db import now_iso


def claim_first_seen(
    conn: sqlite3.Connection,
    *,
    vertical: str,
    normalized_url: str,
    url: str,
    source_name: str,
    record_type: str,
    run_id: str | None,
) -> int:
    """Returns seen_count. 1 == this call won the race; >1 == duplicate."""
    cur = conn.execute(
        """
        INSERT INTO seen_urls (vertical, normalized_url, url, source_name, record_type, run_id)
        VALUES (?,?,?,?,?,?)
        ON CONFLICT (vertical, normalized_url) DO UPDATE
           SET last_seen_at = ?,
               seen_count   = seen_count + 1
        RETURNING seen_count
        """,
        (vertical, normalized_url, url, source_name, record_type, run_id, now_iso()),
    )
    return cur.fetchone()[0]


def mark_emitted(conn: sqlite3.Connection, *, vertical: str, normalized_url: str, content_hash: str) -> bool:
    """
    Returns True if this content hash was unique (no collision). A
    sqlite3.IntegrityError means the vertical already carries identical
    content under a different URL -- caller should quarantine as duplicate.
    """
    try:
        conn.execute(
            "UPDATE seen_urls SET content_hash = ?, disposition = 'emitted' WHERE vertical = ? AND normalized_url = ?",
            (content_hash, vertical, normalized_url),
        )
        return True
    except sqlite3.IntegrityError:
        return False


def mark_disposition(conn: sqlite3.Connection, *, vertical: str, normalized_url: str, disposition: str) -> None:
    conn.execute(
        "UPDATE seen_urls SET disposition = ? WHERE vertical = ? AND normalized_url = ?",
        (disposition, vertical, normalized_url),
    )


def normalize_url(url: str) -> str:
    """
    The single normalizer shared by work_queue.normalized_url and
    seen_urls.normalized_url (schema.md §4.1 requires this). Lowercases
    scheme/host, strips default ports, trailing slash (except root), and
    common tracking query params; sorts remaining query params.
    """
    from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

    TRACKING_PARAMS = {
        "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
        "ref", "fbclid", "gclid", "mc_cid", "mc_eid",
    }
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    if netloc.endswith(":80") and scheme == "http":
        netloc = netloc[:-3]
    if netloc.endswith(":443") and scheme == "https":
        netloc = netloc[:-4]
    path = parts.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    query_pairs = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in TRACKING_PARAMS]
    query_pairs.sort()
    query = urlencode(query_pairs)
    return urlunsplit((scheme, netloc, path, query, ""))
