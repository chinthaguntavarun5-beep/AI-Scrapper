# Product Requirements Document: AI Intelligence Graph — Ingestion & Extraction Pipeline

> **Derived from:** `docs/source-brief.md` (raw human requirements) + `docs/resolved-decisions.md`
> (live verification performed 2026-08-16 plus explicit human decisions), plus two blocking questions
> answered by the human on 2026-08-16 (recorded in §7.1 Resolved).
> **Precedence rule:** where the sources conflict, `resolved-decisions.md` and the §7.1 resolutions
> win. Every such conflict is recorded in **Appendix A — Documented Deviations** so it survives into
> the README.
> **Traceability:** every numbered section of the source brief (§1–§12) maps to at least one
> requirement ID here. See **Appendix B — Coverage Matrix**. Downstream task files must cite these IDs.

---

## 1. Overview

This project builds a working, demonstrable, async, fault-tolerant multi-source data ingestion
pipeline for an "AI Intelligence Graph". It scrapes and normalizes five categories of AI-ecosystem
data — startups, products, research papers, jobs, and news — from real, live, public sources; uses a
free-tier LLM fallback chain to convert messy HTML/text into fixed, validated JSON schemas; resolves
noisy entity names to canonical ones; and exports everything to a six-tab Google Sheet plus a public
GitHub repository with a written architecture document. It is delivered as a take-home technical
assessment, so it is graded not only on the data it produces but on *how it behaves under stress*:
rate limits, oversized payloads, bot protection, stale sources, and restarts. A second, human-added
deliverable is a **live operations dashboard and data explorer** that makes the otherwise-invisible
backend observable: run control, streaming logs, per-source status, LLM fallback counters, work-queue
depth, and browsable output tables including a quarantine view. The single hardest correctness
requirement is provenance: **every emitted record must carry a real, traceable `source_url`**, and no
record — and no *field* the LLM is structurally barred from producing — may ever be invented.

---

## 2. Goals & Non-Goals

### 2.1 Goals

- **G-1** Ship a pipeline that runs end-to-end against *real* live sources and *real* LLM APIs and
  produces *real*, sourced records — not mocks, not fixtures, not fabricated rows.
- **G-2** Demonstrate **scale thinking through architecture**: the same code reaches 500,000+ records
  by changing configuration (worker counts, concurrency, pagination breadth, run duration) rather
  than by rewriting extraction logic.
- **G-3** Demonstrate **graceful degradation**: 429s, 413s/context overflows, bot blocks, dead
  sources, missing credentials, and killed processes are all handled and *reported honestly* rather
  than hidden.
- **G-4** Guarantee **provenance and correctness over volume**: quarantine bad records instead of
  emitting them; drop stale records instead of loosening the freshness filter; mark unknown values
  `UNKNOWN` instead of guessing them.
- **G-5** Make the system **observable** through a live ops dashboard and data explorer.
- **G-6** Produce the full documentation set (README, `architecture.pdf`, `.env.example`, tests,
  `TOKENS.md`) that makes the above legible to a reviewer in minutes.
- **G-7** Operate at **zero LLM cost** — free-tier providers only.

### 2.2 Non-Goals (explicitly out of scope — document, do not build)

- **NG-1** Captcha-solving services or paid anti-bot/proxy infrastructure (2Captcha, Bright Data,
  ScraperAPI, etc.). Strategy is *documented* in `architecture.pdf` instead.
- **NG-2** A production distributed job queue (Kafka, Celery + Redis cluster). Local `asyncio` plus a
  persisted SQLite work queue is the implementation; the broker swap is *documented*.
- **NG-3** A deployed vector or graph database. One is chosen and *argued for in writing*; local dev
  uses SQLite (Postgres as the documented production target).
- **NG-4** Any login-gated or paywalled source requiring credentials not supplied by the human.
- **NG-5** Actually collecting 500,000 records up front. The demo run targets a few hundred rows per
  category; 500k is an *architecture* requirement, not a runtime one.
- **NG-6** Paid LLM tiers, and DeepSeek as a *runtime* provider (no free tier). DeepSeek remains
  supported as a config-only slot.
- **NG-7** Mobile-first or tablet UI. Minimum design width is 1280px (14" laptop).
- **NG-8** Multi-tenant auth, user accounts, or public hosting of the dashboard. Single local operator.
- **NG-9** Padding record counts by loosening the 24-hour filter, backdating, or synthesizing rows.
- **NG-10** Publishing full third-party article bodies to a public surface. Full text is retained
  locally; exports carry an excerpt plus summary (FR-100).

---

## 3. Target Users

| User | What they need |
|---|---|
| **The assessment reviewer** (primary) | To open a Google Sheet and a repo and, within minutes, verify: records are real and traceable to a URL, the freshness filter genuinely works, the LLM fallback chain genuinely fell through, entity resolution decisions are auditable, and the architecture doc shows credible scale reasoning. They will actively look for fabricated data, placeholder URLs, and a loosened 24h filter. |
| **The operator / builder** (the human running this) | To run each phase independently, watch it live, see which sources are producing and which are blocked, resume after a crash without re-scraping, know exactly which credentials are still missing, and get honest counts to report. |
| **The downstream data consumer** (implied, future) | Clean, schema-conformant, deduplicated, canonically-named records with auditable provenance, derivation, and freshness metadata, suitable for loading into an intelligence graph. |

---

## 4. Functional Requirements

Every requirement is **[Must]** unless marked **[Nice-to-have]**.
IDs FR-96 and above were appended after the §7.1 resolutions; earlier IDs are unchanged and remain
stable for citation by downstream task files.

### 4.1 Non-Negotiable Invariants (highest priority — violations are build failures)

These are first-class requirements, not guidance. Downstream agents may not trade them away for
volume, speed, or convenience.

- **FR-1 [Must] — SOURCE URL TRACEABILITY (INSTANT-DISQUALIFICATION INVARIANT).**
  Every record that reaches any output surface (SQLite record tables, Google Sheet, CSV/XLSX, UI
  data explorer) **must** carry a real, fetchable `source_url` that traces back to the page the data
  was extracted from. No placeholder URLs, no LLM-invented URLs, no empty strings, no `example.com`.
  This is graded as an instant-disqualification criterion and is therefore treated as a correctness
  invariant. It **must** be enforced in three independent places:
  1. A database-level `CHECK(source_url LIKE 'http%')` constraint on every record table.
  2. A runtime gate, `src/validation/source_url_gate.py`, through which every record passes before
     persistence.
  3. A test asserting **zero** violations across all five record tables.
  Records failing the gate are written to a `quarantine` table with the failure reason. They **must
  never** enter a record table and **must never** be silently discarded — quarantined records are
  visible in the UI (FR-82) and counted in the README.
- **FR-2 [Must]** The LLM **never sees and never invents a source URL.** The URL is never placed in
  any prompt; it is stamped onto the record by the calling code *after* schema validation succeeds.
  The same treatment is extended to `Product.pricingModel` (FR-96): fields in this class are
  structurally impossible for the model to fabricate because the model is never asked for them.
- **FR-3 [Must]** **Headless purity.** The pipeline core (`src/`) must never import `fastapi`,
  `uvicorn`, `starlette`, or any `app.*` module. The entire pipeline must remain runnable with no UI
  present via `python -m src.scrapers.<vertical>`. Enforced by `tests/test_headless_purity.py`, which
  AST-walks `src/`. (The UI/API layer may import `src`; the dependency is strictly one-directional.)
- **FR-4 [Must]** **URL discovery and page extraction are two distinct stages**, connected *only* by
  a persisted SQLite work queue with lease semantics. Scaling either stage is a configuration change
  (`DISCOVERY_WORKERS`, `EXTRACTION_WORKERS`, pagination breadth), never a code change.
- **FR-5 [Must]** **Never silently coerce bad LLM output.** A schema-validation failure is logged and
  falls through to the next provider in the chain. Never repair, never guess, never default-fill a
  field the model failed to produce.
- **FR-6 [Must]** **Entity resolution never wrongly merges.** Below the fuzzy-match threshold, the
  raw string is emitted flagged `unresolved`. Every resolution decision — including unresolved ones —
  is written to the `entity_mapping_log` table, which *is* the graded Entity Mapping Log tab.

### 4.2 Phase I — Bulk Entity Acquisition: Startups & Products (brief §4.1)

- **FR-7 [Must]** Each vertical ships as an independently runnable scraper module, invocable as
  `python -m src.scrapers.startups`, `...products`, `...papers`, `...news`, `...jobs`, and each is
  independently resumable (FR-24).
- **FR-8 [Must]** **Startups — Y Combinator via Playwright (the discovery/extraction showcase).**
  YC's `robots.txt` disallows `/companies?*` (the faceted/paginated listing) but allows bare
  `/companies` and `/companies/{slug}` detail pages. The build must therefore: load bare `/companies`
  in Playwright, infinite-scroll it, harvest `/companies/{slug}` hrefs into the work queue
  (discovery stage), then extract from the *allowed* detail pages with plain async httpx
  (extraction stage). Robots-compliant to the letter; no request may ever be issued to a
  `/companies?...` URL.
- **FR-9 [Must]** **Startups fallback — HN Algolia YC-tagged posts**, wired from the start (not
  added reactively if YC breaks mid-run).
- **FR-10 [Must]** **Products — Product Hunt GraphQL** (`https://api.producthunt.com/v2/api/graphql`)
  adapter. Its free non-expiring token has a **cost-weighted budget of 6,250 complexity points per
  15 minutes** — request-count limiting is insufficient for this source. The adapter must degrade
  gracefully (skip the source, log clearly, continue the run) when no token is present.
- **FR-11 [Must]** **Products secondary — futuretools.io via `sitemap.xml`** for polite discovery
  (no pagination crawl). Robots allows all except `/go/`, `/admin/`, `/api/`, `/auth/` — those paths
  must never be requested.
- **FR-12 [Must]** **Products floor — `https://huggingface.co/api/spaces?sort=likes`**, an
  always-works keyless source so the Products vertical can never return empty.
- **FR-13 [Nice-to-have]** `theresanaiforthat.com` is Cloudflare-fronted (`/cdn-cgi/` present). Use
  Playwright only if the higher-priority Products sources under-deliver.
- **FR-14 [Must]** Extract into the exact `STARTUP` and `PRODUCT` schemas of §4.8.
- **FR-15 [Must]** Per-domain concurrency is capped by an `asyncio.Semaphore`
  (`MAX_CONCURRENCY_PER_DOMAIN`, default 8) with randomized delay jitter between requests to the same
  domain.
- **FR-96 [Must] — `pricingModel` is derived in code, never by the LLM.** See §4.2.1 below.
- **FR-97 [Must] — Per-source pricing derivation rules are a reviewable table.** See §4.2.1 below.
- **FR-98 [Must] — Every product record records *how* its pricing was derived.** See §4.2.1 below.
- **FR-99 [Must] — `pricingModel` gains an `UNKNOWN` member.** See §4.2.1 below.

#### 4.2.1 Product pricing derivation (resolution of OQ-1)

- **FR-96 [Must]** `Product.pricingModel` is **derived deterministically in code from source
  semantics and is never produced by the LLM.** The extraction prompt must not ask the model to
  infer, guess, classify, or emit a pricing tier, and any pricing-like value returned by a model is
  discarded. The field is stamped by the caller *after* schema validation, exactly as `source_url`
  is (FR-2). A reviewer must be able to conclude that a fabricated pricing tier is structurally
  impossible, not merely unlikely.
- **FR-97 [Must]** The derivation rules live in this PRD as a **reviewable table**, are implemented
  as a single rule table in code (not scattered per-scraper conditionals), and each rule carries a
  stable **rule ID**:

  | Rule ID | Applies to | Signal used | Resulting `pricingModel` | `pricing_source` value | Rationale |
  |---|---|---|---|---|---|
  | **PR-1** | Any source that explicitly declares pricing in a field or on the page | Parsed explicit pricing field/label | The declared tier, mapped to the literal | `stated` | The source itself asserts it; we are transcribing, not inferring. |
  | **PR-2** | Hugging Face Spaces (`/api/spaces?sort=likes`) | Platform semantics: publicly listed Spaces are free to view and use | `FREE` | `derived:PR-2` | Deterministic property of the platform's public listing, not a judgement about the product. |
  | **PR-3** | futuretools.io | The site publishes its own pricing label per tool | Mapped from the site's label vocabulary to the literal | `derived:PR-3` | The source's own taxonomy maps onto ours; the exact label vocabulary **must be confirmed against the live page during implementation** and the confirmed mapping recorded in this table. |
  | **PR-4** | Product Hunt GraphQL | No reliable pricing field is exposed by the API | `UNKNOWN` | `unknown` | No deterministic signal exists; guessing is forbidden (FR-96). |
  | **PR-5** | theresanaiforthat.com *(only if FR-13 is built)* | The site publishes a pricing badge per tool | Mapped from the site's badge vocabulary | `derived:PR-5` | Same reasoning as PR-3; mapping must be confirmed live before use. |
  | **PR-6** | Any source with no applicable rule and no stated signal | — | `UNKNOWN` | `unknown` | Anti-fabrication default of last resort. |

  Adding a product source requires adding a rule row here; a source with no rule falls to PR-6 and
  is never silently assigned a tier.
- **FR-98 [Must]** `Product` carries an audit field, **`pricing_source: str`**, whose value is
  `"stated"`, `"derived:<rule-id>"` (e.g. `derived:PR-2`), or `"unknown"`. This field must be
  persisted, **exported in the Products tab**, and **displayed in the dashboard's product table**
  (FR-101), so a reviewer can tell an asserted tier from a derived one at a glance without reading
  code.
- **FR-99 [Must]** `Product.pricingModel` is extended to
  `Literal["FREE","FREEMIUM","PAID","ENTERPRISE","UNKNOWN"]`. `UNKNOWN` is used **only** when no
  rule applies (PR-4/PR-6) and is never a substitute for a signal that exists. This is a deliberate,
  documented schema deviation (Appendix A, **D-11**) taken because inventing a pricing tier would
  violate the anti-fabrication invariant, and because the alternative — rejecting every product
  without explicit pricing — would empty the Products vertical.

### 4.3 Phase I — Bulk Entity Acquisition: Research Papers (brief §4.2)

- **FR-16 [Must]** **arXiv API** (`http://export.arxiv.org/api/query`) is the primary papers source,
  used *instead of* scraping arXiv HTML. Requests must be paced at **no faster than 1 request per
  3 seconds** per arXiv's published API Terms of Use.
- **FR-17 [Must]** **Papers with Code is dead** (302s to `huggingface.co/papers/trending`; sunset
  2025-07-24) and must not be built against. It is replaced by
  **`https://huggingface.co/api/daily_papers?limit=N`**, which returns JSON with `id` (arXiv ID),
  `title`, `summary`, `publishedAt`, `authors`, `upvotes`, and **pre-resolved `githubRepo` and
  `githubStars`**. `huggingface.co/robots.txt` is `Allow: /`.
- **FR-18 [Must]** For every resolved GitHub repo, call the GitHub REST API
  (`GET /repos/{owner}/{repo}`) for a **live** `stargazers_count`, and record `collectedAt` alongside
  it so staleness is auditable.
- **FR-19 [Must]** Where HF supplies a cached `githubStars`, **diff it against the live count** and
  log the delta as a concrete staleness demonstration for the architecture doc.
- **FR-20 [Must]** GitHub calls must work **unauthenticated** (60 req/hr) and must use `GITHUB_TOKEN`
  when present (5,000 req/hr, plus an approximate 100-concurrent secondary ceiling that the rate
  limiter must respect). Rate-limit headers must be honored, not just assumed.
- **FR-21 [Nice-to-have]** For arXiv-only papers with no HF-supplied repo, attempt a best-effort
  GitHub search by paper title. Any such match must be logged and flagged as
  **best-effort/unconfirmed**, never presented as authoritative.

### 4.4 Two-Stage Architecture, Work Queue & Checkpointing (brief §4.3, §4.4)

- **FR-22 [Must]** A **persisted work queue** table stores URLs with states
  `pending / in_progress / done / failed`, plus lease fields (lease owner, lease expiry, attempt
  count, last error) so an abandoned `in_progress` item is safely reclaimable. No message broker is
  used at this scale.
- **FR-23 [Must]** **Discovery workers** (pagination/listing crawl) only *write* URLs into the queue.
  **Extraction workers** (per-item scrape) only *read/lease* from it. The two stages must be
  independently runnable and independently scalable.
- **FR-24 [Must]** **Checkpointing & resumability.** Every scraper persists progress (e.g. a
  `scrape_state` table) such that a killed and restarted run (a) does not re-scrape completed URLs
  and (b) does not lose partially completed work. This must be demonstrably true, not merely
  intended.
- **FR-25 [Must]** Going from ~1,000 to 500,000+ records must require only: widening the seed
  URL/pagination list, raising the concurrency semaphore and worker counts, and running more worker
  processes against the same queue. It must **not** require rewriting extraction logic.

### 4.5 Phase II — Freshness Pipeline: News & Jobs (brief §5)

- **FR-26 [Must]** Monitor exactly these **five verified-live news sources**:

  | Source | Feed | Full text in feed? |
  |---|---|---|
  | TechCrunch AI | `https://techcrunch.com/category/artificial-intelligence/feed/` | No → needs extractor |
  | The Decoder | `https://the-decoder.com/feed/` | No → needs extractor |
  | MarkTechPost | `https://www.marktechpost.com/feed/` | Yes (`content:encoded`) |
  | MIT Technology Review | `https://www.technologyreview.com/feed/` | Yes (`content:encoded`) |
  | Hugging Face Blog | `https://huggingface.co/blog/feed.xml` | No → extractor; robots `Allow: /` |

  The mix (2 full-text, 3 summary-only) is deliberate: it forces the per-source extractor and the
  readability fallback to earn their place.
- **FR-27 [Must]** **VentureBeat AI is rejected as a source** — its feed's `lastBuildDate` is current
  but its newest article is 2026-05-19 (~3 months stale). The README must state that it was verified
  and dropped; silently including a dead feed would be worse.
- **FR-28 [Must]** Monitor exactly these **five verified-live job boards**, all keyless:

  | Source | Endpoint | Parsing note |
  |---|---|---|
  | Remotive | `https://remotive.com/api/remote-jobs?search=machine+learning` | ISO `publication_date`; response carries redistribution terms → cite source per record |
  | Arbeitnow | `https://www.arbeitnow.com/api/job-board-api` | **`created_at` is a Unix timestamp int** → distinct date-parser branch; pagination unconfirmed |
  | Jobicy | `https://jobicy.com/api/v2/remote-jobs?count=N&industry=engineering` | ISO+offset `pubDate`; **`tag=` returns HTTP 400** — use `industry=` / `geo=` |
  | HN Jobs | `https://hnrss.org/jobs` + `https://hn.algolia.com/api/v1/search_by_date?tags=job` | Algolia job-tagged hits lack `story_text` → take title/url/created_at, fetch linked page for body; YC-skewed, cross-links into Startups |
  | We Work Remotely | `https://weworkremotely.com/categories/remote-programming-jobs.rss` | Known stale (~3 weeks) — kept deliberately |

- **FR-29 [Must]** **We Work Remotely is kept despite being stale.** It will yield zero rows under
  the 24h filter, and that is the point: "this source produced 0 fresh records today" is positive
  evidence that the freshness filter actually works. It must be reported as 0, not hidden.
- **FR-30 [Must]** A per-source full-text extractor (site-specific selectors) with a generic
  readability-style extractor as fallback for news articles.
- **FR-31 [Must]** A **date normalization module** (`src/utils/date_parser.py`), independent of any
  single scraper, that parses **explicit timestamps** in whatever format a site emits: ISO 8601,
  RFC 2822, site-specific formats, and `<meta>` tags such as `article:published_time`.
- **FR-32 [Must]** The same module parses **relative strings** — "2 hours ago", "yesterday",
  "3d ago", "just now" — resolved against the scrape timestamp.
- **FR-33 [Must]** The same module handles **Unix epoch integers** (required by Arbeitnow's
  `created_at`) as a distinct, separately-tested branch.
- **FR-34 [Must]** The same module implements a **documented heuristic fallback** for sources with no
  reliable date signal: e.g. "not seen in the last completed crawl of this listing page" as a proxy
  for "new". Every use of the fallback is logged distinctly from a confirmed timestamp.
- **FR-35 [Must]** Every news and job record carries
  **`date_confidence: Literal["confirmed", "heuristic"]`** so a reviewer can see exactly when the
  system is guessing.
- **FR-36 [Must]** **Hard 24-hour filter.** Any news or job record whose normalized date is not
  within the last 24 hours is **dropped, not emitted**. All comparisons use UTC consistently. The
  filter must **not** be loosened, widened, or bypassed to inflate counts (see NFR-24).
- **FR-37 [Must]** **Cross-run deduplication.** A persisted `seen_urls` store keyed on **normalized
  URL** *and* on **content hash** (for pages whose URL is stable but whose content changes) ensures
  re-running the crawler never re-emits the same article or job. Dedup writes must be atomic so
  concurrent workers cannot double-emit.
- **FR-38 [Must]** **Accumulation across runs.** Because `seen_urls` makes repeated runs safely
  additive, Phase II is designed to be run 3–4× per day over several days, with results accumulating.
  The README reports honest per-category counts **together with the run window** that produced them.
- **FR-39 [Must]** `date_parser` and the entity resolver must be pure, network-free, deterministic
  units directly unit-testable (they are the two most gradeable pure-logic components).

### 4.6 Phase III — LLM Extraction Engine (brief §6)

- **FR-40 [Must]** **Uniform interface.** One entry point in `src/llm/orchestrator.py`:
  `extract(raw_text: str, schema: type[BaseModel]) -> BaseModel | None`, which internally tries
  providers in chain order. Callers never know which provider served them.
- **FR-41 [Must]** **The fallback chain is parsed from the `LLM_CHAIN` env var and never
  hardcoded.** Default value:
  ```
  gemini:gemini-2.5-flash → gemini:gemini-2.5-flash-lite → groq:llama-3.3-70b-versatile
    → groq:llama-3.1-8b-instant → openrouter:auto-free
  ```
  This replaces the brief's `Gemini Flash → Groq → DeepSeek` chain because **DeepSeek has no free
  tier** and the human requires free-tier-only providers (Appendix A, D-2).
- **FR-42 [Must]** An `openai_compat.py` adapter must exist so that **DeepSeek, Ollama, and any other
  OpenAI-compatible provider are addable as chain rungs by configuration alone**, with zero code
  change.
- **FR-43 [Must]** **429 handling.** Exponential backoff with jitter
  (`delay = base * 2**attempt + random.uniform(0, jitter)`), a capped retry count per provider, then
  **fall through to the next provider** rather than failing the record. Rung-1 (Gemini Flash,
  ~10 RPM / 250–500 RPD after the 2025-12-07 free-tier cut) is *expected* to exhaust mid-run;
  `gemini-2.5-flash-lite` (~15 RPM / 1,000 RPD) is an explicit second rung *within* Gemini before
  crossing to Groq. Real fall-through is a feature, not a failure — it produces real numbers for the
  architecture doc.
- **FR-44 [Must]** **413 / context-overflow handling**, applied *before* any provider call:
  1. **Strip boilerplate** (nav, footer, `<script>`, `<style>`, cookie banners) using the HTML
     parser — never the LLM — *before* counting tokens.
  2. **Estimate token count** (char/4 heuristic acceptable; a real tokenizer preferred) and
     truncate or chunk to stay under **each provider's** specific context limit.
  3. **Priority truncation:** when chunking is required, prioritize the sections most likely to
     contain the target fields — title, byline/authors, date, first N paragraphs — over
     mid-document content. This prioritization must be stated explicitly in the architecture doc.
- **FR-45 [Must]** **Structured output.** Each provider is prompted to return **JSON only** matching
  the target Pydantic schema. Output is parsed *through* the schema; validation failure is logged and
  falls through (FR-5). Never coerce, never repair. Caller-stamped fields (`source_url`,
  `pricingModel`, `pricing_source`) are excluded from what the model is asked to produce.
- **FR-46 [Must]** **One frozen system prompt** is used across all extractions, so Groq's prompt
  caching of a constant system prompt applies (cached prompt tokens do not count toward limits).
- **FR-47 [Must]** **`openrouter:auto-free` is a pseudo-entry that expands at orchestrator init**:
  GET the public, unauthenticated `https://openrouter.ai/api/v1/models`, filter to
  `pricing.prompt == "0"`, sort by `context_length` descending. **Free model IDs must never be
  hardcoded** — OpenRouter's free lineup rotates. If that endpoint ever requires auth or fails, the
  chain degrades silently to Groq, which carries the load.
- **FR-48 [Must]** **Provenance.** The record's `source_url` is retained untouched through the LLM
  stage and stamped after validation (FR-2). The LLM structures content that already has a URL
  attached; it never supplies one.
- **FR-49 [Must]** Per-provider, per-run counters must be recorded and exposed: attempts, successes,
  429s, 413s/truncations, validation rejections, and fall-throughs to the next rung. These feed both
  the UI (FR-78) and `architecture.pdf` §10.2.

### 4.7 Phase IV — Entity Resolution (brief §7)

- **FR-50 [Must]** Seed a **canonical entity table of ~50 known AI startups**, each with a canonical
  name and common aliases, stored as JSON or a SQLite table, e.g.
  `{ "canonical": "OpenAI", "aliases": ["OpenAI, Inc.", "Open AI", "openai.com"] }`.
- **FR-51 [Must]** **Layer 1 — exact match** on case- and whitespace-normalized strings against the
  canonical + alias table (cheapest first).
- **FR-52 [Must]** **Layer 2 — fuzzy match** (e.g. `rapidfuzz` token-sort-ratio) above a tuned,
  documented threshold against canonical names and aliases.
- **FR-53 [Must]** **Layer 3 — unresolved fallback.** Below threshold, emit the raw string as-is,
  flagged `unresolved: true`. Nothing is silently dropped and nothing is wrongly merged (FR-6).
- **FR-54 [Must]** **Entity Mapping Log.** Every resolution decision — raw string, resolved canonical
  name, method used (`exact` / `fuzzy` / `unresolved`), and confidence score — is written to the
  `entity_mapping_log` table. This table **is a graded deliverable tab**, not a debug log, and must
  be exported as such.
- **FR-55 [Must]** Canonical (post-resolution) names populate `Startup.entityName`,
  `Product.startupName`, and `Job.company`.

### 4.8 Canonical Schemas (brief §9 — exact field names)

- **FR-56 [Must]** Implement exactly these five Pydantic v2 models, with **these exact field names**.
  Field names are contractual: renaming, adding, or reordering fields is a deviation requiring
  explicit documentation. Three such deviations are approved and documented — `Job.source_url`
  (D-3), the `UNKNOWN` member of `Product.pricingModel` (D-11), and `Product.pricing_source` (D-11).

  ```python
  # src/schemas/startup.py
  class Startup(BaseModel):
      schemaVersion: str = "1.0"
      recordType: Literal["STARTUP"] = "STARTUP"
      source_name: str
      source_url: str
      entityName: str            # canonical, post-resolution
      employeeCount: int | None
      collectedAt: datetime

  # src/schemas/product.py
  class Product(BaseModel):
      schemaVersion: str = "1.0"
      recordType: Literal["PRODUCT"] = "PRODUCT"
      source_name: str
      source_url: str
      startupName: str           # canonical, post-resolution
      pricingModel: Literal["FREE", "FREEMIUM", "PAID", "ENTERPRISE", "UNKNOWN"]
      #   ^ UNKNOWN ADDED - see FR-99 / D-11. Caller-stamped, never LLM-produced (FR-96).
      pricing_source: str        # ADDED - "stated" | "derived:<rule-id>" | "unknown" (FR-98 / D-11)
      collectedAt: datetime

  # src/schemas/research_paper.py
  class ResearchPaper(BaseModel):
      schemaVersion: str = "1.0"
      recordType: Literal["RESEARCH_PAPER"] = "RESEARCH_PAPER"
      title: str
      authors: list[str]
      paper_url: str
      github_url: str | None
      github_stars: int | None
      published_date: datetime

  # src/schemas/job.py
  class Job(BaseModel):
      schemaVersion: str = "1.0"
      recordType: Literal["JOB"] = "JOB"
      company: str               # canonical, post-resolution
      date: datetime
      is_remote: bool
      role_family: str           # e.g. "Engineering", "Research", "Product"
      source_url: str            # ADDED - see FR-57 / D-3
      date_confidence: Literal["confirmed", "heuristic"]

  # src/schemas/news.py
  class News(BaseModel):
      schemaVersion: str = "1.0"
      recordType: Literal["NEWS"] = "NEWS"
      title: str
      source_url: str
      published_date: datetime
      date_confidence: Literal["confirmed", "heuristic"]
      full_text: str             # REQUIRED and stored in full in SQLite; the EXPORT carries an
      #                            excerpt + summary instead - see FR-100 / D-12
      summary: str | None
  ```

- **FR-57 [Must]** **`Job.source_url` is a deliberate addition** to the brief's schema, because §1's
  traceability invariant (FR-1) takes precedence over the literal field table. This must be flagged
  in the README as an intentional deviation, not an oversight.
- **FR-58 [Must]** `schemaVersion` and the `recordType` literal are present on all five models and
  carried through to every export surface.
- **FR-59 [Must]** SQLite is the **local system of record**. Its tables mirror the Pydantic models
  1:1 — including `News.full_text` in full — and carry the FR-1 `CHECK` constraint on the traceable
  URL column. Google Sheets is an *export format*, never the source of truth.
- **FR-60 [Must]** Raw fetched payloads (HTML/JSON) and extraction metadata are persisted separately
  from the clean record tables, so re-extraction never requires re-fetching.

### 4.9 Phase V — Anti-Bot, Politeness & Async Design (brief §8)

- **FR-61 [Must]** **All network I/O is async** — `asyncio` with `httpx`/`aiohttp` for plain HTTP,
  Playwright's async API for JS-rendered pages. No blocking calls in the hot path.
- **FR-62 [Must]** For server-rendered HTML sources: async HTTP client with a rotating pool of
  realistic `User-Agent` headers.
- **FR-63 [Must]** **`robots.txt` is respected by default** for every host, checked before fetch.
- **FR-64 [Must]** **Documented robots override mechanism.** `src/net/robots.py` supports a
  `ROBOTS_OVERRIDE_HOSTS` allowlist in which **each entry carries a mandatory `justification`
  string**. The justification is logged on **every** override and surfaced in the README. This exists
  for exactly one known case: `export.arxiv.org/robots.txt` is `Disallow: /` while arXiv separately
  publishes API Terms of Use explicitly sanctioning programmatic access at ~1 req/3 s. A silent
  robots bypass would be a red flag; a documented, per-host, justified exemption for a documented
  public API is the correct call. An override without a justification string must be rejected at
  config-load time.
- **FR-65 [Must]** **Per-domain jittered rate limiting** via `asyncio.Semaphore` plus randomized
  delays. The rate limiter must support **both** request-count budgets *and* **cost-weighted token
  buckets** (required by Product Hunt's 6,250-complexity-points/15-min model, FR-10), and per-source
  fixed pacing (arXiv's 1 req/3 s, FR-16).
- **FR-66 [Must]** For JS-heavy or bot-protected sources: **Playwright async with a persistent
  browser context**, randomized viewport and user-agent, and human-like delays between actions.
- **FR-67 [Must]** **No programmatic captcha solving, ever.** If a source actively captchas or blocks
  the scraper, log it as `blocked`, stop hitting it, and document the mitigation strategy (residential
  proxy rotation, request-fingerprint diversification, slower crawl rate, paid anti-bot API) in
  `architecture.pdf` — do not hack around it live.
- **FR-68 [Must]** **Document at least one real observed block incident** with concrete evidence:
  what was requested, the actual response (status, headers, captured response body), what was tried,
  and what the production mitigation would be. **The Verge** and **Ars Technica** both refuse fetch
  entirely (bot-protected, exact WAF unconfirmed) and are the designated candidates; they are also
  the Playwright-fallback test cases. Evidence must be captured during a real run — a generic
  paragraph about anti-bot strategy is explicitly worth less to a reviewer than one concrete incident.
- **FR-69 [Must]** A source that blocks, 404s, changes structure, or returns zero rows must **never**
  abort the run. It is logged, marked in per-source status, and the run continues.

### 4.10 Export & Deliverable Outputs (brief §11)

- **FR-70 [Must]** A **Google Sheets exporter** (`gspread` + service account) producing a sheet with
  exactly six tabs: **Startups, Products, Research Papers, Jobs, News, Entity Mapping Log**, shared
  with public view access.
- **FR-71 [Must]** An **always-works CSV/XLSX exporter** that requires no credentials, so the
  deliverable data is never blocked on Google Cloud setup.
- **FR-72 [Must]** Both exporters are driven by **one shared `export/mapping.py`**, so tab/column
  definitions cannot drift between the two paths. All export-time transformations — including the
  News excerpt truncation of FR-100 — are implemented **once, in that module**, and must **not** be
  reimplemented in either exporter.
- **FR-73 [Must]** The Sheets path stays **unverified** until service-account credentials arrive.
  The README must say so plainly rather than implying it was tested. Wiring credentials later must
  require no code change beyond `.env` values.
- **FR-74 [Must]** Exports must be re-runnable idempotently (a second export does not duplicate rows).
- **FR-100 [Must] — News export carries an excerpt, not the full body** (resolution of OQ-2).
  `News.full_text` remains a required model field and is stored **in full** in SQLite (FR-59), so a
  reviewer can verify that extraction genuinely happened. The **exported** News tab instead carries:
  a **truncated excerpt of `full_text`**, the `summary`, and the `source_url` (plus title, dates and
  `date_confidence`). The excerpt budget defaults to **1,000 characters**, is configurable via
  `NEWS_EXCERPT_CHARS`, truncates on a word boundary, and appends a visible ellipsis marker so
  truncation is never mistaken for the whole article. This keeps provenance and evidence of
  extraction intact while avoiding public republication of third-party article bodies. It is a
  property of `export/mapping.py` only — the pipeline, the schema, and the local database are
  unchanged (Appendix A, **D-12**).

### 4.11 Live Operations Dashboard & Data Explorer (human addition — not in the brief)

The UI exists to make the backend observable. It is a **local, single-operator** tool.

- **FR-75 [Must]** **Run control per phase.** Start and stop each phase and each vertical
  independently (Phase I startups / products / papers; Phase II news / jobs; entity resolution;
  export), with current run state visible at all times.
- **FR-76 [Must]** **Live-streaming logs** in the UI, tailing the structured pipeline log as it is
  written, with at minimum level and source filtering.
- **FR-77 [Must]** **Per-source scraper status**: for each configured source — idle / running /
  blocked / failed / done, items discovered, items extracted, items dropped by the 24h filter, items
  deduped, last run time, last error. Sources yielding zero fresh rows (e.g. We Work Remotely) must
  display honestly as zero, not be hidden.
- **FR-78 [Must]** **LLM fallback-chain view**: the active chain in rung order, plus live per-rung
  counters for attempts, successes, **429s**, **413s/truncations**, validation rejections, and
  fall-throughs (source: FR-49). A reviewer must be able to see fall-through actually happening.
- **FR-79 [Must]** **Work-queue depth** by state (`pending` / `in_progress` / `done` / `failed`),
  per vertical, including leased-but-expired items.
- **FR-80 [Must]** **Entity-resolution log viewer**: browse and filter the `entity_mapping_log` by
  method (`exact` / `fuzzy` / `unresolved`) and by confidence, so wrong merges and unresolved names
  are both auditable.
- **FR-81 [Must]** **Browsable, filterable data tables for all six output categories** (Startups,
  Products, Research Papers, Jobs, News, Entity Mapping Log), with the `source_url` visible and
  clickable on every row.
- **FR-82 [Must]** **Quarantine view.** Records rejected by the `source_url` gate (FR-1), records
  dropped by the 24h filter (FR-36), and records dropped as duplicates (FR-37) must all be
  **visible and countable in the UI, not hidden**. Dropped data is evidence that the guards work.
- **FR-83 [Must]** **UI stack:** Vite + React + TypeScript + Tailwind CSS 3 + **shadcn/ui**
  (installed properly, per its own init/add flow — not hand-copied components) + `react-router-dom` +
  `@tanstack/react-query`. Package manager is **npm**, and `node_modules` lives **local to
  `frontend/`** (never hoisted or shared across projects).
- **FR-84 [Must]** **Minimum design width 1280px (14" laptop).** Not mobile-first; layouts are
  designed for desktop operator use.
- **FR-85 [Must]** The UI reads through an API layer that imports `src`; **`src` never imports the
  API layer** (FR-3). Killing the UI must not affect a running headless pipeline.
- **FR-101 [Must]** **Derivation and provenance are visible in the explorer.** The Products table
  displays `pricingModel` **and** `pricing_source` side by side, and is filterable by
  `pricing_source` (`stated` / `derived:*` / `unknown`), so a reviewer can distinguish an asserted
  tier from a derived one at a glance (FR-98). The News table shows the locally stored `full_text`
  (the UI reads SQLite, not the export), while making clear that the exported tab carries the
  FR-100 excerpt.

### 4.12 Documentation, Testing, Configuration & Observability (brief §3, §10, §11, §12)

- **FR-86 [Must]** **Structured logging**: JSON-lines to `logs/pipeline.log` plus human-readable
  console output, via Python's `logging` module.
- **FR-87 [Must]** **Tests** (`pytest`), at minimum:
  - entity resolution logic (exact / fuzzy / unresolved boundaries),
  - date normalization (ISO 8601, RFC 2822, meta tags, relative strings, Unix epoch ints, the
    heuristic fallback, and the 24h UTC boundary),
  - `tests/test_headless_purity.py` (FR-3, AST walk of `src/`),
  - zero `source_url` violations across all five record tables (FR-1),
  - **pricing derivation**: every `Product` row has a `pricing_source` consistent with its
    `pricingModel`, and no pricing value originates from an LLM response (FR-96–FR-99),
  - **export truncation**: no exported News cell exceeds `NEWS_EXCERPT_CHARS` (FR-100).
- **FR-88 [Must]** **`architecture.pdf`** (max 3 pages, Markdown → PDF acceptable), containing
  exactly these four sections:
  - **§10.1 Scale strategy** — 1,000 → 500,000+ records with no code changes: worker horizontal
    scaling, the persisted work queue (FR-22), and where Redis/SQS would replace SQLite.
  - **§10.2 413/429 handling at scale** — chunking and backoff framed for thousands of concurrent
    extractions: provider-level rate budgets, how backoff pressure on one provider routes traffic
    down the fallback chain, and how thundering-herd retries are avoided across parallel workers
    (jitter, shared token bucket).
  - **§10.3 Freshness / dedup across distributed nodes** — why a shared, atomically-updated dedup
    store is required rather than per-worker in-memory sets, and what would back it (Postgres unique
    constraint, Redis set).
  - **§10.4 Storage strategy** — justify the primary DB, and separately argue whether a vector store
    (semantic paper/startup search) or a graph store (startup → product → paper → author) adds real
    value over relational tables with foreign keys. Concluding "not needed at this stage" for one is
    acceptable **if argued, not asserted**.
- **FR-89 [Must]** **`README.md`** containing: setup instructions, every env var, how to run each
  phase, how to run each export, the **actual record counts achieved per category** with the **run
  window**, an honest explanation of any shortfall against 1,000/category with a pointer to
  `architecture.pdf` for how the gap closes with more time/infra, the full deviation list
  (Appendix A, D-1 … D-12), the robots-override justifications (FR-64), the observed block incident
  (FR-68), the pricing derivation rule table (FR-97), a plain statement that the exported News tab
  carries excerpts rather than full bodies and why (FR-100), and a plain statement that the Sheets
  export path is unverified until credentials arrive (FR-73).
- **FR-90 [Must]** **`.env.example`** listing every required environment variable with **no real
  secrets**, and `.env` never committed. Minimum set:
  ```
  # LLM providers (chain is parsed from LLM_CHAIN; keys as needed)
  LLM_CHAIN=gemini:gemini-2.5-flash,gemini:gemini-2.5-flash-lite,groq:llama-3.3-70b-versatile,groq:llama-3.1-8b-instant,openrouter:auto-free
  GEMINI_API_KEY=
  GROQ_API_KEY=
  OPENROUTER_API_KEY=
  DEEPSEEK_API_KEY=            # optional, config-only slot (no free tier)

  # GitHub (star counts; unauthenticated works but is limited to 60/hr)
  GITHUB_TOKEN=

  # Product Hunt (optional; adapter degrades gracefully without it)
  PRODUCT_HUNT_TOKEN=

  # Google Sheets export
  GOOGLE_SERVICE_ACCOUNT_JSON=
  GOOGLE_SHEET_ID=

  # Scraper tuning
  MAX_CONCURRENCY_PER_DOMAIN=8
  REQUEST_TIMEOUT_SECONDS=30
  DISCOVERY_WORKERS=
  EXTRACTION_WORKERS=
  ROBOTS_OVERRIDE_HOSTS=       # host|justification entries; justification mandatory

  # Export tuning
  NEWS_EXCERPT_CHARS=1000      # exported News excerpt budget (FR-100); full text stays in SQLite
  ```
- **FR-91 [Must]** **`TOKENS.md`** — a single consolidated checklist of every credential the build
  ended up needing, what it unlocks, where to get it, and whether it was supplied.
- **FR-92 [Must]** **Repo layout**: `README.md`, `src/` (scrapers, LLM orchestrator, entity resolver,
  schemas, date/net/validation utils, exporters), `frontend/`, `tests/`, `architecture.pdf`,
  `.env.example`, `logs/`.
- **FR-93 [Must]** **Config-driven run scale.** Concurrency, pagination breadth, worker counts,
  per-source enable/disable, and run limits are all configuration — never code edits.
- **FR-94 [Must]** **Never fake output.** When a credential is missing or a source is unreachable,
  the run must clearly report what did and did not execute. Mock data must never reach a record table
  or an export.
- **FR-95 [Nice-to-have]** A single `python -m src.run_all` convenience entry point that sequences the
  phases, without weakening the independent runnability of each module (FR-7).

### 4.13 Definition of Done (Acceptance Criteria)

- **AC-1** Google Sheet exists at a public view link with all six tabs populated from real data
  (or, if credentials never arrive, the CSV/XLSX equivalent exists and the README states exactly why
  the Sheet is unpopulated). *(FR-70–FR-74)*
- **AC-2** Public/link-shared GitHub repo containing `README.md`, `src/`, `architecture.pdf`,
  `tests/`, `.env.example`. *(FR-89–FR-92)*
- **AC-3** Zero records in any record table or export lack a valid `http(s)` traceable URL; the
  enforcing test passes. *(FR-1)*
- **AC-4** `tests/test_headless_purity.py` passes; the full pipeline runs with `frontend/` deleted.
  *(FR-3)*
- **AC-5** A killed-and-restarted run demonstrably resumes without re-scraping completed URLs.
  *(FR-24)*
- **AC-6** Run logs show at least one real LLM fall-through (rung N → rung N+1) caused by a real 429
  or validation rejection, with counters to match. *(FR-43, FR-49)*
- **AC-7** Run logs show at least one real 413/oversize event handled by boilerplate stripping and
  priority truncation. *(FR-44)*
- **AC-8** At least one source shows 0 fresh rows under the 24h filter and is reported as 0.
  *(FR-29, FR-36)*
- **AC-9** A second Phase II run emits no duplicates of the first run's records. *(FR-37)*
- **AC-10** The Entity Mapping Log tab contains exact, fuzzy, **and** unresolved decisions with
  confidence scores. *(FR-54)*
- **AC-11** One real block incident is documented with captured evidence. *(FR-68)*
- **AC-12** `architecture.pdf` covers all four §10 sections in ≤3 pages. *(FR-88)*
- **AC-13** README states actual per-category counts, the run window, and every deviation in
  Appendix A. *(FR-89)*
- **AC-14** The dashboard runs at 1280px, controls each phase, streams logs, and surfaces per-source
  status, LLM counters, queue depth, entity log, all six data tables, the quarantine view, and the
  `pricing_source` column. *(FR-75–FR-85, FR-101)*
- **AC-15** Unit tests for entity resolution and date normalization pass, including the 24h UTC
  boundary and every date-format branch. *(FR-87)*
- **AC-16** Every `Product` row carries a `pricing_source` that matches an entry in the FR-97 rule
  table, no extraction prompt mentions pricing, and no pricing value is traceable to an LLM
  response. Products with no applicable rule are `UNKNOWN`/`unknown`, not guessed. *(FR-96–FR-99)*
- **AC-17** No exported News cell contains a full article body: every excerpt is within
  `NEWS_EXCERPT_CHARS` and visibly marked as truncated, while SQLite retains the complete
  `full_text`. The truncation exists in exactly one place (`export/mapping.py`) and applies
  identically to the Sheets and CSV/XLSX outputs. *(FR-72, FR-100)*

---

## 5. Non-Functional Requirements & Constraints

*(This section feeds the database, backend, and frontend architects directly.)*

### 5.1 Platform & runtime
- **NFR-1** Python 3.11+ backend. Single local machine; no cloud deployment required.
- **NFR-2** Async-first: `asyncio` throughout; `httpx`/`aiohttp` for HTTP, Playwright async API for
  browser work, `selectolax`/BeautifulSoup4 for parsing, `pydantic` v2 for validation.
- **NFR-3** SQLite is the local system of record (via `sqlmodel` or raw `sqlite3`). Postgres is the
  documented production target; the schema must not depend on SQLite-only semantics in ways that
  would block that migration.
- **NFR-4** Frontend: Vite + React + TypeScript + Tailwind 3 + shadcn/ui + react-router-dom +
  @tanstack/react-query, npm, `node_modules` local to `frontend/`.

### 5.2 Scale & performance
- **NFR-5** The architecture must support 500,000+ records via configuration and horizontal worker
  scaling only. Runtime target for this build is a few hundred rows per category.
- **NFR-6** Two-stage discovery/extraction with a leased persisted queue is the mechanism that makes
  NFR-5 true; it is mandatory even though it is over-engineered for the demo volume.
- **NFR-7** Concurrency is bounded per domain, never globally unbounded. Default 8 concurrent
  requests per domain, jittered.

### 5.3 Reliability & fault tolerance
- **NFR-8** No single record, source, provider, or network failure may abort a run. Failures are
  isolated, logged, counted, and surfaced.
- **NFR-9** All runs are resumable and idempotent. Re-running never duplicates, never re-fetches
  completed work, and never re-emits deduped content.
- **NFR-10** Timeouts on every network call (`REQUEST_TIMEOUT_SECONDS`, default 30).

### 5.4 External rate limits & quotas (hard, verified 2026-08-16)
- **NFR-11** Gemini free tier was cut 50–80% on 2025-12-07: `gemini-2.5-flash` ≈10 RPM /
  250–500 RPD; `gemini-2.5-flash-lite` ≈15 RPM / **1,000 RPD**. Rung-1 exhaustion mid-run is
  expected and desirable.
- **NFR-12** Groq is the real safety net: `llama-3.1-8b-instant` = 30 RPM / **14,400 RPD** free.
- **NFR-13** OpenRouter free model IDs rotate and must be discovered at runtime, never hardcoded.
- **NFR-14** GitHub: 60 req/hr unauthenticated, 5,000 req/hr with token, ~100-concurrent secondary
  ceiling.
- **NFR-15** Product Hunt: cost-weighted 6,250 complexity points / 15 min (not request-count).
- **NFR-16** arXiv: ~1 request per 3 seconds, per its API Terms of Use.
- **NFR-17** **Total LLM spend must be $0.** Free tiers only; no paid provider may be added at
  runtime.

### 5.5 Politeness, legality & security
- **NFR-18** `robots.txt` honored by default; overrides only via the justified, logged allowlist
  (FR-64). No source is ever crawled outside its allowed paths.
- **NFR-19** No captcha circumvention, no credential-gated or paywalled scraping, no paid bypass
  services.
- **NFR-20** Redistribution terms attached to source responses (e.g. Remotive) are respected by
  citing the source on every record.
- **NFR-21** Secrets live only in `.env`, never committed, never logged, never rendered in the UI.
- **NFR-22** The dashboard binds to localhost only and has no authentication; it must not be exposed
  publicly, because run-control endpoints trigger process execution.
- **NFR-28** **No third-party article body is republished on a public surface.** Full text is
  retained locally as evidence of extraction; anything leaving the machine carries an excerpt,
  a summary, and the `source_url` that points readers to the original (FR-100).

### 5.6 Data correctness & honesty (graded behaviour)
- **NFR-23** All datetime handling is **UTC**, end to end, including the 24h boundary comparison.
- **NFR-24** **The 24-hour filter stays strict.** The five news feeds yield roughly 30–80 items/day
  combined and We Work Remotely yields zero, so *hundreds of fresh rows in a single run is
  arithmetically impossible*. **This is a documented, accepted structural constraint with a stated
  mitigation — not an open question and not a bug.** The mitigation is FR-37/FR-38: `seen_urls`
  makes repeat runs safely additive, so Phase II runs 3–4×/day over several days and the README
  reports honest per-category counts with the run window stated. Loosening the filter to pad counts
  is forbidden; the filter *is* the graded behaviour and a reviewer will check for exactly this
  temptation.
- **NFR-25** Confidence, derivation, and provenance metadata (`date_confidence`, `pricing_source`,
  `unresolved`, best-effort GitHub matches, `collectedAt`) must always be preserved to the output
  surface, never flattened away.
- **NFR-26** Transparency over appearance: dropped, blocked, stale, unknown, and quarantined items
  are reported, not hidden.
- **NFR-29** **Anti-fabrication generalized.** Any field the pipeline cannot source deterministically
  is either caller-stamped from a documented rule, marked explicitly unknown, or the record is
  quarantined. The LLM is never the origin of `source_url`, `pricingModel`, `pricing_source`, or any
  future field of this class.

### 5.7 Build-budget constraint
- **NFR-27** The build budget is short (~3 days). Where ambiguity exists, prefer the interpretation
  that ships a working end-to-end pipeline over one that maximizes any single component's
  sophistication. A pipeline producing real, sourced rows in every category beats a beautiful
  anti-bot module that handles one site.

---

## 6. User Flows (high level)

- **UF-1 — First bootstrap.** Operator clones the repo, copies `.env.example` to `.env`, fills in
  whatever keys they have, and runs Phase I for one vertical. The system reports exactly which
  sources and providers are active and which are skipped for missing credentials.
- **UF-2 — Bulk acquisition (Phase I).** Discovery workers crawl listing pages (Playwright for YC,
  APIs for HF/arXiv/Product Hunt) and enqueue item URLs. Extraction workers lease URLs, fetch the
  page, strip boilerplate, send text to the LLM chain, validate against the schema, resolve entity
  names, stamp the caller-owned fields (`source_url`, and for products `pricingModel` +
  `pricing_source` from the FR-97 rule table), pass the traceability gate, and persist. Failures are
  marked in the queue and retried within limits.
- **UF-3 — Freshness sweep (Phase II).** For each of the 5 news feeds and 5 job boards: fetch
  listings, normalize each date (explicit → relative → epoch → heuristic), drop anything older than
  24h UTC, drop anything already in `seen_urls`, extract full text where the feed lacks it, validate,
  resolve, stamp, gate, persist. Sources yielding zero fresh items report zero.
- **UF-4 — Repeat sweeps accumulate.** The operator reruns Phase II several times a day over several
  days. Dedup guarantees additive, non-duplicating growth; the README's counts are reported against
  the stated run window.
- **UF-5 — LLM fall-through under pressure.** A Gemini Flash 429 triggers jittered exponential
  backoff; after the capped retries the record falls to Flash-Lite, then to Groq, then to an
  OpenRouter free model discovered at init. Counters increment; the dashboard shows the shift live.
- **UF-6 — Oversize page.** A long article exceeds the provider's context limit. Boilerplate is
  stripped by the parser, tokens are estimated, and the document is priority-truncated (title,
  byline, date, first paragraphs) before the call. The event is logged and counted.
- **UF-7 — Blocked source.** The Verge/Ars Technica refuse the request. The scraper captures the
  response body as evidence, marks the source `blocked`, stops hitting it, continues the run, and the
  incident is written up in `architecture.pdf` and the README.
- **UF-8 — Entity resolution audit.** A reviewer opens the Entity Mapping Log tab (or the UI viewer),
  filters to `unresolved`, and sees exactly which raw strings were not confidently matched and why —
  and confirms nothing was wrongly merged.
- **UF-9 — Crash and resume.** The operator kills a run mid-flight. On restart, leases expire,
  `in_progress` items are reclaimed, completed URLs are skipped, and no work is duplicated or lost.
- **UF-10 — Live monitoring.** The operator watches the dashboard: per-source status, streaming logs,
  queue depth draining, LLM rung counters climbing, quarantine count (ideally zero) and 24h-filter
  drop count (expected non-zero).
- **UF-11 — Quarantine review.** Any record that failed the `source_url` gate appears in the
  quarantine view with its failure reason, so the operator can diagnose the extractor rather than
  wonder where the row went.
- **UF-12 — Pricing audit.** A reviewer opens the Products tab (or the UI table), sorts by
  `pricing_source`, and sees at a glance which tiers the source declared (`stated`), which the
  pipeline derived from a named rule (`derived:PR-2`), and which are honestly `UNKNOWN` — with the
  rule table in the README explaining every derivation.
- **UF-13 — Export & submit.** The operator runs the CSV/XLSX export (always works) and, once
  service-account credentials exist, the six-tab Google Sheets export. Both use the same mapping, so
  the News excerpt truncation applies identically to each. Links plus honest counts go into the
  README and the assessment's Google Form.

---

## 7. Open Questions

**Blocking: 0. Non-Blocking: 12. Resolved: 2.**

Nothing settled in `resolved-decisions.md` is re-opened here. The known tension between the strict
24h filter and achievable volume is **resolved** (NFR-24) and is deliberately *not* listed as a
question.

**There are no unresolved [Blocking] questions.** Both former blockers were answered by the human on
2026-08-16 and are folded into §4 as settled requirements; their reasoning is preserved in §7.1 so it
survives into the README. The 12 [Non-Blocking] items below carry forward as flagged risks, each with
a stated default that lets downstream design proceed.

### 7.1 Resolved (formerly Blocking — decisions recorded, IDs retained)

- **OQ-1 [Resolved 2026-08-16] — `Product.pricingModel` had no "unknown" state.**
  *The problem:* the schema required `Literal["FREE","FREEMIUM","PAID","ENTERPRISE"]` with no null,
  but most Product Hunt / futuretools / HF Spaces listings do not state pricing. Under
  reject-don't-coerce (FR-5) most product records would have been lost; letting the LLM guess a tier
  would have fabricated data.
  **Decision — option (c), with (a) as the documented fallback:**
  1. `pricingModel` is **derived in code from source semantics and never by the LLM**. The model is
     never asked for pricing at all, so it structurally cannot fabricate it — the same treatment
     `source_url` receives. *(FR-96)*
  2. The per-source derivation rules are written down as a **reviewable table in this PRD**
     (§4.2.1), one row per source with the rule and its rationale, not buried in code. *(FR-97)*
  3. Every product record carries **`pricing_source`** — `stated` when the source declares the tier,
     `derived:<rule-id>` when a per-source rule supplied it, `unknown` when neither — surfaced in
     both the dashboard's product table and the export so a reviewer can tell them apart at a
     glance. *(FR-98, FR-101)*
  4. Where no deterministic rule applies, the literal is extended with **`"UNKNOWN"`** rather than
     guessing. *(FR-99)*
  *Recorded as deviation **D-11**, justified by the anti-fabrication invariant.*

- **OQ-2 [Resolved 2026-08-16] — Publishing full article text to a public Google Sheet.**
  *The problem:* `News.full_text` is a required field and the deliverable sheet is publicly viewable,
  which would republish article bodies from TechCrunch, MIT Technology Review, The Decoder and others.
  **Decision — option (b):**
  1. `full_text` **stays required** in the Pydantic model and is stored **in full in SQLite**; the
     local system of record is unchanged, so a reviewer can verify extraction really happened.
     *(FR-56, FR-59)*
  2. The **exported** News tab carries a **truncated excerpt** (default **1,000 characters**,
     configurable via `NEWS_EXCERPT_CHARS`, word-boundary truncation with a visible marker), the
     `summary`, and the `source_url` — not the full body. *(FR-100)*
  3. This is a property of **`export/mapping.py` only**. Both the Sheets and the CSV/XLSX exporters
     consume that single mapping, so the truncation applies uniformly, cannot drift between them,
     and **must not be implemented twice**. *(FR-72)*
  *Recorded as deviation **D-12**, a documented departure from §9/§11.*

### 7.2 Non-Blocking (carried forward as flagged risks)

- **OQ-3 [Non-Blocking] — Which LLM/API keys actually exist right now?** (Gemini, Groq, OpenRouter,
  GitHub, Product Hunt, Google service account.) Design is unaffected — every adapter must degrade
  gracefully and report honestly (FR-94) — but the demo run's realism and the AC-6/AC-7 evidence
  depend on at least one working LLM key. Needed before Phase III can be *verified*, not before it
  can be *built*.
- **OQ-4 [Non-Blocking] — Does `ResearchPaper` need a `source_url` field for FR-1 parity?** Its
  traceable URL is `paper_url`, and the brief's field names are contractual. *Assumed default: apply
  the FR-1 `CHECK` constraint and runtime gate to `paper_url` for that table; do not add a field.*
  Confirm if strict field-name parity across all five tables is preferred instead.
- **OQ-5 [Non-Blocking] — Is `Job.role_family` a free string or a controlled vocabulary?** The brief
  types it `str` with examples ("Engineering", "Research", "Product"). A free string invites LLM
  drift ("SWE", "Software Engineering", "Eng"); a fixed enum risks rejecting valid roles.
  *Assumed default: free string per the brief, normalized through a small documented mapping table,
  with unmapped values passed through verbatim.*
- **OQ-6 [Non-Blocking] — Exact column set for the Entity Mapping Log tab.** The brief names raw
  string, canonical name, method, and confidence. *Assumed default: those four plus timestamp,
  record type, and the record's `source_url`* — richer, and strictly more auditable. Confirm if the
  reviewer-facing tab should be limited to the four named columns.
- **OQ-7 [Non-Blocking] — Is the dashboard read-only beyond run control?** Should the operator be
  able to requeue `failed` work-queue items, retry quarantined records, or edit/delete rows?
  *Assumed default: read-only except phase start/stop and queue requeue; no record editing* (record
  editing would compromise data provenance).
- **OQ-8 [Non-Blocking] — Which arXiv categories and what lookback?** `cs.AI` alone has 194,584
  papers. *Assumed default: `cs.AI`, `cs.LG`, `cs.CL`, `cs.CV`, sorted by submission date descending,
  bounded by a configurable record cap.* Also: papers are Phase I (bulk), so the 24h filter does
  **not** apply to them — confirm that is intended.
- **OQ-9 [Non-Blocking] — Where does `Startup.employeeCount` come from?** YC company detail pages
  expose a team-size field inconsistently, and HN Algolia fallback records have none. *Assumed
  default: populate when the source states it, otherwise `None` — never inferred by the LLM.*
- **OQ-10 [Non-Blocking] — Is `News.summary` LLM-generated or feed-derived?** *Assumed default:
  feed-provided description when present, otherwise LLM-generated from the extracted text, otherwise
  `None`.* Summarization is the one place LLM-generated prose is acceptable, since it is explicitly
  a derived field — and it now carries extra weight, since the summary is part of what the export
  shows in place of the full body (FR-100).
- **OQ-11 [Non-Blocking] — What is the actual submission deadline?** It drives how many Phase II
  accumulation runs fit inside the window (FR-38), which directly determines the counts reported in
  the README.
- **OQ-12 [Non-Blocking] — Who creates the target Google Sheet and shares it with the service
  account?** The exporter needs `GOOGLE_SHEET_ID` to exist and the sheet to be shared with the
  service account's email. *Assumed default: human-provided; the exporter does not create sheets.*
- **OQ-13 [Non-Blocking] — Does the fuzzy-match threshold need human sign-off?** It is tuned and
  documented by the builder. *Assumed default: builder tunes it against the seed alias set and
  documents both the value and the false-merge tests that justify it.*
- **OQ-14 [Non-Blocking] — Should the canonical seed list of ~50 AI startups be human-supplied or
  builder-compiled?** *Assumed default: builder-compiled from well-known AI companies, checked into
  the repo as reviewable data so the human can amend it.*

---

## 8. Assumptions

Only genuinely low-risk assumptions are listed here; anything consequential is in §7.

- **A-1** This is a greenfield build. The project directory currently contains only `docs/`, so no
  existing code or schema constrains the design.
- **A-2** The pipeline runs on a single local developer machine (Windows), single operator, no
  containerization or cloud deployment required for the deliverable.
- **A-3** All sources are English-language; no translation or i18n is required.
- **A-4** No personal data beyond what public job postings and public paper author lists already
  contain is collected; no PII/GDPR workflow is in scope.
- **A-5** The human supplies credentials via `.env` and performs the final Google Form submission;
  the build does not automate submission.
- **A-6** Local wall-clock time is untrusted for correctness; all freshness logic uses UTC (NFR-23).
- **A-7** "Fresh" means published within 24 hours of the *scrape* time, not of a fixed daily cutoff.
- **A-8** The record volume target for the demo run is a few hundred per category (per
  `resolved-decisions.md` §3), with honest reporting of whatever is actually achieved.
- **A-9** Google Sheets is an export format only; SQLite remains the system of record, so an
  unavailable Sheets path never blocks the pipeline.
- **A-10** The dashboard is a build-time/ops tool for this assessment, not a product surface with
  users, uptime targets, or accessibility compliance requirements beyond reasonable defaults.
- **A-11** A 1,000-character excerpt plus summary is sufficient for a reviewer to confirm that full
  text was genuinely extracted, since the complete body remains inspectable in SQLite and in the UI
  (FR-100, FR-101).

---

## Appendix A — Documented Deviations from the Source Brief

Each of these must appear in the README with its justification.

| ID | Brief said | We do | Why |
|---|---|---|---|
| **D-1** | §4.2: use Papers with Code (`paperswithcode.com`) | Use `huggingface.co/api/daily_papers` | Verified 2026-08-16: PwC is dead, 302s to `huggingface.co/papers/trending`; Meta sunset it 2025-07-24. HF returns richer JSON (arXiv ID, authors, `publishedAt`, upvotes) with **pre-resolved `githubRepo` + `githubStars`**, and `robots.txt` is `Allow: /`. *(FR-17)* |
| **D-2** | §6: chain is Gemini Flash → Groq → DeepSeek | Chain is `gemini-2.5-flash → gemini-2.5-flash-lite → llama-3.3-70b-versatile → llama-3.1-8b-instant → openrouter:auto-free`, parsed from `LLM_CHAIN` | DeepSeek has no free tier and the human requires free-tier-only. DeepSeek/Ollama remain addable **by config alone** via the `openai_compat` adapter, so the architecture is unchanged. *(FR-41, FR-42)* |
| **D-3** | §9: `Job` has no source URL field | `Job` gains `source_url` | §1's traceability invariant outranks the literal field table. *(FR-57)* |
| **D-4** | §8: respect `robots.txt` | Respect it, plus a per-host `ROBOTS_OVERRIDE_HOSTS` allowlist with a **mandatory logged justification** | `export.arxiv.org/robots.txt` is `Disallow: /` while arXiv's published API Terms of Use explicitly sanction programmatic access at ~1 req/3 s. A silent bypass is a red flag; a documented, justified, per-host exemption for a documented public API is correct. *(FR-64)* |
| **D-5** | §5: "pick 5 news sources" | VentureBeat AI verified and **dropped** | Its `lastBuildDate` is current but its newest article is 2026-05-19 (~3 months stale). Reporting the rejection is a stronger signal than shipping a dead feed. *(FR-27)* |
| **D-6** | §5: pick live job boards | We Work Remotely **kept despite being stale** | It will produce 0 rows under the 24h filter, which is direct evidence the filter works. *(FR-29)* |
| **D-7** | §4.1: scrape YC's company directory | Playwright loads **bare `/companies`** only, infinite-scrolls, harvests `/companies/{slug}` links; extraction hits the allowed detail pages with httpx | YC `robots.txt` contains `Disallow: /companies?*`, so the faceted/paginated listing is off-limits; the page is a JS app with no server-rendered data. Robots-compliant to the letter, and it demonstrates the discovery/extraction split. *(FR-8)* |
| **D-8** | §11: deliver a Google Sheet | Build the 6-tab Sheets exporter **and** an always-works CSV/XLSX exporter behind one shared mapping; the Sheets path stays **unverified** until credentials arrive | Avoids blocking the deliverable on Google Cloud setup; README states the unverified status plainly rather than implying it was tested. *(FR-70–FR-73)* |
| **D-9** | Brief has no UI | A live ops dashboard + data explorer is built (shadcn/ui, 1280px min) | Human addition: it makes the backend observable and is the fastest way for a reviewer to see fall-through, queue depth, drops, and provenance in action. *(FR-75–FR-85, FR-101)* |
| **D-10** | §1/§2: "1,000 rows per category" | Demo run targets a few hundred per category, accumulated across repeated Phase II runs, with honest counts and the run window stated | The strict 24h filter structurally caps single-run volume (~30–80 news items/day across 5 feeds). Padding by loosening the filter is forbidden; scale is demonstrated architecturally instead. *(NFR-24)* |
| **D-11** | §9: `Product.pricingModel` is `Literal["FREE","FREEMIUM","PAID","ENTERPRISE"]` and (implicitly) LLM-extracted | The literal gains **`"UNKNOWN"`**, a **`pricing_source`** audit field is added, and the value is **derived in code from a documented per-source rule table — never by the LLM** | Most product sources do not state pricing. Asking the LLM to infer a tier would invent commercial facts, violating the same anti-fabrication invariant that governs `source_url`; rejecting every product without explicit pricing would empty the vertical. Deriving from named, reviewable rules and marking the rest `UNKNOWN` keeps every value either sourced or honestly absent, and `pricing_source` makes which-is-which visible without reading code. *(FR-96–FR-99, FR-101; rules in §4.2.1)* |
| **D-12** | §9 requires `News.full_text`; §11 requires a public 6-tab Sheet | `full_text` stays required and is stored **in full in SQLite**; the **exported** News tab carries a 1,000-char excerpt (configurable via `NEWS_EXCERPT_CHARS`) + `summary` + `source_url` | Republishing complete third-party article bodies (TechCrunch, MIT Technology Review, The Decoder, …) on a publicly viewable sheet is an unnecessary exposure. The excerpt plus summary plus a live source link still proves extraction genuinely happened and preserves provenance, while pointing readers to the original. Implemented once in the shared `export/mapping.py`, so Sheets and CSV/XLSX cannot diverge. *(FR-72, FR-100, NFR-28)* |

## Appendix B — Coverage Matrix (source brief § → requirement IDs)

| Brief section | Covered by |
|---|---|
| §1 Objective (incl. instant-DQ `source.url` invariant) | FR-1, FR-2, G-1–G-4, AC-3 |
| §2 Scope / out of scope | NG-1–NG-10, NFR-5, NFR-19, NFR-27 |
| §3 Tech stack | NFR-1–NFR-4, FR-56, FR-59, FR-86, FR-87 |
| §4.1 Startups & Products | FR-8–FR-15, FR-96–FR-99 |
| §4.2 Research papers (arXiv, PwC→HF, GitHub stars) | FR-16–FR-21, D-1 |
| §4.3 Scalability / two-stage split | FR-4, FR-22, FR-23, FR-25, NFR-5, NFR-6 |
| §4.4 Checkpointing & resumability | FR-24, AC-5, NFR-9 |
| §5 Freshness pipeline (sources, extractors, dates, 24h, dedup) | FR-26–FR-39, NFR-23, NFR-24 |
| §6 LLM extraction engine | FR-40–FR-49, FR-5, FR-96 (fields the LLM is barred from producing) |
| §7 Entity resolution + Entity Mapping Log tab | FR-6, FR-50–FR-55 |
| §8 Anti-bot & async design | FR-61–FR-69, NFR-18, NFR-19 |
| §9 Canonical schemas (exact field names) | FR-56–FR-60, D-3, D-11, D-12 |
| §10.1–§10.4 architecture.pdf | FR-88, AC-12 |
| §11 Deliverables checklist | FR-70–FR-74, FR-100, FR-89–FR-92, AC-1–AC-17 |
| §12 Environment variables | FR-90, FR-91, FR-93 |
| *(Human addition)* UI | FR-75–FR-85, FR-101, AC-14, D-9 |
| *(Human addition)* Invariants | FR-1–FR-6, NFR-29 |
| *(Human resolution)* OQ-1 pricing derivation | FR-96–FR-99, FR-101, §4.2.1 rule table, AC-16, D-11 |
| *(Human resolution)* OQ-2 news export excerpt | FR-72, FR-100, NFR-28, AC-17, D-12 |
