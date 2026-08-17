"""Block incidents (FR-68/AC-11) -- concrete evidence of anti-bot blocks."""
from __future__ import annotations

from fastapi import APIRouter, Query

from src.storage.db import get_connection

from app.api.pagination import paginate

router = APIRouter(prefix="/api/incidents", tags=["incidents"])


@router.get("")
def list_incidents(vertical: str | None = Query(default=None), source_name: str | None = Query(default=None),
                    page: int = Query(default=1), page_size: int = Query(default=25)) -> dict:
    where = ["1=1"]
    params: list = []
    if vertical:
        where.append("vertical = ?")
        params.append(vertical)
    if source_name:
        where.append("source_name = ?")
        params.append(source_name)
    clause = f"WHERE {' AND '.join(where)}"
    conn = get_connection()
    try:
        return paginate(
            conn,
            base_query=f"SELECT * FROM block_incident {clause}",
            count_query=f"SELECT COUNT(*) FROM block_incident {clause}",
            params=params, page=page, page_size=page_size, order_by="ORDER BY occurred_at DESC",
        )
    finally:
        conn.close()
