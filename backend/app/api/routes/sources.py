"""B-43: per-source status grid (FR-77), plus robots posture and last
incident for context."""
from __future__ import annotations

from fastapi import APIRouter, Query

from src.config.settings import SETTINGS
from src.storage.db import get_connection

router = APIRouter(prefix="/api/sources", tags=["sources"])


def _robots_posture(source_name: str) -> dict | None:
    for o in SETTINGS.robots_override_hosts:
        if o.host.split(".")[0] in source_name or source_name in o.host:
            return {"host": o.host, "override": True, "justification": o.justification}
    return None


@router.get("")
def list_sources(vertical: str | None = Query(default=None)) -> dict:
    conn = get_connection()
    try:
        q = "SELECT source_name, vertical, state, enabled, last_run_id, last_run_at, last_success_at, " \
            "last_error, last_error_at, items_discovered, items_extracted, items_dropped_stale, " \
            "items_deduped, items_quarantined, last_run_items_discovered, last_run_items_extracted, " \
            "last_run_items_dropped_stale, last_run_items_deduped, updated_at FROM source_status"
        params: list = []
        if vertical:
            q += " WHERE vertical = ?"
            params.append(vertical)
        q += " ORDER BY vertical, source_name"
        rows = [dict(r) for r in conn.execute(q, params).fetchall()]
        for r in rows:
            r["robots_posture"] = _robots_posture(r["source_name"])
            incident = conn.execute(
                "SELECT block_signal, http_status, outcome, occurred_at FROM block_incident "
                "WHERE source_name = ? AND vertical = ? ORDER BY occurred_at DESC LIMIT 1",
                (r["source_name"], r["vertical"]),
            ).fetchone()
            r["last_incident"] = dict(incident) if incident else None
        return {"items": rows}
    finally:
        conn.close()
