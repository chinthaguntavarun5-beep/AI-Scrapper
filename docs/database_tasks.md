# Database Tasks

> Source: `docs/prd.md` (FR-1..FR-101, NFR-1..NFR-29, AC-1..AC-17)
> Owner agent: `database-optimiser`
> Territory: `backend/db/` — `db/migrate.py`, `db/migrations/*.sql`, `db/seeds/*.sql`, and `docs/schema.md`.
> Do not write application code, scrapers, repositories, API routes, or UI.

## Build-order context (cross-layer)

```
DATABASE  →  B-core (backend/src)  →  B-api (backend/app)  →  FRONTEND
```

This layer is **first and blocking**. Nothing in `backend_tasks.md` (B-core) can be
completed until the tables it reads/writes exist. There are no upstream dependencies
on this file — start immediately.

Hard downstream dependencies created by this file (recorded here so the orchestrator
can sequence, and repeated in `backend_tasks.md`):

| Downstream task | Blocked until |
|---|---|
| B-3 storage repositories | D-2, D-7 |
| B-5 work-queue client / B-6 runner engine | D-3, D-4 |
| B-17 source_url validation gate | D-2, D-8 |
| B-16 LLM counters | D-10 |
| B-22 dedup | D-5, D-6 |
| B-30 entity resolver | D-9, D-13 |
| B-32 block-incident capture | D-11 |
| B-37 per-source status | D-12 |

## Design constraints that apply to every task here

- **NFR-3 / FR-88 §10.4** SQLite is the local system of record, but Postgres is the
  documented production target. Do not use SQLite-only semantics in ways that block that
  migration (avoid `rowid` as a semantic key, avoid untyped columns, avoid relying on
  dynamic typing). Where a SQLite-only construct is unavoidable, note the Postgres
  equivalent in `docs/schema.md`.
- **NFR-23 / A-6** Every datetime column stores **UTC** in a single documented text or
  integer encoding. No local time, no naive mixed encodings.
- **FR-59** Record tables mirror the five Pydantic models of FR-56 **1:1**, including
  `News.full_text` stored in full. Google Sheets is an export format, never the source of
  truth (A-9).
- **NFR-21** No secret, token, or API key is ever stored in the database.

---

## Tasks

### D-1: Migration runner and database bootstrap
- Derives from: FR-59, FR-92, NFR-1, NFR-3, NFR-9
- Description: Provide `db/migrate.py` plus a `db/migrations/` directory of ordered,
  forward-only SQL migration files, and an applied-migrations ledger table so migrations
  are idempotent and re-runnable. Establish the connection pragmas the whole system
  depends on (see D-16). The runner must be invocable standalone with no web dependency.
- Acceptance: Running the migrator twice in a row on a fresh database and on an existing
  database both succeed with no error and no duplicated objects; the ledger shows each
  migration applied exactly once.

### D-2: Five record tables with the FR-1 traceability CHECK constraint
- Derives from: FR-1, FR-56, FR-57, FR-58, FR-59, FR-98, FR-99, NFR-3, NFR-23, NFR-25, AC-3
- Description: Create `startup`, `product`, `research_paper`, `job`, `news`, mirroring the
  five Pydantic models field-for-field with the exact field names of FR-56 (including the
  approved deviations: `Job.source_url` per D-3, `Product.pricingModel` with the `UNKNOWN`
  member per D-11, `Product.pricing_source` per D-11). `schemaVersion` and `recordType`
  are columns on all five (FR-58). `News.full_text` is stored complete — export truncation
  is a backend concern and must not be pushed into the schema (FR-100/D-12).
  **Every one of the five tables carries a `CHECK(<traceable_url_col> LIKE 'http%')`
  constraint.** For `research_paper` the traceable column is `paper_url` (PRD OQ-4 assumed
  default: constrain `paper_url`, do **not** add a `source_url` field). This constraint is
  enforcement layer 1 of 3 for the instant-disqualification invariant.
- Acceptance: A direct SQL `INSERT` of a row with an empty, `null`, `example.com`, or
  non-`http` traceable URL is rejected by the engine on all five tables. A test can
  `SELECT COUNT(*)` violations across all five tables and get zero without needing
  application code.

### D-3: Two-stage work queue with lease semantics  **[HIGH RISK / HEAVILY GRADED]**
- Derives from: FR-4, FR-22, FR-23, FR-25, FR-79, NFR-5, NFR-6, NFR-9, AC-5
- Description: Design the persisted work-queue table that is the *only* connection between
  the discovery stage and the extraction stage. It must carry, at minimum: the URL, the
  vertical/source it belongs to, state in `pending | in_progress | done | failed`, lease
  owner, lease expiry, attempt count, last error, and enqueue/update timestamps. Design the
  **state machine** explicitly (legal transitions, who may perform each, how an expired
  `in_progress` lease returns to `pending`) and document it in `docs/schema.md`. Design the
  claim/lease operation so that it is atomic under concurrent workers — a URL may be leased
  by at most one worker at a time even with multiple processes against the same file. Add a
  uniqueness constraint that prevents the same URL being enqueued twice for the same
  vertical, so discovery workers can enqueue blindly and idempotently.
- Acceptance: (a) concurrent claim attempts never hand the same row to two owners;
  (b) a row whose `leased_until` has passed is reclaimable and its attempt count increments;
  (c) re-enqueueing an already-known URL is a no-op rather than a duplicate;
  (d) queue depth by state and by vertical, including *leased-but-expired*, is answerable by
  a single indexed query (this is what FR-79 renders).
- Notes: This is the mechanism that makes NFR-5 (500k records by configuration only) true,
  and it is one of the most heavily graded pieces of the build. Over-invest here.

### D-4: Checkpoint / resume state (`scrape_state`)
- Derives from: FR-24, FR-7, NFR-9, AC-5, UF-9
- Description: Per-scraper, per-source progress checkpoints (e.g. last processed listing
  page/cursor, last successful item, run boundaries) sufficient that a killed and restarted
  run does not re-scrape completed URLs and does not lose partially completed work. Must
  support each vertical being resumed independently (FR-7).
- Depends on: D-1.
- Acceptance: State written by an interrupted run is readable on restart and identifies
  exactly where to resume; the table supports the AC-5 kill-and-restart demonstration.

### D-5: Cross-run dedup store (`seen_urls`)
- Derives from: FR-37, FR-38, NFR-9, AC-9
- Description: Persisted dedup keyed on **both** normalized URL **and** content hash (for
  pages whose URL is stable but whose content changes). Uniqueness must be enforced by the
  database, not by application-side check-then-insert, so concurrent workers cannot
  double-emit. Provide the constraint/insert semantics that let a worker attempt an insert
  and learn atomically whether it was the first to see the item.
- Acceptance: Two concurrent inserts of the same normalized URL result in exactly one
  winner and no exception path that loses the record; a repeat Phase II run finds prior
  keys present (supports AC-9).

### D-6: Listing snapshot tables for the heuristic freshness fallback
- Derives from: FR-34, FR-35, NFR-25
- Description: Tables (`listing_crawl`, `listing_snapshot`) recording, per listing page and
  per crawl, the set of item URLs observed, so "not seen in the last completed crawl of this
  listing page" can be used as a documented proxy for "new" when a source publishes no
  reliable date. Must distinguish a *completed* crawl from an aborted one, or the heuristic
  produces false positives.
- Acceptance: Given two completed crawls of the same listing, a query returns the set of
  URLs newly present in the second; incomplete crawls are excluded from that comparison.

### D-7: Raw payload and extraction-metadata storage (`raw_document`)
- Derives from: FR-60, FR-44, FR-68
- Description: Persist raw fetched payloads (HTML/JSON) and extraction metadata separately
  from the clean record tables, keyed so a record can be traced back to the exact bytes it
  came from, so that re-extraction never requires re-fetching. Account for large bodies —
  document the storage approach (inline blob vs. on-disk file with a path column) and its
  size implications in `docs/schema.md`.
- Acceptance: A record can be re-derived from stored raw payloads with zero network calls;
  storing a multi-hundred-KB HTML page does not degrade record-table query performance.

### D-8: Quarantine table
- Derives from: FR-1, FR-36, FR-37, FR-82, NFR-26, AC-3, UF-11
- Description: A single `quarantine` table holding every record the pipeline refused to
  emit, with a typed reason discriminator covering at least: failed the `source_url` gate
  (FR-1), dropped by the 24h freshness filter (FR-36), dropped as a duplicate (FR-37), plus
  free-text detail, the intended record type, the payload as captured, and a timestamp.
  Quarantined rows must never be able to reach a record table and must never be silently
  discarded — they are counted in the README and rendered in the UI (FR-82).
  Note: this table is deliberately **not** subject to the FR-1 CHECK constraint; holding a
  bad URL is its entire purpose. State that explicitly in `docs/schema.md` so it does not
  read as an oversight.
- Depends on: D-2 (to define the record shapes being quarantined).
- Acceptance: Counts by reason and by record type are answerable with one indexed query;
  no path exists by which a quarantined row is deleted rather than retained.

### D-9: Entity mapping log table
- Derives from: FR-6, FR-54, FR-55, AC-10, UF-8
- Description: `entity_mapping_log` capturing every resolution decision including
  unresolved ones: raw string, resolved canonical name, method (`exact` | `fuzzy` |
  `unresolved`), confidence score, timestamp, record type, and the record's traceable URL.
  (PRD OQ-6 assumed default is those seven columns — the four named in the brief plus
  timestamp, record type and source URL.) This table **is** a graded deliverable tab, not a
  debug log; design it as reviewer-facing output.
- Acceptance: Filtering by method and by confidence range is indexed; the table can be read
  straight into an export tab without a join to reconstruct meaning.

### D-10: LLM call / counter tables
- Derives from: FR-49, FR-43, FR-44, FR-78, AC-6, AC-7
- Description: Storage for per-provider, per-rung, per-run LLM telemetry: attempts,
  successes, 429s, 413s/truncations, schema-validation rejections, and fall-throughs to the
  next rung. Design so both the live dashboard read (FR-78) and the after-the-fact
  architecture-doc numbers (FR-88 §10.2) come from the same source of truth. Decide and
  document whether this is a per-call event table with aggregation, or aggregated counters,
  or both — the AC-6/AC-7 evidence requirement means individual fall-through and
  truncation events must remain individually inspectable.
- Acceptance: A query returns, for a given run, per-rung counters in chain order; a
  specific fall-through event (rung N → N+1) and a specific 413/truncation event can each
  be pulled out individually as evidence.

### D-11: Block incident table
- Derives from: FR-67, FR-68, FR-69, AC-11, UF-7
- Description: `block_incident` storing concrete evidence of a real observed block: the URL
  requested, response status, response headers, captured response body, what was attempted,
  and a timestamp. Body storage must tolerate a full WAF challenge page.
- Acceptance: A single row contains enough captured evidence to write the AC-11 incident
  write-up without consulting logs.

### D-12: Run and per-source status tables
- Derives from: FR-75, FR-77, FR-94, NFR-8, NFR-26, UF-10
- Description: A `run` table (which phase/vertical, start, end, outcome, config snapshot
  used) and a per-source status table covering: state (`idle | running | blocked | failed |
  done`), items discovered, items extracted, items dropped by the 24h filter, items
  deduped, last run time, last error. Zero-yield sources (e.g. We Work Remotely, FR-29)
  must be representable as an honest zero, distinct from "never ran" and from "errored".
- Acceptance: The three states "ran and produced 0", "never ran", and "failed" are
  distinguishable in the data, not collapsed; a dashboard query returns the full FR-77
  per-source grid without application-side aggregation.

### D-13: Canonical entity seed data (~50 AI startups) as versioned reference data
- Derives from: FR-50, FR-51, FR-52, FR-55, OQ-14
- Description: A canonical entity table (canonical name plus alias list, e.g.
  `{"canonical": "OpenAI", "aliases": ["OpenAI, Inc.", "Open AI", "openai.com"]}`) **and**
  its ~50-row seed content checked in as `db/seeds/entities.sql`. This is versioned
  reference data, not code, and lives with the schema so the human can review and amend it
  (PRD OQ-14 default: builder-compiled, checked into the repo as reviewable data). Seeding
  must be idempotent and re-runnable, and aliases must be stored so that both the exact
  normalized match (FR-51) and the fuzzy scan (FR-52) can query them efficiently.
- Acceptance: Re-running the seed does not duplicate entities or aliases; an exact
  case/whitespace-normalized lookup against canonical names and aliases is a single indexed
  query; the file is human-readable and diff-friendly.

### D-14: Index and query-shape pass for the dashboard and the pipeline hot paths
- Derives from: FR-77, FR-79, FR-80, FR-81, FR-82, FR-101, NFR-5, NFR-7
- Description: Add the indexes required by the queries this schema is actually asked for:
  work-queue claim and depth-by-state-and-vertical (D-3), `seen_urls` lookup (D-5), record
  tables filtered/sorted for the explorer (D-2), `entity_mapping_log` by method and
  confidence (D-9), quarantine by reason (D-8), products filtered by `pricing_source`
  (FR-101), news/jobs by date for the freshness window. Do not index speculatively — index
  the query shapes named by the FRs and record each index's justification in
  `docs/schema.md`.
- Depends on: D-2, D-3, D-5, D-8, D-9, D-12.
- Acceptance: Each named query has a supporting index and a recorded rationale; no index
  exists without a query that uses it.

### D-15: SQLite write-contention configuration  **[HIGH RISK]**
- Derives from: FR-37, NFR-6, NFR-8, NFR-9, NFR-5
- Description: The two-stage queue means many concurrent async workers (plus a separate API
  process) write to one SQLite file. Establish and document the concurrency posture: WAL
  mode, busy timeout, transaction scope guidance for writers, and which operations must be
  single-statement atomic (queue claim, `seen_urls` insert). Document the known ceiling —
  SQLite serializes writers — and what changes at Postgres (FR-88 §10.1/§10.3).
- Depends on: D-1, D-3, D-5.
- Acceptance: Concurrent writers under the configured worker counts do not produce
  `database is locked` failures under a representative load; the configuration and its
  limits are written down in `docs/schema.md`.
- Risk: This is the single most likely source of intermittent, hard-to-reproduce runtime
  failures in this build. Verify it under real concurrency, not in a single-threaded test.

### D-16: `docs/schema.md` — the contract for B-core
- Derives from: FR-59, FR-60, FR-88 §10.1/§10.3/§10.4, NFR-3
- Description: Write the schema contract the backend consumes: every table, every column
  and its UTC/type encoding, the work-queue state machine and lease protocol, the
  uniqueness/atomicity guarantees the backend may rely on, the CHECK constraints and which
  invariant each enforces, the quarantine-is-exempt note, the index list with rationale,
  the concurrency configuration from D-15, and the Postgres-migration notes. This file is
  owned solely by this agent; backend and frontend conform to it and never edit it.
- Depends on: D-1 through D-15.
- Acceptance: A backend agent with no access to the migration SQL can implement
  repositories, the queue client, and the validation gate from this file alone.

---

## Credential-blocked tasks

None. This entire layer is credential-free and can be completed and verified with no API
keys, no `GITHUB_TOKEN`, no Google service account, and no Product Hunt token.

---

## High-risk items in this layer

1. **D-15 SQLite write contention** — multiple async workers plus the API process against
   one file. Highest chance of intermittent runtime failure. Verify under real concurrency.
2. **D-3 work-queue lease atomicity** — a subtly non-atomic claim yields double-extraction
   and duplicate records, which reads as a correctness failure downstream. Also the most
   heavily graded piece of the schema.
3. **D-2 CHECK constraint coverage** — missing it on even one of the five tables breaks the
   instant-disqualification invariant's first enforcement layer (FR-1, AC-3).

## Carried-forward risks (non-blocking open questions touching this layer)

- **OQ-4** — `ResearchPaper` has no `source_url`; its traceable URL is `paper_url`.
  Proceeding on the PRD default: apply the CHECK constraint and the runtime gate to
  `paper_url`, do not add a field. If strict field-name parity across all five tables is
  later preferred, D-2 changes.
- **OQ-5** — `Job.role_family` typed as a free string (PRD default), normalized by a
  backend mapping table. Schema should not encode it as an enum.
- **OQ-6** — Entity Mapping Log column set assumed to be the four named columns plus
  timestamp, record type and source URL. If the reviewer-facing tab must be limited to four
  columns, that is an export-mapping change (backend), not a schema change — keep the
  richer set in the table.
- **OQ-8** — arXiv category/lookback breadth is configurable and bounded by a record cap;
  papers are Phase I and the 24h filter does not apply to them. The schema must not assume
  a freshness window on `research_paper`.
- **OQ-14** — Canonical seed list is builder-compiled and checked in for human amendment
  (D-13). Expect the human to edit it; keep the format reviewable.

---

## Coverage check — IDs claimed by this file

- **FR:** 1, 4, 6, 7, 22, 23, 24, 25, 34, 35, 36, 37, 38, 49, 50, 51, 52, 54, 55, 56, 57,
  58, 59, 60, 67, 68, 69, 75, 77, 79, 80, 81, 82, 92, 94, 98, 99, 101
- **NFR:** 1, 3, 5, 6, 7, 8, 9, 21, 23, 25, 26
- **AC:** 3, 5, 9, 10, 11 *(schema-side enablement; the passing tests themselves live in B-core)*
- **Deviations touched:** D-3 (`Job.source_url`), D-11 (`pricingModel` UNKNOWN +
  `pricing_source`), D-12 (full text stored locally, excerpt only on export)

IDs cited here are the ones this layer *enables or enforces*. Requirements citing the same
IDs also appear in `backend_tasks.md` and `frontend_tasks.md` where those layers own the
runtime or presentation half of the same requirement — that overlap is intended fan-out,
not duplication.
