# API Contract

> **Status: FROZEN.** Written and stable as of this build pass. The frontend agent
> builds against this file alone and never reads `backend/app/` source. Any gap
> found later is routed back through the orchestrator to this agent, not worked
> around in the frontend.
>
> **Base URL:** `http://127.0.0.1:8000` (configurable via `AIG_API_HOST` /
> `AIG_API_PORT` — see `.env.example`). Binds to localhost only (NFR-22).
> **Prefix:** every resource route is under `/api`, except `GET /health` which is
> bare.
> **Auth:** none. v1 is single-tenant, no authentication, permissive CORS
> (`AIG_API_CORS_ORIGINS`, default `*`).
> **Source tasks:** `docs/backend_tasks.md` §B-api (B-40 … B-52).
> **Source of truth for storage shapes:** `docs/schema.md`. Field names on the five
> record tables and `entity_mapping_log` are returned **verbatim** as columns —
> this contract does not rename or reshape them.

---

## Conventions

### Error envelope

Every non-2xx response has this exact shape, with no exceptions (unifies FastAPI's
own request-validation errors and every application-level error):

```json
{
  "error": {
    "code": "run_in_flight",
    "message": "a run for vertical 'papers' is already in flight (status=running)",
    "details": {}
  }
}
```

Common `code` values and their status codes:

| status | code | meaning |
|---|---|---|
| 404 | `not_found` (route-specific, e.g. `run_not_found`, `export_not_found`) | resource does not exist |
| 422 | `validation_error` | request body/query failed FastAPI/Pydantic validation — `details.errors` is FastAPI's own error list |
| 422 | `unknown_vertical`, `phase_vertical_mismatch`, `unsupported_override`, `invalid_override` | `POST /api/runs` semantic validation |
| 409 | `run_in_flight` | a run for that `(phase, vertical)` is already in progress — start a new one only after it reaches a terminal state |
| 409 | `run_not_running` | `POST /api/runs/{id}/stop` called on a run that's already terminal |
| 503 | `unavailable` | reserved for honestly-unreachable dependencies (not currently raised directly; the Sheets export instead reports its unavailability inside the export job body — see below) |
| 500 | `internal_error` | unexpected server error |

### Pagination

Every list endpoint that supports pagination returns this shape:

```json
{
  "items": [ ... ],
  "page": 1,
  "page_size": 25,
  "total": 143,
  "total_pages": 6
}
```

Query params: `page` (1-based, default `1`), `page_size` (default varies by
endpoint, 25–50; max `200`). Endpoints without meaningful pagination (e.g. queue
depth stats, the active LLM chain) return `{"items": [...]}` with no page fields.

### Datetimes

All datetimes are UTC ISO-8601 with milliseconds and a literal `Z`
(`2026-08-16T09:41:02.371Z`), read straight through from `docs/schema.md`'s
storage encoding — no conversion happens in this layer. `run.started_at` /
`run.ended_at` in the **run-lifecycle** endpoints (`/api/runs*`) are the one
exception: those are Unix epoch **seconds as a float** (`started_at`, `ended_at`),
because the run manager tracks in-memory handles by wall-clock time, not just
persisted rows. Everything read from a database table (records, queue items,
entity mappings, quarantine, incidents, source status) is the ISO-8601-with-`Z`
string form.

### Status codes for actions

- `POST /api/runs`, `POST /api/runs/{id}/stop`, `POST /api/export` all return
  **202 Accepted** immediately — they start work on a background thread and never
  block the request. Poll the corresponding `GET` endpoint for progress/completion.
- Plain reads are `200 OK`.

---

## Endpoints

### Health

#### `GET /health`
Public. No prefix.

Response `200`:
```json
{"status": "ok", "time": "2026-08-16T22:04:59.535Z"}
```

---

### Config

#### `GET /api/config`
Effective non-secret configuration, and which provider credentials are present —
**booleans only, values are never rendered** (NFR-21).

Response `200`:
```json
{
  "llm_chain": ["gemini:gemini-2.5-flash", "gemini:gemini-2.5-flash-lite", "groq:llama-3.3-70b-versatile", "groq:llama-3.1-8b-instant", "openrouter:auto-free"],
  "llm_rungs_active": ["openrouter:auto-free"],
  "credentials": {
    "GEMINI_API_KEY": false, "GROQ_API_KEY": false, "OPENROUTER_API_KEY": false,
    "DEEPSEEK_API_KEY": false, "GITHUB_TOKEN": false, "PRODUCT_HUNT_TOKEN": false,
    "GOOGLE_SERVICE_ACCOUNT_JSON": false, "GOOGLE_SHEET_ID": false
  },
  "product_hunt_active": false,
  "github_star_mode": "unauthenticated (60/hr)",
  "sheets_export_active": false,
  "robots_overrides": [{"host": "export.arxiv.org", "justification": "arXiv API Terms of Use ..."}],
  "discovery_workers": 2,
  "extraction_workers": 4,
  "max_concurrency_per_domain": 8,
  "news_excerpt_chars": 1000,
  "request_timeout_seconds": 30,
  "env_loaded_from_dotenv": true
}
```

---

### Sources — per-source status grid (FR-77)

#### `GET /api/sources`
Query: `vertical` (optional, one of `startups|products|papers|news|jobs`).

Response `200`:
```json
{
  "items": [
    {
      "source_name": "arxiv", "vertical": "papers", "state": "done", "enabled": 1,
      "last_run_id": "51655ae2-...", "last_run_at": "2026-08-16T22:05:15.096Z",
      "last_success_at": "2026-08-16T22:05:15.096Z", "last_error": null, "last_error_at": null,
      "items_discovered": 3, "items_extracted": 3, "items_dropped_stale": 0,
      "items_deduped": 0, "items_quarantined": 0,
      "last_run_items_discovered": 3, "last_run_items_extracted": 3,
      "last_run_items_dropped_stale": 0, "last_run_items_deduped": 0,
      "updated_at": "2026-08-16T22:05:15.421Z",
      "robots_posture": {"host": "export.arxiv.org", "override": true, "justification": "arXiv API Terms of Use ..."},
      "last_incident": null
    }
  ]
}
```
`state` is one of `idle|running|blocked|failed|done`. Per schema.md §7.4, "ran and
produced 0" (`state='done'`, `last_run_items_extracted=0`), "never ran"
(`last_run_at IS NULL`), and "failed" (`state='failed'`, `last_error` set) are all
distinguishable — never collapsed (FR-29/AC-8). `robots_posture` is `null` when no
override applies to that source; `last_incident` is the most recent `block_incident`
row for that `(source_name, vertical)`, or `null`.

---

### Runs — lifecycle, control, and live logs (B-41/B-42)

**Runnable verticals and their phase:**

| vertical | phase | credential-free? |
|---|---|---|
| `papers` | `phase1` | yes |
| `startups` | `phase1` | yes (Playwright, no API key) |
| `products` | `phase1` | yes (Product Hunt skipped without `PRODUCT_HUNT_TOKEN`; HF Spaces floor always carries it) |
| `news` | `phase2` | yes |
| `jobs` | `phase2` | yes |

`entity_resolution` and `export` are **not** separately startable phases through
`/api/runs` — B-core has no standalone entry point for entity resolution (it runs
inline inside every scraper's per-record write path) and export has its own
trigger family (`POST /api/export`, below). Entity-resolution activity is
observable, not triggerable, via `GET /api/entity-mappings`.

**Config overrides (whitelisted per vertical — anything else is a 422
`unsupported_override`):**

| vertical | allowed `config_overrides` keys |
|---|---|
| `papers` | `limit` (int), `categories` (array of strings), `fetch_github_stars` (bool) |
| `startups` | `headless` (bool), `max_scroll_rounds` (int), `target_count` (int), `extraction_workers` (int) |
| `products` | `futuretools_limit` (int), `hf_spaces_limit` (int) |
| `news` | (none) |
| `jobs` | (none) |

`db_path` can never be overridden through this API (security — arbitrary file
write), even though the underlying vertical function technically accepts it.

**One in-flight run per `(phase, vertical)`** is enforced server-side — a second
`POST /api/runs` for the same vertical while one is running/starting/stopping
returns `409 run_in_flight`.

#### `POST /api/runs`
Auth: none. Start a phase/vertical run.

Request body:
```json
{"phase": "phase1", "vertical": "papers", "config_overrides": {"limit": 20}}
```
`config_overrides` is optional.

Response `202`:
```json
{
  "run_id": "51655ae2-c51f-491e-b405-6cde52fc2e4e",
  "api_run_id": "71de4079-c831-40ca-a77a-bc244aef0c93",
  "linked": true,
  "phase": "phase1", "vertical": "papers",
  "status": "running",
  "error": null, "result": null,
  "started_at": 1786917914.207747, "ended_at": null
}
```
Use `run_id` for every subsequent lookup (`GET /api/runs/{run_id}`,
`GET /api/runs/{run_id}/events`, `POST /api/runs/{run_id}/stop`) — it is the same
identifier the pipeline itself uses internally (`work_queue.run_id`,
`llm_call.run_id`, `run_source_stat.run_id`), so it composes directly with
`GET /api/llm/stats?run_id=` and `GET /api/entity-mappings?run_id=`. `api_run_id`
is an internal correlation id and can be ignored by the frontend. `linked: false`
(very rare — only if the underlying `run` row could not be found within ~3s of
starting the thread) means `run_id` is provisional; poll `GET /api/runs/{run_id}`
regardless, it resolves the same way.

`status` values across the run's lifetime: `starting → running → (stopping) →
completed | failed | stopped`.

#### `GET /api/runs`
Query: `phase`, `vertical` (both optional filters), `limit` (default 50, max 200).
Lists recent runs from the persisted `run` table (survives server restarts),
merged with live in-memory status where available.

Response `200`: `{"items": [ <run object, same shape as POST's response>, ... ]}`,
ordered most-recent-first.

#### `GET /api/runs/{run_id}`
Response `200`: the run object (same shape as `POST /api/runs`'s response).
`result` is populated once `status` is `completed` — its shape is whatever that
vertical's own `run()` function returns, e.g. for papers:
`{"arxiv": 15, "hf": 15, "quarantined": 0, "github_enriched": 5}`.
`404 run_not_found` if the id is unknown.

#### `POST /api/runs/{run_id}/stop`
Requests a graceful stop. Response `202`: the run object with `status: "stopping"`
(transitioning to `"stopped"` shortly after). `409 run_not_running` if the run is
already in a terminal state. `404 run_not_found` if unknown.

Stopping is cooperative, not instantaneous — the in-flight vertical coroutine is
cancelled at its next `await` point (network call, sleep, Playwright action),
never mid-database-write. Any `work_queue` rows the run still held `in_progress`
are released back to `pending` (or `failed` if attempts are exhausted)
immediately as part of the stop, mirroring the reaper's own transition logic —
**verified**: starting a `startups` run, stopping it mid-extraction, and
confirming `GET /api/queue/stats` shows zero `in_progress` rows for that vertical
afterward.

#### `GET /api/events`
SSE stream of the entire pipeline log, unscoped by run.

#### `GET /api/runs/{run_id}/events`
SSE stream, best-effort scoped to that run's vertical (see the caveat below).

**Both endpoints share the same mechanics:**

- Response is `text/event-stream`. Each event:
  ```
  id: 34213
  event: log
  data: {"ts": "2026-08-16T21:29:13.844Z", "level": "INFO", "logger": "aig.sources.arxiv", "message": "arxiv_request", "url": "...", "status": 200}

  ```
  `data` is the raw JSONL log object as written by `src.observability.logger`
  (always has `ts`, `level`, `logger`, `message`; other keys vary per event and
  are exactly whatever that call site logged — secrets are pre-redacted by
  B-core before they ever reach the file).
- `id:` is a **byte offset** into `logs/pipeline.log`, not a sequence number.
  Reconnecting with the standard SSE `Last-Event-ID` request header (browsers'
  `EventSource` does this automatically) resumes tailing from exactly that byte
  offset — **no replay of already-seen lines**. Verified manually: reconnecting
  with the last-received `id` yields nothing until new lines are actually
  appended, then yields only the new lines.
- First connect (no `Last-Event-ID`): an instant backfill of the last ~500 log
  lines is sent before live tailing begins, so the panel isn't empty on load.
- Heartbeat: an SSE comment line (`: heartbeat\n\n`) every 15s of silence, so
  proxies/browsers don't time out an idle connection. Comment lines have no
  `id`/`event`/`data` and should be ignored by the client (EventSource ignores
  them natively).
- Query filters (both endpoints): `level` — comma-separated level names,
  e.g. `?level=WARNING,ERROR` (matched against the JSONL `level` field
  case-insensitively); `source` — substring match against the JSONL `logger`
  field (e.g. `?source=scrapers.startups`).
- Log rotation / truncation: if the file shrinks under the stream (external
  rotation), the stream detects it and resumes from byte 0 rather than erroring.

**Caveat on `/api/runs/{run_id}/events` scoping — read this before building on
it.** B-core's log lines do **not** carry a `run_id` field on every event (only
some scraper-internal calls happen to pass one, inconsistently) — this is a
B-core logging-shape limitation, not something this endpoint can paper over.
Per-run scoping is therefore **best-effort keyword matching** against each
event's `logger`/`message` text using the run's vertical name (e.g. a
`startups` run's stream matches lines whose logger/message contain `startups`,
`yc_`, `ycombinator`, or `hn_algolia`). In practice this is accurate because
each vertical's own module/source names are distinctive, but if two verticals'
runs are active at the same time their streams are not perfectly hermetic. If
you need a stronger guarantee, use the vertical-unscoped `GET /api/events` and
filter client-side on `logger`, or flag this back as a CHECKPOINT — closing the
gap properly requires B-core to start stamping `run_id` on every `log_event`
call, which is out of this layer's editing rights.

---

### Queue — work-queue depth, browsing, retry (B-45)

#### `GET /api/queue/stats`
Query: `vertical` (optional).

Response `200`:
```json
{"items": [
  {"vertical": "startups", "state": "pending", "n": 145, "n_lease_expired": 0},
  {"vertical": "startups", "state": "in_progress", "n": 2, "n_lease_expired": 0},
  {"vertical": "startups", "state": "done", "n": 53, "n_lease_expired": 0}
]}
```
One row per `(vertical, state)` that has ever occurred, from
`work_queue_depth`. `n_lease_expired` counts `in_progress` rows whose lease has
passed but not yet been reaped — reported separately from `in_progress`, per
FR-79.

#### `GET /api/queue/items`
Query: `state` (`pending|in_progress|done|failed`), `vertical`, `source_name`
(all optional filters), `page`, `page_size` (default 50).

Response `200`: paginated list of raw `work_queue` rows: `id, vertical,
source_name, url, state, priority, lease_owner, leased_until, attempts,
max_attempts, last_error, run_id, enqueued_at, updated_at, completed_at`.

#### `POST /api/queue/retry`
The one permitted operator mutation beyond run control (OQ-7): requeue `failed`
items back to `pending`, resetting their attempt count.

Request body (both fields optional; omit both to requeue every failed item
across all verticals):
```json
{"vertical": "jobs", "source_name": "remotive"}
```
Response `200`: `{"requeued": 3}`.

---

### LLM — fallback-chain visibility (B-44)

#### `GET /api/llm/chain`
Response `200`: `{"rungs": ["gemini:gemini-2.5-flash", ...], "rungs_active": ["openrouter:auto-free"]}`
— the full parsed chain in rung order, and the subset actually usable given
currently-present credentials.

#### `GET /api/llm/rung-counters`
Query: `run_id` (optional — omit for all runs).

Response `200`: `{"items": [ <llm_rung_counter row>, ... ]}`, ordered
`(run_id, rung_index)`. Each row is exactly the `llm_rung_counter` view from
`docs/schema.md` §7.2 (attempts/successes/429s/413s/rejections/fall-throughs per
rung) — this is the same single source of truth the architecture doc's numbers
come from.

#### `GET /api/llm/stats`
Query: `run_id` (optional).

Per-provider/model breakdown with latency percentiles, computed from
individual `llm_call` rows:

```json
{"items": [
  {
    "provider": "groq", "model": "llama-3.1-8b-instant",
    "ok": 41, "rate_limited": 3, "context_overflow": 1, "validation_failed": 0,
    "provider_error": 0, "timeout": 0, "skipped": 0,
    "fell_through": 4, "attempts": 45,
    "p50_ms": 412.0, "p95_ms": 980.5
  }
]}
```
`ok` = `llm_call.outcome='success'` count; `validation_failed` =
`outcome='validation_rejected'` count; `fell_through` = count where
`llm_call.fell_through=1`; `p50_ms`/`p95_ms` are `null` if no calls carried a
latency value.

---

### Records — the data explorer, all five categories (B-47)

#### `GET /api/records/{category}`
`category` ∈ `startup | product | research_paper | job | news`.

Query params:

| param | applies to | meaning |
|---|---|---|
| `page`, `page_size` | all | pagination (`page_size` default 25, max 200) |
| `q` | all | substring search — `entityName` (startup), `startupName` (product), `title` (research_paper), `company`+`role_family` (job), `title`+`summary` (news) |
| `source` | all | exact match on `source_name` |
| `since` | all | UTC ISO-8601 lower bound on the category's own date column (`collectedAt` / `published_date` / `date`) |
| `date_confidence` | `news`, `job` only | `confirmed \| heuristic`; 422 if used on another category |
| `pricing_source` | `product` only | `stated \| derived:PR-<n> \| unknown`; 422 if used on another category |
| `sort` | all | `<column>[:asc\|desc]`, default is the category's date column, descending. Sortable columns: `collectedAt, published_date, date, created_at, updated_at` |

Response `200`: paginated list of raw rows from the corresponding table in
`docs/schema.md` §2 — **every field is returned as-is**, including provenance
columns (`raw_document_id`, `run_id`, `entity_id`, `created_at`, `updated_at`),
so `date_confidence`, `pricing_source`, `schemaVersion`, `recordType`,
`collectedAt` etc. are never flattened away (FR-101). Every row's traceable URL
(`source_url`, or `paper_url` for `research_paper`) is guaranteed non-empty
`http(s)` by the schema's own CHECK constraints.

For `news`: `full_text` is the **complete** stored text (read from SQLite, not
the export) — the response additionally carries a top-level `"note"` string
reminding the caller that the exported News tab carries only a
`NEWS_EXCERPT_CHARS`-truncated excerpt (FR-100/FR-101).

`422 validation_error` for an unknown category, an unsortable column, or a
category-mismatched filter param.

---

### Entity Mapping Log (B-46)

#### `GET /api/entity-mappings`
Query: `method` (`exact|fuzzy|unresolved`), `q` (substring match against
`raw_string` or `canonical_name`), `run_id`, `min_confidence`, `max_confidence`
(floats 0.0–1.0), `page`, `page_size` (default 50).

Response `200`: paginated `entity_mapping_log` rows: `raw_string,
canonical_name, method, confidence, record_type, source_url, decided_at,
entity_id, matched_key, threshold, field_name, run_id`. `canonical_name` is
`null` exactly when `method="unresolved"` (schema invariant). Ordered
`decided_at DESC`.

---

### Incidents (FR-68/AC-11)

#### `GET /api/incidents`
Query: `vertical`, `source_name` (optional), `page`, `page_size` (default 25).

Response `200`: paginated `block_incident` rows — `source_name, vertical, url,
request_method, request_headers, fetch_method, http_status, response_headers,
response_body, body_bytes, body_truncated, block_signal, what_was_attempted,
outcome, mitigation_note, run_id, occurred_at`. `response_body` may contain a
full captured WAF/challenge page verbatim.

---

### Quarantine — deliberately exposed, not hidden (FR-82/AC-14)

#### `GET /api/quarantine/summary`
Response `200`: `{"items": [<quarantine_summary row>, ...]}` — counts grouped
by `(reason, record_type, source)`, straight from the `quarantine_summary` view.

#### `GET /api/quarantine`
Query: `reason` (`source_url_gate|freshness_24h|duplicate|schema_validation|
pricing_rule_missing|other`), `vertical`, `source_name`,
`intended_record_type`, `page`, `page_size` (default 25).

Response `200`: paginated `quarantine` rows: `id, reason, detail,
intended_record_type, attempted_url, vertical, source_name, payload,
raw_document_id, run_id, quarantined_at`. `payload` is the JSON-encoded
attempted record (as text — parse client-side if you need structured access).
`attempted_url` may be empty/malformed/`null` — that column is deliberately
unconstrained here (§6.2 of schema.md).

---

### Export (B-49)

#### `POST /api/export`
Request body: `{"targets": ["csv", "xlsx", "sheets"]}` — any non-empty subset of
`csv|xlsx|sheets`. `422` if `targets` is empty or contains an unknown value.

Response `202`:
```json
{
  "export_id": "b1e2...", "targets": ["csv", "xlsx", "sheets"],
  "status": "running", "results": {}, "errors": {},
  "started_at": 1786918200.1, "ended_at": null
}
```

#### `GET /api/export/{export_id}`
Response `200`: same shape, updated as each target finishes. `status` is
`running` while in progress, then `completed` (all targets succeeded),
`completed_with_errors` (some succeeded, some failed/unconfigured), or `failed`
(all targets failed). `results` holds each successful target's output — for
`csv`: list of written file paths; for `xlsx`: the written file path; for
`sheets`: `{"status": "success", "tabs": {...counts...}}`. `errors` holds a
human-readable message per failed/unavailable target — in particular, `sheets`
without `GOOGLE_SERVICE_ACCOUNT_JSON`/`GOOGLE_SHEET_ID` configured always lands
in `errors.sheets` with an explicit "unverified/unconfigured" message, **never**
a silent skip or a false success (FR-73). `404 export_not_found` for an unknown
id.

Running `csv`/`xlsx` twice is idempotent (no duplicate rows) — this is a B-core
guarantee (FR-74), this layer only triggers it.

---

## Endpoints NOT built in this pass, and why

- **`POST /api/runs {phase: "entity_resolution"}`** — not exposed. B-core has no
  standalone entity-resolution entry point; resolution runs inline inside each
  scraper. If a standalone re-resolution pass is ever needed, that requires a
  new `src.resolution` entry point (a B-core change) before this layer can wrap
  it — route that need back through the orchestrator to `api-architect`/B-core
  rather than treating this as covered.
- **Record editing** — deliberately absent everywhere (PRD OQ-7: the dashboard
  is read-only except phase start/stop and queue requeue, to protect
  provenance).

## Known limitation carried forward from this build pass

- **Per-run SSE scoping is best-effort** (see `GET /api/runs/{run_id}/events`
  above) because B-core's log lines don't consistently carry `run_id`. This is
  documented, not silently glossed over — the frontend should treat
  `/api/runs/{id}/events` as "logs likely belonging to this run" rather than a
  strict filter, or fall back to the global `/api/events` stream plus
  client-side `logger`/`vertical` filtering for anything safety-critical.
