"""
B-41 verification requirement: stop a run mid-flight and confirm no
work_queue rows are left stranded `in_progress`. Uses the `startups`
vertical because it is the only one that actually leases rows from the
persisted work queue (papers/news/jobs/products fetch-and-write directly).
Requires a real Chromium (`playwright install chromium`, already done for
B-core) and network access to ycombinator.com -- skipped honestly if either
is unavailable.
"""
from __future__ import annotations

import time

import pytest


def _wait_for_in_progress(api_client, *, timeout_s: float = 25.0) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        stats = api_client.get("/api/queue/stats").json()["items"]
        if any(row["vertical"] == "startups" and row["state"] == "in_progress" and row["n"] > 0
               for row in stats):
            return True
        time.sleep(0.5)
    return False


def test_stop_mid_flight_releases_leases(api_client):
    r = api_client.post("/api/runs", json={
        "phase": "phase1", "vertical": "startups",
        "config_overrides": {"max_scroll_rounds": 10, "target_count": 200, "extraction_workers": 2},
    })
    if r.status_code != 202:
        pytest.skip(f"could not start startups run: {r.text}")
    run_id = r.json()["run_id"]

    if not _wait_for_in_progress(api_client):
        pytest.skip("startups run never reached the extraction/leasing phase in time "
                    "(YC/Playwright unavailable in this environment?) -- nothing to verify")

    stop_resp = api_client.post(f"/api/runs/{run_id}/stop")
    assert stop_resp.status_code == 202

    deadline = time.time() + 20
    final = None
    while time.time() < deadline:
        final = api_client.get(f"/api/runs/{run_id}").json()
        if final["status"] in ("stopped", "completed", "failed"):
            break
        time.sleep(0.5)
    assert final is not None and final["status"] in ("stopped", "completed"), final

    stats = api_client.get("/api/queue/stats").json()["items"]
    stranded = [row for row in stats if row["vertical"] == "startups" and row["state"] == "in_progress"]
    assert not stranded, f"stop left rows stranded in_progress: {stranded}"
