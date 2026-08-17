"""B-49: export trigger endpoints -- CSV/XLSX (always-works) and the honest
Sheets-unconfigured path."""
from __future__ import annotations

import time


def test_export_bad_target_422(api_client):
    r = api_client.post("/api/export", json={"targets": ["pdf"]})
    assert r.status_code == 422


def test_export_csv_xlsx_and_sheets_honest_unconfigured(api_client, tmp_path, monkeypatch):
    import os

    monkeypatch.chdir(tmp_path)
    os.makedirs("var/exports", exist_ok=True)

    r = api_client.post("/api/export", json={"targets": ["csv", "xlsx", "sheets"]})
    assert r.status_code == 202
    export_id = r.json()["export_id"]

    deadline = time.time() + 15
    body = None
    while time.time() < deadline:
        body = api_client.get(f"/api/export/{export_id}").json()
        if body["status"] != "running":
            break
        time.sleep(0.2)
    assert body is not None
    assert "csv" in body["results"]
    assert "xlsx" in body["results"]
    assert "sheets" in body["errors"]  # unconfigured in this environment -- honest, not silent
    assert "GOOGLE_SERVICE_ACCOUNT_JSON" in body["errors"]["sheets"]
