# Backend Tasks

> Source: `docs/prd.md` (FR-1..FR-101, NFR-1..NFR-29, AC-1..AC-17)
> Owner agent: `api-architect`
> Also reads: `docs/schema.md` (owned by `database-optimiser` — conform, never edit)
> Writes: `docs/api-contract.md` (owned by this agent), plus `backend/src/**` and `backend/app/**`

## Build-order context (cross-layer)

```
DATABASE  →  B-core (backend/src)  →  B-api (backend/app)  →  FRONTEND
```

- This file is **blocked on the database layer**. `docs/schema.md` must exist and the
  migrations must run before B-core storage work begins.
- **B-api is blocked on B-core.** Do not interleave the two. Every B-api task assumes the
  `src.*` module it wraps already exists and runs headlessly.
- **The frontend is blocked on `docs/api-contract.md`**, which is produced in B-api
  (task B-50). The frontend cannot start until that file exists and is frozen.

## THE TWO SECTIONS OF THIS FILE

This file has two clearly separated halves. They are not interchangeable and must not be
worked on together.

| Section | Path | What it is | Web dependency |
|---|---|---|---|
| **B-core** (B-1 … B-37) | `backend/src/` | The headless pipeline: scrapers, work-queue engine, LLM orchestrator, entity resolver, date parser, freshness/dedup, validation gate, exporters, storage repositories, observability | **ZERO.** Runnable as `python -m src.scrapers.<vertical>` with `frontend/` and `app/` deleted. |
| **B-api** (B-40 … B-52) | `backend/app/` | FastAPI wrapper, run manager, SSE log streaming, HTTP routes | FastAPI/uvicorn. Imports `src.*` freely. |

### The invariant that governs the split (FR-3, AC-4)

`src/` must **never** import `fastapi`, `uvicorn`, `starlette`, or any `app.*` module.
The dependency is strictly one-directional: `app` → `src`, never the reverse. This is
enforced by `tests/test_headless_purity.py` (B-33), which AST-walks `src/`. Killing the UI
or the API must not affect a running headless pipeline (FR-85).

**Dependency: all of B-api depends on all of B-core.** Individually noted per task only
where a specific `src` module is the direct subject.

---

# SECTION B-core — `backend/src/` (headless pipeline, zero web dependency)

## Mandatory ordering

The PRD establishes this sequence and it must be preserved, because it front-loads risk
and reaches a verifiable end-to-end result early:

1. **B-1 … B-4** models / storage / config / observability
2. **B-5 … B-8** work queue + runner engine **with tests, before any real source**
3. **B-9 … B-11** arXiv + papers scraper — *first real rows*
4. **B-12 … B-16** LLM orchestrator
5. **B-17 … B-19** source_url validation gate + CSV/XLSX export — **END-TO-END MILESTONE.
   This is the point at which real, sourced, exported rows exist. It de-risks most of the
   build. Do not proceed past it with any part of it unverified.**
6. **B-11b** GitHub stars
7. **B-20 … B-25** freshness + news + jobs
8. **B-26 … B-29** Playwright + YC + products
9. **B-30 … B-31** entity resolution + Sheets export
10. **B-32 … B-37** cross-cutting: block incidents, purity test, test suite, docs

## Tasks

### B-1: Pydantic v2 models for the five record types
- Derives from: FR-56, FR-57, FR-58, FR-98, FR-99, NFR-2
- Description: Implement `src/schemas/{startup,product,research_paper,job,news}.py` with
  the **exact** field names of PRD §4.8. Field names are contractual. The three approved
  deviations are `Job.source_url` (D-3), the `UNKNOWN` member of `Product.pricingModel`
  (D-11) and `Product.pricing_source` (D-11). `schemaVersion` and the `recordType` literal
  are present on all five. Caller-stamped fields (`source_url`, `pricingModel`,
  `pricing_source`) must be modelled so they are excluded from what the LLM is asked to
  produce (see B-12).
- Depends on: `docs/schema.md` for column/type alignment.
- Acceptance: Models validate the schema.md table shapes 1:1; a diff of model field names
  against PRD §4.8 shows only the three documented deviations.

### B-2: Configuration module and credential-presence reporting
- Derives from: FR-64, FR-90, FR-93, FR-94, NFR-10, NFR-17, NFR-21, UF-1, OQ-3
- Description: Single config layer loading every env var of FR-90 from `.env`. All run
  scale is configuration: concurrency, pagination breadth, `DISCOVERY_WORKERS`,
  `EXTRACTION_WORKERS`, per-source enable/disable, run limits, `REQUEST_TIMEOUT_SECONDS`,
  `NEWS_EXCERPT_CHARS`, `LLM_CHAIN`, `MAX_CONCURRENCY_PER_DOMAIN` — never code edits
  (FR-93, FR-25). `ROBOTS_OVERRIDE_HOSTS` entries carry a **mandatory `justification`
  string; an override without one is rejected at config-load time** (FR-64). At startup the
  system reports exactly which sources and providers are active and which are skipped for
  missing credentials (FR-94, UF-1). Secrets are never logged and never rendered (NFR-21).
- Acceptance: Booting with an empty `.env` produces a clear, honest activation report and
  no crash; a `ROBOTS_OVERRIDE_HOSTS` entry lacking a justification fails config load with
  a specific error.

### B-3: Storage repositories over the SQLite schema
- Derives from: FR-59, FR-60, NFR-3, NFR-9, NFR-23
- Description: Repository layer for the five record tables, `raw_document`, and the
  supporting tables, conforming to `docs/schema.md`. Raw payloads and extraction metadata
  are persisted separately from clean records so re-extraction never requires re-fetching
  (FR-60). All datetimes UTC end-to-end (NFR-23). Writes must respect the transaction and
  atomicity guidance from schema.md D-15.
- Depends on: D-2, D-7, D-16 (`docs/schema.md`).
- Acceptance: A record written and re-read round-trips byte-identically including full
  `News.full_text`; re-extraction from `raw_document` performs zero network calls.

### B-4: Structured logging and observability core
- Derives from: FR-86, FR-49, NFR-8, NFR-21, NFR-26
- Description: JSON-lines structured logging to `logs/pipeline.log` plus human-readable
  console output via Python's `logging`. Every log line carries at least level, source,
  vertical, and run id, because the UI filters on level and source (FR-76). Secrets are
  never logged. Establish the counter/metric write path that B-16, B-32 and B-37 feed.
- Acceptance: `logs/pipeline.log` is valid JSONL, one object per line, tail-able while
  being written (this is what SSE streaming in B-42 consumes); no line contains a
  credential value.

### B-5: Work-queue client with lease semantics
- Derives from: FR-4, FR-22, FR-23, FR-24, NFR-6, NFR-9, AC-5, UF-9
- Description: The runtime half of the two-stage split. Enqueue (discovery writes only),
  atomic lease/claim (extraction reads only), heartbeat/renew, complete, fail-with-retry,
  and expired-lease reclamation — all implemented against the state machine defined in
  `docs/schema.md`, not reinvented here. Attempt caps and last-error recording per FR-22.
- Depends on: D-3, D-16.
- Acceptance: Two concurrent workers never obtain the same URL; a killed worker's leases
  expire and are reclaimed with attempt count incremented; completed URLs are never
  re-leased.

### B-6: Async runner engine (discovery and extraction workers)
- Derives from: FR-4, FR-23, FR-25, FR-61, NFR-2, NFR-5, NFR-6, NFR-7, NFR-8
- Description: The asyncio worker engine that runs N discovery workers and M extraction
  workers against the queue, with counts driven purely by config (`DISCOVERY_WORKERS`,
  `EXTRACTION_WORKERS`). The two stages must be independently runnable and independently
  scalable. No blocking calls in the hot path. No single record or source failure may abort
  the run (NFR-8) — failures are isolated, logged, counted, marked in the queue, and the
  run continues.
- Depends on: B-5.
- Acceptance: Discovery and extraction can each be run alone; raising worker counts in
  config alone increases throughput with no code change; a deliberately raised exception in
  one item's extraction does not stop the other workers.

### B-7: Checkpoint / resume implementation
- Derives from: FR-24, FR-7, NFR-9, AC-5, UF-9
- Description: Wire `scrape_state` into the runner and every scraper so each vertical is
  independently resumable: a killed and restarted run does not re-scrape completed URLs and
  does not lose partially completed work.
- Depends on: D-4, B-6.
- Acceptance: **AC-5 demonstration** — kill a run mid-flight, restart, and show from logs
  and queue state that completed URLs were skipped, `in_progress` items were reclaimed, and
  no work was duplicated or lost. This must be actually demonstrated, not asserted.

### B-8: Tests for the queue and runner engine — **before any real source is built**
- Derives from: FR-22, FR-23, FR-24, FR-87, NFR-6, NFR-9, AC-5
- Description: pytest coverage of lease acquisition under concurrency, lease expiry and
  reclamation, attempt caps and failure marking, idempotent enqueue, resume-after-kill, and
  independent scaling of the two stages. This task sits **before** the first real scraper
  deliberately: the queue is the load-bearing component and must be trustworthy before real
  data flows through it.
- Depends on: B-5, B-6, B-7.
- Acceptance: Tests pass repeatedly (not flakily) under concurrent execution.

### B-9: Network layer — async HTTP, politeness, robots, rate limiting
- Derives from: FR-15, FR-61, FR-62, FR-63, FR-64, FR-65, FR-69, NFR-2, NFR-7, NFR-10,
  NFR-14, NFR-15, NFR-16, NFR-18, NFR-19, NFR-20
- Description: `src/net/` providing: async `httpx` client with timeouts on every call
  (`REQUEST_TIMEOUT_SECONDS`, default 30); a rotating pool of realistic `User-Agent`
  headers; `robots.txt` checked before every fetch, per host, honored by default; the
  justified-allowlist override mechanism of FR-64 (`src/net/robots.py`), logging the
  justification on **every** override; per-domain `asyncio.Semaphore`
  (`MAX_CONCURRENCY_PER_DOMAIN`, default 8) with randomized delay jitter. The rate limiter
  must support **three** distinct budget models: request-count budgets, **cost-weighted
  token buckets** (Product Hunt's 6,250 complexity points / 15 min, FR-10/NFR-15), and
  per-source fixed pacing (arXiv 1 req/3 s, FR-16/NFR-16). GitHub's rate-limit *headers*
  must be honored, not assumed (FR-20/NFR-14), including the ~100-concurrent secondary
  ceiling. No source may be crawled outside its allowed paths.
- Acceptance: A request to a robots-disallowed path is refused by the client itself, not by
  scraper discipline; the cost-weighted bucket demonstrably throttles on points rather than
  request count; overrides are impossible without a logged justification.

### B-10: arXiv papers source
- Derives from: FR-16, FR-64, NFR-16, OQ-8, FR-7
- Description: `src/scrapers/papers` arXiv adapter against
  `http://export.arxiv.org/api/query`, used **instead of** scraping arXiv HTML, paced at no
  faster than 1 request per 3 seconds. Requires the FR-64 justified robots override for
  `export.arxiv.org` (its robots is `Disallow: /` while arXiv's published API Terms of Use
  sanction programmatic access) — the justification string is part of this task's output.
  Categories and lookback are configurable, bounded by a record cap (PRD OQ-8 default:
  `cs.AI`, `cs.LG`, `cs.CL`, `cs.CV`, submission date descending). The 24h filter does
  **not** apply to papers — they are Phase I bulk.
- Depends on: B-6, B-9, D-2.
- Acceptance: **First real rows.** `python -m src.scrapers.papers` produces real
  `research_paper` rows with real `paper_url` values; pacing is observably ≥3 s between
  arXiv requests; the override justification appears in the log on every override.

### B-11: Hugging Face daily_papers source
- Derives from: FR-17, FR-7, D-1
- Description: `https://huggingface.co/api/daily_papers?limit=N` adapter returning `id`
  (arXiv ID), `title`, `summary`, `publishedAt`, `authors`, `upvotes`, and pre-resolved
  `githubRepo` / `githubStars`. Papers with Code is **dead** (302s to
  `huggingface.co/papers/trending`, sunset 2025-07-24) and must not be built against.
  `huggingface.co/robots.txt` is `Allow: /`.
- Depends on: B-9, B-10.
- Acceptance: Papers vertical produces rows from both arXiv and HF, deduplicated on arXiv
  ID; no request is ever issued to `paperswithcode.com`.

### B-11b: GitHub star enrichment and staleness diff
- Derives from: FR-18, FR-19, FR-20, FR-21, NFR-14
- Description: For every resolved repo, `GET /repos/{owner}/{repo}` for a **live**
  `stargazers_count`, recording `collectedAt` alongside so staleness is auditable. Where HF
  supplies a cached `githubStars`, **diff it against the live count and log the delta** as
  a concrete staleness demonstration for `architecture.pdf`. Must work **unauthenticated**
  (60 req/hr) and use `GITHUB_TOKEN` when present (5,000 req/hr). *(Nice-to-have, FR-21)*
  best-effort GitHub search by paper title for arXiv-only papers, with every such match
  logged and flagged **best-effort/unconfirmed**, never presented as authoritative.
- Depends on: B-9, B-11.
- **Credential-degraded:** works without `GITHUB_TOKEN` at 60 req/hr; must throttle
  accordingly and report the reduced mode honestly rather than silently dropping stars.
- Acceptance: Star counts are live and timestamped; at least one HF-cached-vs-live delta is
  logged; unauthenticated mode completes without exhausting the 60/hr budget mid-run.

### B-12: LLM orchestrator — uniform interface and frozen prompt
- Derives from: FR-2, FR-5, FR-40, FR-41, FR-45, FR-46, FR-48, NFR-17, NFR-29
- Description: One entry point, `src/llm/orchestrator.py`:
  `extract(raw_text: str, schema: type[BaseModel]) -> BaseModel | None`, trying providers in
  chain order; callers never know which provider served them. **The chain is parsed from
  the `LLM_CHAIN` env var and never hardcoded** (FR-41). **One frozen system prompt** across
  all extractions so Groq's constant-prompt caching applies (FR-46). Providers are prompted
  to return JSON only, parsed **through** the target Pydantic schema; a validation failure
  is logged and falls through to the next provider — **never coerce, never repair, never
  guess, never default-fill** (FR-5). Caller-stamped fields (`source_url`, `pricingModel`,
  `pricing_source`) are excluded from what the model is asked to produce, and the URL is
  never placed in any prompt (FR-2, FR-48, NFR-29).
- Depends on: B-1, B-2.
- Acceptance: An AST/string check of the prompt construction confirms `source_url` and
  pricing are never in prompt text; a deliberately malformed model response falls through
  rather than being repaired; total spend is $0 (NFR-17).

### B-13: Provider adapters and the OpenAI-compatible slot
- Derives from: FR-41, FR-42, FR-47, NFR-11, NFR-12, NFR-13, NFR-17, D-2
- Description: Adapters for Gemini (`gemini-2.5-flash`, `gemini-2.5-flash-lite`), Groq
  (`llama-3.3-70b-versatile`, `llama-3.1-8b-instant`), and OpenRouter, plus
  `src/llm/openai_compat.py` so **DeepSeek, Ollama, and any OpenAI-compatible provider are
  addable as chain rungs by configuration alone, with zero code change** (FR-42).
  `openrouter:auto-free` is a **pseudo-entry expanded at orchestrator init**: GET the
  public unauthenticated `https://openrouter.ai/api/v1/models`, filter to
  `pricing.prompt == "0"`, sort by `context_length` descending. **Free model IDs must never
  be hardcoded** (FR-47, NFR-13). If that endpoint requires auth or fails, the chain
  degrades silently to Groq.
- Depends on: B-12.
- **Credential-blocked (OQ-3):** requires at least one of `GEMINI_API_KEY`, `GROQ_API_KEY`,
  `OPENROUTER_API_KEY` to be *verified*, though not to be *built*. Missing keys must skip
  that rung with an honest log line, never fake a response.
- Acceptance: Adding a DeepSeek or Ollama rung requires only an `LLM_CHAIN` edit; the
  OpenRouter free list is resolved at runtime and appears in the log; a chain with zero
  usable keys reports that clearly and does not fabricate extractions.

### B-14: 429 handling and real fall-through
- Derives from: FR-43, NFR-8, NFR-11, NFR-12, AC-6, UF-5
- Description: Exponential backoff with jitter
  (`delay = base * 2**attempt + random.uniform(0, jitter)`), a capped retry count per
  provider, then **fall through to the next provider rather than failing the record**.
  Rung-1 exhaustion mid-run is expected and desirable — `gemini-2.5-flash-lite` is an
  explicit second rung *within* Gemini before crossing to Groq. Jitter must prevent
  thundering-herd retries across parallel workers.
- Depends on: B-13.
- Acceptance: **AC-6** — run logs show at least one real rung N → rung N+1 fall-through
  caused by a real 429 or validation rejection, with matching counters.

### B-15: 413 / context-overflow handling
- Derives from: FR-44, AC-7, UF-6
- Description: Applied **before** any provider call, in this order: (1) strip boilerplate
  (nav, footer, `<script>`, `<style>`, cookie banners) using the **HTML parser, never the
  LLM**; (2) estimate token count (char/4 acceptable, real tokenizer preferred) and
  truncate/chunk to stay under **each provider's specific** context limit; (3) **priority
  truncation** — prioritize title, byline/authors, date, and first N paragraphs over
  mid-document content. The prioritization must be stated explicitly in `architecture.pdf`.
- Depends on: B-12.
- Acceptance: **AC-7** — run logs show at least one real oversize event handled by
  boilerplate stripping and priority truncation, counted as such.

### B-16: LLM counters and telemetry persistence
- Derives from: FR-49, FR-78, FR-88 §10.2, AC-6, AC-7
- Description: Record per-provider, per-rung, per-run counters — attempts, successes, 429s,
  413s/truncations, validation rejections, fall-throughs — into the tables from D-10. These
  feed the dashboard (FR-78) and `architecture.pdf` §10.2 from a single source of truth.
- Depends on: D-10, B-14, B-15.
- Acceptance: Counters are queryable in chain/rung order for a run; individual
  fall-through and truncation events remain individually inspectable as AC-6/AC-7 evidence.

### B-17: `source_url` validation gate  **[INVARIANT — build failure if wrong]**
- Derives from: FR-1, FR-2, FR-48, NFR-25, NFR-29, AC-3, UF-11
- Description: `src/validation/source_url_gate.py` — the runtime gate (enforcement layer 2
  of 3) through which **every** record passes before persistence. Every record reaching any
  output surface must carry a real, fetchable `source_url` (for `ResearchPaper`,
  `paper_url` — PRD OQ-4 default) that traces to the page it was extracted from. No
  placeholders, no LLM-invented URLs, no empty strings, no `example.com`. The URL is
  stamped onto the record by the calling code *after* schema validation succeeds — it is
  never in a prompt (FR-2). Records failing the gate are written to `quarantine` with the
  failure reason; they must **never** enter a record table and **never** be silently
  discarded.
- Depends on: D-2, D-8, B-3, B-12.
- Acceptance: **AC-3** — a test asserts **zero** `source_url` violations across all five
  record tables and passes; a deliberately URL-less record lands in quarantine with a
  reason, not in a record table and not in the void.

### B-18: `export/mapping.py` — the single shared export mapping
- Derives from: FR-72, FR-100, NFR-28, AC-17, D-12
- Description: **One** module defining the six tabs (Startups, Products, Research Papers,
  Jobs, News, Entity Mapping Log) and their columns, consumed by *both* exporters so
  definitions cannot drift. **All** export-time transformations live here and are
  implemented exactly once — in particular the FR-100 News excerpt: a truncated excerpt of
  `full_text` (default 1,000 chars, configurable via `NEWS_EXCERPT_CHARS`, truncated on a
  word boundary, with a visible ellipsis marker), plus `summary` and `source_url`. The full
  body is never exported. `schemaVersion`, `recordType`, `date_confidence`,
  `pricing_source` and other provenance metadata are carried through to every export
  surface, never flattened away (FR-58, NFR-25).
- Depends on: B-3.
- Acceptance: **AC-17** — no exported News cell exceeds `NEWS_EXCERPT_CHARS`, every
  excerpt is visibly marked truncated, SQLite retains the complete `full_text`, and the
  truncation exists in exactly one place applying identically to both output paths. A grep
  confirms neither exporter reimplements it.

### B-19: CSV/XLSX exporter (always-works path)  **[END-TO-END MILESTONE]**
- Derives from: FR-71, FR-74, FR-94, AC-1, UF-13
- Description: Credential-free CSV/XLSX exporter driven entirely by B-18's mapping, so the
  deliverable data is never blocked on Google Cloud setup. Exports must be idempotently
  re-runnable — a second export does not duplicate rows (FR-74).
- Depends on: B-17, B-18.
- Acceptance: **This completes the first end-to-end path: source → queue → LLM → gate →
  SQLite → export file, with real sourced rows.** Running the export twice produces
  identical output with no duplication. Do not proceed to later milestones with any part of
  this unverified.

### B-20: Date normalization module (`src/utils/date_parser.py`)
- Derives from: FR-31, FR-32, FR-33, FR-34, FR-35, FR-39, NFR-23, AC-15
- Description: A **pure, network-free, deterministic** module independent of any single
  scraper, parsing: explicit timestamps (ISO 8601, RFC 2822, site-specific formats,
  `<meta>` tags such as `article:published_time`); relative strings ("2 hours ago",
  "yesterday", "3d ago", "just now") resolved against the scrape timestamp; **Unix epoch
  integers as a distinct, separately-tested branch** (required by Arbeitnow's `created_at`);
  and a **documented heuristic fallback** ("not seen in the last completed crawl of this
  listing page" as a proxy for "new"). Every use of the fallback is logged distinctly from a
  confirmed timestamp, and every news/job record carries
  `date_confidence: Literal["confirmed","heuristic"]`. All comparisons UTC.
- Depends on: D-6 (for the heuristic's listing-snapshot backing).
- Acceptance: **AC-15** — unit tests pass for every branch including the 24h UTC boundary;
  the module imports no network library and is directly unit-testable.

### B-21: Hard 24-hour freshness filter
- Derives from: FR-29, FR-36, NFR-23, NFR-24, NFR-26, AC-8, UF-3
- Description: Any news or job record whose normalized date is not within the last 24 hours
  is **dropped, not emitted**, with the drop recorded in quarantine and counted per source.
  All comparisons UTC. **The filter must not be loosened, widened, or bypassed to inflate
  counts** — NFR-24 is explicit that this is graded behaviour and a reviewer will check for
  exactly this temptation. "Fresh" means within 24h of the *scrape* time (A-7).
- Depends on: B-20, D-8, D-12.
- Acceptance: **AC-8** — at least one source (We Work Remotely is the designated case,
  FR-29) shows 0 fresh rows and is reported as 0, not hidden.

### B-22: Cross-run deduplication and accumulation
- Derives from: FR-37, FR-38, NFR-9, AC-9, UF-4
- Description: Wire `seen_urls` (normalized URL **and** content hash) into every Phase II
  path so re-running never re-emits the same article or job. Dedup writes must be atomic so
  concurrent workers cannot double-emit — rely on the database uniqueness guarantee from
  `docs/schema.md`, not on check-then-insert. Repeated runs are safely additive: Phase II is
  designed to be run 3–4×/day over several days with results accumulating, and the README
  reports honest per-category counts **together with the run window** (FR-38).
- Depends on: D-5, B-6.
- Acceptance: **AC-9** — a second Phase II run emits no duplicates of the first run's
  records; duplicate drops are counted and visible, not silent.

### B-23: News sources — the five verified-live feeds
- Derives from: FR-7, FR-26, FR-27, FR-69, D-5
- Description: `python -m src.scrapers.news` monitoring **exactly** these five: TechCrunch
  AI (`/category/artificial-intelligence/feed/`, no full text), The Decoder (`/feed/`, no
  full text), MarkTechPost (`/feed/`, `content:encoded`), MIT Technology Review (`/feed/`,
  `content:encoded`), Hugging Face Blog (`/blog/feed.xml`, no full text, robots `Allow: /`).
  The 2-full-text / 3-summary-only mix is deliberate. **VentureBeat AI is rejected** — feed
  `lastBuildDate` is current but its newest article is 2026-05-19 (~3 months stale); the
  README must state it was verified and dropped (FR-27). A source that blocks, 404s, changes
  structure, or returns zero rows must never abort the run (FR-69).
- Depends on: B-9, B-20, B-21, B-22.
- Acceptance: All five feeds parse; VentureBeat appears nowhere in the fetch path but does
  appear in the README rejection note; killing one feed's connectivity does not stop the
  other four.

### B-24: Full-text extractor with readability fallback
- Derives from: FR-30, OQ-10
- Description: Per-source full-text extractors using site-specific selectors for the three
  summary-only feeds, with a generic readability-style extractor as fallback. `News.summary`
  per PRD OQ-10 default: feed-provided description when present, otherwise LLM-generated
  from extracted text, otherwise `None` — summarization is the one place LLM-generated
  prose is acceptable, and it carries extra weight because the export shows summary in place
  of the full body (FR-100).
- Depends on: B-23, B-12.
- Acceptance: Each of the three summary-only feeds yields non-empty `full_text` via its
  specific extractor; disabling a site-specific selector falls through to readability rather
  than producing an empty body.

### B-25: Job sources — the five verified-live boards
- Derives from: FR-7, FR-28, FR-29, FR-33, FR-69, NFR-20, D-6, OQ-5
- Description: `python -m src.scrapers.jobs` against, exactly: **Remotive**
  (`/api/remote-jobs?search=machine+learning`, ISO `publication_date`; response carries
  redistribution terms → **cite source per record**, NFR-20); **Arbeitnow**
  (`/api/job-board-api`, **`created_at` is a Unix timestamp int** → the distinct date-parser
  branch of FR-33; pagination unconfirmed); **Jobicy**
  (`/api/v2/remote-jobs?count=N&industry=engineering`, ISO+offset `pubDate`; **`tag=`
  returns HTTP 400** — use `industry=` / `geo=`); **HN Jobs** (`hnrss.org/jobs` +
  `hn.algolia.com/api/v1/search_by_date?tags=job`; Algolia job hits lack `story_text` → take
  title/url/created_at and fetch the linked page for the body; YC-skewed, cross-links into
  Startups); **We Work Remotely**
  (`/categories/remote-programming-jobs.rss`, known ~3 weeks stale, **kept deliberately**).
  `Job.role_family` is a free string per PRD OQ-5 default, normalized through a small
  documented mapping table with unmapped values passed through verbatim.
- Depends on: B-9, B-20, B-21, B-22.
- Acceptance: The Arbeitnow epoch branch is separately unit-tested; Jobicy is never called
  with `tag=`; Remotive records carry the source citation; We Work Remotely reports 0 fresh
  rows honestly (feeds AC-8).

### B-26: Playwright browser layer  **[HIGH RISK]**
- Derives from: FR-61, FR-66, FR-67, NFR-2, A-2
- Description: Playwright **async** API with a persistent browser context, randomized
  viewport and user-agent, and human-like delays between actions, for JS-heavy or
  bot-protected sources. **No programmatic captcha solving, ever** — if a source captchas or
  blocks, log it `blocked`, stop hitting it, and document the mitigation strategy in
  `architecture.pdf` (FR-67).
- Depends on: B-9.
- Acceptance: A JS-rendered page yields post-render DOM content; the browser context
  survives multiple sequential page loads without relaunch.
- **Risk (highest in the build): Playwright on Windows inside a spawned thread.** The API
  layer (B-41) starts pipeline runs from a FastAPI process; asyncio subprocess/event-loop
  policy on Windows plus Playwright's own loop requirements is a known failure mode. Decide
  the process model here — most likely a separate spawned **process**, not a thread — and
  verify it *both* headlessly (`python -m ...`) and when launched from the run manager.
  Flag this as a CHECKPOINT to the orchestrator if the process model has architectural
  consequences beyond this module.

### B-27: Startups — YC via Playwright, HN Algolia fallback  **[HIGH RISK]**
- Derives from: FR-7, FR-8, FR-9, FR-14, FR-63, D-7
- Description: The discovery/extraction showcase. YC's `robots.txt` disallows `/companies?*`
  (the faceted/paginated listing) but allows bare `/companies` and `/companies/{slug}`.
  Therefore: load **bare `/companies`** in Playwright, **infinite-scroll it**, harvest
  `/companies/{slug}` hrefs into the work queue (discovery stage), then extract from the
  **allowed detail pages with plain async httpx** (extraction stage). **No request may ever
  be issued to a `/companies?...` URL** — robots-compliant to the letter. Wire the **HN
  Algolia YC-tagged posts fallback from the start** (FR-9), not reactively if YC breaks
  mid-run. Extract into the exact `STARTUP` schema. `Startup.employeeCount` per PRD OQ-9
  default: populate when the source states it, otherwise `None`, **never inferred by the
  LLM**.
- Depends on: B-26, B-5, B-12, B-17.
- Acceptance: `python -m src.scrapers.startups` enqueues detail URLs from a scrolled bare
  listing and extracts real startups; a network trace shows zero `/companies?` requests; the
  HN fallback produces rows when YC is disabled.
- **Risk: YC infinite scroll.** Scroll termination, lazy-render timing, and virtualized
  lists make harvest counts non-deterministic. Bound it by config (scroll rounds / target
  count), make partial harvests resumable via the queue, and never let a short harvest look
  like a complete one.

### B-28: Products — Product Hunt, futuretools, HF Spaces floor
- Derives from: FR-7, FR-10, FR-11, FR-12, FR-13, FR-14, FR-94, NFR-15
- Description: `python -m src.scrapers.products` with: **Product Hunt GraphQL**
  (`https://api.producthunt.com/v2/api/graphql`) using the **cost-weighted 6,250 complexity
  points / 15 min** budget from B-9 — request-count limiting is insufficient here — and
  degrading gracefully (skip the source, log clearly, continue the run) when no token is
  present; **futuretools.io via `sitemap.xml`** for polite discovery, with **no pagination
  crawl** and never requesting `/go/`, `/admin/`, `/api/`, `/auth/`; **`huggingface.co/api/
  spaces?sort=likes`** as the always-works keyless floor so Products can never return empty.
  *(Nice-to-have, FR-13)* `theresanaiforthat.com` is Cloudflare-fronted — Playwright only if
  the higher-priority sources under-deliver.
- Depends on: B-9, B-26 (only for FR-13), B-29.
- **Credential-degraded (OQ-3):** Product Hunt requires `PRODUCT_HUNT_TOKEN`; without it the
  source is skipped with an honest log line and the HF Spaces floor carries the vertical.
  Never fake product rows (FR-94).
- Acceptance: With no `PRODUCT_HUNT_TOKEN` the vertical still produces rows and the skip is
  visible in per-source status; the disallowed futuretools paths are never requested.

### B-29: Pricing derivation rule table  **[INVARIANT]**
- Derives from: FR-96, FR-97, FR-98, FR-99, NFR-29, AC-16, UF-12, D-11
- Description: `Product.pricingModel` is **derived deterministically in code from source
  semantics and never produced by the LLM**. The extraction prompt must not ask the model to
  infer, guess, classify, or emit a pricing tier, and any pricing-like value returned by a
  model is **discarded**. The field is stamped by the caller after schema validation, exactly
  as `source_url` is. Implement the PRD §4.2.1 rules as **a single rule table in code, not
  scattered per-scraper conditionals**, with stable rule IDs: PR-1 stated → `stated`;
  PR-2 HF Spaces → `FREE` / `derived:PR-2`; PR-3 futuretools → mapped from the site's label
  vocabulary / `derived:PR-3` (**the exact vocabulary must be confirmed against the live page
  during implementation and the confirmed mapping recorded back into the PRD table**);
  PR-4 Product Hunt → `UNKNOWN` / `unknown`; PR-5 theresanaiforthat (only if FR-13 built) →
  `derived:PR-5`, mapping confirmed live; PR-6 no applicable rule → `UNKNOWN` / `unknown`.
  Adding a product source requires adding a rule row.
- Depends on: B-1, B-12.
- Acceptance: **AC-16** — every `Product` row carries a `pricing_source` matching an FR-97
  rule-table entry, no extraction prompt mentions pricing, no pricing value is traceable to
  an LLM response, and products with no applicable rule are `UNKNOWN`/`unknown` rather than
  guessed. A reviewer must be able to conclude fabrication is *structurally impossible*, not
  merely unlikely.

### B-30: Entity resolution (three layers) and the mapping log
- Derives from: FR-6, FR-39, FR-50, FR-51, FR-52, FR-53, FR-54, FR-55, AC-10, UF-8, OQ-13
- Description: A **pure, network-free, deterministic, directly unit-testable** resolver
  (FR-39). Layer 1: exact match on case- and whitespace-normalized strings against the
  canonical + alias seed table (cheapest first). Layer 2: fuzzy match (e.g. `rapidfuzz`
  token-sort-ratio) above a **tuned, documented threshold**. Layer 3: below threshold, emit
  the raw string as-is flagged `unresolved: true` — **never wrongly merge, never silently
  drop**. Every decision, including unresolved ones, is written to `entity_mapping_log`
  (raw string, canonical, method, confidence). Canonical names populate `Startup.entityName`,
  `Product.startupName`, and `Job.company`. Per PRD OQ-13 the builder tunes the threshold and
  documents both the value and the **false-merge tests that justify it**.
- Depends on: D-9, D-13.
- Acceptance: **AC-10** — the Entity Mapping Log contains exact, fuzzy, **and** unresolved
  decisions with confidence scores. Unit tests cover the exact/fuzzy/unresolved boundaries
  including deliberate near-miss false-merge cases.

### B-31: Google Sheets exporter (six tabs)  **[HIGH RISK — first run is on submission day]**
- Derives from: FR-70, FR-72, FR-73, FR-74, AC-1, UF-13, OQ-12, D-8
- Description: `gspread` + service account exporter producing exactly six tabs — Startups,
  Products, Research Papers, Jobs, News, Entity Mapping Log — shared with public view
  access, driven **entirely by B-18's mapping** (no tab/column logic here). Idempotently
  re-runnable. The exporter does not create sheets: `GOOGLE_SHEET_ID` must exist and the
  sheet must already be shared with the service account's email (PRD OQ-12 default,
  human-provided).
- Depends on: B-18, B-19.
- **Credential-blocked (OQ-3/OQ-12):** requires `GOOGLE_SERVICE_ACCOUNT_JSON` and
  `GOOGLE_SHEET_ID`. **The Sheets path stays unverified until credentials arrive, and the
  README must say so plainly rather than implying it was tested** (FR-73). Wiring credentials
  later must require no code change beyond `.env` values.
- Acceptance: With credentials absent, the exporter fails loudly and honestly and the
  CSV/XLSX path still satisfies AC-1. With credentials present, six tabs populate and a
  second run does not duplicate rows.
- **Risk:** this path is structurally guaranteed to run for the first time under deadline
  pressure. Mitigate by making every part except the final `gspread` auth call testable
  without credentials, and by asserting the row payloads against the shared mapping offline.

### B-32: Blocked-source handling and the real block incident
- Derives from: FR-67, FR-68, FR-69, NFR-8, NFR-19, AC-11, UF-7
- Description: When a source blocks, mark it `blocked`, stop hitting it, continue the run,
  and **capture concrete evidence into `block_incident`**: what was requested, the actual
  response (status, headers, captured response body), what was tried, and what the production
  mitigation would be. **The Verge** and **Ars Technica** both refuse fetch entirely
  (bot-protected, exact WAF unconfirmed) and are the designated candidates — they are also
  the Playwright-fallback test cases. Evidence must be captured during a **real run**; a
  generic paragraph about anti-bot strategy is explicitly worth less to a reviewer than one
  concrete incident.
- Depends on: D-11, B-9, B-26.
- Acceptance: **AC-11** — one real block incident is stored with captured evidence
  sufficient to write it up without consulting logs.

### B-33: `tests/test_headless_purity.py`  **[INVARIANT]**
- Derives from: FR-3, FR-85, FR-92, AC-4
- Description: A test that **AST-walks `src/`** and fails if any module imports `fastapi`,
  `uvicorn`, `starlette`, or any `app.*` module. The dependency direction is strictly
  one-way. Write this test **during B-core, before B-api exists**, so the boundary is
  enforced from the moment the API layer is introduced.
- Acceptance: **AC-4** — the test passes and the full pipeline runs with `frontend/`
  deleted (and with `app/` deleted).

### B-34: Test suite
- Derives from: FR-87, AC-3, AC-4, AC-15, AC-16, AC-17
- Description: `pytest` covering at minimum: entity resolution (exact/fuzzy/unresolved
  boundaries); date normalization (ISO 8601, RFC 2822, meta tags, relative strings, Unix
  epoch ints, the heuristic fallback, the 24h UTC boundary); `test_headless_purity.py`;
  **zero `source_url` violations across all five record tables**; **pricing derivation** —
  every `Product` row's `pricing_source` is consistent with its `pricingModel` and no pricing
  value originates from an LLM response; **export truncation** — no exported News cell
  exceeds `NEWS_EXCERPT_CHARS`.
- Depends on: B-17, B-18, B-20, B-29, B-30, B-33.
- Acceptance: The full suite passes; AC-3, AC-4, AC-15, AC-16 and AC-17 each map to a named
  passing test.

### B-35: Per-source status and honest reporting
- Derives from: FR-69, FR-77, FR-94, NFR-8, NFR-25, NFR-26, AC-8
- Description: Write per-source state into the D-12 tables from every scraper: idle /
  running / blocked / failed / done, items discovered, items extracted, items dropped by the
  24h filter, items deduped, last run time, last error. Sources yielding zero fresh rows must
  record an honest zero, distinguishable from "never ran" and "failed". When a credential is
  missing or a source is unreachable, the run clearly reports what did and did not execute —
  **mock data must never reach a record table or an export** (FR-94).
- Depends on: D-12, B-21, B-22, B-32.
- Acceptance: A run with a deliberately broken source, a credential-less source, and a stale
  source produces three distinguishable, honest status rows.

### B-36: `python -m src.run_all` convenience entry point  *(Nice-to-have)*
- Derives from: FR-95, FR-7
- Description: Sequences the phases in one command **without weakening the independent
  runnability of each module**.
- Depends on: B-27, B-28, B-11, B-23, B-25, B-30, B-19.
- Acceptance: `run_all` completes a full sequence; each vertical remains independently
  invocable and independently resumable afterwards.

### B-37: Documentation set
- Derives from: FR-88, FR-89, FR-90, FR-91, FR-92, NFR-27, NFR-28, AC-2, AC-12, AC-13
- Description: (a) **`architecture.pdf`**, max 3 pages, exactly four sections: §10.1 scale
  strategy 1,000 → 500,000+ with no code changes (worker scaling, the persisted queue, where
  Redis/SQS replaces SQLite); §10.2 413/429 handling at scale (provider rate budgets, how
  backoff pressure routes traffic down the chain, how thundering-herd retries are avoided —
  jitter, shared token bucket); §10.3 freshness/dedup across distributed nodes (why a shared
  atomically-updated dedup store rather than per-worker in-memory sets, and what backs it);
  §10.4 storage strategy (justify the primary DB, and separately **argue** whether a vector
  store or a graph store adds real value over relational tables with FKs — "not needed" is
  acceptable **if argued, not asserted**). (b) **`README.md`**: setup, every env var, how to
  run each phase and each export, the **actual per-category record counts with the run
  window**, an honest explanation of any shortfall against 1,000/category pointing to
  `architecture.pdf`, the full deviation list D-1…D-12, the robots-override justifications,
  the observed block incident, the FR-97 pricing rule table, a plain statement that the
  exported News tab carries excerpts and why, and a plain statement that the Sheets path is
  unverified until credentials arrive. (c) **`.env.example`** with every var of FR-90 and no
  real secrets; `.env` never committed. (d) **`TOKENS.md`** — a consolidated checklist of
  every credential needed, what it unlocks, where to get it, and whether it was supplied.
  (e) **Repo layout** per FR-92.
- Depends on: B-16 (real counter numbers), B-32 (real incident), B-35 (real counts).
- Acceptance: **AC-2, AC-12, AC-13** — all four §10 sections present in ≤3 pages; README
  states real counts, the run window, and every deviation. Numbers must come from real runs,
  never estimated (NFR-26).

---

# SECTION B-api — `backend/app/` (FastAPI wrapper)

> **DEPENDS ON: ALL OF B-core.** Do not begin this section until the headless pipeline runs
> end-to-end and `tests/test_headless_purity.py` (B-33) passes. `app/` imports `src.*`
> freely; `src/` must never import `app.*`, `fastapi`, `uvicorn`, or `starlette` (FR-3).
> **This section produces `docs/api-contract.md` (B-50), which unblocks the frontend.**

### B-40: FastAPI application skeleton, localhost-only binding
- Derives from: FR-3, FR-85, NFR-1, NFR-21, NFR-22
- Description: `backend/app/` FastAPI app that imports `src` and exposes it over HTTP.
  **Binds to localhost only, no authentication, and must not be exposed publicly, because
  run-control endpoints trigger process execution** (NFR-22). Secrets are never rendered in
  any response (NFR-21). Killing the API must not affect a running headless pipeline (FR-85).
- Depends on: B-33 (purity test in place first).
- Acceptance: The app starts and serves; the purity test still passes; stopping the API
  mid-run leaves the pipeline process unaffected.

### B-41: Run manager — start/stop per phase and per vertical
- Derives from: FR-75, FR-93, NFR-22, UF-10, OQ-7
- Description: Start and stop each phase and each vertical independently (Phase I
  startups / products / papers; Phase II news / jobs; entity resolution; export), with
  current run state visible at all times. Per PRD OQ-7 default the dashboard is **read-only
  except phase start/stop and queue requeue** — no record editing, because that would
  compromise provenance.
- Depends on: B-6, B-40, and **B-26's process-model decision**.
- Acceptance: Each phase/vertical starts and stops independently; run state is queryable at
  any moment; a stopped run leaves the queue in a reclaimable state, not a corrupt one.
- **Risk:** this is where the Playwright-on-Windows-in-a-spawned-context failure mode
  (B-26) will actually surface. Verify the YC vertical specifically when launched *through*
  the run manager, not only from the CLI.

### B-42: SSE live log streaming
- Derives from: FR-76, FR-86
- Description: Stream the structured JSONL pipeline log to the UI as it is written, with at
  minimum **level and source filtering**. Must tolerate log rotation, a very fast writer, and
  a client that disconnects and reconnects.
- Depends on: B-4, B-40.
- Acceptance: A client connected during an active run receives lines within a second of
  their being written; filtering by level and by source works server-side; a disconnect does
  not wedge the writer or leak a handle.

### B-43: Per-source status endpoints
- Derives from: FR-77, FR-94, NFR-26
- Description: Expose the full FR-77 grid per configured source: idle / running / blocked /
  failed / done, items discovered, extracted, dropped by the 24h filter, deduped, last run
  time, last error. Zero-yield sources must be returned as honest zeros, never omitted.
- Depends on: D-12, B-35, B-40.
- Acceptance: A source that ran and produced zero is distinguishable in the response from
  one that never ran and one that failed.

### B-44: LLM fallback-chain endpoints
- Derives from: FR-49, FR-78, AC-6, AC-7
- Description: Expose the active chain **in rung order** plus live per-rung counters:
  attempts, successes, 429s, 413s/truncations, validation rejections, fall-throughs. A
  reviewer must be able to see fall-through actually happening.
- Depends on: D-10, B-16, B-40.
- Acceptance: Counters update live during a run and reflect the same source of truth as the
  architecture-doc numbers.

### B-45: Work-queue depth endpoints
- Derives from: FR-79, FR-22, OQ-7
- Description: Queue depth by state (`pending` / `in_progress` / `done` / `failed`) per
  vertical, **including leased-but-expired items** as a distinct figure. Per OQ-7, also
  expose requeue of `failed` items (the one permitted mutation beyond run control).
- Depends on: D-3, B-5, B-40.
- Acceptance: Depths match a direct SQL count; leased-but-expired is reported separately
  from `in_progress`.

### B-46: Entity mapping log endpoint
- Derives from: FR-80, FR-54, AC-10
- Description: Browse and filter `entity_mapping_log` by method (`exact` / `fuzzy` /
  `unresolved`) and by confidence, so wrong merges and unresolved names are both auditable.
  Paginated.
- Depends on: D-9, B-30, B-40.
- Acceptance: Filtering by method and by confidence range returns correct, paginated results.

### B-47: Data explorer endpoints for all six categories
- Derives from: FR-1, FR-81, FR-101, NFR-25, NFR-28
- Description: Browsable, filterable, paginated endpoints for Startups, Products, Research
  Papers, Jobs, News, Entity Mapping Log. The traceable `source_url` is present on **every**
  row. The Products payload includes `pricingModel` **and** `pricing_source` side by side and
  supports filtering by `pricing_source` (`stated` / `derived:*` / `unknown`) (FR-101). The
  News payload serves the locally stored **`full_text`** — the UI reads SQLite, not the
  export (FR-101) — while the response makes clear that the exported tab carries the FR-100
  excerpt. Provenance metadata (`date_confidence`, `pricing_source`, `unresolved`,
  `collectedAt`, `schemaVersion`, `recordType`) is never flattened away.
- Depends on: D-2, D-14, B-3, B-40.
- Acceptance: Every row of every category carries a non-empty `http(s)` traceable URL;
  products filter correctly by `pricing_source`; news rows carry complete `full_text`.

### B-48: Quarantine endpoints
- Derives from: FR-1, FR-36, FR-37, FR-82, NFR-26, AC-14, UF-11
- Description: Expose, countable and browsable by reason: records rejected by the
  `source_url` gate, records dropped by the 24h filter, and records dropped as duplicates.
  Dropped data is evidence that the guards work and must be visible, not hidden.
- Depends on: D-8, B-17, B-21, B-22, B-40.
- Acceptance: Counts by reason are exposed and a quarantined record's failure reason is
  readable per row.

### B-49: Export trigger endpoints
- Derives from: FR-70, FR-71, FR-73, FR-74, FR-75, UF-13
- Description: Trigger the CSV/XLSX export and the Sheets export from the API, surfacing
  progress, result, and — for Sheets — the honest "unverified / credentials missing" state
  rather than a silent failure.
- Depends on: B-19, B-31, B-41.
- Acceptance: Triggering an export twice does not duplicate rows; a missing Google
  credential produces an explicit, readable error state, not a generic 500.

### B-50: `docs/api-contract.md` — the contract for the frontend  **[UNBLOCKS FRONTEND]**
- Derives from: FR-75–FR-82, FR-85, FR-101, AC-14
- Description: Document every endpoint the dashboard consumes: path, method, query/filter
  parameters, response shape, pagination model, error shapes, and the SSE stream format and
  its event types. This file is **owned solely by this agent**; the frontend conforms to it
  and never edits it. If the frontend later needs something the contract lacks, that gap is
  routed back here through the orchestrator.
- Depends on: B-41 … B-49.
- Acceptance: A frontend agent with no access to `app/` source can implement every FR-75 …
  FR-82 and FR-101 view from this file alone. **Once written and stable, this file is frozen
  and the frontend may begin.**

### B-51: API-layer smoke verification
- Derives from: NFR-8, NFR-22, AC-14
- Description: Verify every documented endpoint actually starts and responds against a
  populated database — including the SSE stream under an active run. An endpoint that could
  not be exercised must be reported as unverified, not assumed working.
- Depends on: B-50.
- Acceptance: Every endpoint in `api-contract.md` returns a real response against real data;
  any that could not be exercised is explicitly listed as unverified.

### B-52: Boundary re-verification after the API exists
- Derives from: FR-3, FR-85, AC-4
- Description: Re-run `tests/test_headless_purity.py` with `app/` fully built, and confirm
  the pipeline still runs with both `app/` and `frontend/` deleted.
- Depends on: B-33, B-50.
- Acceptance: **AC-4** holds after the API layer exists — the one-directional dependency was
  not quietly violated during B-api.

---

## Credential-blocked / credential-degraded tasks

Per PRD OQ-3, no task is blocked from being **built**; several are blocked from being
**verified**. Every one must degrade gracefully and report honestly — never fake output
(FR-94, NFR-26).

| Task | Credential | Behaviour without it |
|---|---|---|
| B-13, B-14, B-15, B-16 | `GEMINI_API_KEY` / `GROQ_API_KEY` / `OPENROUTER_API_KEY` | Buildable; **AC-6 and AC-7 evidence require at least one working key**. Rungs with no key are skipped with an honest log line. |
| B-11b | `GITHUB_TOKEN` | Works unauthenticated at 60 req/hr; must throttle and report the reduced mode, not silently drop stars. |
| B-28 | `PRODUCT_HUNT_TOKEN` | Product Hunt is skipped with a clear log line; the HF Spaces keyless floor carries the vertical so Products is never empty. |
| B-31, B-49 | `GOOGLE_SERVICE_ACCOUNT_JSON`, `GOOGLE_SHEET_ID` | **Path stays unverified**; README must state so plainly (FR-73). CSV/XLSX satisfies AC-1 in the meantime. |

## Highest-risk tasks in this file

1. **B-26 / B-41 — Playwright on Windows launched from the API's spawned context.** Most
   likely hard failure. Decide the process model early; verify both CLI and run-manager
   paths. Raise a CHECKPOINT if the process model reaches beyond this module.
2. **B-27 — YC infinite scroll.** Non-deterministic harvest; bound by config, make partial
   harvests resumable, never let a short harvest masquerade as complete.
3. **B-31 — Google Sheets export first-run-on-submission-day.** Structurally guaranteed to
   be exercised under deadline pressure. Make everything except the final auth call testable
   without credentials.
4. **SQLite write contention** (schema-side D-15) surfaces here as intermittent failures
   under B-6's worker counts and the concurrently-running B-40 API process.
5. **B-19 end-to-end milestone slipping.** If the gate + export milestone is passed with
   anything unverified, every later milestone inherits the defect.

## Carried-forward risks (non-blocking open questions touching this layer)

- **OQ-3** credential availability — see the table above.
- **OQ-4** `ResearchPaper` traceable URL is `paper_url`; the gate (B-17) applies there.
- **OQ-5** `Job.role_family` is a free string normalized via a documented mapping table,
  unmapped values passed through verbatim (B-25).
- **OQ-6** Entity Mapping Log tab column set — the richer 7-column default is used; if the
  human restricts it to the 4 named columns, that changes `export/mapping.py` (B-18) only.
- **OQ-8** arXiv categories/lookback configurable and record-capped; the 24h filter does not
  apply to papers (B-10).
- **OQ-9** `Startup.employeeCount` populated only when stated, else `None`, never LLM-
  inferred (B-27).
- **OQ-10** `News.summary` — feed description, else LLM-generated, else `None` (B-24).
- **OQ-11** submission deadline unknown; it determines how many Phase II accumulation runs
  fit the window and therefore the README counts (B-22, B-37).
- **OQ-12** the human creates and shares the target Sheet; the exporter does not create
  sheets (B-31).
- **OQ-13** fuzzy threshold tuned and documented by the builder with justifying false-merge
  tests (B-30).
- **OQ-14** canonical seed list is builder-compiled reference data owned by the DB layer
  (D-13); B-30 consumes it and must tolerate the human editing it.

---

## Coverage check — IDs claimed by this file

**B-core FRs:** 1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22,
23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45,
46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68,
69, 70, 71, 72, 73, 74, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100

**B-api FRs:** 3, 75, 76, 77, 78, 79, 80, 81, 82, 85, 101 *(plus 1, 22, 36, 37, 49, 54, 70,
71, 73, 74 re-surfaced through endpoints)*

**Not claimed here (frontend-owned):** FR-83, FR-84 — and the *rendering* half of FR-75–FR-82,
FR-101, which appear in `frontend_tasks.md`.

**NFR:** 1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24,
25, 26, 27, 28, 29 *(all 29; NFR-4 is claimed only as the constraint the frontend owns)*

**AC:** 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 15, 16, 17 *(AC-14 is frontend-owned; the
API half of it is B-43…B-49)*
