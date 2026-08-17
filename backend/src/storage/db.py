"""
Connection factory (B-3). Every connection opened anywhere in src/ must go
through `get_connection()` so the schema.md §0 pragmas are always applied.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from src.config.settings import SETTINGS


def now_iso() -> str:
    """UTC ISO-8601 with milliseconds and a literal Z, matching schema.md §0."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    path = db_path or SETTINGS.db_path
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA trusted_schema = OFF")
    return conn


@contextmanager
def connection(db_path: str | None = None):
    conn = get_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()
