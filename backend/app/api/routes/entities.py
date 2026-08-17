"""B-46: browse/filter the Entity Mapping Log (exact/fuzzy/unresolved)."""
from __future__ import annotations

from fastapi import APIRouter, Query

from src.storage.db import get_connection

from app.api.pagination import paginate
from app.errors import ValidationError

router = APIRouter(prefix="/api/entity-mappings", tags=["entities"])


@router.get("")
def list_mappings(
    method: str | None = Query(default=None, description="exact|fuzzy|unresolved"),
    q: str | None = Query(default=None, description="matches raw_string or canonical_name"),
    run_id: str | None = Query(default=None),
    min_confidence: float | None = Query(default=None),
    max_confidence: float | None = Query(default=None),
    page: int = Query(default=1),
    page_size: int = Query(default=50),
) -> dict:
    if method and method not in ("exact", "fuzzy", "unresolved"):
        raise ValidationError("method must be one of exact|fuzzy|unresolved")
    where = ["1=1"]
    params: list = []
    if method:
        where.append("method = ?")
        params.append(method)
    if q:
        where.append("(raw_string LIKE ? OR canonical_name LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%"])
    if run_id:
        where.append("run_id = ?")
        params.append(run_id)
    if min_confidence is not None:
        where.append("confidence >= ?")
        params.append(min_confidence)
    if max_confidence is not None:
        where.append("confidence <= ?")
        params.append(max_confidence)
    clause = f"WHERE {' AND '.join(where)}"
    cols = "raw_string, canonical_name, method, confidence, record_type, source_url, decided_at, entity_id, matched_key, threshold, field_name, run_id"
    conn = get_connection()
    try:
        return paginate(
            conn,
            base_query=f"SELECT {cols} FROM entity_mapping_log {clause}",
            count_query=f"SELECT COUNT(*) FROM entity_mapping_log {clause}",
            params=params, page=page, page_size=page_size, order_by="ORDER BY decided_at DESC",
        )
    finally:
        conn.close()
