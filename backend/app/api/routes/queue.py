"""B-45: work-queue depth + browsing + the one permitted operator mutation
(requeue failed items)."""
from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel

from src.queue.client import queue_depth, requeue_failed
from src.storage.db import get_connection

from app.api.pagination import paginate

router = APIRouter(prefix="/api/queue", tags=["queue"])


@router.get("/stats")
def stats(vertical: str | None = Query(default=None)) -> dict:
    conn = get_connection()
    try:
        rows = [dict(r) for r in queue_depth(conn)]
        if vertical:
            rows = [r for r in rows if r["vertical"] == vertical]
        return {"items": rows}
    finally:
        conn.close()


@router.get("/items")
def items(state: str | None = Query(default=None), vertical: str | None = Query(default=None),
          source_name: str | None = Query(default=None), page: int = Query(default=1),
          page_size: int = Query(default=50)) -> dict:
    conn = get_connection()
    try:
        where = []
        params: list = []
        if state:
            where.append("state = ?")
            params.append(state)
        if vertical:
            where.append("vertical = ?")
            params.append(vertical)
        if source_name:
            where.append("source_name = ?")
            params.append(source_name)
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        cols = ("id, vertical, source_name, url, state, priority, lease_owner, leased_until, "
                "attempts, max_attempts, last_error, run_id, enqueued_at, updated_at, completed_at")
        return paginate(
            conn,
            base_query=f"SELECT {cols} FROM work_queue {clause}",
            count_query=f"SELECT COUNT(*) FROM work_queue {clause}",
            params=params, page=page, page_size=page_size, order_by="ORDER BY updated_at DESC",
        )
    finally:
        conn.close()


class RetryRequest(BaseModel):
    vertical: str | None = None
    source_name: str | None = None


@router.post("/retry")
def retry(body: RetryRequest) -> dict:
    conn = get_connection()
    try:
        n = requeue_failed(conn, vertical=body.vertical, source_name=body.source_name)
        return {"requeued": n}
    finally:
        conn.close()
