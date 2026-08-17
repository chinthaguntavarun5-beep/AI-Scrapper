-- 0005_dedup_listing.sql
-- Cross-run deduplication and the listing-snapshot freshness heuristic.
-- Tasks: D-5, D-6.  Requirements: FR-34, FR-35, FR-37, FR-38, NFR-9, NFR-25, AC-9.

-- ---------------------------------------------------------------------------
-- seen_urls (D-5, FR-37): the cross-run dedup store, keyed on TWO independent
-- identities because there are two independent failure modes:
--   (1) normalized_url  -- the same article/job re-appears in a later feed pull
--   (2) content_hash    -- the URL is stable but the body changed, or two URLs
--                          serve identical content (syndication, canonical vs
--                          tracking variants that survived normalization)
--
-- Uniqueness is enforced by the DATABASE, never by application-side
-- check-then-insert: with N concurrent extraction workers, check-then-insert
-- has a race window and would double-emit. The claim is a single statement that
-- tells the caller atomically whether it was first (see docs/schema.md).
--
-- Scoped per vertical: an HN item can legitimately be both a job posting and a
-- startup signal, and one vertical claiming it must not blind the other.
-- ---------------------------------------------------------------------------
CREATE TABLE seen_urls (
    id             INTEGER NOT NULL PRIMARY KEY,
    vertical       TEXT NOT NULL
                       CHECK (vertical IN ('startups','products','papers','news','jobs')),
    normalized_url TEXT NOT NULL,
    -- Raw URL kept for display/debugging; identity is normalized_url only.
    url            TEXT,
    -- sha256 hex of the canonicalized extracted content. NULL until the item
    -- has actually been fetched: a URL is claimed at discovery time, its content
    -- identity only exists after extraction.
    content_hash   TEXT CHECK (content_hash IS NULL OR length(content_hash) = 64),
    record_type    TEXT CHECK (record_type IS NULL OR record_type IN
                               ('STARTUP','PRODUCT','RESEARCH_PAPER','JOB','NEWS')),
    source_name    TEXT,
    -- Whether the item that claimed this key was actually emitted, dropped by
    -- the 24h filter, or quarantined -- so a later run does not re-attempt work
    -- that is known to be stale (FR-36/FR-38).
    disposition    TEXT NOT NULL DEFAULT 'claimed'
                       CHECK (disposition IN ('claimed','emitted','dropped_stale','quarantined')),
    first_seen_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    last_seen_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    seen_count     INTEGER NOT NULL DEFAULT 1 CHECK (seen_count >= 1),
    run_id         TEXT,

    -- DEDUP KEY 1: normalized URL, per vertical.
    UNIQUE (vertical, normalized_url)
) STRICT;

-- DEDUP KEY 2: content hash, per vertical. Partial so that the many rows still
-- awaiting extraction (content_hash IS NULL) do not collide with each other.
-- Postgres supports this identical partial unique index.
CREATE UNIQUE INDEX ux_seen_urls_content
    ON seen_urls (vertical, content_hash)
    WHERE content_hash IS NOT NULL;

-- Reporting: how much did dedup actually suppress this run (FR-77 items_deduped).
CREATE INDEX idx_seen_urls_disposition ON seen_urls (vertical, disposition, last_seen_at DESC);

-- ---------------------------------------------------------------------------
-- listing_crawl / listing_snapshot (D-6, FR-34): the documented heuristic
-- fallback for sources that publish no reliable date. "Absent from the last
-- COMPLETED crawl of this listing page" is the proxy for "new"; a record dated
-- that way carries date_confidence='heuristic' (FR-35).
--
-- Only a crawl with status='completed' is a valid baseline. An aborted or
-- in-flight crawl saw only part of the listing, so treating it as a baseline
-- would mark every unseen-because-not-yet-scrolled item as "new" -- exactly the
-- false-positive class the requirement calls out.
-- ---------------------------------------------------------------------------
CREATE TABLE listing_crawl (
    id           INTEGER NOT NULL PRIMARY KEY,
    vertical     TEXT NOT NULL
                     CHECK (vertical IN ('startups','products','papers','news','jobs')),
    source_name  TEXT NOT NULL,
    listing_url  TEXT NOT NULL
                     CHECK (listing_url LIKE 'http://%' OR listing_url LIKE 'https://%'),
    status       TEXT NOT NULL DEFAULT 'in_progress'
                     CHECK (status IN ('in_progress','completed','aborted')),
    item_count   INTEGER NOT NULL DEFAULT 0 CHECK (item_count >= 0),
    started_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    completed_at TEXT,
    run_id       TEXT,
    error        TEXT,
    -- A crawl is only a baseline once it says so, with a time.
    CHECK (status <> 'completed' OR completed_at IS NOT NULL),
    CHECK (status <> 'aborted'   OR completed_at IS NOT NULL)
) STRICT;

-- The baseline lookup: "the most recent COMPLETED crawl of this listing URL".
-- Partial index so aborted/in-flight crawls are not even visited.
CREATE INDEX idx_listing_crawl_baseline
    ON listing_crawl (listing_url, completed_at DESC)
    WHERE status = 'completed';

CREATE INDEX idx_listing_crawl_source ON listing_crawl (source_name, started_at DESC);

CREATE TABLE listing_snapshot (
    crawl_id       INTEGER NOT NULL
                       REFERENCES listing_crawl (id) ON DELETE CASCADE,
    normalized_url TEXT NOT NULL,
    item_url       TEXT NOT NULL
                       CHECK (item_url LIKE 'http://%' OR item_url LIKE 'https://%'),
    position       INTEGER,     -- rank on the listing page, when meaningful
    title          TEXT,
    observed_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    -- One row per item per crawl; re-observing an item within one crawl is a
    -- no-op (INSERT ... ON CONFLICT DO NOTHING).
    PRIMARY KEY (crawl_id, normalized_url)
) STRICT;

-- "Was this URL present in crawl X?" -- the anti-join that drives the heuristic.
CREATE INDEX idx_listing_snapshot_url ON listing_snapshot (normalized_url);
