-- 0003_raw_records_quarantine.sql
-- Raw payload storage, the five record tables (mirroring the FR-56 Pydantic
-- models 1:1), and the quarantine table.
-- Tasks: D-2, D-7, D-8.  Requirements: FR-1, FR-36, FR-37, FR-44, FR-56, FR-57,
--        FR-58, FR-59, FR-60, FR-68, FR-82, FR-96..FR-101, NFR-25, NFR-26, AC-3.
--
-- COLUMN NAMING: the record tables use the EXACT field names of FR-56, including
-- camelCase (schemaVersion, recordType, entityName, employeeCount, collectedAt,
-- startupName, pricingModel). Field names are contractual (FR-56). SQLite
-- identifiers are case-insensitive; Postgres folds unquoted identifiers to lower
-- case, so the port must quote them (see docs/schema.md, Postgres notes).

-- ---------------------------------------------------------------------------
-- raw_document (D-7, FR-60): the exact bytes a record was derived from, stored
-- OUTSIDE the record tables so that (a) re-extraction never re-fetches and
-- (b) a multi-hundred-KB HTML body never sits on a page the record-table scans
-- have to walk.
--
-- Storage strategy (documented per D-7):
--   storage='inline' -> body holds the payload. Default for bodies below
--                       RAW_INLINE_MAX_BYTES (default 1 MiB).
--   storage='file'   -> body_path holds a path relative to the raw-document
--                       root; the file holds the payload. For anything larger.
-- SQLite keeps large TEXT values on overflow pages linked from the row, so
-- inline storage costs nothing to queries that do not SELECT body.
-- ---------------------------------------------------------------------------
CREATE TABLE raw_document (
    id               INTEGER NOT NULL PRIMARY KEY,
    url              TEXT NOT NULL
                         CHECK (url LIKE 'http://%' OR url LIKE 'https://%'),
    normalized_url   TEXT NOT NULL,
    vertical         TEXT
                         CHECK (vertical IS NULL OR vertical IN
                                ('startups','products','papers','news','jobs')),
    source_name      TEXT NOT NULL,
    run_id           TEXT,

    fetch_method     TEXT NOT NULL DEFAULT 'httpx'
                         CHECK (fetch_method IN ('httpx','playwright','api','feed')),
    http_status      INTEGER,
    content_type     TEXT,
    request_headers  TEXT,        -- JSON; NFR-21: never contains Authorization
    response_headers TEXT,        -- JSON
    fetched_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),

    content_hash     TEXT NOT NULL,   -- sha256 hex of the canonicalized body
    byte_size        INTEGER NOT NULL CHECK (byte_size >= 0),
    storage          TEXT NOT NULL CHECK (storage IN ('inline','file')),
    body             TEXT,            -- storage='inline'
    body_path        TEXT,            -- storage='file'

    -- Extraction metadata (FR-44, FR-60): what the boilerplate stripper and the
    -- extractor did to these bytes, so a re-extraction is reproducible.
    extractor_name    TEXT,
    extractor_version TEXT,
    extraction_meta   TEXT,           -- JSON: stripped_chars, est_tokens,
                                      -- truncated, sections_kept, selectors used
    UNIQUE (normalized_url, content_hash),
    CHECK ((storage = 'inline') = (body IS NOT NULL)),
    CHECK ((storage = 'file')   = (body_path IS NOT NULL))
) STRICT;

-- Re-extraction path: "give me the newest raw payload for this URL" (FR-60).
CREATE INDEX idx_raw_document_url ON raw_document (normalized_url, fetched_at DESC);
-- Evidence lookups and per-source raw volume.
CREATE INDEX idx_raw_document_source ON raw_document (source_name, fetched_at DESC);

-- ===========================================================================
-- THE FIVE RECORD TABLES (D-2)
--
-- Every one carries the FR-1 traceability CHECK on its traceable URL column.
-- This is enforcement layer 1 of 3 (layer 2 = src/validation/source_url_gate.py,
-- layer 3 = the zero-violations test). The constraint is stronger than the
-- literal FR-1 text (LIKE 'http%'), which it subsumes: it additionally rejects
-- 'httpfoo://', placeholder hosts, embedded whitespace, and stub-length values.
-- ===========================================================================

-- --------------------------------------------------------------------------
-- startup  (FR-56 Startup)
-- --------------------------------------------------------------------------
CREATE TABLE startup (
    id              INTEGER NOT NULL PRIMARY KEY,
    schemaVersion   TEXT NOT NULL DEFAULT '1.0',
    recordType      TEXT NOT NULL DEFAULT 'STARTUP' CHECK (recordType = 'STARTUP'),
    source_name     TEXT NOT NULL,
    source_url      TEXT NOT NULL,
    entityName      TEXT NOT NULL CHECK (length(trim(entityName)) > 0),
    employeeCount   INTEGER,
    collectedAt     TEXT NOT NULL,

    -- Provenance columns (outside the FR-56 model, nullable/defaulted):
    raw_document_id INTEGER REFERENCES raw_document (id) ON DELETE SET NULL,
    run_id          TEXT,
    entity_id       INTEGER REFERENCES canonical_entity (id) ON DELETE SET NULL,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),

    UNIQUE (source_url),          -- idempotent upsert key (NFR-9)
    CHECK (employeeCount IS NULL OR employeeCount >= 0),
    -- FR-1 TRACEABILITY INVARIANT
    CHECK (source_url LIKE 'http://%' OR source_url LIKE 'https://%'),
    CHECK (length(source_url) >= 11),
    CHECK (source_url NOT LIKE '% %'),
    CHECK (source_url NOT LIKE '%example.com%'
           AND source_url NOT LIKE '%example.org%'
           AND source_url NOT LIKE '%example.net%'
           AND source_url NOT LIKE '%localhost%')
) STRICT;

CREATE INDEX idx_startup_explorer ON startup (collectedAt DESC);
CREATE INDEX idx_startup_source   ON startup (source_name, collectedAt DESC);
CREATE INDEX idx_startup_entity   ON startup (entityName);

-- --------------------------------------------------------------------------
-- product  (FR-56 Product, with the D-11 deviations)
-- --------------------------------------------------------------------------
CREATE TABLE product (
    id              INTEGER NOT NULL PRIMARY KEY,
    schemaVersion   TEXT NOT NULL DEFAULT '1.0',
    recordType      TEXT NOT NULL DEFAULT 'PRODUCT' CHECK (recordType = 'PRODUCT'),
    source_name     TEXT NOT NULL,
    source_url      TEXT NOT NULL,
    startupName     TEXT NOT NULL CHECK (length(trim(startupName)) > 0),
    -- Caller-stamped, never LLM-produced (FR-96). UNKNOWN added by FR-99/D-11.
    pricingModel    TEXT NOT NULL
                        CHECK (pricingModel IN ('FREE','FREEMIUM','PAID','ENTERPRISE','UNKNOWN')),
    -- FR-98: 'stated' | 'derived:<rule-id>' | 'unknown'
    pricing_source  TEXT NOT NULL
                        CHECK (pricing_source = 'stated'
                               OR pricing_source = 'unknown'
                               OR pricing_source LIKE 'derived:PR-%'),
    collectedAt     TEXT NOT NULL,

    raw_document_id INTEGER REFERENCES raw_document (id) ON DELETE SET NULL,
    run_id          TEXT,
    entity_id       INTEGER REFERENCES canonical_entity (id) ON DELETE SET NULL,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),

    UNIQUE (source_url),
    -- AC-16 invariant, read straight off the FR-97 rule table: a tier is
    -- UNKNOWN if and only if no rule supplied a signal (PR-4/PR-6 -> 'unknown').
    -- Every other rule row (PR-1 stated, PR-2/PR-3/PR-5 derived) yields a
    -- concrete tier. This makes "UNKNOWN with a claimed derivation" and
    -- "a concrete tier with no provenance" both unstorable.
    CHECK ((pricingModel = 'UNKNOWN') = (pricing_source = 'unknown')),
    -- FR-1 TRACEABILITY INVARIANT
    CHECK (source_url LIKE 'http://%' OR source_url LIKE 'https://%'),
    CHECK (length(source_url) >= 11),
    CHECK (source_url NOT LIKE '% %'),
    CHECK (source_url NOT LIKE '%example.com%'
           AND source_url NOT LIKE '%example.org%'
           AND source_url NOT LIKE '%example.net%'
           AND source_url NOT LIKE '%localhost%')
) STRICT;

CREATE INDEX idx_product_explorer ON product (collectedAt DESC);
CREATE INDEX idx_product_source   ON product (source_name, collectedAt DESC);
-- FR-101: the explorer filters the Products table by pricing_source.
CREATE INDEX idx_product_pricing  ON product (pricing_source, pricingModel);
CREATE INDEX idx_product_startup  ON product (startupName);

-- --------------------------------------------------------------------------
-- research_paper  (FR-56 ResearchPaper)
-- Traceable URL is paper_url (PRD OQ-4 default: no source_url field is added).
-- No freshness window applies to papers (OQ-8) -- nothing here assumes one.
-- --------------------------------------------------------------------------
CREATE TABLE research_paper (
    id              INTEGER NOT NULL PRIMARY KEY,
    schemaVersion   TEXT NOT NULL DEFAULT '1.0',
    recordType      TEXT NOT NULL DEFAULT 'RESEARCH_PAPER'
                        CHECK (recordType = 'RESEARCH_PAPER'),
    title           TEXT NOT NULL CHECK (length(trim(title)) > 0),
    authors         TEXT NOT NULL CHECK (json_valid(authors)
                                          AND json_type(authors) = 'array'),
    paper_url       TEXT NOT NULL,
    github_url      TEXT,
    github_stars    INTEGER,
    published_date  TEXT NOT NULL,

    -- Provenance columns (outside the FR-56 model):
    source_name              TEXT,   -- 'arxiv' | 'huggingface_daily_papers'
    -- FR-18: when the live stargazers_count was read, so staleness is auditable.
    github_stars_collectedAt TEXT,
    -- FR-19: HF's cached count, kept so the live-vs-cached delta is inspectable.
    github_stars_cached      INTEGER,
    -- FR-21: a title-search match is best-effort and must never read as
    -- authoritative.
    github_match_method      TEXT
                                 CHECK (github_match_method IS NULL
                                        OR github_match_method IN
                                           ('hf_resolved','arxiv_declared','best_effort_search')),
    raw_document_id INTEGER REFERENCES raw_document (id) ON DELETE SET NULL,
    run_id          TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),

    UNIQUE (paper_url),
    CHECK (github_stars IS NULL OR github_stars >= 0),
    CHECK (github_url IS NULL
           OR github_url LIKE 'http://%' OR github_url LIKE 'https://%'),
    -- A star count without a repo, or a repo with no stated match method, is
    -- unprovenanced data (NFR-25/NFR-29).
    CHECK (github_stars IS NULL OR github_url IS NOT NULL),
    CHECK (github_url IS NULL OR github_match_method IS NOT NULL),
    -- FR-1 TRACEABILITY INVARIANT (on paper_url, per OQ-4)
    CHECK (paper_url LIKE 'http://%' OR paper_url LIKE 'https://%'),
    CHECK (length(paper_url) >= 11),
    CHECK (paper_url NOT LIKE '% %'),
    CHECK (paper_url NOT LIKE '%example.com%'
           AND paper_url NOT LIKE '%example.org%'
           AND paper_url NOT LIKE '%example.net%'
           AND paper_url NOT LIKE '%localhost%')
) STRICT;

CREATE INDEX idx_research_paper_explorer ON research_paper (published_date DESC);
CREATE INDEX idx_research_paper_source   ON research_paper (source_name, published_date DESC);
CREATE INDEX idx_research_paper_stars    ON research_paper (github_stars DESC)
    WHERE github_url IS NOT NULL;

-- --------------------------------------------------------------------------
-- job  (FR-56 Job; source_url is the deliberate D-3 addition, FR-57)
-- "date" is quoted because it collides with a type name in Postgres.
-- role_family is a free string, NOT an enum (PRD OQ-5).
-- --------------------------------------------------------------------------
CREATE TABLE job (
    id              INTEGER NOT NULL PRIMARY KEY,
    schemaVersion   TEXT NOT NULL DEFAULT '1.0',
    recordType      TEXT NOT NULL DEFAULT 'JOB' CHECK (recordType = 'JOB'),
    company         TEXT NOT NULL CHECK (length(trim(company)) > 0),
    "date"          TEXT NOT NULL,
    is_remote       INTEGER NOT NULL CHECK (is_remote IN (0,1)),
    role_family     TEXT NOT NULL,
    source_url      TEXT NOT NULL,
    date_confidence TEXT NOT NULL CHECK (date_confidence IN ('confirmed','heuristic')),

    -- Provenance columns (outside the FR-56 model):
    source_name     TEXT,        -- NFR-20: Remotive requires per-record citation
    raw_document_id INTEGER REFERENCES raw_document (id) ON DELETE SET NULL,
    run_id          TEXT,
    entity_id       INTEGER REFERENCES canonical_entity (id) ON DELETE SET NULL,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),

    UNIQUE (source_url),
    -- FR-1 TRACEABILITY INVARIANT
    CHECK (source_url LIKE 'http://%' OR source_url LIKE 'https://%'),
    CHECK (length(source_url) >= 11),
    CHECK (source_url NOT LIKE '% %'),
    CHECK (source_url NOT LIKE '%example.com%'
           AND source_url NOT LIKE '%example.org%'
           AND source_url NOT LIKE '%example.net%'
           AND source_url NOT LIKE '%localhost%')
) STRICT;

-- FR-36 freshness window queries and the explorer's default sort.
CREATE INDEX idx_job_date       ON job ("date" DESC);
CREATE INDEX idx_job_source     ON job (source_name, "date" DESC);
CREATE INDEX idx_job_confidence ON job (date_confidence);
CREATE INDEX idx_job_company    ON job (company);

-- --------------------------------------------------------------------------
-- news  (FR-56 News)
-- full_text is stored COMPLETE here (FR-59/FR-100/D-12). Export truncation is
-- export/mapping.py's job and must not be pushed into the schema.
-- --------------------------------------------------------------------------
CREATE TABLE news (
    id              INTEGER NOT NULL PRIMARY KEY,
    schemaVersion   TEXT NOT NULL DEFAULT '1.0',
    recordType      TEXT NOT NULL DEFAULT 'NEWS' CHECK (recordType = 'NEWS'),
    title           TEXT NOT NULL CHECK (length(trim(title)) > 0),
    source_url      TEXT NOT NULL,
    published_date  TEXT NOT NULL,
    date_confidence TEXT NOT NULL CHECK (date_confidence IN ('confirmed','heuristic')),
    full_text       TEXT NOT NULL CHECK (length(full_text) > 0),
    summary         TEXT,

    -- Provenance columns (outside the FR-56 model):
    source_name     TEXT,
    raw_document_id INTEGER REFERENCES raw_document (id) ON DELETE SET NULL,
    run_id          TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),

    UNIQUE (source_url),
    -- FR-1 TRACEABILITY INVARIANT
    CHECK (source_url LIKE 'http://%' OR source_url LIKE 'https://%'),
    CHECK (length(source_url) >= 11),
    CHECK (source_url NOT LIKE '% %'),
    CHECK (source_url NOT LIKE '%example.com%'
           AND source_url NOT LIKE '%example.org%'
           AND source_url NOT LIKE '%example.net%'
           AND source_url NOT LIKE '%localhost%')
) STRICT;

CREATE INDEX idx_news_published  ON news (published_date DESC);
CREATE INDEX idx_news_source     ON news (source_name, published_date DESC);
CREATE INDEX idx_news_confidence ON news (date_confidence);

-- ===========================================================================
-- quarantine (D-8, FR-1, FR-36, FR-37, FR-82, UF-11)
--
-- Holds every record the pipeline refused to emit. DELIBERATELY EXEMPT from the
-- FR-1 traceability CHECK: holding a record whose URL is empty, fake, or
-- non-http is this table's entire purpose. That exemption is not an oversight
-- (see docs/schema.md).
-- ===========================================================================
CREATE TABLE quarantine (
    id                   INTEGER NOT NULL PRIMARY KEY,
    reason               TEXT NOT NULL
                             CHECK (reason IN (
                                 'source_url_gate',     -- FR-1  failed the traceability gate
                                 'freshness_24h',       -- FR-36 outside the 24h UTC window
                                 'duplicate',           -- FR-37 already in seen_urls
                                 'schema_validation',   -- FR-5  no provider produced valid JSON
                                 'pricing_rule_missing',-- FR-97 no rule row matched the source
                                 'other')),
    detail               TEXT NOT NULL,     -- free-text diagnosis shown in the UI
    intended_record_type TEXT NOT NULL
                             CHECK (intended_record_type IN
                                    ('STARTUP','PRODUCT','RESEARCH_PAPER','JOB','NEWS')),
    -- The URL as captured. NO CHECK constraint here, by design.
    attempted_url        TEXT,
    vertical             TEXT,
    source_name          TEXT,
    -- The record as captured at the moment of rejection, as JSON. Required:
    -- a quarantined row with no payload is not evidence.
    payload              TEXT NOT NULL CHECK (json_valid(payload)),
    raw_document_id      INTEGER REFERENCES raw_document (id) ON DELETE SET NULL,
    run_id               TEXT,
    quarantined_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
) STRICT;

-- FR-82: counts by reason and by record type from one indexed query.
CREATE INDEX idx_quarantine_reason ON quarantine (reason, intended_record_type);
CREATE INDEX idx_quarantine_time   ON quarantine (quarantined_at DESC);
CREATE INDEX idx_quarantine_source ON quarantine (source_name, reason);

-- Quarantined rows are evidence that the guards work (NFR-26). They are never
-- deleted -- not by a cleanup job, not by an FK cascade, not by hand. Enforced
-- at the storage layer so "silently discarded" is impossible.
-- Postgres equivalent: a BEFORE DELETE trigger function raising an exception,
-- or REVOKE DELETE ON quarantine FROM the application role.
CREATE TRIGGER quarantine_no_delete
BEFORE DELETE ON quarantine
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT,
        'quarantine rows are retained permanently (FR-1/FR-82): deletion is forbidden');
END;
