"""B-44: LLM fallback-chain endpoints -- the active chain in rung order plus
live per-rung counters, and a per-provider/model breakdown with latency
percentiles."""
from __future__ import annotations

import math

from fastapi import APIRouter, Query

from src.config.settings import SETTINGS, activation_report
from src.storage.db import get_connection

router = APIRouter(prefix="/api/llm", tags=["llm"])


def _percentile(sorted_values: list[float], pct: float) -> float | None:
    if not sorted_values:
        return None
    k = (len(sorted_values) - 1) * pct
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_values[int(k)]
    return sorted_values[f] + (sorted_values[c] - sorted_values[f]) * (k - f)


@router.get("/chain")
def chain() -> dict:
    report = activation_report(SETTINGS)
    return {"rungs": report["llm_chain_rungs"], "rungs_active": report["llm_rungs_active"]}


@router.get("/rung-counters")
def rung_counters(run_id: str | None = Query(default=None)) -> dict:
    conn = get_connection()
    try:
        if run_id:
            rows = conn.execute(
                "SELECT * FROM llm_rung_counter WHERE run_id = ? ORDER BY rung_index", (run_id,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM llm_rung_counter ORDER BY run_id, rung_index").fetchall()
        return {"items": [dict(r) for r in rows]}
    finally:
        conn.close()


@router.get("/stats")
def stats(run_id: str | None = Query(default=None)) -> dict:
    """Per provider/model: ok/rate_limited/context_overflow/validation_failed
    counts, fell_through count, and p50/p95 latency (ms)."""
    conn = get_connection()
    try:
        q = "SELECT provider, model, outcome, fell_through, latency_ms FROM llm_call"
        params: list = []
        if run_id:
            q += " WHERE run_id = ?"
            params.append(run_id)
        rows = conn.execute(q, params).fetchall()
    finally:
        conn.close()

    buckets: dict[tuple[str, str], dict] = {}
    for r in rows:
        key = (r["provider"], r["model"])
        b = buckets.setdefault(key, {
            "provider": r["provider"], "model": r["model"],
            "ok": 0, "rate_limited": 0, "context_overflow": 0, "validation_failed": 0,
            "provider_error": 0, "timeout": 0, "skipped": 0, "fell_through": 0,
            "attempts": 0, "_latencies": [],
        })
        b["attempts"] += 1
        outcome = r["outcome"]
        if outcome == "success":
            b["ok"] += 1
        elif outcome == "rate_limited":
            b["rate_limited"] += 1
        elif outcome == "context_overflow":
            b["context_overflow"] += 1
        elif outcome == "validation_rejected":
            b["validation_failed"] += 1
        elif outcome in ("provider_error", "timeout", "skipped"):
            b[outcome] += 1
        if r["fell_through"]:
            b["fell_through"] += 1
        if r["latency_ms"] is not None:
            b["_latencies"].append(r["latency_ms"])

    out = []
    for b in buckets.values():
        latencies = sorted(b.pop("_latencies"))
        b["p50_ms"] = _percentile(latencies, 0.50)
        b["p95_ms"] = _percentile(latencies, 0.95)
        out.append(b)
    return {"items": out}
