# Frontend Tasks

> Source: `docs/prd.md` (FR-75..FR-85, FR-101, NFR-4, NFR-22, NFR-25, NFR-26, AC-14)
> Owner agent: `frontend-architect`
> Also reads: `docs/api-contract.md` (owned by `api-architect` — conform, never edit)
> Writes: `frontend/**` only.

## Build-order context (cross-layer)

```
DATABASE  →  B-core (backend/src)  →  B-api (backend/app)  →  FRONTEND
```

**This layer is blocked. Do not start until `docs/api-contract.md` exists and has been
declared frozen by the orchestrator.** That file is produced during B-api (task B-50). Every
task below except F-1 and F-2 consumes it.

If a view needs data the contract does not expose, **do not invent an endpoint, do not query
the database directly, and do not work around it.** Raise it to the orchestrator, who routes
it to the contract's owner. `docs/api-contract.md` is never edited by this agent.

## Standing constraints for every task here

- **FR-83 / NFR-4 — stack is fixed:** Vite + React + TypeScript + Tailwind CSS **3** +
  **shadcn/ui installed properly via its own `init`/`add` flow — not hand-copied
  components** + `react-router-dom` + `@tanstack/react-query`. Package manager is **npm**,
  and `node_modules` lives **local to `frontend/`**, never hoisted or shared across projects.
- **FR-84 — minimum design width 1280px (14" laptop).** Not mobile-first. Layouts are
  designed for desktop operator use. Mobile/tablet is explicitly out of scope (NG-7).
- **FR-85 / NFR-22 — local, single-operator tool.** No auth, localhost only, not publicly
  exposed. No user accounts, no multi-tenancy (NG-8). Killing the UI must not affect a
  running headless pipeline; the UI is strictly a consumer.
- **NFR-21 — no secret, token, or key is ever rendered.** Show credential *presence* and
  *absence*, never values.
- **NFR-25 / NFR-26 — transparency over appearance.** Dropped, blocked, stale, unknown and
  quarantined items are *displayed*, not hidden. A zero is a result, not an empty state to be
  designed away. Never render a placeholder, a mock row, or a "coming soon" where real data
  is missing — say what is missing and why.
- **A-10** — this is an ops tool for an assessment, not a product surface. Reasonable
  defaults on accessibility and polish; no uptime or compliance targets.

---

## Tasks

### F-1: Scaffold `frontend/` with the mandated stack
- Derives from: FR-83, FR-92, NFR-4
- Description: Vite + React + TypeScript project at `frontend/`, Tailwind CSS **3** (not 4),
  shadcn/ui via its own init flow, `react-router-dom`, `@tanstack/react-query`. npm, with
  `node_modules` local to `frontend/`. Components are added through `shadcn add`, never
  pasted by hand.
- Acceptance: `npm install && npm run build` succeeds from inside `frontend/`;
  `frontend/node_modules` exists and nothing was hoisted to a parent directory; at least one
  shadcn component is present with its generated registry metadata intact.

### F-2: App shell, routing, and the 1280px layout baseline
- Derives from: FR-75, FR-83, FR-84, AC-14
- Description: The operator shell — persistent navigation across the views this file
  defines (run control, logs, sources, LLM chain, queue, entity log, the six data tables,
  quarantine), routed with `react-router-dom`, with a global run-state indicator visible at
  all times (FR-75). Designed against a **1280px minimum viewport**; dense, information-first
  layout suited to a monitoring tool rather than a marketing page.
- Acceptance: Every view is reachable by URL; at exactly 1280px width no content is
  clipped, horizontally scrolled, or collapsed into a mobile layout; current run state is
  visible from every route.

### F-3: API data layer over `api-contract.md`
- Derives from: FR-85, FR-83
- Description: A typed `@tanstack/react-query` client layer whose request/response types are
  derived strictly from `docs/api-contract.md` — paths, query parameters, pagination model,
  and error shapes. Centralize polling intervals for the live views, and handle the
  "backend not running" case as an explicit, readable state rather than an infinite spinner.
- Depends on: `docs/api-contract.md` (B-50) frozen.
- Acceptance: Every network call in the app goes through this layer; no component fetches
  directly; with the API stopped, every view shows a clear "API unreachable" state within a
  few seconds.

### F-4: Run control — per phase and per vertical
- Derives from: FR-75, FR-93, AC-14, UF-10, OQ-7
- Description: Start and stop each phase and each vertical **independently**: Phase I
  startups / products / papers; Phase II news / jobs; entity resolution; export. Current run
  state per target is visible at all times. Per PRD OQ-7 the UI is **read-only apart from
  phase start/stop and work-queue requeue** — no record editing, because that would
  compromise provenance.
- Depends on: F-3; contract endpoints from B-41.
- Acceptance: Each phase/vertical can be started and stopped on its own; a running target is
  visually distinct from idle, stopping, and failed; no control exists that edits a record.

### F-5: Live-streaming log viewer
- Derives from: FR-76, FR-86, AC-14, UF-10
- Description: Tail the structured pipeline log live via the SSE stream, with **at minimum
  level and source filtering**. Must stay usable under a fast writer: bounded buffer,
  autoscroll with a pause-on-scroll-up affordance, and visible reconnect state when the
  stream drops. Never render a credential value even if one somehow appears in a line.
- Depends on: F-3; SSE stream from B-42.
- Acceptance: Lines appear within about a second of being written during an active run;
  level and source filters work; a dropped stream shows a reconnecting state and recovers
  without a page reload; the view does not degrade after thousands of lines.

### F-6: Per-source scraper status board
- Derives from: FR-29, FR-69, FR-77, FR-94, NFR-26, AC-8, AC-14, UF-10
- Description: For **every configured source**: state (idle / running / blocked / failed /
  done), items discovered, items extracted, items dropped by the 24h filter, items deduped,
  last run time, last error. **Sources yielding zero fresh rows must display honestly as
  zero and must not be hidden, dimmed away, or filtered out by default** — We Work Remotely
  showing 0 is positive evidence the freshness filter works (FR-29, AC-8). "Ran and produced
  0", "never ran", and "failed" must be three visually distinct states, not one empty cell.
  Sources skipped for missing credentials must say so explicitly (FR-94).
- Depends on: F-3; endpoints from B-43.
- Acceptance: All configured sources are listed, including zero-yield and blocked ones; the
  three zero-ish states are distinguishable at a glance; a credential-skipped source names
  the missing credential (not its value).

### F-7: LLM fallback-chain view
- Derives from: FR-49, FR-78, AC-6, AC-7, AC-14, UF-5
- Description: The active chain **in rung order** with live per-rung counters: attempts,
  successes, **429s**, **413s/truncations**, validation rejections, and fall-throughs to the
  next rung. **A reviewer must be able to watch fall-through actually happening** — make the
  moment traffic shifts from one rung to the next legible, not buried in a number that
  quietly increments.
- Depends on: F-3; endpoints from B-44.
- Acceptance: Rungs render in chain order as configured (never a hardcoded list — the chain
  comes from the API, which reads `LLM_CHAIN`); all six counter types are shown per rung;
  during a run with a real 429, the shift down the chain is visible.

### F-8: Work-queue depth view
- Derives from: FR-22, FR-79, AC-14, UF-9, UF-10, OQ-7
- Description: Depth by state (`pending` / `in_progress` / `done` / `failed`) **per
  vertical**, with **leased-but-expired items shown as their own figure**, not folded into
  `in_progress`. Include the one permitted mutation: requeue of `failed` items (OQ-7).
  Should make the queue visibly drain during a run.
- Depends on: F-3; endpoints from B-45.
- Acceptance: Counts match the API exactly; leased-but-expired is a separate visible number;
  requeue works and the affected count updates.

### F-9: Entity-resolution log viewer
- Derives from: FR-6, FR-54, FR-80, AC-10, AC-14, UF-8
- Description: Browse and filter `entity_mapping_log` by **method** (`exact` / `fuzzy` /
  `unresolved`) and by **confidence**, so wrong merges and unresolved names are both
  auditable. Show raw string, resolved canonical name, method, confidence, timestamp, record
  type, and the record's traceable URL. The primary user story is a reviewer filtering to
  `unresolved` and confirming nothing was wrongly merged (UF-8).
- Depends on: F-3; endpoints from B-46.
- Acceptance: Filtering to `unresolved` returns exactly the unresolved decisions; confidence
  filtering works; all three methods are represented when the data contains them (supports
  AC-10).

### F-10: Browsable, filterable data tables for all six categories
- Derives from: FR-1, FR-81, NFR-25, AC-14
- Description: Tables for Startups, Products, Research Papers, Jobs, News, Entity Mapping
  Log, with server-driven pagination and filtering per the contract. **The traceable
  `source_url` is visible and clickable on every row** (for Research Papers this is
  `paper_url` — PRD OQ-4). Provenance and confidence metadata (`date_confidence`,
  `pricing_source`, `collectedAt`, `schemaVersion`, `recordType`, unresolved flags) must be
  displayed, never flattened away for visual tidiness (NFR-25).
- Depends on: F-3; endpoints from B-47.
- Acceptance: Every row in every table shows a clickable `http(s)` URL that opens the real
  source page; no row anywhere renders an empty, placeholder, or `example.com` URL; the six
  categories are all reachable and filterable.

### F-11: Products table — pricing derivation made visible
- Derives from: FR-96, FR-98, FR-101, AC-16, AC-14, UF-12
- Description: The Products table displays **`pricingModel` and `pricing_source` side by
  side**, and is **filterable by `pricing_source`** (`stated` / `derived:*` / `unknown`), so
  a reviewer can tell an asserted tier from a derived one **at a glance without reading
  code**. Derived values should surface their rule ID (e.g. `derived:PR-2`) rather than a
  generic "derived" label. `UNKNOWN` is displayed plainly as an honest unknown, never styled
  as an error or hidden behind a default filter.
- Depends on: F-10.
- Acceptance: Both columns are present and adjacent; filtering by each of the three
  `pricing_source` classes returns the correct subset; the rule ID is legible on derived
  rows; `UNKNOWN` rows are visible by default.

### F-12: News table — full text locally, excerpt on export
- Derives from: FR-100, FR-101, NFR-28, AC-17, D-12
- Description: The News table shows the **locally stored `full_text`** — the UI reads SQLite
  through the API, not the export (FR-101) — so a reviewer can confirm extraction genuinely
  happened. The view must **make explicit** that the *exported* News tab carries a
  ~1,000-character excerpt plus summary plus `source_url` rather than the full body, and why
  (no republication of third-party article bodies on a public surface, NFR-28). Also show
  `date_confidence` per row.
- Depends on: F-10.
- Acceptance: A news row's complete body is readable in the UI; the export-carries-an-excerpt
  note is visible in the News view itself, not only in the README; `date_confidence` is shown
  per row.

### F-13: Quarantine view
- Derives from: FR-1, FR-36, FR-37, FR-82, NFR-26, AC-3, AC-14, UF-11
- Description: Records rejected by the `source_url` gate (FR-1), records dropped by the 24h
  filter (FR-36), and records dropped as duplicates (FR-37) must all be **visible and
  countable**, filterable by reason, each with its failure reason readable per row.
  **Dropped data is evidence that the guards work** — present it as such, not as an error
  state to be minimized. The operator's story is diagnosing an extractor rather than
  wondering where a row went (UF-11).
- Depends on: F-3; endpoints from B-48.
- Acceptance: Counts by each of the three reasons are shown; a gate-rejected record's reason
  is readable per row; an ideally-empty quarantine renders as a meaningful "0 quarantined"
  rather than an ambiguous blank.

### F-14: Credential and honesty banner
- Derives from: FR-73, FR-94, NFR-21, NFR-26, UF-1, OQ-3
- Description: A persistent, always-truthful status surface stating which sources and
  providers are **active** and which are **skipped for missing credentials** (LLM keys,
  `GITHUB_TOKEN`, `PRODUCT_HUNT_TOKEN`, Google service account), plus the plain statement
  that the Google Sheets export path is **unverified until credentials arrive** (FR-73).
  Names only — **never render a credential value** (NFR-21).
- Depends on: F-3; endpoints from B-43/B-49.
- Acceptance: With an empty `.env` the banner lists every missing credential by name and
  what it disables; no view anywhere renders a secret value; the Sheets-unverified statement
  is visible in the UI, not only in the README.

### F-15: Export control view
- Derives from: FR-70, FR-71, FR-73, FR-74, FR-75, AC-1, UF-13
- Description: Trigger the CSV/XLSX export (always works, no credentials) and the six-tab
  Google Sheets export, showing progress, result, and — for Sheets — an explicit, readable
  credentials-missing/unverified state rather than a generic failure. Make clear that both
  paths share one mapping so the News excerpt truncation applies identically (FR-72).
- Depends on: F-4; endpoints from B-49.
- Acceptance: The CSV/XLSX export can be run from the UI with no credentials configured; a
  missing Google credential produces a specific, actionable message; re-running an export
  does not present as having duplicated data.

### F-16: AC-14 acceptance pass
- Derives from: FR-75–FR-85, FR-101, AC-14
- Description: A single end-to-end verification against a **live backend with real data**:
  the dashboard runs at 1280px, controls each phase, streams logs, and surfaces per-source
  status, LLM counters, queue depth, the entity log, all six data tables, the quarantine
  view, and the `pricing_source` column. Confirm the build succeeds and every view renders
  real rows — an unverified view must be reported as unverified, not assumed working.
- Depends on: F-1 … F-15.
- Acceptance: **AC-14 satisfied and demonstrated**, plus `npm run build` succeeds and the
  built app renders. Any item of AC-14 that could not be exercised against real data is
  explicitly reported to the orchestrator rather than quietly passed.

---

## Credential-blocked tasks

No frontend task requires a credential of its own. Several **display** credential-dependent
state and must therefore be built and verified against the honest degraded case:

| Task | Depends on backend credential state | Required behaviour |
|---|---|---|
| F-7 | LLM keys (OQ-3) | With no key, show the chain with zeroed/skipped rungs and say why — never simulate fall-through. |
| F-6, F-14 | `GITHUB_TOKEN`, `PRODUCT_HUNT_TOKEN` | Name the missing credential and what it disables; show the source as skipped, not failed. |
| F-15, F-14 | Google service account | Show the Sheets path as unverified/unavailable per FR-73; CSV/XLSX remains fully usable. |

**Never fake output (FR-94, NFR-26).** No mock rows, no seeded demo data, no illustrative
placeholder counters. If the backend has no data yet, the UI says so.

## Risk notes for this layer

- **Contract drift is the main risk here.** The frontend must not begin until
  `api-contract.md` is frozen (B-50), and must not paper over a gap by inventing a call or
  reading the database directly. Any gap goes to the orchestrator.
- **F-5 live log volume** — an unbounded log view will degrade badly under a real run's
  write rate. Bound the buffer from the start.
- **F-6 / F-13 "empty state" temptation** — the strongest failure mode in this layer is a
  well-intentioned UI that hides zeros, dims blocked sources, or treats quarantine as an
  error banner. The PRD grades the opposite behaviour: these zeros are the evidence.
- **F-16 timing** — this view depends on real data existing, which depends on the pipeline
  having run. Do not defer it to the end of the schedule.

## Carried-forward risks (non-blocking open questions touching this layer)

- **OQ-7** — the dashboard is read-only beyond phase start/stop and queue requeue; no record
  editing, no quarantine retry, since editing would compromise data provenance. If the human
  later wants quarantine retry, that is a contract change routed to B-api first.
- **OQ-3** — credential availability determines what F-7 and F-15 can actually be verified
  against; build for the degraded case and report honestly.
- **OQ-4** — Research Papers' traceable URL is `paper_url`, not `source_url`; F-10 must
  render the right column per table rather than assuming one field name across all six.
- **OQ-6** — the Entity Mapping Log is shown with the richer column set (raw, canonical,
  method, confidence, timestamp, record type, source URL). If the human restricts the
  *exported* tab to four columns, the UI view is unaffected.
- **OQ-11** — the submission deadline determines how many accumulation runs have happened
  and therefore how populated the tables look at review time; F-16 should be run against the
  most accumulated state available.

---

## Coverage check — IDs claimed by this file

- **FR:** 1 *(clickable traceable URL on every row)*, 6, 22, 29, 36, 37, 49, 54, 69, 70, 71,
  72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 92, 93, 94, 96, 98, 100, 101
- **NFR:** 4, 21, 22, 25, 26, 28
- **AC:** 14 *(owned outright)*; 1, 3, 8, 10, 16, 17 *(surfaced/evidenced in the UI; the
  passing tests themselves live in B-core)*
- **Sole owner of:** FR-83, FR-84, NFR-4, AC-14. Every other ID here is the presentation half
  of a requirement whose runtime half lives in `backend_tasks.md`.
