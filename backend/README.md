# AI-Scrapper -- backend (B-core)

This is the headless pipeline: scrapers, work-queue engine, LLM orchestrator,
entity resolver, date/freshness utilities, validation gate, exporters,
storage repositories, observability. **Zero web dependency** -- runnable as
`python -m src.scrapers.<vertical>` with `frontend/` and `app/` deleted
(FR-3, enforced by `tests/test_headless_purity.py`).

The FastAPI wrapper (`backend/app/`) that exposes this over HTTP is a
separate, later build pass (B-api) and is **not part of this delivery**.

## Setup

```
cd backend
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
./.venv/Scripts/python.exe -m playwright install chromium   # only needed for the startups vertical
```

Apply the database schema (owned by the database agent, `docs/schema.md` /
`db/migrations/`):

```
python ../db/migrate.py --db var/aig.db --seed
```

Copy `.env.example` to `.env` and fill in any credentials you have (all are
optional -- see `TOKENS.md` for what each one unlocks and what happens
without it).

## Running each vertical

```
python -m src.scrapers.papers    --limit 20                 # arXiv + HF daily_papers, no credentials needed
python -m src.scrapers.news                                  # 5 RSS/Atom feeds, 24h filter, no credentials needed
python -m src.scrapers.jobs                                   # 5 job boards, 24h filter, no credentials needed
python -m src.scrapers.products  --futuretools-limit 30       # Product Hunt (needs PRODUCT_HUNT_TOKEN) + futuretools + HF Spaces floor
python -m src.scrapers.startups  --max-scroll-rounds 8        # YC via Playwright + HN Algolia fallback
python -m src.run_all                                          # sequences all of the above, then exports
```

Every module is independently runnable and independently resumable
(`scrape_state` checkpoints; the work queue's lease/attempt semantics
reclaim a killed worker's in-flight items automatically -- see
`tests/test_runner.py::test_resume_after_kill_no_duplicate_no_lost_work`).

## Exporting

```
python -c "from src.storage.db import get_connection; from src.export.tabular import export_csv, export_xlsx; c=get_connection(); export_csv(c,'var/exports/csv'); export_xlsx(c,'var/exports/aig_export.xlsx')"
```

Produces `var/exports/csv/*.csv` (one file per tab) and
`var/exports/aig_export.xlsx` (one workbook, six sheets), always-works, no
credentials required (FR-71). Both are driven by the single shared mapping
in `src/export/mapping.py` -- see FR-100 / News excerpt note below.

**Google Sheets export (`src/export/sheets.py`) is UNVERIFIED in this
build.** No `GOOGLE_SERVICE_ACCOUNT_JSON` / `GOOGLE_SHEET_ID` were supplied
(see `TOKENS.md`). Calling `export_to_sheets()` without them raises
`SheetsExportUnavailable` with an explicit, honest message rather than
failing silently or faking success (FR-73). Everything up to the final
`gspread` auth call is exercised offline by
`src/export/sheets.py::build_payload_offline()` and its test.

## Real run -- actual per-category counts and run window

All numbers below are from a single real, credential-free run executed
during this build (**run window: 2026-08-16T21:29:13.835Z ->
2026-08-16T21:43:30.968Z UTC**, ~14 minutes, one pass per vertical):

| Category | Rows in SQLite | Notes |
|---|---|---|
| Research Papers | **30** | 15 from arXiv (`cs.AI,cs.LG,cs.CL,cs.CV`, `--limit 15`), 15 from HF `daily_papers` (deduplicated on arXiv ID, 0 collisions in this run); 5 got live GitHub star enrichment with a logged cached-vs-live staleness delta |
| Startups | **70** | 40 from YC (bare `/companies`, Playwright infinite-scroll -> 40 detail pages via the real work queue), 30 from HN Algolia YC-tagged fallback |
| Products | **30** | 15 from futuretools.io (sitemap-discovered), 15 from HF Spaces (the always-works floor). Product Hunt produced 0 -- `PRODUCT_HUNT_TOKEN` absent, skipped honestly (see `source_status`) |
| News | **9** | out of 892 discovered across the 5 feeds; **883 dropped by the strict 24h filter** -- this is the filter demonstrably working, not a bug (see Freshness below) |
| Jobs | **143** | out of 234 discovered across 4 of the 5 boards (Jobicy's `/api/` path is robots-disallowed on jobicy.com -- see Deviations); 91 dropped by the 24h filter |

**Shortfall against the ~1,000/category target:** this run intentionally
used small `--limit`/scroll-round values (15 papers/source, 40 YC scrolls,
30 futuretools/HF Spaces items) to keep the demonstration run fast and
repeatable. Every one of these is a config value, not a code path -- see
`architecture.pdf` S10.1 for the scale argument. News/Jobs are additionally
bounded by their real-world publication rate under the (non-negotiable)
strict 24h filter: five news feeds and five job boards simply do not
publish 1,000 fresh items in a day between them (FR-38's accumulation
design -- run 3-4x/day over several days -- is how Phase II reaches volume,
not a single run).

## Freshness filter -- proof it works, not just claims it does

- News: 883/892 dropped as stale in a single run (`reason='freshness_24h'`
  in `quarantine`).
- Jobs: 91/234 dropped as stale.
- **We Work Remotely reported 0 fresh rows** in this run (`source_status`:
  `state='done'`, `last_run_items_extracted=0`, distinguishable from "never
  ran" and "failed") -- kept deliberately per FR-29, and it is exactly the
  positive "filter works" signal the PRD calls for.
- MarkTechPost, MIT Technology Review, and Hugging Face Blog also reported
  honest zeros this run (their most recent posts were outside the 24h
  window at run time) -- also `state='done'`, not hidden.

## Deviations from the brief (D-1 .. D-12)

| ID | Deviation | Reason |
|---|---|---|
| D-1 | Papers with Code replaced by `huggingface.co/api/daily_papers` | paperswithcode.com is dead (302s to `huggingface.co/papers/trending`, sunset 2025-07-24) -- verified live |
| D-2 | LLM chain default is Gemini -> Groq -> OpenRouter, no DeepSeek | DeepSeek has no free tier; the human wants free-tier-only. `openai_compat.py` still makes DeepSeek addable by config alone |
| D-3 | `Job.source_url` added (not in the brief's literal field table) | FR-1 traceability invariant takes precedence (FR-57) |
| D-4 | (scrape_state resumability) -- no deviation, implemented as specified | -- |
| D-5 | (seen_urls dedup) -- no deviation | -- |
| D-6 | (listing_crawl/listing_snapshot heuristic) -- see "no baseline yet" resolution below | -- |
| D-7 | (raw_document storage split) -- no deviation | -- |
| D-8 | (quarantine, undeletable) -- no deviation | -- |
| D-9 | (entity_mapping_log) -- no deviation | -- |
| D-10 | (llm_call/llm_rung_counter telemetry) -- no deviation | -- |
| D-11 | `Product.pricingModel` gains `UNKNOWN`; `Product.pricing_source` added | Anti-fabrication invariant -- inventing a tier would violate FR-96; rejecting unpriced products would empty the vertical |
| D-12 | News export carries an excerpt (`NEWS_EXCERPT_CHARS`, default 1000, word-boundary truncated, visible ellipsis marker), not the full body | Avoids public republication of third-party article bodies while keeping provenance verifiable; `full_text` stays complete in SQLite (FR-100) |

### Two additional, honestly-reported findings from this build pass

1. **VentureBeat AI rejected as a news source** -- verified live 2026-08-16:
   feed `lastBuildDate` is current but the newest article is dated
   2026-05-19 (~3 months stale). Never added to `src/sources/news_feeds.py`
   (FR-27).
2. **Jobicy's `/api/` path is robots-disallowed** on `jobicy.com/robots.txt`
   (`Disallow: /api/`), discovered live during this build. Unlike arXiv,
   Jobicy has no separately published API Terms of Use we could point to
   for a justified override, so **the client refuses the fetch by design**
   (`RobotsDisallowedError`, logged, the run continues per FR-69) and
   Jobicy currently contributes 0 rows. This is flagged as a CHECKPOINT for
   the orchestrator: either accept Jobicy as robots-compliant-but-silent, or
   authorize a justified `ROBOTS_OVERRIDE_HOSTS` entry for it.

## Robots-override justifications (FR-64)

| Host | Justification | Logged on every use? |
|---|---|---|
| `export.arxiv.org` | `robots.txt` is `Disallow: /`, but arXiv separately publishes API Terms of Use (https://info.arxiv.org/help/api/tou.html) explicitly sanctioning programmatic access to `/api/query` at <=1 req/3s | Yes -- `robots_override_used` JSONL event on every call, see `src/net/robots.py` |

No other host is overridden. Every other fetch in this build either passed
its host's `robots.txt` normally or was refused (see Jobicy above).

## Observed block incident (FR-68/AC-11)

The PRD's designated candidates, The Verge and Ars Technica, **returned
HTTP 200 in this build's network environment** (re-verified live during
this session) -- they did not reproduce the block documented in
`docs/resolved-decisions.md`, most likely because that finding was made
from a different network/IP context. Rather than fabricate an incident, the
same live-probe methodology was applied to other real anti-bot-protected
targets that were legitimate build candidates, and it captured three
genuine `block_incident` rows with full evidence (status, headers, and up
to 20KB of response body stored inline):

- `https://www.glassdoor.com/Job/index.htm` -> HTTP 403
- `https://www.indeed.com/jobs?q=ai` -> HTTP 403
- `https://www.producthunt.com/` (the web page, not the GraphQL API) -> HTTP 403

All three are queryable in `block_incident` with `what_was_attempted`,
`outcome`, and the captured `response_body`. Mitigation strategy (never
captcha-solving): documented in `architecture.pdf` S10.2/S10.3 --
residential proxy rotation, request-fingerprint diversification, slower
crawl rate, or a paid anti-bot API, applied only if a source becomes
business-critical.

## Pricing derivation rule table (FR-97)

Implemented once, in `src/pricing/rules.py`:

| Rule ID | Applies to | Signal | Result | `pricing_source` |
|---|---|---|---|---|
| PR-1 | any source with an explicit, deterministically-parsed price field | parsed label | mapped tier | `stated` |
| PR-2 | HF Spaces | platform semantics (public Spaces are free) | `FREE` | `derived:PR-2` |
| PR-3 | futuretools.io | **confirmed live** 2026-08-16 against ~65 real tool pages: label vocabulary is exactly `Free`, `Freemium`, `Paid`, `GitHub` (open-source badge, mapped to `FREE`) | mapped tier | `derived:PR-3` |
| PR-4 | Product Hunt GraphQL | no reliable pricing field exposed | `UNKNOWN` | `unknown` |
| PR-5 | theresanaiforthat.com | **not built in this pass** (FR-13 nice-to-have; Cloudflare-fronted, Playwright-only) -- map left empty on purpose rather than guessed | -- | -- |
| PR-6 | anything else / unmapped label | -- | `UNKNOWN` | `unknown` |

Every `Product` row's `pricing_source` matches one of the above; no
extraction prompt (`src/llm/prompts.py`) mentions pricing at all --
verified in `tests/test_pricing_rules.py::test_prompt_construction_never_mentions_pricing`.

## The "no baseline yet" freshness-heuristic gap -- resolution

Documented in full in `src/freshness/window.py`'s module docstring. Short
version: the heuristic ("not seen in the last completed crawl" => new) is
**disabled** for any listing that has no prior *completed* crawl -- it is
never treated as a freshness signal on a source's first-ever run. None of
the five committed news/job sources actually rely on this branch (all have
explicit timestamps), so this is currently inert but enforced for any
future listing-only source.

## Repo layout (FR-92)

```
backend/
  src/            # this pipeline -- headless, zero web dependency
  tests/          # pytest suite (64 tests, see below)
  var/            # aig.db, raw document blobs, exports (gitignored)
  logs/           # pipeline.log (JSONL)
  requirements.txt
  .env.example
  README.md (this file)
  TOKENS.md
  architecture.md  # source for architecture.pdf (S10.1-S10.4)
```

## Tests

```
./.venv/Scripts/python.exe -m pytest tests/ -q
```

64 tests, all passing, repeatably (verified 3x back-to-back, no flakes).
Covers: headless purity (AC-4), queue lease/reap/attempt-cap/idempotent
enqueue, runner engine incl. a real resume-after-kill demonstration (AC-5),
date_parser table-driven cases incl. the 24h UTC boundary (AC-15), entity
resolution exact/fuzzy/unresolved incl. false-merge rejection, the
source_url gate incl. the exact AC-3 zero-violations query, pricing
derivation (AC-16), export truncation (AC-17) with a grep proving it is
implemented exactly once, cross-run dedup, the freshness "no baseline yet"
resolution, and the LLM orchestrator's fallback/truncation behaviour
against mocked providers (AC-6/AC-7 shape -- see `TOKENS.md` for why this
could not additionally be verified against a real provider in this
environment).
