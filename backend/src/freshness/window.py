"""
Hard 24-hour freshness filter (B-21 / FR-29, FR-36, NFR-23, NFR-24, NFR-26,
AC-8) + the listing-crawl heuristic baseline (D-6 / FR-34).

======================================================================
DECISION: the "no baseline yet" freshness-heuristic gap (flagged by the
database agent, resolved here rather than worked around).
======================================================================
`listing_snapshot`/`listing_crawl` back the heuristic "not seen in the last
completed crawl of this listing => new". schema.md S5.2 is explicit: "no
baseline yet" must NOT be treated as a freshness signal, because every item
in a source's first-ever crawl would look "new" by that heuristic, which is
a false-positive class, not evidence of freshness.

Resolution implemented here: `heuristic_baseline_available()` checks
whether a `completed` `listing_crawl` row for this listing_url EXISTS with
`id < this_crawl_id`. If it does not (this is genuinely the source's first
crawl, or the operator is running for the first time), the heuristic path
is DISABLED for that listing on that run -- `date_confidence='heuristic'`
records are never produced from it. Concretely:

  - Sources with an EXPLICIT date signal (Remotive ISO, Arbeitnow epoch,
    Jobicy ISO+offset, HN Algolia created_at, RSS pubDate/meta tags) are
    completely unaffected: they never touch the heuristic branch at all.
  - Sources that would ONLY be able to date an item via "new in this
    listing vs. the last completed crawl" (i.e. no explicit timestamp on
    the page/API at all) are, on a first-ever crawl, WITHHELD from the 24h
    freshness path entirely: `passes_24h_filter()` returns False for them
    and the caller quarantines with reason='freshness_24h', detail noting
    "no prior completed-crawl baseline; heuristic withheld". They become
    eligible on the SECOND completed crawl of that listing_url onward, once
    a genuine baseline exists.
  - This means a literal first-ever run of such a source can legitimately
    emit zero heuristically-dated records -- exactly like We Work Remotely
    emitting zero under staleness (FR-29): an honest zero, not silently
    padded, and reported as such in source_status (B-35).

None of the five committed news/job sources actually require this branch in
practice (all nine explicit-date parsers in date_parser.py cover them), so
this gap is inert for the confirmed-live source set, but the mechanism
exists and is enforced for any future listing-only source.
======================================================================
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone


def is_within_24h(dt: datetime, *, scraped_at: datetime) -> bool:
    """FR-36: fresh means within 24h of scrape time (A-7), all comparisons UTC."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    if scraped_at.tzinfo is None:
        scraped_at = scraped_at.replace(tzinfo=timezone.utc)
    return (scraped_at - dt) <= timedelta(hours=24) and dt <= scraped_at + timedelta(minutes=5)


def heuristic_baseline_available(conn: sqlite3.Connection, *, listing_url: str, this_crawl_id: int) -> bool:
    """True iff a prior COMPLETED crawl of this listing exists (schema.md S5.2)."""
    row = conn.execute(
        """
        SELECT id FROM listing_crawl
         WHERE listing_url = ? AND status = 'completed' AND id < ?
         ORDER BY completed_at DESC, id DESC LIMIT 1
        """,
        (listing_url, this_crawl_id),
    ).fetchone()
    return row is not None


def new_since_last_completed_crawl(conn: sqlite3.Connection, *, listing_url: str, this_crawl_id: int) -> list[sqlite3.Row]:
    """schema.md S5.2 query, verbatim. Only meaningful when heuristic_baseline_available() is True."""
    return conn.execute(
        """
        SELECT s.normalized_url, s.item_url
          FROM listing_snapshot s
         WHERE s.crawl_id = :this_crawl
           AND s.normalized_url NOT IN (
               SELECT p.normalized_url FROM listing_snapshot p
                WHERE p.crawl_id = (SELECT id FROM listing_crawl
                                     WHERE listing_url = :listing_url
                                       AND status = 'completed'
                                       AND id < :this_crawl
                                     ORDER BY completed_at DESC, id DESC
                                     LIMIT 1))
        """,
        {"this_crawl": this_crawl_id, "listing_url": listing_url},
    ).fetchall()
