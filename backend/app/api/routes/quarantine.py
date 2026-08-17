"""B-48: quarantine is deliberately exposed, not hidden -- countable and
browsable by reason (FR-82/AC-14)."""
from __future__ import annotations

from fastapi import APIRouter, Query

from src.storage.db import get_connection

from app.api.pagination import paginate

router = APIRouter(prefix="/api/quarantine", tags=["quarantine"])


@router.get("/summary")
def summary() -> dict:
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM quarantine_summary").fetchall()
        return {"items": [dict(r) for r in rows]}
    finally:
        conn.close()


@router.get("")
def list_quarantine(
    reason: str | None = Query(default=None),
    vertical: str | None = Query(default=None),
    source_name: str | None = Query(default=None),
    intended_record_type: str | None = Query(default=None),
    page: int = Query(default=1),
    page_size: int = Query(default=25),
) -> dict:
    where = ["1=1"]
    params: list = []
    if reason:
        where.append("reason = ?")
        params.append(reason)
    if vertical:
        where.append("vertical = ?")
        params.append(vertical)
    if source_name:
        where.append("source_name = ?")
        params.append(source_name)
    if intended_record_type:
        where.append("intended_record_type = ?")
        params.append(intended_record_type)
    clause = f"WHERE {' AND '.join(where)}"
    conn = get_connection()
    try:
        return paginate(
            conn,
            base_query=f"SELECT * FROM quarantine {clause}",
            count_query=f"SELECT COUNT(*) FROM quarantine {clause}",
            params=params, page=page, page_size=page_size, order_by="ORDER BY quarantined_at DESC",
        )
    finally:
        conn.close()
