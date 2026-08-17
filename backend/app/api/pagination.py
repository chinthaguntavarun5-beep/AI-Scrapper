"""Shared pagination helper -- one shape used by every list endpoint."""
from __future__ import annotations

import sqlite3


def paginate(conn: sqlite3.Connection, *, base_query: str, count_query: str, params: list,
             page: int, page_size: int, order_by: str) -> dict:
    page = max(1, page)
    page_size = max(1, min(page_size, 200))
    offset = (page - 1) * page_size
    total = conn.execute(count_query, params).fetchone()[0]
    rows = conn.execute(f"{base_query} {order_by} LIMIT ? OFFSET ?", [*params, page_size, offset]).fetchall()
    return {
        "items": [dict(r) for r in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size if page_size else 0,
    }
