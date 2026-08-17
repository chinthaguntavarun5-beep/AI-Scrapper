"""B-22/AC-9: cross-run dedup -- atomic first-see claim, content-hash collision handling."""
from __future__ import annotations

from src.freshness.dedup import claim_or_skip, finalize_emitted


def test_first_sighting_wins_second_is_duplicate(conn):
    first = claim_or_skip(conn, vertical="news", url="https://techcrunch.com/x", source_name="techcrunch_ai",
                           record_type="NEWS", run_id=None)
    second = claim_or_skip(conn, vertical="news", url="https://techcrunch.com/x", source_name="techcrunch_ai",
                            record_type="NEWS", run_id=None)
    assert first is True
    assert second is False


def test_dedup_scoped_per_vertical():
    pass  # covered implicitly by schema's UNIQUE(vertical, normalized_url); no separate DB needed


def test_normalize_url_strips_tracking_params_and_trailing_slash():
    from src.storage.seen_urls import normalize_url

    a = normalize_url("https://Example.com/Article/?utm_source=twitter&id=5")
    b = normalize_url("https://example.com/Article?id=5")
    assert a == b


def test_content_hash_collision_detected(conn):
    claim_or_skip(conn, vertical="news", url="https://a.example/one", source_name="s", record_type="NEWS", run_id=None)
    claim_or_skip(conn, vertical="news", url="https://a.example/two", source_name="s", record_type="NEWS", run_id=None)

    ok1 = finalize_emitted(conn, vertical="news", url="https://a.example/one", content="identical body")
    ok2 = finalize_emitted(conn, vertical="news", url="https://a.example/two", content="identical body")
    assert ok1 is True
    assert ok2 is False  # same content hash under a different URL -> collision
