"""B-45/46/47/48: queue, records, entity-mappings, quarantine, incidents --
seeded directly against the isolated test db (fast, no live scraping)."""
from __future__ import annotations

from datetime import datetime, timezone

from src.storage.db import now_iso
from src.storage.quarantine import quarantine_record
from src.storage.records import insert_news, insert_product
from src.schemas.news import News
from src.schemas.product import Product


def _seed(conn):
    now = datetime.now(timezone.utc)
    insert_product(conn, Product(
        source_name="hf_spaces", source_url="https://huggingface.co/spaces/foo/bar",
        startupName="Foo", pricingModel="FREE", pricing_source="derived:PR-2", collectedAt=now,
    ), raw_document_id=None, run_id="seed-run", entity_id=None)
    insert_product(conn, Product(
        source_name="product_hunt", source_url="https://producthunt.com/posts/baz",
        startupName="Baz", pricingModel="UNKNOWN", pricing_source="unknown", collectedAt=now,
    ), raw_document_id=None, run_id="seed-run", entity_id=None)
    insert_news(conn, News(
        title="Test article", source_url="https://example-news.test/a", published_date=now,
        date_confidence="confirmed", full_text="x" * 2000, summary="short summary",
    ), raw_document_id=None, run_id="seed-run", source_name="techcrunch_ai")
    conn.execute(
        "INSERT INTO entity_mapping_log (raw_string, canonical_name, method, confidence, record_type, "
        "source_url, decided_at, run_id) VALUES (?,?,?,?,?,?,?,?)",
        ("Acme Inc.", "Acme", "fuzzy", 0.92, "STARTUP", "https://example.test/acme", now_iso(), "seed-run"),
    )
    conn.execute(
        "INSERT INTO entity_mapping_log (raw_string, canonical_name, method, confidence, record_type, "
        "source_url, decided_at, run_id) VALUES (?,?,?,?,?,?,?,?)",
        ("Totally Unknown Co", None, "unresolved", 0.0, "STARTUP", "https://example.test/unk", now_iso(), "seed-run"),
    )
    quarantine_record(conn, reason="freshness_24h", detail="too old", intended_record_type="NEWS",
                       attempted_url="https://example-news.test/stale", vertical="news",
                       source_name="the_decoder", payload={"title": "stale"}, run_id="seed-run")
    conn.execute(
        "INSERT INTO work_queue (vertical, source_name, url, normalized_url, state, run_id) "
        "VALUES ('startups','ycombinator','https://ycombinator.com/companies/x','ycombinator.com/companies/x','pending','seed-run')"
    )
    conn.execute(
        "INSERT INTO block_incident (source_name, vertical, url, request_method, fetch_method, "
        "http_status, block_signal, what_was_attempted, outcome, occurred_at) VALUES "
        "('theverge','news','https://theverge.com/x','GET','httpx',403,'http_403','plain GET','blocked, HTTP 403', ?)",
        (now_iso(),),
    )


def test_products_filter_by_pricing_source(api_client, conn):
    _seed(conn)
    r = api_client.get("/api/records/product?pricing_source=derived:PR-2")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["startupName"] == "Foo"

    r2 = api_client.get("/api/records/product?pricing_source=unknown")
    assert r2.json()["total"] == 1
    assert r2.json()["items"][0]["startupName"] == "Baz"


def test_news_full_text_is_complete_not_excerpted(api_client, conn):
    _seed(conn)
    r = api_client.get("/api/records/news")
    body = r.json()
    assert body["items"][0]["full_text"] == "x" * 2000
    assert "note" in body


def test_records_unknown_category_422(api_client):
    r = api_client.get("/api/records/bogus")
    assert r.status_code == 422


def test_entity_mappings_filter_by_method(api_client, conn):
    _seed(conn)
    r = api_client.get("/api/entity-mappings?method=unresolved")
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["canonical_name"] is None

    r2 = api_client.get("/api/entity-mappings?method=fuzzy")
    assert r2.json()["items"][0]["raw_string"] == "Acme Inc."


def test_quarantine_visible_and_summarized(api_client, conn):
    _seed(conn)
    r = api_client.get("/api/quarantine?reason=freshness_24h")
    assert r.json()["total"] == 1

    r2 = api_client.get("/api/quarantine/summary")
    assert any(row["reason"] == "freshness_24h" for row in r2.json()["items"])


def test_queue_stats_and_items(api_client, conn):
    _seed(conn)
    r = api_client.get("/api/queue/stats")
    items = r.json()["items"]
    assert any(row["vertical"] == "startups" and row["state"] == "pending" and row["n"] == 1 for row in items)

    r2 = api_client.get("/api/queue/items?state=pending&vertical=startups")
    assert r2.json()["total"] == 1


def test_queue_retry_requeues_failed(api_client, conn):
    conn.execute(
        "INSERT INTO work_queue (vertical, source_name, url, normalized_url, state, attempts, "
        "max_attempts, last_error, completed_at) VALUES ('jobs','remotive','https://remotive.com/x','remotive.com/x',"
        "'failed', 3, 3, 'boom', ?)",
        (now_iso(),),
    )
    r = api_client.post("/api/queue/retry", json={"vertical": "jobs"})
    assert r.json()["requeued"] == 1
    r2 = api_client.get("/api/queue/items?state=pending&vertical=jobs")
    assert r2.json()["total"] == 1


def test_incidents_visible(api_client, conn):
    _seed(conn)
    r = api_client.get("/api/incidents?vertical=news")
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["http_status"] == 403


def test_sources_show_robots_posture_and_incident(api_client, conn):
    conn.execute(
        "INSERT INTO source_status (source_name, vertical, state, enabled, last_run_at, last_error) "
        "VALUES ('arxiv','papers','done',1,?,NULL)", (now_iso(),),
    )
    r = api_client.get("/api/sources?vertical=papers")
    body = r.json()["items"]
    assert body[0]["robots_posture"]["host"] == "export.arxiv.org"
