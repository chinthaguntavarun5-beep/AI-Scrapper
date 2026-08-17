"""B-41 run lifecycle: start, poll to completion, conflict guard, validation."""
from __future__ import annotations

import time


def _poll_until_terminal(api_client, run_id: str, *, timeout_s: float = 30.0) -> dict:
    deadline = time.time() + timeout_s
    body = None
    while time.time() < deadline:
        r = api_client.get(f"/api/runs/{run_id}")
        assert r.status_code == 200
        body = r.json()
        if body["status"] in ("completed", "failed", "stopped"):
            return body
        time.sleep(0.3)
    raise AssertionError(f"run {run_id} did not reach a terminal state in {timeout_s}s: {body}")


def test_unknown_vertical_rejected(api_client):
    r = api_client.post("/api/runs", json={"phase": "phase1", "vertical": "not_real"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "unknown_vertical"


def test_phase_vertical_mismatch_rejected(api_client):
    r = api_client.post("/api/runs", json={"phase": "phase2", "vertical": "papers"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "phase_vertical_mismatch"


def test_unsupported_override_rejected(api_client):
    r = api_client.post("/api/runs", json={
        "phase": "phase1", "vertical": "papers", "config_overrides": {"db_path": "/etc/passwd"},
    })
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "unsupported_override"


def test_papers_run_end_to_end(api_client):
    r = api_client.post("/api/runs", json={
        "phase": "phase1", "vertical": "papers", "config_overrides": {"limit": 2},
    })
    assert r.status_code == 202
    started = r.json()
    assert started["status"] in ("starting", "running")
    run_id = started["run_id"]

    final = _poll_until_terminal(api_client, run_id)
    assert final["status"] == "completed", final
    assert final["result"]["arxiv"] >= 1

    # the run actually produced real, queryable rows through the same DB the
    # records endpoint reads
    records = api_client.get("/api/records/research_paper").json()
    assert records["total"] >= 1

    # run history survives via the `run` table (list endpoint)
    listed = api_client.get("/api/runs?vertical=papers").json()
    assert any(item["run_id"] == run_id for item in listed["items"])


def test_conflict_when_same_vertical_already_in_flight(api_client):
    r1 = api_client.post("/api/runs", json={"phase": "phase1", "vertical": "papers", "config_overrides": {"limit": 2}})
    assert r1.status_code == 202
    r2 = api_client.post("/api/runs", json={"phase": "phase1", "vertical": "papers", "config_overrides": {"limit": 2}})
    assert r2.status_code == 409
    assert r2.json()["error"]["code"] == "run_in_flight"
    _poll_until_terminal(api_client, r1.json()["run_id"])


def test_stop_unknown_run_is_404(api_client):
    r = api_client.post("/api/runs/does-not-exist/stop")
    assert r.status_code == 404
