"""B-51 smoke coverage: health, config, sources, error envelope."""
from __future__ import annotations


def test_health(api_client):
    r = api_client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_config_never_leaks_secret_values(api_client):
    r = api_client.get("/api/config")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["credentials"]["GEMINI_API_KEY"], bool)
    # nothing in the body is a real secret value -- credentials are booleans only
    assert "GEMINI_API_KEY=" not in str(body)


def test_sources_empty_db(api_client):
    r = api_client.get("/api/sources")
    assert r.status_code == 200
    assert r.json() == {"items": []}


def test_unknown_route_uses_error_envelope(api_client):
    r = api_client.get("/api/records/not_a_category")
    assert r.status_code == 422
    body = r.json()
    assert "error" in body
    assert body["error"]["code"] == "validation_error"


def test_request_validation_error_envelope(api_client):
    r = api_client.post("/api/runs", json={"phase": "phase1"})  # missing `vertical`
    assert r.status_code == 422
    body = r.json()
    assert body["error"]["code"] == "validation_error"
    assert "details" in body["error"]
