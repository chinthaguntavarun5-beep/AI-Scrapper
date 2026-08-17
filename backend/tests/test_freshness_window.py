"""B-21: the 'no baseline yet' heuristic-gap resolution (see freshness/window.py docstring)."""
from __future__ import annotations

from src.freshness.window import heuristic_baseline_available, new_since_last_completed_crawl
from src.storage.db import now_iso


def _insert_crawl(conn, *, listing_url, status, completed=True):
    # schema.md S3.5: BOTH 'completed' and 'aborted' require completed_at set
    # (an aborted crawl still records when it stopped); only a genuinely
    # in-flight crawl has completed_at NULL.
    now = now_iso()
    has_completed_at = completed or status in ("completed", "aborted")
    cur = conn.execute(
        "INSERT INTO listing_crawl (vertical, source_name, listing_url, status, started_at, completed_at) VALUES (?,?,?,?,?,?)",
        ("startups", "ycombinator", listing_url, status, now, now if has_completed_at else None),
    )
    return cur.lastrowid


def test_no_baseline_on_first_ever_crawl(conn):
    crawl_id = _insert_crawl(conn, listing_url="https://example.test/listing", status="completed")
    assert heuristic_baseline_available(conn, listing_url="https://example.test/listing", this_crawl_id=crawl_id) is False


def test_baseline_available_after_a_prior_completed_crawl(conn):
    first = _insert_crawl(conn, listing_url="https://example.test/listing2", status="completed")
    second = _insert_crawl(conn, listing_url="https://example.test/listing2", status="completed")
    assert heuristic_baseline_available(conn, listing_url="https://example.test/listing2", this_crawl_id=second) is True


def test_aborted_crawl_never_used_as_baseline(conn):
    _insert_crawl(conn, listing_url="https://example.test/listing3", status="completed")
    _insert_crawl(conn, listing_url="https://example.test/listing3", status="aborted", completed=False)
    third = _insert_crawl(conn, listing_url="https://example.test/listing3", status="completed")
    assert heuristic_baseline_available(conn, listing_url="https://example.test/listing3", this_crawl_id=third) is True

    # And the new-since-last-completed query must skip the aborted crawl as a baseline.
    conn.execute(
        "INSERT INTO listing_snapshot (crawl_id, normalized_url, item_url, observed_at) VALUES (?,?,?,?)",
        (third, "https://example.test/item-x", "https://example.test/item-x", now_iso()),
    )
    rows = new_since_last_completed_crawl(conn, listing_url="https://example.test/listing3", this_crawl_id=third)
    urls = {r["normalized_url"] for r in rows}
    assert "https://example.test/item-x" in urls
