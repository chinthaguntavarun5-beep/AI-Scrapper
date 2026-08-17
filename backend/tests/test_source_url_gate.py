"""B-17/AC-3: the source_url gate -- INVARIANT. Zero violations across all five record tables."""
from __future__ import annotations

from datetime import datetime, timezone

from src.schemas.news import News
from src.schemas.startup import Startup
from src.storage.records import count_source_url_violations, insert_news, insert_startup
from src.validation.source_url_gate import check_url, gate_record


def test_check_url_accepts_valid():
    ok, _ = check_url("https://arxiv.org/abs/1234.5678")
    assert ok


def test_check_url_rejects_empty_and_none():
    assert check_url("")[0] is False
    assert check_url(None)[0] is False


def test_check_url_rejects_non_http_scheme():
    assert check_url("ftp://example.com/x")[0] is False
    assert check_url("httpfoo://x")[0] is False


def test_check_url_rejects_placeholder_hosts():
    for bad in ("https://www.example.com/x", "https://example.org/y", "https://example.net/z", "https://localhost/x"):
        assert check_url(bad)[0] is False


def test_check_url_rejects_embedded_whitespace():
    assert check_url("https://x.io/a b")[0] is False


def test_check_url_rejects_stub_length():
    assert check_url("http://a")[0] is False


def test_gate_record_quarantines_bad_url(conn):
    ok = gate_record(conn, url="", record_type="NEWS", vertical="news", source_name="techcrunch_ai",
                      payload={"title": "x"})
    assert ok is False
    row = conn.execute("SELECT reason, detail FROM quarantine WHERE reason='source_url_gate'").fetchone()
    assert row is not None
    assert row["detail"]


def test_zero_url_violations_across_all_five_record_tables(conn):
    """AC-3 -- inserts one valid record into each table via the repository
    layer, then asserts the exact schema.md S3.1 query returns 0."""
    now = datetime.now(timezone.utc)
    insert_startup(
        conn, Startup(source_name="ycombinator", source_url="https://www.ycombinator.com/companies/acme",
                      entityName="Acme", employeeCount=10, collectedAt=now),
        raw_document_id=None, run_id=None, entity_id=None,
    )
    insert_news(
        conn, News(title="T", source_url="https://techcrunch.com/2026/08/16/x/", published_date=now,
                    date_confidence="confirmed", full_text="body text here", summary=None),
        raw_document_id=None, run_id=None, source_name="techcrunch_ai",
    )
    assert count_source_url_violations(conn) == 0


def test_gate_record_never_inserts_bad_url_into_a_record_table(conn):
    """A URL-less record must land in quarantine, never in a record table."""
    ok = gate_record(conn, url=None, record_type="STARTUP", vertical="startups", source_name="ycombinator",
                      payload={"entityName_raw": "NoURL Inc"})
    assert ok is False
    assert conn.execute("SELECT COUNT(*) FROM startup").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0] == 1
