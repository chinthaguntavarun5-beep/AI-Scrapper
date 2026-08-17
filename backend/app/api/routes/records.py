"""B-47: browsable, filterable, paginated data explorer for all five record
tables (the sixth explorer category, Entity Mapping Log, is `app.api.routes
.entities`)."""
from __future__ import annotations

from fastapi import APIRouter, Query

from src.storage.db import get_connection

from app.api.pagination import paginate
from app.errors import ValidationError

router = APIRouter(prefix="/api/records", tags=["records"])

# category -> (table, url_column, search_columns, default_sort_column [public name])
CATEGORIES = {
    "startup": ("startup", "source_url", ("entityName",), "collectedAt"),
    "product": ("product", "source_url", ("startupName",), "collectedAt"),
    "research_paper": ("research_paper", "paper_url", ("title",), "published_date"),
    "job": ("job", "source_url", ("company", "role_family"), "date"),
    "news": ("news", "source_url", ("title", "summary"), "published_date"),
}

SORTABLE = {"collectedAt", "published_date", "date", "created_at", "updated_at"}


def _sql_col(public_name: str) -> str:
    """`date` collides with a SQL/Postgres type name and is stored quoted
    (schema.md §2.4) -- this is the one column needing translation between
    the public API name and the SQL identifier."""
    return '"date"' if public_name == "date" else public_name


@router.get("/{category}")
def list_records(
    category: str,
    page: int = Query(default=1),
    page_size: int = Query(default=25),
    q: str | None = Query(default=None),
    source: str | None = Query(default=None, description="matches source_name"),
    since: str | None = Query(default=None, description="UTC ISO-8601; filters the category's date column"),
    date_confidence: str | None = Query(default=None, description="news/job only: confirmed|heuristic"),
    pricing_source: str | None = Query(default=None, description="product only: stated|derived:PR-n|unknown"),
    sort: str | None = Query(default=None, description="column[:asc|desc]; defaults to the category's date column desc"),
) -> dict:
    if category not in CATEGORIES:
        raise ValidationError(f"unknown category {category!r}; must be one of {sorted(CATEGORIES)}")
    table, url_col, search_cols, default_sort = CATEGORIES[category]

    where = [f"{url_col} IS NOT NULL"]
    params: list = []
    if q:
        ors = " OR ".join(f"{c} LIKE ?" for c in search_cols)
        where.append(f"({ors})")
        params.extend(f"%{q}%" for _ in search_cols)
    if source:
        where.append("source_name = ?")
        params.append(source)
    if since:
        where.append(f"{_sql_col(default_sort)} >= ?")
        params.append(since)
    if date_confidence:
        if category not in ("news", "job"):
            raise ValidationError("date_confidence only applies to news/job")
        where.append("date_confidence = ?")
        params.append(date_confidence)
    if pricing_source:
        if category != "product":
            raise ValidationError("pricing_source only applies to product")
        where.append("pricing_source = ?")
        params.append(pricing_source)

    sort_col, _, sort_dir = (sort or "").partition(":")
    sort_col = sort_col or default_sort
    sort_dir = (sort_dir or "desc").lower()
    if sort_col not in SORTABLE:
        raise ValidationError(f"unsortable column {sort_col!r}; allowed: {sorted(SORTABLE)}")
    if sort_dir not in ("asc", "desc"):
        raise ValidationError("sort direction must be asc or desc")

    clause = f"WHERE {' AND '.join(where)}"
    conn = get_connection()
    try:
        result = paginate(
            conn,
            base_query=f"SELECT * FROM {table} {clause}",
            count_query=f"SELECT COUNT(*) FROM {table} {clause}",
            params=params, page=page, page_size=page_size,
            order_by=f"ORDER BY {_sql_col(sort_col)} {sort_dir}",
        )
    finally:
        conn.close()
    result["category"] = category
    if category == "news":
        result["note"] = "full_text is complete here (read from SQLite); the exported News tab carries an excerpt only (FR-100)."
    return result
