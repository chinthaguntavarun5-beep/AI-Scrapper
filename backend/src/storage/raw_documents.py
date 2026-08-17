"""
raw_document repository (B-3 / FR-60). Bodies below RAW_INLINE_MAX_BYTES are
stored inline; larger bodies go to disk under AIG_RAW_DOC_ROOT, referenced by
body_path. Re-extraction reads this table and performs zero network calls.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from pathlib import Path

from src.config.settings import SETTINGS
from src.storage.db import now_iso


def content_hash(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _redact_headers(headers: dict | None) -> str | None:
    if headers is None:
        return None
    redacted = {
        k: ("<redacted>" if k.lower() in ("authorization", "cookie", "set-cookie", "x-api-key") else v)
        for k, v in headers.items()
    }
    return json.dumps(redacted)


def store_raw_document(
    conn: sqlite3.Connection,
    *,
    url: str,
    normalized_url: str,
    vertical: str,
    source_name: str,
    run_id: str | None,
    fetch_method: str,
    http_status: int | None,
    content_type: str | None,
    request_headers: dict | None,
    response_headers: dict | None,
    body: bytes,
    extractor_name: str | None = None,
    extractor_version: str | None = None,
    extraction_meta: dict | None = None,
) -> int:
    chash = content_hash(body)
    storage = "inline" if len(body) <= SETTINGS.raw_inline_max_bytes else "file"
    body_text: str | None = None
    body_path: str | None = None
    if storage == "inline":
        body_text = body.decode("utf-8", errors="replace")
    else:
        root = Path(SETTINGS.raw_document_root)
        root.mkdir(parents=True, exist_ok=True)
        rel = f"{vertical}/{chash}.bin"
        full = root / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(body)
        body_path = rel

    fetched_at = now_iso()
    cur = conn.execute(
        """
        INSERT INTO raw_document (
            url, normalized_url, vertical, source_name, run_id, fetch_method,
            http_status, content_type, request_headers, response_headers,
            fetched_at, content_hash, byte_size, storage, body, body_path,
            extractor_name, extractor_version, extraction_meta
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT (normalized_url, content_hash) DO UPDATE SET
            fetched_at = excluded.fetched_at
        RETURNING id
        """,
        (
            url, normalized_url, vertical, source_name, run_id, fetch_method,
            http_status, content_type, _redact_headers(request_headers), _redact_headers(response_headers),
            fetched_at, chash, len(body), storage, body_text, body_path,
            extractor_name, extractor_version, json.dumps(extraction_meta) if extraction_meta else None,
        ),
    )
    row = cur.fetchone()
    return row[0]


def read_raw_document(conn: sqlite3.Connection, raw_document_id: int) -> bytes | None:
    row = conn.execute(
        "SELECT storage, body, body_path FROM raw_document WHERE id = ?", (raw_document_id,)
    ).fetchone()
    if row is None:
        return None
    if row["storage"] == "inline":
        return row["body"].encode("utf-8") if row["body"] is not None else None
    path = Path(SETTINGS.raw_document_root) / row["body_path"]
    return path.read_bytes() if path.exists() else None


def new_run_id() -> str:
    return str(uuid.uuid4())
