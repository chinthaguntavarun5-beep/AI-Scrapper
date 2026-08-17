"""B-20/AC-15: table-driven date_parser tests -- every branch, incl. 24h UTC boundary."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from src.freshness.date_parser import (
    parse_date, parse_iso8601, parse_meta_tags, parse_relative, parse_unix_epoch,
)
from src.freshness.window import is_within_24h

SCRAPED_AT = datetime(2026, 8, 16, 12, 0, 0, tzinfo=timezone.utc)


def test_iso8601_z():
    r = parse_iso8601("2026-08-16T10:00:00Z")
    assert r is not None and r.confidence == "confirmed" and r.branch == "iso8601"
    assert r.dt == datetime(2026, 8, 16, 10, 0, 0, tzinfo=timezone.utc)


def test_iso8601_offset():
    r = parse_iso8601("2026-08-16T10:00:00+02:00")
    assert r is not None
    assert r.dt == datetime(2026, 8, 16, 8, 0, 0, tzinfo=timezone.utc)


def test_rfc2822():
    r = parse_date("Sun, 16 Aug 2026 10:00:00 GMT", scraped_at=SCRAPED_AT)
    assert r is not None and r.branch == "rfc2822"


def test_unix_epoch_seconds():
    ts = int(SCRAPED_AT.timestamp()) - 3600
    r = parse_unix_epoch(ts)
    assert r is not None and r.branch == "unix_epoch"
    assert abs((r.dt - (SCRAPED_AT - timedelta(hours=1))).total_seconds()) < 2


def test_unix_epoch_milliseconds():
    ts_ms = int(SCRAPED_AT.timestamp() * 1000) - 3600_000
    r = parse_unix_epoch(ts_ms)
    assert r is not None
    assert abs((r.dt - (SCRAPED_AT - timedelta(hours=1))).total_seconds()) < 2


def test_relative_hours_ago():
    r = parse_relative("2 hours ago", scraped_at=SCRAPED_AT)
    assert r is not None
    assert r.dt == SCRAPED_AT - timedelta(hours=2)


def test_relative_days_ago():
    r = parse_relative("3d ago", scraped_at=SCRAPED_AT)
    assert r.dt == SCRAPED_AT - timedelta(days=3)


def test_relative_just_now():
    r = parse_relative("just now", scraped_at=SCRAPED_AT)
    assert r.dt == SCRAPED_AT


def test_relative_yesterday():
    r = parse_relative("yesterday", scraped_at=SCRAPED_AT)
    assert r.dt == SCRAPED_AT - timedelta(days=1)


def test_meta_tag_article_published_time():
    r = parse_meta_tags({"article:published_time": "2026-08-16T09:00:00Z"})
    assert r is not None and r.branch == "meta:article:published_time"


def test_unified_entry_point_dispatches_correctly():
    assert parse_date("2026-08-16T10:00:00Z", scraped_at=SCRAPED_AT).branch == "iso8601"
    assert parse_date(1755338400, scraped_at=SCRAPED_AT).branch == "unix_epoch"
    assert parse_date("2 hours ago", scraped_at=SCRAPED_AT).branch == "relative"
    assert parse_date(None, scraped_at=SCRAPED_AT, meta={"date": "2026-08-16T09:00:00Z"}) is not None
    assert parse_date("complete nonsense", scraped_at=SCRAPED_AT) is None


# --- 24h UTC boundary (AC-15) ---
def test_24h_boundary_exactly_within():
    dt = SCRAPED_AT - timedelta(hours=23, minutes=59)
    assert is_within_24h(dt, scraped_at=SCRAPED_AT) is True


def test_24h_boundary_exactly_at_edge():
    dt = SCRAPED_AT - timedelta(hours=24)
    assert is_within_24h(dt, scraped_at=SCRAPED_AT) is True


def test_24h_boundary_just_outside():
    dt = SCRAPED_AT - timedelta(hours=24, minutes=1)
    assert is_within_24h(dt, scraped_at=SCRAPED_AT) is False


def test_24h_boundary_future_date_rejected():
    dt = SCRAPED_AT + timedelta(hours=1)
    assert is_within_24h(dt, scraped_at=SCRAPED_AT) is False
