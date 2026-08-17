-- 0006_telemetry_and_views.sql
-- Entity mapping log (a graded deliverable tab), LLM telemetry, block incidents,
-- and the reporting views the dashboard reads.
-- Tasks: D-9, D-10, D-11, D-14.
-- Requirements: FR-6, FR-43, FR-44, FR-49, FR-54, FR-55, FR-67, FR-68, FR-69,
--               FR-78, FR-79, FR-80, AC-6, AC-7, AC-10, AC-11.

-- ---------------------------------------------------------------------------
-- entity_mapping_log (D-9, FR-54): NOT a debug log. This table IS the graded
-- "Entity Mapping Log" tab and the FR-80 UI viewer. It is therefore denormalized
-- on purpose: canonical_name is stored as text, not only as a foreign key, so an
-- export is a straight
--     SELECT raw_string, canonical_name, method, confidence,
--            record_type, source_url, decided_at
--       FROM entity_mapping_log ORDER BY decided_at;
-- with no join and nothing to reconstruct. (Columns per PRD OQ-6 default.)
--
-- EVERY decision is logged, including unresolved ones (FR-6/FR-53): the absence
-- of a merge is exactly as auditable as a merge.
-- ---------------------------------------------------------------------------
CREATE TABLE entity_mapping_log (
    id             INTEGER NOT NULL PRIMARY KEY,
    raw_string     TEXT NOT NULL,
    canonical_name TEXT,                 -- NULL iff method='unresolved'
    method         TEXT NOT NULL CHECK (method IN ('exact','fuzzy','unresolved')),
    confidence     REAL NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    record_type    TEXT NOT NULL
                       CHECK (record_type IN
                              ('STARTUP','PRODUCT','RESEARCH_PAPER','JOB','NEWS')),
    -- The traceable URL of the record whose field was being resolved. Lets a
    -- reviewer jump from a questionable merge straight to the page it came from.
    source_url     TEXT NOT NULL,
    decided_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),

    -- Audit columns beyond the exported seven (not part of the tab):
    entity_id      INTEGER REFERENCES canonical_entity (id) ON DELETE SET NULL,
    matched_key    TEXT,     -- the canonical name or alias that actually matched
    threshold      REAL,     -- the FR-52 threshold in force for this decision
    field_name     TEXT,     -- 'entityName' | 'startupName' | 'company' (FR-55)
    run_id         TEXT,

    -- An unresolved decision resolves to nothing, and a resolved one must name
    -- what it resolved to. This is FR-6 at the storage layer: there is no way to
    -- record a merge without recording what was merged into.
    CHECK ((method = 'unresolved') = (canonical_name IS NULL)),
    CHECK (method <> 'exact' OR confidence = 1.0)
) STRICT;

-- FR-80: filter by method and by confidence range; AC-10 evidence pull.
CREATE INDEX idx_entity_map_method     ON entity_mapping_log (method, confidence DESC);
CREATE INDEX idx_entity_map_confidence ON entity_mapping_log (confidence);
CREATE INDEX idx_entity_map_time       ON entity_mapping_log (decided_at DESC);
CREATE INDEX idx_entity_map_raw        ON entity_mapping_log (raw_string);

-- ---------------------------------------------------------------------------
-- llm_call (D-10, FR-49): per-CALL event rows, one per provider attempt.
--
-- Decision: event table + aggregate VIEW, not stored counters. AC-6 and AC-7
-- require that an individual fall-through (rung N -> N+1) and an individual
-- 413/truncation event be pullable as evidence, which pre-aggregated counters
-- destroy. The FR-78 dashboard and the architecture doc's numbers both read the
-- llm_rung_counter view below, so there is exactly one source of truth and the
-- two can never disagree.
--
-- NFR-21: no API key, token, or Authorization header is ever written here.
-- FR-2: no prompt text containing a source URL is stored; source_url is carried
-- as its own column, stamped by the caller.
-- ---------------------------------------------------------------------------
CREATE TABLE llm_call (
    id               INTEGER NOT NULL PRIMARY KEY,
    run_id           TEXT NOT NULL,
    -- Position in the LLM_CHAIN as parsed at orchestrator init (FR-41), 0-based.
    rung_index       INTEGER NOT NULL CHECK (rung_index >= 0),
    chain_spec       TEXT NOT NULL,      -- e.g. 'gemini:gemini-2.5-flash'
    provider         TEXT NOT NULL,      -- 'gemini' | 'groq' | 'openrouter' | ...
    model            TEXT NOT NULL,
    target_schema    TEXT NOT NULL
                         CHECK (target_schema IN
                                ('STARTUP','PRODUCT','RESEARCH_PAPER','JOB','NEWS')),
    -- Retry number WITHIN this rung (FR-43 backoff loop), 1-based.
    attempt          INTEGER NOT NULL DEFAULT 1 CHECK (attempt >= 1),

    outcome          TEXT NOT NULL CHECK (outcome IN (
                         'success',              -- validated against the schema
                         'rate_limited',         -- 429 (FR-43)
                         'context_overflow',     -- 413 / over context limit (FR-44)
                         'validation_rejected',  -- parsed, failed the schema (FR-5)
                         'provider_error',
                         'timeout',
                         'skipped')),            -- no credential for this rung
    http_status      INTEGER,
    -- 1 when this attempt handed the record to the next rung (AC-6 evidence).
    fell_through     INTEGER NOT NULL DEFAULT 0 CHECK (fell_through IN (0,1)),
    next_rung_index  INTEGER,
    -- 1 when FR-44 priority truncation was applied before the call (AC-7).
    truncated        INTEGER NOT NULL DEFAULT 0 CHECK (truncated IN (0,1)),

    input_chars      INTEGER,
    input_tokens_est INTEGER,
    output_chars     INTEGER,
    context_limit    INTEGER,
    -- JSON: what FR-44 stripping/priority-truncation actually did, so AC-7 can
    -- be written up from one row.
    truncation_meta  TEXT,
    latency_ms       INTEGER,
    backoff_ms       INTEGER,           -- delay applied before this attempt
    error_detail     TEXT,

    source_url       TEXT,              -- record being extracted, if any
    raw_document_id  INTEGER REFERENCES raw_document (id) ON DELETE SET NULL,
    started_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),

    CHECK (fell_through = 0 OR outcome <> 'success'),
    CHECK (fell_through = 0 OR next_rung_index IS NOT NULL)
) STRICT;

-- The FR-78 aggregate: counters per run, in chain/rung order.
CREATE INDEX idx_llm_call_run_rung ON llm_call (run_id, rung_index, outcome);
-- AC-6 evidence: "show me a real fall-through".
CREATE INDEX idx_llm_call_fallthrough ON llm_call (run_id, started_at DESC)
    WHERE fell_through = 1;
-- AC-7 evidence: "show me a real 413/truncation".
CREATE INDEX idx_llm_call_truncated ON llm_call (run_id, started_at DESC)
    WHERE truncated = 1;
CREATE INDEX idx_llm_call_time ON llm_call (started_at DESC);

-- ---------------------------------------------------------------------------
-- block_incident (D-11, FR-67/FR-68, AC-11): concrete evidence of one real
-- observed block. A single row must contain enough to write the incident up
-- without consulting logs.
-- ---------------------------------------------------------------------------
CREATE TABLE block_incident (
    id                 INTEGER NOT NULL PRIMARY KEY,
    source_name        TEXT NOT NULL,
    vertical           TEXT,
    url                TEXT NOT NULL,
    request_method     TEXT NOT NULL DEFAULT 'GET',
    -- JSON; NFR-21: redacted of any credential before insert.
    request_headers    TEXT,
    fetch_method       TEXT NOT NULL DEFAULT 'httpx'
                           CHECK (fetch_method IN ('httpx','playwright','api','feed')),
    http_status        INTEGER,
    response_headers   TEXT,          -- JSON: Server, cf-ray, Retry-After, ...
    -- The captured body, TEXT so a full WAF challenge page fits verbatim. Stored
    -- inline: incidents are rare and the whole point is that the evidence is in
    -- the row. body_truncated=1 if the backend capped an extreme body.
    response_body      TEXT,
    body_bytes         INTEGER,
    body_truncated     INTEGER NOT NULL DEFAULT 0 CHECK (body_truncated IN (0,1)),
    block_signal       TEXT NOT NULL CHECK (block_signal IN (
                           'http_403','http_429','captcha','waf_challenge',
                           'tls_fingerprint','empty_body','timeout','connection_refused','other')),
    what_was_attempted TEXT NOT NULL,   -- narrative: UA rotation, Playwright, ...
    outcome            TEXT NOT NULL,   -- what the pipeline did next (FR-69)
    mitigation_note    TEXT,            -- what production would do (NG-1)
    run_id             TEXT,
    occurred_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
) STRICT;

CREATE INDEX idx_block_incident_source ON block_incident (source_name, occurred_at DESC);
CREATE INDEX idx_block_incident_time   ON block_incident (occurred_at DESC);

-- ===========================================================================
-- REPORTING VIEWS (D-14) -- the dashboard reads these so no aggregation logic
-- lives in application code, and the architecture doc quotes the same numbers.
-- ===========================================================================

-- FR-79: work-queue depth by vertical and state, with leased-but-expired broken
-- out as its own bucket. Served by idx_work_queue_depth.
CREATE VIEW work_queue_depth AS
    SELECT vertical,
           state,
           COUNT(*) AS n,
           SUM(CASE WHEN state = 'in_progress'
                     AND leased_until < strftime('%Y-%m-%dT%H:%M:%fZ','now')
                    THEN 1 ELSE 0 END) AS n_lease_expired
      FROM work_queue
     GROUP BY vertical, state;

-- FR-78 / FR-88 §10.2: per-run, per-rung LLM counters in chain order.
CREATE VIEW llm_rung_counter AS
    SELECT run_id,
           rung_index,
           chain_spec,
           provider,
           model,
           COUNT(*)                                                       AS attempts,
           SUM(CASE WHEN outcome = 'success'             THEN 1 ELSE 0 END) AS successes,
           SUM(CASE WHEN outcome = 'rate_limited'        THEN 1 ELSE 0 END) AS rate_limited_429,
           SUM(CASE WHEN outcome = 'context_overflow'    THEN 1 ELSE 0 END) AS context_overflow_413,
           SUM(CASE WHEN truncated = 1                   THEN 1 ELSE 0 END) AS truncations,
           SUM(CASE WHEN outcome = 'validation_rejected' THEN 1 ELSE 0 END) AS validation_rejections,
           SUM(CASE WHEN outcome = 'provider_error'      THEN 1 ELSE 0 END) AS provider_errors,
           SUM(CASE WHEN outcome = 'timeout'             THEN 1 ELSE 0 END) AS timeouts,
           SUM(fell_through)                                              AS fall_throughs,
           MIN(started_at)                                                AS first_call_at,
           MAX(started_at)                                                AS last_call_at
      FROM llm_call
     GROUP BY run_id, rung_index, chain_spec, provider, model;

-- FR-82: quarantine counts by reason and record type for the UI badge and the
-- README's honest totals.
CREATE VIEW quarantine_summary AS
    SELECT reason,
           intended_record_type,
           source_name,
           COUNT(*) AS n,
           MAX(quarantined_at) AS last_at
      FROM quarantine
     GROUP BY reason, intended_record_type, source_name;
