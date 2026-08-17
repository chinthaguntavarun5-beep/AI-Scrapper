-- 0002_work_queue.sql
-- The two-stage work queue: the ONLY connection between URL discovery and page
-- extraction (D-3).  Requirements: FR-4, FR-22, FR-23, FR-25, FR-79,
--                                  NFR-5, NFR-6, NFR-9, AC-5.
--
-- Discovery workers only INSERT. Extraction workers only lease/UPDATE.
-- Scaling either stage is a config change (DISCOVERY_WORKERS /
-- EXTRACTION_WORKERS), never a code change.
--
-- STATE MACHINE (full protocol documented in docs/schema.md):
--
--     (enqueue)                claim              complete
--        |                       |                    |
--        v      lease acquired   v    work succeeds    v
--     pending -----------------> in_progress --------> done
--        ^                       |  |
--        |   lease expired /     |  |  work failed, attempts < max_attempts
--        +---- released ---------+  |
--        |                          |
--        |                          |  work failed, attempts >= max_attempts
--        |                          v
--        |                       failed
--        +---- requeue (operator, FR: dashboard requeue of failed) ----+
--
-- The claim is a SINGLE atomic UPDATE ... WHERE id = (SELECT ... LIMIT 1)
-- RETURNING ... . SQLite serializes writers, so two workers can never take the
-- same row; the same statement in Postgres becomes
--     ... WHERE id = (SELECT id ... FOR UPDATE SKIP LOCKED LIMIT 1) ...
-- with no other change (see docs/schema.md, Postgres notes).

CREATE TABLE work_queue (
    id            INTEGER NOT NULL PRIMARY KEY,

    vertical      TEXT NOT NULL
                      CHECK (vertical IN ('startups','products','papers','news','jobs')),
    source_name   TEXT NOT NULL,
    -- The URL to fetch. FR-1's traceability starts here: nothing that is not an
    -- http(s) URL may ever enter the queue.
    url           TEXT NOT NULL
                      CHECK (url LIKE 'http://%' OR url LIKE 'https://%'),
    -- Normalized form of `url` (lowercased scheme+host, tracking params removed,
    -- fragment dropped). Computed by the backend's URL normalizer, the SAME one
    -- that feeds seen_urls, so the two stores agree on identity.
    normalized_url TEXT NOT NULL,

    state         TEXT NOT NULL DEFAULT 'pending'
                      CHECK (state IN ('pending','in_progress','done','failed')),
    -- Higher runs first. Lets a source be drained ahead of others without a
    -- code change (e.g. finish YC detail pages before the HN fallback).
    priority      INTEGER NOT NULL DEFAULT 0,

    -- Lease fields. Deliberately a lease, not a boolean in_progress flag: a
    -- crashed worker's rows expire and are reaped rather than stranded (UF-9).
    lease_owner   TEXT,          -- "<host>:<pid>:<worker-index>"
    leased_until  TEXT,          -- UTC ISO-8601; NULL unless state='in_progress'
    last_lease_owner TEXT,       -- retained after completion for forensics

    attempts      INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts  INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts >= 1),
    last_error    TEXT,

    -- Optional JSON hint produced by discovery (e.g. listing title, feed GUID,
    -- HF daily_papers record). Extraction may use it, but must never treat it
    -- as a substitute for fetching the page.
    payload       TEXT,

    run_id        TEXT,          -- advisory: run that enqueued this row
    enqueued_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    completed_at  TEXT,

    -- IDEMPOTENT ENQUEUE (D-3 acceptance (c)): discovery workers may enqueue
    -- blindly; a repeat enqueue of a known URL for the same vertical is a
    -- no-op via INSERT ... ON CONFLICT DO NOTHING/DO UPDATE. Scoped per
    -- vertical because the same URL can legitimately be work for two verticals
    -- (an HN item is both a job posting and a startup signal).
    UNIQUE (vertical, normalized_url),

    -- Lease/state coherence. in_progress REQUIRES a live lease; pending must
    -- carry no lease at all, so a reaped row is unambiguously free.
    CHECK (state <> 'in_progress' OR (lease_owner IS NOT NULL AND leased_until IS NOT NULL)),
    CHECK (state <> 'pending'     OR (lease_owner IS NULL     AND leased_until IS NULL)),
    CHECK (state NOT IN ('done','failed') OR completed_at IS NOT NULL)
) STRICT;

-- INDEX 1 — the claim hot path. Partial index over pending rows only, so the
-- index stays small no matter how many done rows accumulate (this is what keeps
-- the claim O(log n) at 500k+ rows, NFR-5). Column order matches the claim
-- statement's WHERE + ORDER BY exactly: filter on vertical, order by priority
-- desc then FIFO by enqueue time.
CREATE INDEX idx_work_queue_claim
    ON work_queue (vertical, priority DESC, enqueued_at)
    WHERE state = 'pending';

-- INDEX 2 — the reaper scan. Partial index over leased rows only; the reaper
-- asks "which leases expired before now?" and this answers it as a range scan
-- with no table access for the filter (D-3 acceptance (b)).
CREATE INDEX idx_work_queue_expired_lease
    ON work_queue (leased_until)
    WHERE state = 'in_progress';

-- INDEX 3 — FR-79 queue depth by state and by vertical, INCLUDING
-- leased-but-expired, from a single indexed GROUP BY (D-3 acceptance (d)).
-- leased_until is carried in the index so the expired bucket is computed
-- without touching the table.
CREATE INDEX idx_work_queue_depth
    ON work_queue (vertical, state, leased_until);

-- INDEX 4 — per-source progress and the "requeue this source's failures"
-- operator action.
CREATE INDEX idx_work_queue_source
    ON work_queue (source_name, state);

-- ---------------------------------------------------------------------------
-- Guard: enforce the legal state transitions of the machine above at the
-- storage layer, so a buggy worker cannot resurrect a done row or hand a
-- pending row straight to 'done' without a lease.
-- Legal: pending->in_progress, in_progress->{done,failed,pending},
--        failed->pending (operator requeue), plus same-state updates
--        (lease renewal / heartbeat).
-- Postgres equivalent: the same logic in a BEFORE UPDATE trigger function.
-- ---------------------------------------------------------------------------
CREATE TRIGGER work_queue_legal_transition
BEFORE UPDATE OF state ON work_queue
FOR EACH ROW
WHEN OLD.state <> NEW.state
     AND NOT (
         (OLD.state = 'pending'     AND NEW.state = 'in_progress') OR
         (OLD.state = 'in_progress' AND NEW.state IN ('done','failed','pending')) OR
         (OLD.state = 'failed'      AND NEW.state = 'pending')
     )
BEGIN
    SELECT RAISE(ABORT, 'work_queue: illegal state transition');
END;
