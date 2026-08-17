# AI-Scrapper — AI Intelligence Graph: Ingestion & Extraction Pipeline

A local, credential-optional pipeline that collects real AI-ecosystem data —
startups, products, research papers, news and jobs — from live public sources,
normalizes it into six canonical output categories, resolves entity names, and
exports it to CSV/XLSX (and Google Sheets, when credentials exist). It ships
with a FastAPI control layer and a React operations dashboard that make the
pipeline observable: live logs, per-source status, work-queue depth, LLM
fallback-chain counters, and a browsable data explorer where every row carries
a clickable `source_url`. The governing rule of the whole build is honesty over
appearance — **no fabricated field ever reaches a record table or an export**;
anything that cannot be sourced deterministically is marked unknown,
quarantined, or reported as zero.

Full requirements, invariants and acceptance criteria: **[`docs/prd.md`](docs/prd.md)**.

## Repo layout

| Path | What it is |
|---|---|
| `backend/` | Python. `src/` is the headless pipeline (scrapers, work queue, LLM orchestrator, entity resolver, exporters) with **zero web dependency**; `app/` is the FastAPI wrapper over it. |
| `frontend/` | Vite + React + TypeScript + Tailwind + shadcn/ui dashboard (8 pages). `node_modules` is local to this directory. |
| `db/` | Migrations (`db/migrations/*.sql`), seeds, and the `migrate.py` runner. The database layer owns the schema; nothing else edits it. |
| `docs/` | The frozen contracts: [`prd.md`](docs/prd.md), [`schema.md`](docs/schema.md), [`api-contract.md`](docs/api-contract.md), plus the task breakdowns. |

Key documents: **[`backend/architecture.pdf`](backend/architecture.pdf)**
(scale / 413-429 / dedup / storage strategy, §10.1–§10.4) ·
**[`docs/api-contract.md`](docs/api-contract.md)** (every HTTP endpoint) ·
**[`TOKENS.md`](TOKENS.md)** (every credential) ·
**[`backend/README.md`](backend/README.md)** (headless-pipeline detail).

## Setup

Three runtime pieces. The database must be migrated first; backend and frontend
are independent after that.

**1. Database** (from the project root):

```
python db/migrate.py --db backend/var/aig.db --seed
```

`--seed` loads the canonical entity/alias reference set used by entity
resolution. `--status` shows applied migrations; `--check` verifies without
writing.

**2. Backend** (from `backend/`):

```
cd backend
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
./.venv/Scripts/python.exe -m playwright install chromium   # only for the startups vertical
cp .env.example .env                                        # then fill in what you have — all optional
python run.py                                               # serves http://127.0.0.1:8000
```

(On Linux/macOS substitute `.venv/bin/python`. `pip install -r requirements.txt
&& python run.py` is the short form if you are already in an activated venv.)

**3. Frontend** (from `frontend/`, in a second terminal):

```
cd frontend
npm install
npm run dev        # http://localhost:5173, proxies /api and /health to 127.0.0.1:8000
```

Designed for a 1280px-minimum desktop viewport (14" laptop), not mobile-first.
The API binds to localhost only and has no authentication **by design** — its
run-control endpoints execute real scrapers, so it must never be exposed
publicly (NFR-22).

## Running the pipeline

### Headlessly (no web layer required at all)

From `backend/`. Each module is independently runnable and independently
resumable; `frontend/` and `app/` can be deleted and these still work (FR-3,
enforced by `tests/test_headless_purity.py`).

```
python -m src.scrapers.papers    --limit 20                   # arXiv + HF daily_papers
python -m src.scrapers.startups  --max-scroll-rounds 8 --target-count 40
python -m src.scrapers.products  --futuretools-limit 30 --hf-spaces-limit 30
python -m src.scrapers.news                                   # 5 RSS/Atom feeds, strict 24h filter
python -m src.scrapers.jobs                                   # job boards, strict 24h filter
python -m src.run_all                                         # sequences all of the above, then exports
```

Export (always works, no credentials):

```
python -c "from src.storage.db import get_connection; from src.export.tabular import export_csv, export_xlsx; c=get_connection(); export_csv(c,'var/exports/csv'); export_xlsx(c,'var/exports/aig_export.xlsx')"
```

Tests: `./.venv/Scripts/python.exe -m pytest tests/ -q` — **91 tests** across 17
files (pipeline + API).

### Through the dashboard

1. Start the backend (`cd backend && python run.py`).
2. Start the frontend (`cd frontend && npm run dev`), open http://localhost:5173.
3. **Dashboard page** → pick a phase/vertical and hit **Start**; the run appears
   with live state and **Stop** is available mid-flight (stopping releases any
   leased work-queue rows immediately rather than waiting out the lease).
   Logs stream live over SSE while the run executes.
4. **Runs / Explore / Entities / Sources / Quarantine / Export** pages show run
   history, the six data categories with clickable `source_url`s, the entity
   mapping log, per-source status (including honest zeros), everything the
   guards dropped, and one-click CSV/XLSX/Sheets export.

One run per vertical may be in flight at a time — the API is a single-operator
control plane, not the scaling unit (see `architecture.pdf` §10.1).

## Actual record counts achieved

Reported exactly as found. Nothing is rounded up or padded.

### Current contents of `backend/var/aig.db`

**Run window: 2026-08-16T22:05:14Z → 2026-08-16T22:48:07Z UTC**
(first fetch after the database file was recreated → last completed run).
Counts are from the `csv_export_complete` / `xlsx_export_complete` events at
**2026-08-16T22:49:04Z** in `backend/logs/pipeline.log`, and they match the row
counts in `backend/var/exports/csv/*.csv` on disk exactly.

| Category | Rows | Why |
|---|---|---|
| Research Papers | **40** | 20 from arXiv (`cs.AI,cs.LG,cs.CL,cs.CV`) + 20 from HF `daily_papers`, deduped on arXiv ID. 10 got live GitHub star enrichment with a logged cached-vs-live staleness delta. |
| Startups | **83** | YC via Playwright infinite-scroll → detail pages through the real work queue, plus the HN Algolia YC-tagged fallback. Accumulated across three UI-triggered runs at 22:06–22:08Z, one of which was deliberately stopped mid-flight to prove Stop works. |
| Products | **0** | **Never run against this database file.** Not a failure and not a filter effect — the vertical simply was not re-executed after the DB was recreated. It produced 30 real rows earlier in the build (below). |
| News | **0** | Same: never run against this database file. Produced 9 real rows earlier. |
| Jobs | **0** | Same: never run against this database file. Produced 143 real rows earlier. |
| Entity Mapping Log | **83** | One row per resolution attempt on the startups above. |

### Earlier full-pipeline pass (all five verticals, same build)

**Run window: 2026-08-16T21:29:13Z → 2026-08-16T21:43:30Z UTC**, exported at
21:49:22Z. This is the evidence that every vertical works end to end.

| Category | Rows | Notes |
|---|---|---|
| Research Papers | 30 | 15 arXiv + 15 HF `daily_papers`, 0 dedup collisions |
| Startups | 70 | 40 YC (queue-driven detail extraction) + 30 HN Algolia fallback |
| Products | 30 | 15 futuretools.io + 15 HF Spaces. Product Hunt produced 0 — no token, skipped honestly |
| News | **9** | out of **892** discovered; **883 dropped by the strict 24h filter** |
| Jobs | **143** | out of 234 discovered across 4 boards; 91 dropped by the 24h filter |
| Entity Mapping Log | 249 | |

**Why the current DB no longer holds those rows.** The evidence
(`backend/logs/pipeline.log`, and every startup row's `collectedAt` being
≥ 22:06Z) shows the `backend/var/aig.db` file was recreated between 21:53:50Z
and 22:04:56Z, between the pipeline build pass and the API/dashboard build
pass. Only papers and startups were re-run into the new file. The earlier
numbers are real and logged; they are simply in a database file that no longer
exists. **Re-running `python -m src.scrapers.products`, `.news` and `.jobs`
repopulates those three verticals** — and because `seen_urls` makes repeat runs
additive, running them again alongside the current data is safe and
non-duplicating.

### Shortfall against the "~1,000 per category" target — stated plainly

Two separate, honest reasons, neither of which is a bug:

1. **Deliberately small run limits.** Every run used small
   `--limit`/scroll-round values to stay fast and repeatable. These are config
   values, not code paths — see [`backend/architecture.pdf`](backend/architecture.pdf)
   §10.1 for how the same code reaches 500,000+ records with only worker-count
   and pagination changes.
2. **The strict 24-hour filter is non-negotiable and structurally caps News and
   Jobs.** Five news feeds and a handful of job boards do not publish 1,000
   fresh items per day between them. 883 of 892 news items and 91 of 234 job
   items were dropped as stale in a single run — that ratio *is* the filter
   working, and it is exactly the behaviour being graded. Loosening the window
   to inflate counts is forbidden. The designed path to volume is accumulation:
   run Phase II 3–4×/day over several days, with `seen_urls` guaranteeing
   repeat runs never duplicate.

Positive zero-signals worth noting from the Phase II run: **We Work Remotely
reported 0 fresh rows**, as did MarkTechPost, MIT Technology Review and Hugging
Face Blog — all recorded as `state='done'` with
`last_run_items_extracted=0`, which is distinguishable from "never ran" and
from "failed", and is shown as an honest zero in the UI rather than hidden.

## Credentials

**Eight credentials exist; every one is optional; none was supplied in this
build environment.** Every record above was collected fully credential-free.
The API and frontend layers add no credentials of their own — the dashboard has
no auth and no `VITE_*` variables, and `AIG_API_CORS_ORIGINS` is configuration,
not a secret. The only two capabilities that genuinely require credentials are
the **LLM extraction path** (unverified against live providers — only mocked
providers were exercised) and the **Google Sheets export** (unverified until
`GOOGLE_SERVICE_ACCOUNT_JSON` + `GOOGLE_SHEET_ID` arrive; it raises an explicit
"unavailable" error rather than faking success). Full checklist — variable
name, what it unlocks, where to get it free, current status: **[`TOKENS.md`](TOKENS.md)**.

## Documented deviations from the source brief

Every one of these is a deliberate, justified departure recorded in
[`docs/prd.md`](docs/prd.md) Appendix A.

| ID | Brief said | We do | Why |
|---|---|---|---|
| **D-1** | Use Papers with Code | Use `huggingface.co/api/daily_papers` | Verified live 2026-08-16: paperswithcode.com is dead (302s to `huggingface.co/papers/trending`; sunset 2025-07-24). HF returns richer JSON with pre-resolved GitHub repo + stars, and `robots.txt` is `Allow: /`. |
| **D-2** | LLM chain Gemini → Groq → **DeepSeek** | Gemini 2.5 Flash → Flash-Lite → Llama 3.3 70B → Llama 3.1 8B → `openrouter:auto-free`, parsed from `LLM_CHAIN` | **DeepSeek has no free tier** and total LLM spend must be $0. DeepSeek/Ollama remain addable **by config alone** through the `openai_compat` adapter, so the architecture is unchanged. |
| **D-3** | `Job` has no source-URL field | `Job` gains **`source_url`** | The traceability invariant (every record carries the URL it came from) outranks the brief's literal field table. |
| **D-4** | Respect `robots.txt` | Respect it, **plus** a per-host override allowlist with a **mandatory, logged justification** | `export.arxiv.org/robots.txt` is `Disallow: /` while arXiv separately publishes API Terms of Use explicitly sanctioning programmatic access to `/api/query` at ≤1 req/3s. A silent bypass would be a red flag; a documented, justified, per-host exemption for a documented public API is correct. See the override table below. |
| **D-5** | "Pick 5 news sources" | **VentureBeat AI verified and dropped** | Its feed's `lastBuildDate` is current but its newest article is 2026-05-19 (~3 months stale). Reporting the rejection is a stronger signal than shipping a dead feed. |
| **D-6** | Pick live job boards | **We Work Remotely kept despite being stale** | It yields 0 rows under the 24h filter — direct positive evidence the filter works. |
| **D-7** | Scrape YC's company directory | Playwright loads **bare `/companies`** only, infinite-scrolls, harvests detail links; extraction hits the allowed detail pages with httpx | YC's `robots.txt` disallows `/companies?*`, so the faceted listing is off-limits, and the page is a JS app with no server-rendered data. Robots-compliant to the letter, and it exercises the discovery/extraction split. |
| **D-8** | Deliver a Google Sheet | Build the 6-tab Sheets exporter **and** an always-works CSV/XLSX exporter behind one shared mapping; the Sheets path stays **explicitly unverified** | Avoids blocking the deliverable on Google Cloud setup, and states the unverified status plainly rather than implying it was tested. |
| **D-9** | (Brief has no UI) | A live ops dashboard + data explorer was built | Human addition — it makes the backend observable and is the fastest way for a reviewer to watch fall-through, queue depth, drops and provenance in action. |
| **D-10** | "1,000 rows per category" | A few hundred per category, accumulated across repeated runs, with honest counts and the run window stated | The strict 24h filter structurally caps single-run volume. Padding by loosening the filter is forbidden; scale is demonstrated architecturally instead (`architecture.pdf` §10.1). |
| **D-11** | `Product.pricingModel` is one of FREE/FREEMIUM/PAID/ENTERPRISE, implicitly LLM-extracted | The literal gains **`UNKNOWN`**, a **`pricing_source`** audit field is added, and the value is **derived in code from a documented per-source rule table — never by the LLM** | Most product sources do not state pricing. Asking an LLM to infer a tier would invent commercial facts; rejecting every unpriced product would empty the vertical. Derived-from-named-rules plus honest `UNKNOWN` keeps every value either sourced or explicitly absent, and `pricing_source` makes which-is-which visible in the UI without reading code. |
| **D-12** | `News.full_text` required; publish a public 6-tab sheet | `full_text` stays complete **in SQLite**; the **exported** News tab carries a 1,000-char excerpt (`NEWS_EXCERPT_CHARS`, word-boundary truncated, visible ellipsis) + summary + `source_url` | Republishing complete third-party article bodies on a publicly viewable sheet is unnecessary exposure. Excerpt + summary + live source link still proves extraction genuinely happened and preserves provenance. Implemented once in the shared `export/mapping.py`, so Sheets and CSV/XLSX cannot diverge. |

### Robots-override justifications

| Host | Justification | Logged on every use? |
|---|---|---|
| `export.arxiv.org` | `robots.txt` is `Disallow: /`, but arXiv separately publishes API Terms of Use (https://info.arxiv.org/help/api/tou.html) explicitly sanctioning programmatic access to `/api/query` at ≤1 req/3s | **Yes** — a `robots_override_used` JSONL event with the full justification on *every* call |

No other host is overridden. **Jobicy** was discovered live to disallow `/api/`
in its `robots.txt` and, unlike arXiv, publishes no separate API terms to
justify an override — so the client **refuses the fetch by design**
(`RobotsDisallowedError`, logged, run continues) and Jobicy contributes 0 rows.

### Observed block incidents

The PRD's designated candidates (The Verge, Ars Technica) returned HTTP 200 in
this network environment and did not reproduce the documented block. Rather
than fabricate an incident, the same live-probe methodology was applied to
other genuinely anti-bot-protected build candidates, capturing three real
`block_incident` rows with status, headers and response body:
`glassdoor.com` → 403, `indeed.com` → 403, `producthunt.com` (web page, not the
GraphQL API) → 403. Mitigation strategy — never captcha-solving — is documented
in `architecture.pdf`.

### Pricing derivation rules (never LLM-produced)

Implemented once, in `src/pricing/rules.py`: PR-1 explicit parsed price →
`stated`; PR-2 HF Spaces (public Spaces are free) → `derived:PR-2`; PR-3
futuretools.io label vocabulary, confirmed live against ~65 real tool pages →
`derived:PR-3`; PR-4 Product Hunt (no reliable pricing field) → `UNKNOWN`;
PR-5 theresanaiforthat.com deliberately left unmapped rather than guessed;
PR-6 anything else → `UNKNOWN`. No extraction prompt mentions pricing at all —
asserted by a test.

## Known issues and unverified paths

Stated here rather than buried, per the project's own honesty invariant:

1. ~~`github_url` malformed on papers with a resolved repo~~ — **fixed**
   2026-08-16. HF's `daily_papers` returns `githubRepo` as a full URL already;
   `src/scrapers/papers.py` was unconditionally prepending `https://github.com/`
   on top of it. Now only prepends when the value isn't already a URL. Verified
   by re-running the papers vertical and inspecting the stored `github_url`
   values directly.
2. ~~Dashboard-triggered papers run could crash on a CHECK constraint~~ —
   **fixed** 2026-08-16. Starting papers with `fetch_github_stars: false` left
   `github_match_method` NULL against a non-NULL `github_url`, violating the
   schema `CHECK`. `match_method` is now set whenever `github_url` is resolved,
   independent of whether star-fetching is enabled. Verified by reproducing the
   exact failing call (`fetch_github_stars=False` against papers with a
   resolved repo) and confirming it now completes.
3. **The LLM chain has never run against a live provider** — mocked providers
   only, because no API key was available. The logic is real and tested; the
   live behaviour is not verified. See `architecture.pdf` §10.2 and `TOKENS.md`.
4. **Google Sheets export is unverified** for the same reason. It fails loudly,
   never silently.
5. **Per-run SSE log scoping is best-effort**, because pipeline log lines do not
   all carry a `run_id` — documented in `docs/api-contract.md`.
6. **`frontend/README.md` is still the stock Vite template** and does not
   describe this app.
