# Resolved Decisions — read this WITH `source-brief.md`

Everything below was verified live on **2026-08-16** or decided by the human
before the build started. These are **settled**. Do not re-litigate them, do not
re-open them as open questions, and do not build against the parts of
`source-brief.md` that this document overrides.

---

## 1. Source corrections (verified live — the brief is wrong in places)

| Finding | Consequence for the build |
|---|---|
| **`paperswithcode.com` is DEAD.** It 302s to `https://huggingface.co/papers/trending`; Meta sunset it 2025-07-24. The brief §4.2 itself flagged its example URL as suspicious — it was right. | Replace it with **`https://huggingface.co/api/daily_papers?limit=N`** — returns JSON with `id` (arXiv ID), `title`, `summary`, `publishedAt`, `authors`, `upvotes`, and **pre-resolved `githubRepo` + `githubStars`**. `huggingface.co/robots.txt` is `Allow: /`. We still call GitHub live for a fresh `stargazers_count` + `collectedAt`, and can diff HF's cached count against live as a staleness demo. |
| **arXiv API is live** (`http://export.arxiv.org/api/query`, 194,584 papers in `cs.AI`) **but `export.arxiv.org/robots.txt` is `User-agent: * / Disallow: /`**, and `arxiv.org/robots.txt` also disallows `/api`. arXiv separately publishes API Terms of Use explicitly sanctioning programmatic access at ~1 req / 3 s. | **Decided:** `src/net/robots.py` supports a `ROBOTS_OVERRIDE_HOSTS` allowlist where each entry carries a **mandatory `justification` string**, logged on every override and surfaced in the README. Honor 1 req / 3 s for arXiv. A silent robots bypass would be a red flag; a documented, per-host, justified exemption for a documented public API is the correct call. |
| **VentureBeat AI feed is ~3 months stale** — `lastBuildDate` is current but the newest article is 2026-05-19. | **Rejected as a news source.** README notes we verified and dropped it — that is a stronger signal than silently including a dead feed. |
| **The Verge and Ars Technica refuse fetch entirely** (bot-protected; exact WAF unconfirmed). | These are the designated Playwright-fallback candidates and the **documented block incident** for brief §8. Capture the real response body as evidence during the run. |
| **We Work Remotely's newest post is ~3 weeks old** — will yield zero rows under the 24h filter. | **Keep it wired** as the 5th job board. It proves the freshness filter actually works and is a legitimate "this source produced 0 fresh records today" data point. |
| **YC `robots.txt` contains `Disallow: /companies?*`** — the faceted/paginated listing is off-limits; bare `/companies` and `/companies/{slug}` detail pages are allowed. The page is a JS app with no server-rendered company data. | YC is the **Playwright case**: browser loads bare `/companies`, infinite-scrolls, harvests `/companies/{slug}` hrefs into the work queue; extraction then hits the *allowed* detail pages with plain httpx. Robots-compliant to the letter, and it demos the discovery/extraction split perfectly. |

### Confirmed-live source set

**News (5)** — deliberate mix of 2 full-text feeds (cheap, always work) and 3 summary-only
feeds that force the per-source extractor and readability fallback to earn their place:

| Source | Feed | Full text in feed? |
|---|---|---|
| TechCrunch AI | `https://techcrunch.com/category/artificial-intelligence/feed/` | No → needs extractor |
| The Decoder | `https://the-decoder.com/feed/` | No → needs extractor |
| MarkTechPost | `https://www.marktechpost.com/feed/` | **Yes** (`content:encoded`) |
| MIT Technology Review | `https://www.technologyreview.com/feed/` | **Yes** (`content:encoded`) |
| Hugging Face Blog | `https://huggingface.co/blog/feed.xml` | No → extractor; robots `Allow: /` |

**Jobs (5)** — all keyless JSON/RSS:

| Source | Endpoint | Note |
|---|---|---|
| Remotive | `https://remotive.com/api/remote-jobs?search=machine+learning` | ISO `publication_date`. Response carries redistribution terms — cite source per record. |
| Arbeitnow | `https://www.arbeitnow.com/api/job-board-api` | **`created_at` is a Unix timestamp int** → distinct `date_parser` branch. Pagination unconfirmed. |
| Jobicy | `https://jobicy.com/api/v2/remote-jobs?count=N&industry=engineering` | ISO+offset `pubDate`. **`tag=` returns HTTP 400** — use `industry=` / `geo=`. |
| HN Jobs | `https://hnrss.org/jobs` + `https://hn.algolia.com/api/v1/search_by_date?tags=job` | Algolia job-tagged hits lack `story_text` — take title/url/created_at, fetch linked page for body. YC-skewed → cross-links into the Startups vertical. |
| We Work Remotely | `https://weworkremotely.com/categories/remote-programming-jobs.rss` | Stale (see above); kept deliberately. |

**Startups / Products:**
- Startups: YC via Playwright → **fallback:** HN Algolia YC-tagged posts (wire this from the start, not in a panic).
- Products: Product Hunt GraphQL (`https://api.producthunt.com/v2/api/graphql`, free non-expiring token, **6,250 complexity points / 15 min** — cost-weighted, not request-count, so the rate limiter needs a cost-weighted token bucket for this one source) → futuretools.io **sitemap.xml** (polite discovery, no pagination crawl; robots allows all but `/go/ /admin /api/ /auth/`) → **`https://huggingface.co/api/spaces?sort=likes`** as the always-works floor so the Products vertical never returns empty.
- `theresanaiforthat.com` is Cloudflare-fronted (`/cdn-cgi/` present) → Playwright only if needed.

---

## 2. LLM chain (overrides brief §6)

**DeepSeek has no free tier.** The human wants free-tier providers only.

**Decided chain (default value of `LLM_CHAIN`):**
```
gemini:gemini-2.5-flash → gemini:gemini-2.5-flash-lite → groq:llama-3.3-70b-versatile
  → groq:llama-3.1-8b-instant → openrouter:auto-free
```

- The chain is **parsed from the `LLM_CHAIN` env var**, never hardcoded. DeepSeek and Ollama remain fully supported slots addable **by config alone** via an `openai_compat.py` adapter. README flags the DeepSeek substitution as a deliberate, documented deviation from brief §6 — not an oversight.
- **Gemini free tier was cut 50–80% on 2025-12-07**: `gemini-2.5-flash` ≈10 RPM / 250–500 RPD; `gemini-2.5-flash-lite` ≈15 RPM / **1,000 RPD**. Hence Flash-Lite is an explicit second rung *within* Gemini before crossing to Groq. Expect rung-1 exhaustion mid-run — that is a **feature**: it exercises real fall-through and generates real numbers for the architecture doc.
- **Groq** is the real safety net: `llama-3.1-8b-instant` = 30 RPM / **14,400 RPD** free. Groq's prompt caching of a constant system prompt does not count toward limits → use **one frozen system prompt** across all extractions.
- **OpenRouter's free lineup rotates — never hardcode free model IDs.** `https://openrouter.ai/api/v1/models` is public (no auth) and returns `id`, `context_length`, `pricing.prompt`. The `openrouter:auto-free` pseudo-entry expands at orchestrator init by GETting that endpoint, filtering `pricing.prompt == "0"`, and sorting by `context_length` desc. Treat OpenRouter as garnish; if that endpoint ever requires auth, Groq carries the load.

---

## 3. Other locked decisions

| Topic | Decision |
|---|---|
| **Sheets export** | Build the full 6-tab `gspread` exporter **and** an always-works CSV/XLSX exporter, both driven by **one shared `export/mapping.py`**. The Sheets path stays unverified until service-account creds arrive; the README must say so plainly rather than implying it was tested. |
| **GitHub API** | Human will supply `GITHUB_TOKEN` (5,000/hr, plus a ~100-concurrent secondary ceiling). Code must work unauthenticated (60/hr) too. |
| **24-hour filter** | **Stays strict.** 5 news feeds yield ~30–80 items/day combined and WWR yields zero, so hundreds of *fresh* rows in a single run is arithmetically impossible. Mitigation is `seen_urls` making repeat runs safely additive → run Phase II 3–4×/day over several days and report **honest** per-category counts with the run window stated. **Do not pad counts by loosening the filter** — the filter is the graded behaviour and a reviewer will check for exactly this temptation. |
| **Run scale** | Demo run of a few hundred rows/category. Concurrency, pagination, and worker counts are all config-driven so the identical code reaches 500k with more workers and time. |
| **UI** *(not in the brief — added by the human)* | A live ops dashboard + data explorer: start/stop each phase, live-streaming logs, per-source scraper status, LLM fallback-chain and 429/413 counters, entity-resolution log viewer, work-queue depth, and browsable/filterable tables for all 6 output categories. |
| **UI stack** | Vite + React + TypeScript + Tailwind 3 + **shadcn/ui** (installed properly) + react-router-dom + @tanstack/react-query, npm, `node_modules` local to `frontend/`. Minimum design width **1280px (14" laptop)** — not mobile-first. |
| **Product Hunt token** | Build the adapter; it degrades gracefully without a token. Every credential the build ends up needing gets listed in a single consolidated `TOKENS.md` checklist at the end. |
| **Schema deviation** | `Job` gains `source_url` (brief §9 omits it) because §1's traceability invariant takes precedence. Flag in README as deliberate. |

---

## 4. Non-negotiable invariants

1. **Every emitted record carries a real, traceable `source_url`.** Enforced in three
   independent places: a SQL `CHECK(source_url LIKE 'http%')` constraint, a
   `src/validation/source_url_gate.py` runtime gate that quarantines failures, and a
   test asserting zero violations across all five record tables. Records failing the
   gate land in a `quarantine` table — **never** in a record table, and never silently
   discarded.
2. **The LLM never sees or invents a source URL.** The URL is never placed in the prompt;
   it is stamped by the caller *after* schema validation.
3. **The pipeline core (`src/`) never imports `fastapi`, `uvicorn`, `starlette`, or `app.*`.**
   It must remain runnable headless via `python -m src.scrapers.<vertical>`. Enforced by
   `tests/test_headless_purity.py`, which AST-walks `src/`.
4. **URL discovery and page extraction are two distinct stages** connected only by a
   persisted SQLite work queue with lease semantics. Scaling is a config change
   (`DISCOVERY_WORKERS`, `EXTRACTION_WORKERS`, pagination breadth), never a code change.
5. **Never silently coerce bad LLM output.** Validation failure → log + fall through to
   the next provider. Never repair, never guess.
6. **Entity resolution never wrongly merges.** Below the fuzzy threshold, emit the raw
   string flagged `unresolved` — every decision, including unresolved ones, is written to
   the `entity_mapping_log` table, which *is* the graded Entity Mapping Log tab.
