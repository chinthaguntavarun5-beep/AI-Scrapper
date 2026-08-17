# Architecture Notes (source for architecture.pdf)

> FR-89/AC-12 require a max-3-page PDF with exactly these four sections. This
> markdown is the content source; `architecture.pdf` in this same directory is
> the deliverable, rendered from it with `reportlab` (`pypdf` asserts the
> 3-page limit). Regenerate with:
> `./.venv/Scripts/python.exe tools/render_architecture_pdf.py`
> **Every number below is measured, not projected. Where something was only
> exercised against mocks, this document says so in the same sentence.**

## S10.1 -- Scale strategy: 1,000 -> 500,000+ records, no code changes

Every scale lever in this build is a **config value, not a code path**:
`DISCOVERY_WORKERS`, `EXTRACTION_WORKERS`, `MAX_CONCURRENCY_PER_DOMAIN`,
per-scraper `--limit`/scroll-round/page-count CLI flags, and per-source
enable/disable via `source_status.enabled`. The two-stage architecture
(`src/scrapers/runner.py`) separates discovery (writes only) from extraction
(leases only) through the persisted `work_queue`; going from 1,000 to 500,000
rows means widening the seed/pagination list and raising worker counts, and the
extraction logic is untouched. This is now **observable at runtime, not just
designed**: the FastAPI layer runs each triggered phase on its own daemon
`threading.Thread` owning a fresh `asyncio` loop
(`app/services/run_manager.py`), so a slow pipeline can never starve the HTTP
server; `GET /api/config` reports the live `discovery_workers` /
`extraction_workers` values, and `GET /api/queue/stats` reports depth by
`(vertical, state)` including leased-but-expired rows. Stop is cooperative and
was exercised end-to-end: a startups run that had enqueued 200 YC detail URLs
was stopped mid-flight from the dashboard (2026-08-16T22:08:03Z) and its two
`in_progress` rows were released back to `pending` immediately rather than
waiting out the lease
(`stranded_leases_released count=2` in `logs/pipeline.log`).

Two honest limits on that picture. First, **only the `startups` vertical
currently drives the persisted queue** -- papers, products, news and jobs fetch
and write directly, because their sources are single API/feed calls with no
discovery/extraction split worth paying for at this volume. The queue engine is
generic and vertical-agnostic; extending another vertical onto it is an
enqueue call, not an architecture change. Second, the API layer deliberately
permits **one in-flight run per vertical in one process** -- it is a
single-operator control plane, not the scaling unit. Horizontal scale is
*more worker processes claiming from the same `work_queue`*, which the
lease protocol already supports and which the database agent measured at 6 OS
processes x 1,000 rows and 8 threads x 200 rows with zero double-takes and zero
`database is locked` errors. Beyond SQLite's single-writer lane (roughly a few
thousand small writes/second, or any multi-machine fan-out), the same queue
moves to Postgres with `FOR UPDATE SKIP LOCKED` added to the claim
(`docs/schema.md` S9). `raw_document` bodies already split inline-vs-file at
1 MiB, so record-table scans never pay for HTML payload size; the next lever
after Postgres is a message queue (Redis Streams/SQS) in front of `work_queue`
for cross-machine fan-out, with the relational store remaining system of record.

## S10.2 -- 413/429 handling at scale

**Verification status, stated up front: no LLM provider API key was available
in this build environment, so the orchestrator was exercised only against
mocked providers (`tests/test_llm_orchestrator.py`). The fall-through, backoff,
truncation and telemetry logic is real, executed and asserted; the behaviour of
a live Gemini/Groq/OpenRouter endpoint under real 429/413 pressure is NOT
verified here.** The log evidence of rate-limit backoff, rung exhaustion and
context-overflow retry in `logs/pipeline.log` carries the rung id `gemini:x` --
a test double, not a real provider. Nothing below should be read as a
live-provider measurement.

`src/llm/orchestrator.py` treats every provider call as one rung in a
configured chain (`LLM_CHAIN`, parsed at runtime, never hardcoded). A 429 on
rung N triggers exponential backoff with jitter
(`base * 2**attempt + random(0, jitter)`) up to `MAX_RETRIES_PER_RUNG`
attempts, then **falls through to rung N+1** rather than failing the record --
a designed feature, not a failure mode: Gemini's free tier (10-15 RPM,
250-1,000 RPD) is expected to exhaust mid-run, and Groq's larger free budget
(30 RPM / 14,400 RPD on the 8b model) is the real safety net. Jitter prevents
thundering-herd retries when many parallel extraction workers hit a limit at
the same instant -- each worker's backoff is decorrelated by its own random
draw, needing no shared state. A 413/context overflow is handled *before* any
provider call where possible: boilerplate stripping via the HTML parser (never
the LLM, `src/llm/truncation.py::strip_boilerplate`), then a token estimate
against that rung's context limit, then **priority truncation** (title, byline,
date, then the first N paragraphs are kept; mid/late content is dropped first).
Every attempt -- success, 429, 413, validation rejection, provider error -- is
persisted to `llm_call` with `fell_through`/`next_rung_index`/`truncated`
flags and aggregated by the `llm_rung_counter` view, which the dashboard
renders live (`GET /api/llm/rung-counters`); this is what makes AC-6/AC-7
individually pullable as evidence rather than visible only in aggregate. At
scale the mechanism is unchanged: more parallel workers means more independent
backoff timers against a shared, honored per-provider budget (request-count for
most providers, a cost-weighted token bucket specifically for Product Hunt's
6,250-points/15-min model).

## S10.3 -- Freshness/dedup across distributed nodes

`seen_urls` is a single, atomically-updated table (`UNIQUE (vertical,
normalized_url)` plus a partial `UNIQUE (vertical, content_hash)`), not a
per-worker in-memory set, precisely because Phase II is designed to span
workers and machines: `INSERT ... ON CONFLICT ... DO UPDATE ... RETURNING
seen_count` is the atomic first-see claim
(`src/storage/seen_urls.py::claim_first_seen`) -- `seen_count = 1` means this
caller and only this caller won the race, however many other workers raced the
same URL at the same instant. An in-memory set cannot make that guarantee
across processes; a uniquely-constrained shared table can, and the guarantee is
enforced by the engine, not by application discipline. The database agent
measured 8 threads x 400 concurrent claims with zero double-takes. The same
reasoning governs the queue's claim/reap protocol (`src/queue/client.py`):
every worker anywhere contends for the same row through one atomic
`UPDATE ... WHERE ... LIMIT 1 ... RETURNING`. At Postgres scale,
`FOR UPDATE SKIP LOCKED` removes even SQLite's writer serialization so claims
from different machines genuinely run in parallel; a Redis set is the
alternative backing for `seen_urls` if dedup ever needs to outrun the
relational store, at the cost of a second system of record. The listing
heuristic uses `listing_crawl` (one row per listing crawl, `status='completed'`
requires `completed_at`) and `listing_snapshot` (`PRIMARY KEY (crawl_id,
normalized_url)`), so "new since the last *completed* crawl" is a set
difference against durable, per-crawl state rather than against whatever one
worker happens to remember -- and it is **disabled entirely when no prior
completed crawl exists**, so a source's first run never mistakes "never seen"
for "new". The 24-hour filter itself
(`src/freshness/window.py::is_within_24h`) is a pure function of two UTC
timestamps, requires no shared state, and evaluates identically on every node.

## S10.4 -- Storage strategy

**Primary store: SQLite (this build), Postgres (documented production target,
`docs/schema.md` S9).** This is a small-to-medium relational domain with strong
invariants -- FR-1's per-record URL traceability, FR-96's pricing-derivation
rule, FR-6's entity-merge safety -- that are naturally expressed as `CHECK`
constraints, `UNIQUE` indexes and `FOREIGN KEY`s and are *enforced by the
engine*, not by application discipline (FR-1 has three independent layers: the
SQL CHECK, a runtime gate, and a test). Relational storage also yields the
`entity_lookup` / `work_queue_depth` / `llm_rung_counter` / `quarantine_summary`
views for free as plain SQL, which is exactly what the dashboard reads --
no separate aggregation service exists or is needed.

The lease-based work queue confirms rather than complicates that choice.
CLAIM and REAP are **two separate, individually atomic statements**, not one
fused claim: the fused version was implemented and measured first, and
`EXPLAIN QUERY PLAN` showed it could not use the partial pending index and fell
back to a scan plus a temp B-tree sort -- degrading exactly where NFR-5 needs
it not to. Split, each statement rides its own partial index
(`idx_work_queue_claim`, `idx_work_queue_expired_lease`), and double-take
remains impossible because each is atomic on its own. Both statements are
ordinary portable SQL; the Postgres port adds one clause.

**Vector store -- argued not needed.** Nothing here does semantic similarity
search at query time. Entity resolution (`src/resolution/entity_resolver.py`)
runs `rapidfuzz` token-sort-ratio over a small reference set (76 canonical
entities, 142 aliases), fast as a linear scan and not needing ANN indexing at
this scale; paper/article text is stored for provenance and excerpting, not
retrieval. If "find similar papers by meaning" ever becomes a first-class
feature, `pgvector` inside the same Postgres instance earns its place then --
avoiding a second system entirely. Adding one now solves a problem this build
does not have.

**Graph store -- argued not needed.** The only graph-shaped relationship is
entity resolution (startup/product/job -> canonical entity, canonical <->
alias): shallow and star-shaped, one hop, already modelled exactly by
`canonical_entity` / `entity_alias` / `entity_mapping_log` with foreign keys,
with `entity_lookup` serving FR-51 as an indexed `UNION ALL`. No multi-hop
traversal requirement (e.g. "companies within 2 degrees of funding
relationship X") appears anywhere in the PRD. A graph database would add an
operational dependency without adding query capability this domain needs.
