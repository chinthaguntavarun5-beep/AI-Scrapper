# Source Brief (as supplied by the user)

> This is the raw input document. It is **not** the PRD. `project-planner` owns
> `docs/prd.md`, which is derived from this file plus `docs/resolved-decisions.md`.
> Encoding artifacts in the original have been repaired; content is otherwise verbatim.

---

# PRD: AI Intelligence Graph — Ingestion & Extraction Pipeline

**Purpose:** Build a working, demonstrable version of a multi-source data ingestion
pipeline for an "Intelligence Graph" covering AI startups, products, research
papers, jobs, and news — per a take-home technical assessment.

---

## 0. How to use this document

This is a build spec, not a wish list. Sections 1–2 set scope and explicitly
say what NOT to build so the 3-day budget isn't wasted on infrastructure that
doesn't move the grading needle. Sections 3–9 are the actual engineering
requirements, in the order they should be built. Section 10 is the
architecture writeup that must ship alongside the code. Section 11 is the
literal deliverable checklist — treat it as the definition of done.

If anything here is ambiguous, prefer the interpretation that ships a working
end-to-end pipeline over one that maximizes any single component's
sophistication. A pipeline that runs and produces 1,000 real, sourced rows in
each category beats a beautiful anti-bot module that only handles one site.

---

## 1. Objective

Build an async, fault-tolerant pipeline that:

1. Scrapes structured entity data (startups, products, research papers) from
   public directories and research-index sites.
2. Continuously monitors AI news sites and job boards for content published
   in the last 24 hours.
3. Uses an LLM fallback chain to convert raw scraped HTML/text into a fixed
   JSON schema.
4. Resolves messy entity names (e.g. "OpenAI, Inc.") to canonical names
   (e.g. "OpenAI").
5. Handles anti-bot protections, rate limits, and oversized payloads
   gracefully.
6. Outputs everything to a Google Sheet (6 tabs) and a GitHub repo with a
   written architecture doc.

**Hard constraint:** every emitted record must carry a real `source.url` that
traces back to the page it was extracted from. No LLM-invented records, no
placeholder URLs. This is graded as an instant-disqualification criterion, so
treat it as a correctness invariant, not a nice-to-have — build validation
that drops/quarantines any record missing a verifiable source URL rather than
letting it reach the output sheet.

---

## 2. Scope (read this before writing code)

The original brief describes a system that theoretically scales to 500,000+
records. That is an **architecture requirement**, not a volume requirement
for the initial build. Do not attempt to actually collect 500k records
up front.

### In scope (must build and run for real)
- A real, working async scraper hitting real sources (see §4).
- A real LLM extraction fallback chain (see §6), using actual API keys the
  user will supply — not mocked LLM calls.
- Real entity resolution logic against a seed canonical list (see §7).
- Real date normalization for "fresh" content (see §5).
- Google Sheets export of whatever real data volume is achieved. If 1,000
  rows/category isn't immediately reachable against real sites, ship
  what was actually collected, be transparent about the shortfall in the
  README, and make sure the architecture doc explains how the same code
  reaches 1,000+ / 500k+ with more infrastructure (more workers, more
  proxies, longer run time) — not more code changes.

### Explicitly out of scope (document instead of build)
- Actual captcha-solving services or paid proxy/anti-bot bypass
  infrastructure (Bright Data, ScraperAPI, 2Captcha, etc.) — **document the
  strategy in architecture.pdf** (§10) instead of integrating a paid
  service, unless the user explicitly provides credentials for one.
- A production-grade distributed job queue (Kafka, Celery+Redis cluster,
  etc.) — use `asyncio` concurrency locally; document how you'd swap in a
  distributed queue at scale.
- A real vector/graph database deployment — pick one (see §10.4), justify
  it in writing, and it's fine if local dev uses SQLite/Postgres as a
  stand-in.
- Building a login-gated or paywalled scraper for any source that requires
  credentials you don't have.

Building the out-of-scope items is not a bonus — reviewers said this is
scored on "scale thinking," meaning a clear, correct written plan, not extra
infra. Do not spend build time there.

---

## 3. Tech stack

Unless the user overrides this, use:

- **Language:** Python 3.11+
- **Async HTTP:** `httpx` (async client) or `aiohttp`
- **JS-rendered pages:** Playwright (async API)
- **HTML parsing:** `selectolax` or `BeautifulSoup4`
- **LLM calls:** direct HTTP to each provider's API (Gemini, Groq, DeepSeek)
  — use a thin abstraction layer, not a heavy framework
- **Data validation:** `pydantic` v2, models mirroring §9 schemas exactly
- **Storage (working data):** SQLite (via `sqlmodel` or raw `sqlite3`) as the
  local system of record; export to Google Sheets as the deliverable format
- **Google Sheets export:** `gspread` + a service account, OR
  `google-api-python-client`
- **Config/secrets:** `.env` file (see §8), never committed
- **Logging:** Python `logging` module, structured (JSON lines) to
  `logs/pipeline.log`, plus human-readable console output
- **Testing:** `pytest` for entity resolution and date-parsing logic at
  minimum (these are the two most "gradeable" pure-logic units)

---

## 4. Phase I — Bulk entity acquisition

Build an async scraper module per vertical. Each should be independently
runnable (`python -m src.scrapers.startups`, etc.) and independently
resumable (see checkpointing below).

### 4.1 Startups & Products
- Source candidates: public startup directories (e.g. Y Combinator's public
  company directory, Product Hunt, a public AI-tools directory/index site).
  Pick 2–3 real, scrapable sources — verify each site's `robots.txt` and
  actual page structure before committing to it; don't build against an
  assumed structure.
- Extract into the `STARTUP` and `PRODUCT` schemas (§9).
- Concurrency: use an `asyncio.Semaphore` to cap concurrent requests per
  domain (start at 5–10), plus randomized delay jitter between requests to
  the same domain.

### 4.2 Research papers
- Sources: **Arxiv** (has a real, documented public API —
  `http://export.arxiv.org/api/query` — use it instead of scraping HTML)
  and **Papers with Code** (verify the real domain is `paperswithcode.com`;
  the brief's example URL `paperswithcode.co/paper/98456` looks like a typo
  or a lookalike domain — do not build against it without confirming it
  resolves to the real site first).
- For each paper, attempt to resolve an associated GitHub repo (Papers with
  Code links these directly; for Arxiv-only papers, a best-effort GitHub
  search by paper title is acceptable and should be logged as
  best-effort/unconfirmed).
- For each resolved GitHub repo, call the GitHub REST API
  (`GET /repos/{owner}/{repo}`) to pull the current `stargazers_count`. This
  is a **live/dynamic metric** — record `collectedAt` alongside it so
  staleness is auditable later. Respect GitHub's unauthenticated rate limit
  (60/hr) — use a `GITHUB_TOKEN` if provided to raise it to 5,000/hr.

### 4.3 Scalability requirement (architecture, not runtime)
The scraper must be structured so that going from 1,000 → 500,000 records is
a matter of:
- widening the seed URL / pagination list,
- raising the concurrency semaphore and worker count,
- horizontally running more worker processes against the same queue,

...and **not** a matter of rewriting extraction logic. Concretely: separate
"URL discovery" (pagination/listing crawl) from "page extraction" (per-item
scrape) as two distinct, independently-scalable stages, connected by a
persisted work queue (a DB table of `pending / in_progress / done / failed`
URLs is sufficient — no need for a message broker at this scale).

### 4.4 Checkpointing & resumability
Every scraper must persist progress (e.g. a `scrape_state` SQLite table) so
a killed/restarted run does not re-scrape completed URLs and does not lose
partially completed work.

---

## 5. Phase II — Freshness pipeline (news + jobs)

- Monitor **5 AI news sources** and **5 AI job boards** (pick real,
  currently-live sites — verify each loads and has parseable listing pages
  before committing to it in code).
- Build a full-text extractor per source (most sources will need individual
  selectors; a generic `readability`-style extractor as a fallback for news
  articles is reasonable).
- **Date normalization module** (`src/utils/date_parser.py`), independent of
  any single scraper, responsible for:
  - Parsing explicit timestamps in whatever format each site emits (ISO
    8601, RFC 2822, site-specific formats, `<meta>` tags like
    `article:published_time`).
  - Parsing relative strings ("2 hours ago", "yesterday", "3d ago") against
    the scrape timestamp.
  - A documented **heuristic fallback** for sources with no reliable date
    signal at all: e.g. treat "not seen in the last completed crawl of this
    listing page" as a proxy for "new," and log every use of this fallback
    distinctly from confirmed timestamps (add a `date_confidence` field:
    `confirmed` vs `heuristic`) so reviewers can see when you're guessing.
- **24-hour filter:** drop (don't emit) any news/job record whose normalized
  `content.date` is not within the last 24 hours, using UTC consistently.
- **Dedup across runs:** persist a `seen_urls` table keyed by normalized URL
  (and content hash, for pages whose URL doesn't change but content does) so
  re-running the crawler doesn't re-emit the same article/job twice. This is
  also what §10.3 of the architecture doc must describe at a distributed
  scale.

---

## 6. Phase III — LLM extraction engine

Build `src/llm/orchestrator.py` implementing a **provider-agnostic fallback
chain**:

```
Primary   → Gemini Flash
Secondary → Groq (Llama 3)
Tertiary  → DeepSeek
```

### Requirements
- **Uniform interface:** one function, e.g.
  `extract(raw_text: str, schema: type[BaseModel]) -> BaseModel | None`,
  that internally tries providers in order.
- **429 handling:** exponential backoff with jitter
  (`delay = base * 2**attempt + random.uniform(0, jitter)`), capped retry
  count per provider, then fall through to the next provider in the chain
  rather than failing the whole record.
- **413 / context-overflow handling:** before sending raw HTML/text to any
  provider, run it through a **chunking/truncation strategy** that:
  1. Strips boilerplate (nav, footer, script/style tags) before counting
     tokens — do this with the HTML parser, not the LLM.
  2. Estimates token count (a simple char/4 heuristic is acceptable; a real
     tokenizer like `tiktoken` is better if available) and truncates or
     chunks to stay under each provider's context limit.
  3. When chunking is required (long article/paper pages), prioritize
     the sections most likely to contain the target fields (title,
     byline/authors, date, first N paragraphs) over mid-document content —
     state this prioritization explicitly in the architecture doc.
- **Structured output:** prompt each provider to return JSON only, matching
  the target Pydantic schema; parse with the schema and reject
  (log + retry/fallback) on validation failure rather than silently coercing
  bad data.
- **Provenance:** every record produced by this stage must retain the
  original `source.url` it was extracted from, untouched by the LLM step.
  The LLM never invents a URL — it only structures content that already
  has one attached.

---

## 7. Phase IV — Entity resolution

Build `src/resolution/entity_resolver.py`:

- Seed a **canonical entity table** of ~50 known AI startups (name +
  common aliases), stored as a JSON or SQLite table, e.g.:
  ```json
  { "canonical": "OpenAI", "aliases": ["OpenAI, Inc.", "Open AI", "openai.com"] }
  ```
- Resolution strategy (layer these, cheapest first):
  1. Exact match (case/whitespace-normalized) against alias table.
  2. Fuzzy match (e.g. `rapidfuzz` token-sort-ratio) above a tuned
     threshold against canonical names + aliases.
  3. Fallback: emit the raw string as-is, flagged `unresolved: true`, so
     nothing is silently dropped or wrongly merged.
- **Entity Mapping Log:** every resolution decision (raw string → canonical
  name, method used, confidence score) must be logged to the `Entity
  Mapping Log` output tab — this is a graded deliverable tab, not just a
  debug log.

---

## 8. Phase V — Anti-bot & async design

- All network I/O must be async (`asyncio` + `httpx`/`aiohttp` for plain
  HTTP; Playwright's async API for JS-rendered pages).
- For sources that are simple server-rendered HTML: plain async HTTP
  client, rotate a small pool of realistic `User-Agent` headers, respect
  `robots.txt`, add jittered per-domain rate limiting (§4.1).
- For JS-heavy or bot-protected sources (Cloudflare/Datadome-fronted
  sites): use Playwright async with a persistent browser context,
  randomized viewport/user-agent, and human-like delays between actions.
  Do **not** attempt to defeat captchas programmatically — if a source
  actively captchas you, log it as blocked and document the mitigation
  strategy (residential proxy rotation, request-fingerprint diversification,
  slower crawl rate, or paid anti-bot API) in architecture.pdf instead of
  hacking around it live.
- Document, for at least one real high-value source that blocked or
  rate-limited the scraper during testing, exactly what happened and what
  was tried — this concrete example is worth more in review than a generic
  paragraph about anti-bot strategy.

---

## 9. Canonical schemas (implement as pydantic models, exact field names)

```python
# src/schemas/startup.py
class Startup(BaseModel):
    schemaVersion: str = "1.0"
    recordType: Literal["STARTUP"] = "STARTUP"
    source_name: str          # source.name
    source_url: str           # source.url
    entityName: str           # content.entityName (canonical, post-resolution)
    employeeCount: int | None # content.data.employeeCount
    collectedAt: datetime     # ISO-8601

# src/schemas/product.py
class Product(BaseModel):
    schemaVersion: str = "1.0"
    recordType: Literal["PRODUCT"] = "PRODUCT"
    source_name: str
    source_url: str
    startupName: str          # canonical, post-resolution
    pricingModel: Literal["FREE", "FREEMIUM", "PAID", "ENTERPRISE"]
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
    source_url: str            # not in original table but required by §1 invariant
    date_confidence: Literal["confirmed", "heuristic"]

# src/schemas/news.py  (not fully specified in brief — infer sensibly)
class News(BaseModel):
    schemaVersion: str = "1.0"
    recordType: Literal["NEWS"] = "NEWS"
    title: str
    source_url: str
    published_date: datetime
    date_confidence: Literal["confirmed", "heuristic"]
    full_text: str
    summary: str | None
```

Note: the original brief's Job schema doesn't include a source URL field,
but §1's hard constraint requires every record to trace to a source — add
`source_url` to Job as shown above and flag this addition in the README as
a deliberate deviation from the literal spec, not an oversight.

---

## 10. Phase VI — architecture.pdf (max 3 pages)

Write this as an actual document (Markdown → PDF is fine), not filler. It
must answer, specifically:

### 10.1 Scale strategy
How would this exact codebase go from ~1,000 records/category to 500,000+
without code changes? Cover: worker horizontal scaling, the persisted work
queue from §4.3, and where a message broker (e.g. Redis/SQS) would replace
the SQLite queue at that scale.

### 10.2 413/429 handling at scale
Restate §6's chunking and backoff strategy, but framed for "thousands of
concurrent extractions": provider-level rate budgets, how backoff pressure
on one provider routes traffic to the fallback chain, and how you'd avoid
thundering-herd retries across many parallel workers (e.g. jitter, shared
rate-limit token bucket).

### 10.3 Freshness / dedup across distributed nodes
Restate §5's `seen_urls` approach, but explain how it holds up with
multiple crawler processes/machines running concurrently (i.e. why a
shared, atomically-updated dedup store — not per-worker in-memory sets — is
required, and what you'd use for it: Postgres unique constraint, Redis set,
etc.).

### 10.4 Storage strategy
Justify the primary DB (e.g. Postgres for structured entities +
relationships) and, separately, justify whether/where a vector store
(embeddings for semantic paper/startup search) or graph store (explicit
entity-relationship modeling — startup → product → paper → author) adds
real value versus relational tables with foreign keys. It's fine to
conclude "not needed at this stage" for one of them, as long as it's
argued, not just asserted.

---

## 11. Deliverables checklist (definition of done)

- [ ] **Google Sheet** (public link, view access) with 6 tabs:
  Startups, Products, Research Papers, Jobs, News, Entity Mapping Log
- [ ] **GitHub repo**, public or link-shared, containing:
  - [ ] `README.md` — setup instructions (env vars, how to run each
        phase, how to run the Sheets export) + architecture overview
  - [ ] `src/` — scrapers, LLM orchestrator, entity resolver, schemas,
        date/utils, Sheets exporter
  - [ ] `architecture.pdf` — the doc from §10
  - [ ] `tests/` — at minimum, unit tests for entity resolution and date
        normalization
  - [ ] `.env.example` — every required env var, no real secrets
- [ ] Both links submitted via the assessment's Google Form
- [ ] README explicitly states actual record counts achieved per category
      and, if under 1,000, why — and points to the architecture doc for
      how that gap closes with more time/infra

---

## 12. Required environment variables (`.env.example`)

```
# LLM providers (fallback chain order)
GEMINI_API_KEY=
GROQ_API_KEY=
DEEPSEEK_API_KEY=

# GitHub (for star counts; unauthenticated works but rate-limited to 60/hr)
GITHUB_TOKEN=

# Google Sheets export (service account JSON path, or inline creds)
GOOGLE_SERVICE_ACCOUNT_JSON=
GOOGLE_SHEET_ID=

# Scraper tuning
MAX_CONCURRENCY_PER_DOMAIN=8
REQUEST_TIMEOUT_SECONDS=30
```

**Note to whoever runs this build:** the LLM API keys, a GitHub token, and a
Google Cloud service account (with Sheets API enabled and the target sheet
shared with the service account's email) all need to be supplied before
Phase III and the export step can run for real. Claude Code should scaffold
everything and run against real sources/APIs wherever keys are present, and
clearly report what did and didn't run if keys are missing rather than
faking output.

It's recommended (not required) to build the Arxiv + GitHub-stars path
first: it's the one vertical with zero anti-bot risk and a real public API,
so it de-risks the LLM orchestrator, schema validation, and Sheets export
before touching harder, flakier sources.
