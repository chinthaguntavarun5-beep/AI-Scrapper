# Schema Contract

> **Engine:** SQLite 3.45+ (bundled with Python 3.13). Postgres is the documented
> production target — see [§9 Postgres migration notes](#9-postgres-migration-notes).
> **Source tasks:** `docs/database_tasks.md` (D-1 … D-16)
> **Migrations:** `db/migrations/0001…0006_*.sql` · **Runner:** `db/migrate.py` ·
> **Reference data:** `db/seeds/0001_entities.sql`
> **Owner:** the database agent. Backend and frontend conform to this file and never edit it.
> If something here is insufficient, raise it to the orchestrator — do not work around it.

This file is the complete contract. A backend developer with no access to the migration
SQL can implement the repositories, the queue client, and the validation gate from this
document alone.

---

## 0. Global conventions

| Concern | Rule |
|---|---|
| **Table mode** | Every table is `STRICT`. Values are type-checked by the engine; there is no dynamic typing to rely on (NFR-3). |
| **Datetimes** | Every datetime column is `TEXT`, **UTC**, ISO-8601 with milliseconds and a literal `Z`: `2026-08-16T09:41:02.371Z`. Produced by `strftime('%Y-%m-%dT%H:%M:%fZ','now')`. This encoding sorts lexicographically in chronological order, so range filters (the 24 h window, lease expiry) are plain string comparisons. **No naive datetimes, no local time, no epoch integers anywhere in the schema** (NFR-23). Python side: `datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.') + f'{us//1000:03d}Z'`, or simply `isoformat(timespec='milliseconds').replace('+00:00','Z')`. |
| **Booleans** | `INTEGER` 0/1 with a `CHECK (col IN (0,1))`. `STRICT` has no boolean type. |
| **JSON** | `TEXT` holding a JSON document. Where correctness depends on it, a `CHECK (json_valid(col))` is applied. |
| **Primary keys** | Explicit surrogate `INTEGER PRIMARY KEY` (or a `TEXT` natural key for `run`). `rowid` is never a semantic key. |
| **Enums** | Plain `TEXT` + `CHECK (col IN (...))`. Every permitted value is listed in this document. |
| **Secrets** | **No secret, token, API key or `Authorization` header is ever stored in any table** (NFR-21). The backend redacts before writing `config_snapshot`, `request_headers`, and `response_headers`. |
| **Naming** | Infrastructure tables use `snake_case`. The five record tables use the **exact FR-56 Pydantic field names**, including camelCase (`schemaVersion`, `entityName`, `collectedAt`, `pricingModel`, …), because FR-56 declares field names contractual. |

### Connection pragmas — required on **every** connection

The backend must set these on every connection it opens (the migrator sets them too):

```python
conn.execute("PRAGMA foreign_keys = ON")     # FKs are OFF by default in SQLite
conn.execute("PRAGMA busy_timeout = 5000")   # ms; see §8 concurrency
conn.execute("PRAGMA synchronous = NORMAL")  # safe under WAL
conn.execute("PRAGMA trusted_schema = OFF")
```

`journal_mode = WAL` is **persistent in the database file** — set once by the migrator,
not per connection.

### Running the migrator

```
python db/migrate.py --db backend/var/aig.db            # apply pending migrations
python db/migrate.py --db backend/var/aig.db --seed     # ... then apply db/seeds/*.sql
python db/migrate.py --db backend/var/aig.db --status   # applied/pending, no writes
python db/migrate.py --db backend/var/aig.db --check    # integrity + FK check only
```

Stdlib-only, no web dependency, forward-only, idempotent. Safe to invoke from FastAPI
startup **and** from the CLI. Exit codes: `0` ok, `2` a migration file changed after being
applied, `3` FK violation, `4` integrity failure. Migration files are **immutable once
applied** (checksummed in the `schema_migration` ledger); to change the schema, add a new
numbered file.

---

## 1. Entity map

| Group | Tables |
|---|---|
| Ledger | `schema_migration` |
| Run bookkeeping | `run`, `source_status`, `run_source_stat`, `scrape_state` |
| Work queue | `work_queue` |
| Entities (reference data) | `canonical_entity`, `entity_alias` |
| Raw storage | `raw_document` |
| **Record tables** | `startup`, `product`, `research_paper`, `job`, `news` |
| Rejected records | `quarantine` |
| Dedup & freshness | `seen_urls`, `listing_crawl`, `listing_snapshot` |
| Observability | `entity_mapping_log`, `llm_call`, `block_incident` |
| Views | `entity_lookup`, `work_queue_depth`, `llm_rung_counter`, `quarantine_summary` |

`vertical` is the same closed set everywhere it appears:
`'startups' | 'products' | 'papers' | 'news' | 'jobs'`.
`record_type` is the same closed set everywhere:
`'STARTUP' | 'PRODUCT' | 'RESEARCH_PAPER' | 'JOB' | 'NEWS'`.

---

## 2. The five record tables (D-2)

All five mirror the FR-56 Pydantic models 1:1. Beyond the model fields, each carries the
same small set of **provenance columns**, which are additive and never exported as part of
the model:

| Provenance column | Type | Meaning |
|---|---|---|
| `id` | INTEGER PK | surrogate key |
| `raw_document_id` | INTEGER, null, FK → `raw_document.id` `ON DELETE SET NULL` | the exact bytes this record came from (FR-60) |
| `run_id` | TEXT, null | advisory; **no FK**, so a worker never blocks on run-row ordering |
| `entity_id` | INTEGER, null, FK → `canonical_entity.id` `ON DELETE SET NULL` | resolved entity (`startup`, `product`, `job` only) |
| `created_at`, `updated_at` | TEXT, default now | UTC |

### 2.1 `startup`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `schemaVersion` | TEXT | no | `'1.0'` | FR-58 |
| `recordType` | TEXT | no | `'STARTUP'` | `CHECK = 'STARTUP'` |
| `source_name` | TEXT | no | — | e.g. `'ycombinator'`, `'hn_algolia'` |
| `source_url` | TEXT | no | — | **FR-1 traceable URL**, `UNIQUE` |
| `entityName` | TEXT | no | — | canonical, post-resolution (FR-55); non-blank |
| `employeeCount` | INTEGER | yes | — | `>= 0` when present |
| `collectedAt` | TEXT | no | — | UTC |

### 2.2 `product`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `schemaVersion` | TEXT | no | `'1.0'` | |
| `recordType` | TEXT | no | `'PRODUCT'` | `CHECK = 'PRODUCT'` |
| `source_name` | TEXT | no | — | `'product_hunt'`, `'futuretools'`, `'hf_spaces'` |
| `source_url` | TEXT | no | — | **FR-1 traceable URL**, `UNIQUE` |
| `startupName` | TEXT | no | — | canonical, post-resolution |
| `pricingModel` | TEXT | no | — | `FREE \| FREEMIUM \| PAID \| ENTERPRISE \| UNKNOWN` (FR-99). **Caller-stamped, never LLM-produced** (FR-96) |
| `pricing_source` | TEXT | no | — | `'stated'` \| `'derived:PR-<n>'` \| `'unknown'` (FR-98) |
| `collectedAt` | TEXT | no | — | UTC |

### 2.3 `research_paper`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `schemaVersion` | TEXT | no | `'1.0'` | |
| `recordType` | TEXT | no | `'RESEARCH_PAPER'` | |
| `title` | TEXT | no | — | non-blank |
| `authors` | TEXT | no | — | **JSON array**; `CHECK json_valid AND json_type='array'` |
| `paper_url` | TEXT | no | — | **FR-1 traceable URL** (OQ-4: papers have no `source_url`), `UNIQUE` |
| `github_url` | TEXT | yes | — | http(s) when present |
| `github_stars` | INTEGER | yes | — | `>= 0`; requires `github_url` |
| `published_date` | TEXT | no | — | UTC |
| `source_name` | TEXT | yes | — | `'arxiv'` \| `'huggingface_daily_papers'` (provenance) |
| `github_stars_collectedAt` | TEXT | yes | — | FR-18: when the live star count was read |
| `github_stars_cached` | INTEGER | yes | — | FR-19: HF's cached count, for the staleness delta |
| `github_match_method` | TEXT | yes | — | `hf_resolved \| arxiv_declared \| best_effort_search`; **required whenever `github_url` is set** (FR-21) |

The last four are provenance columns, not FR-56 model fields. **No freshness window applies
to papers** (OQ-8) and nothing in this table assumes one.

### 2.4 `job`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `schemaVersion` | TEXT | no | `'1.0'` | |
| `recordType` | TEXT | no | `'JOB'` | |
| `company` | TEXT | no | — | canonical, post-resolution |
| `"date"` | TEXT | no | — | UTC. **Must be written quoted** — it collides with a Postgres type name |
| `is_remote` | INTEGER | no | — | 0/1 |
| `role_family` | TEXT | no | — | **free string, not an enum** (OQ-5); the backend owns the mapping table |
| `source_url` | TEXT | no | — | **FR-1 traceable URL** (D-3 deviation, FR-57), `UNIQUE` |
| `date_confidence` | TEXT | no | — | `confirmed \| heuristic` (FR-35) |
| `source_name` | TEXT | yes | — | provenance; **required in practice for Remotive** (NFR-20 per-record citation) |

### 2.5 `news`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `schemaVersion` | TEXT | no | `'1.0'` | |
| `recordType` | TEXT | no | `'NEWS'` | |
| `title` | TEXT | no | — | non-blank |
| `source_url` | TEXT | no | — | **FR-1 traceable URL**, `UNIQUE` |
| `published_date` | TEXT | no | — | UTC |
| `date_confidence` | TEXT | no | — | `confirmed \| heuristic` |
| `full_text` | TEXT | no | — | **stored COMPLETE**, non-empty (FR-59). Export truncation is `export/mapping.py`'s job and must not be pushed down here (FR-100 / D-12) |
| `summary` | TEXT | yes | — | |
| `source_name` | TEXT | yes | — | provenance |

---

## 3. Constraints & invariants

### 3.1 FR-1 — source-URL traceability (instant-disqualification invariant)

Present on **all five** record tables, on the traceable column
(`source_url`, or `paper_url` for `research_paper`):

```sql
CHECK (<col> LIKE 'http://%' OR <col> LIKE 'https://%')
CHECK (length(<col>) >= 11)
CHECK (<col> NOT LIKE '% %')
CHECK (<col> NOT LIKE '%example.com%' AND <col> NOT LIKE '%example.org%'
       AND <col> NOT LIKE '%example.net%' AND <col> NOT LIKE '%localhost%')
```

This is **enforcement layer 1 of 3**. It is deliberately *stronger* than the literal FR-1
text (`LIKE 'http%'`), which it subsumes: it also rejects `httpfoo://`, embedded
whitespace, stub-length values and placeholder hosts. The column is additionally
`NOT NULL`, so empty and null both fail.

**Verified:** direct SQL inserts of `''`, `NULL`, `'example.com'`,
`'https://www.example.com/x'`, `'ftp://…'`, `'httpfoo://x'`, `'not a url'`,
`'https://localhost/x'` and `'https://x.io/a b'` are each rejected by the engine on all
five tables.

The AC-3 test query the backend should run (must return 0):

```sql
SELECT
 (SELECT COUNT(*) FROM startup        WHERE source_url IS NULL OR source_url NOT LIKE 'http%')
+(SELECT COUNT(*) FROM product        WHERE source_url IS NULL OR source_url NOT LIKE 'http%')
+(SELECT COUNT(*) FROM research_paper WHERE paper_url  IS NULL OR paper_url  NOT LIKE 'http%')
+(SELECT COUNT(*) FROM job            WHERE source_url IS NULL OR source_url NOT LIKE 'http%')
+(SELECT COUNT(*) FROM news           WHERE source_url IS NULL OR source_url NOT LIKE 'http%');
```

**`work_queue.url` and `raw_document.url` carry the http(s) check too**, so a non-http URL
cannot even enter the pipeline.

**`quarantine` is deliberately EXEMPT from this constraint.** Holding a record whose URL is
empty, fake or non-http is that table's entire purpose (FR-1, FR-82). This is a design
decision, not an oversight. See §6.2.

### 3.2 FR-96…FR-99 — pricing derivation invariant

```sql
CHECK ((pricingModel = 'UNKNOWN') = (pricing_source = 'unknown'))
CHECK (pricing_source = 'stated' OR pricing_source = 'unknown'
       OR pricing_source LIKE 'derived:PR-%')
```

Read straight off the FR-97 rule table: a tier is `UNKNOWN` **if and only if** no rule
supplied a signal (PR-4 / PR-6 → `pricing_source='unknown'`). Every other rule row
(PR-1 `stated`, PR-2 / PR-3 / PR-5 `derived:PR-n`) yields a concrete tier. Consequences the
backend must respect:

- A concrete tier with `pricing_source='unknown'` is **unstorable**.
- `UNKNOWN` with a claimed derivation is **unstorable**.
- If PR-3/PR-5's live label vocabulary ever produces an unmapped label, that product falls
  to **PR-6** (`UNKNOWN`/`unknown`) — it must not be stored as a derived `UNKNOWN`.

If a future rule row legitimately derives `UNKNOWN` from a real signal, this CHECK must
change — raise it to the orchestrator rather than working around it.

### 3.3 FR-6 — entity resolution never wrongly merges

Three storage-level guarantees:

1. `canonical_entity.normalized_name` is `UNIQUE`; `entity_alias.normalized_alias` is
   **globally** `UNIQUE` (not per-entity) — two entities can never claim the same alias.
2. Triggers `entity_alias_not_canonical` / `canonical_entity_not_alias` reject an alias
   that equals any canonical name and vice versa. Together with (1), every key in the
   `entity_lookup` view resolves to **exactly one** entity — exact match can never be
   decided by accident of row order.
3. `entity_mapping_log` enforces `(method='unresolved') = (canonical_name IS NULL)`: a
   merge cannot be recorded without naming what it merged into, and an unresolved decision
   cannot secretly carry one. `method='exact'` additionally requires `confidence = 1.0`.

### 3.4 Uniqueness / idempotency keys (NFR-9)

| Table | Key | Purpose |
|---|---|---|
| `startup`, `product`, `job`, `news` | `UNIQUE (source_url)` | idempotent upsert; a re-run never duplicates |
| `research_paper` | `UNIQUE (paper_url)` | same |
| `work_queue` | `UNIQUE (vertical, normalized_url)` | idempotent enqueue (§4) |
| `seen_urls` | `UNIQUE (vertical, normalized_url)` + partial `UNIQUE (vertical, content_hash)` | dedup (§5) |
| `raw_document` | `UNIQUE (normalized_url, content_hash)` | the same bytes are stored once |
| `source_status` | `UNIQUE (source_name, vertical)` | one row per source |
| `scrape_state` | `UNIQUE (vertical, source_name, stage, scope)` | one checkpoint per resumable unit |
| `listing_snapshot` | `PRIMARY KEY (crawl_id, normalized_url)` | one observation per item per crawl |

Persist with `INSERT … ON CONFLICT (<key>) DO UPDATE SET …` (upsert) or `DO NOTHING`
(claim). Never check-then-insert: with N concurrent workers that has a race window.

### 3.5 Other enforced invariants

| Table | Invariant |
|---|---|
| `run` | `state='running'` ⟺ `ended_at IS NULL`; `state='failed'` requires `error` |
| `source_status` | `state='done'` requires `last_run_at`; `state='failed'` requires `last_error` — this is what keeps "ran and produced 0", "never ran" and "failed" from collapsing (FR-29 / AC-8) |
| `scrape_state` | `status='completed'` requires `completed_at` |
| `listing_crawl` | `status='completed'` (and `'aborted'`) require `completed_at`; an in-flight crawl cannot claim one |
| `raw_document` | `storage='inline'` ⟺ `body IS NOT NULL`; `storage='file'` ⟺ `body_path IS NOT NULL` |
| `research_paper` | `github_stars` requires `github_url`; `github_url` requires `github_match_method` |
| `llm_call` | `fell_through=1` requires a non-success outcome **and** a `next_rung_index` |
| `quarantine` | `payload` must be valid JSON; **rows can never be deleted** (trigger) |
| `work_queue` | lease/state coherence + legal transitions (§4) |

---

## 4. The work queue (D-3) — the piece the backend must get exactly right

`work_queue` is the **only** connection between discovery and extraction (FR-4).
Discovery workers only `INSERT`. Extraction workers only lease and `UPDATE`.

### 4.1 Columns

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | INTEGER | no | PK | |
| `vertical` | TEXT | no | — | closed set |
| `source_name` | TEXT | no | — | |
| `url` | TEXT | no | — | http(s) enforced |
| `normalized_url` | TEXT | no | — | **produced by the same normalizer that feeds `seen_urls`** |
| `state` | TEXT | no | `'pending'` | `pending \| in_progress \| done \| failed` |
| `priority` | INTEGER | no | `0` | higher first |
| `lease_owner` | TEXT | yes | — | `"<host>:<pid>:<worker-index>"` |
| `leased_until` | TEXT | yes | — | UTC; set only while `in_progress` |
| `last_lease_owner` | TEXT | yes | — | retained after completion for forensics |
| `attempts` | INTEGER | no | `0` | incremented **by the claim** |
| `max_attempts` | INTEGER | no | `3` | per-row, so a stubborn source can be tuned by data |
| `last_error` | TEXT | yes | — | |
| `payload` | TEXT | yes | — | optional JSON hint from discovery; never a substitute for fetching |
| `run_id` | TEXT | yes | — | advisory |
| `enqueued_at`, `updated_at` | TEXT | no | now | |
| `completed_at` | TEXT | yes | — | required for `done`/`failed` |

### 4.2 State machine

```
   (enqueue)              claim                 complete
       |                    |                       |
       v                    v                       v
    pending ----------> in_progress ------------> done
       ^                 |    |
       |  reap / release |    |  fail, attempts < max_attempts
       +-----------------+    |
       |                      |  fail, attempts >= max_attempts
       |                      v
       |                   failed
       +------ operator requeue -------+
```

Legal transitions (**enforced by the `work_queue_legal_transition` trigger**):

| From | To | Who |
|---|---|---|
| `pending` | `in_progress` | the claim statement, only |
| `in_progress` | `done` | the worker that holds the lease |
| `in_progress` | `failed` | the worker, or the reaper when attempts are exhausted |
| `in_progress` | `pending` | the worker (voluntary release) or the reaper (expired lease) |
| `failed` | `pending` | the operator (dashboard requeue) |

Anything else — `pending → done`, `done → pending` (resurrection), `done → anything` — is
**rejected by the engine**. Same-state updates (lease renewal/heartbeat) are allowed.

Two coherence CHECKs back this up:
`state='in_progress'` requires both lease fields set; `state='pending'` requires both lease
fields `NULL`, so a reaped row is unambiguously free.

### 4.3 Enqueue — idempotent, blind, safe from any number of discovery workers

```sql
INSERT INTO work_queue (vertical, source_name, url, normalized_url, priority, payload, run_id)
VALUES (?,?,?,?,?,?,?)
ON CONFLICT (vertical, normalized_url) DO NOTHING;
```

Re-enqueueing a known URL is a no-op, never a duplicate. Discovery therefore needs no
"have I seen this?" read. The key is scoped per vertical because the same URL can
legitimately be work for two verticals (an HN item is both a job posting and a startup
signal).

### 4.4 Claim — ONE atomic statement, no exceptions

```sql
UPDATE work_queue
   SET state        = 'in_progress',
       lease_owner  = :owner,
       last_lease_owner = :owner,
       leased_until = strftime('%Y-%m-%dT%H:%M:%fZ','now', :lease_seconds),  -- e.g. '+300 seconds'
       attempts     = attempts + 1,
       updated_at   = strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id = (
     SELECT id FROM work_queue
      WHERE state = 'pending'
        AND vertical = :vertical
        AND attempts < max_attempts
      ORDER BY priority DESC, enqueued_at
      LIMIT 1)
RETURNING id, url, normalized_url, source_name, payload, attempts;
```

Rules the backend must follow:

- **Never** split this into `SELECT` then `UPDATE`. The atomicity is the whole design.
- Run it in autocommit (`isolation_level=None`), not inside a longer transaction — the
  statement is its own write transaction and must be as short as possible (§8).
- `RETURNING` yields `None` when the queue is empty for that vertical. That is the signal
  to run the reaper (§4.5) and try once more, then back off.
- Every subsequent write for that item must be guarded by the lease:
  `... WHERE id = ? AND lease_owner = ?`. If it affects 0 rows, the lease was lost —
  abandon the item rather than writing anything.

Completion:

```sql
UPDATE work_queue
   SET state='done', lease_owner=NULL, leased_until=NULL,
       completed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),
       updated_at  =strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id = :id AND lease_owner = :owner;
```

Failure (retryable → back to `pending`; exhausted → `failed`):

```sql
UPDATE work_queue
   SET state = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'pending' END,
       lease_owner=NULL, leased_until=NULL, last_error=:err,
       completed_at = CASE WHEN attempts >= max_attempts
                          THEN strftime('%Y-%m-%dT%H:%M:%fZ','now') ELSE completed_at END,
       updated_at   = strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE id = :id AND lease_owner = :owner;
```

### 4.5 Reap — the crash-recovery half, also ONE atomic statement

```sql
UPDATE work_queue
   SET state = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'pending' END,
       lease_owner = NULL,
       leased_until = NULL,
       completed_at = CASE WHEN attempts >= max_attempts
                          THEN strftime('%Y-%m-%dT%H:%M:%fZ','now') ELSE completed_at END,
       last_error = COALESCE(last_error, 'lease expired; worker presumed dead'),
       updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
 WHERE state = 'in_progress'
   AND leased_until < strftime('%Y-%m-%dT%H:%M:%fZ','now');
```

This is why the design uses a **lease, not an `in_progress` boolean**: a killed worker's
rows are reclaimed automatically instead of being stranded forever (UF-9, AC-5). Any worker
may run the reaper — no dedicated reaper process is required. The recommended loop is:

```
row = CLAIM(vertical)
if row is None:
    REAP()                 # cheap: partial-index range scan
    row = CLAIM(vertical)
if row is None: back off and retry
```

**Design note (why claim and reap are separate statements).** A single fused claim
(`state='pending' OR (state='in_progress' AND leased_until < now)`) was implemented and
measured first. `EXPLAIN QUERY PLAN` showed it could not use the partial pending index and
fell back to a scan plus a temp B-tree sort — i.e. it degrades exactly where NFR-5 needs it
not to. Splitting the protocol lets each statement ride its own partial index
(verified: `idx_work_queue_claim` for the claim with no temp sort, covering
`idx_work_queue_expired_lease` for the reap). Both statements remain individually atomic,
so double-take is still impossible.

### 4.6 Queue depth (FR-79)

```sql
SELECT vertical, state, n, n_lease_expired FROM work_queue_depth;
```

The `work_queue_depth` view groups by `(vertical, state)` and additionally reports
`n_lease_expired` — rows that are nominally `in_progress` but whose lease has passed. Served
entirely by `idx_work_queue_depth`.

### 4.7 Guarantees the backend may rely on

1. A row is leased by **at most one owner at a time**, across threads, processes and
   machines sharing the file.
2. A repeat enqueue is a **no-op**, never a duplicate.
3. An expired lease is **reclaimable**, and the reclaiming claim **increments `attempts`**.
4. A row that reaches `max_attempts` is **never handed out again**; the reaper retires it to
   `failed`.
5. Queue depth by state and vertical, including leased-but-expired, is a **single indexed
   query**.
6. Illegal transitions are **rejected by the engine**, not merely discouraged.

**Verified** (see §10): 8 threads × 200 URLs and 6 OS processes × 1000 URLs — every row
claimed exactly once, zero double-takes, zero `database is locked` errors.

---

## 5. Dedup and freshness

### 5.1 `seen_urls` (D-5, FR-37)

Two independent dedup identities because there are two independent failure modes:

| Key | Constraint | Failure mode it catches |
|---|---|---|
| normalized URL | `UNIQUE (vertical, normalized_url)` | the same article/job reappears in a later feed pull |
| content hash | `UNIQUE (vertical, content_hash) WHERE content_hash IS NOT NULL` | URL is stable but the body changed; or two URLs serve identical content |

Columns: `id`, `vertical`, `normalized_url`, `url`, `content_hash` (sha256 hex, exactly 64
chars, null until fetched), `record_type`, `source_name`, `disposition`
(`claimed \| emitted \| dropped_stale \| quarantined`), `first_seen_at`, `last_seen_at`,
`seen_count`, `run_id`.

**Atomic first-see claim** — one statement, tells the caller whether it won:

```sql
INSERT INTO seen_urls (vertical, normalized_url, url, source_name, record_type, run_id)
VALUES (?,?,?,?,?,?)
ON CONFLICT (vertical, normalized_url) DO UPDATE
   SET last_seen_at = strftime('%Y-%m-%dT%H:%M:%fZ','now'),
       seen_count   = seen_count + 1
RETURNING seen_count;
```

`seen_count = 1` ⇒ **this worker is the first to see it, proceed**.
`seen_count > 1` ⇒ **duplicate, quarantine with `reason='duplicate'` and stop**.
There is no exception path that can lose the record.

The content-hash claim happens after extraction:

```sql
UPDATE seen_urls SET content_hash = ?, disposition = 'emitted'
 WHERE vertical = ? AND normalized_url = ?;
```

A `sqlite3.IntegrityError` on that statement means another URL in the same vertical already
carries identical content — treat as a duplicate and quarantine.

**Verified:** 8 concurrent workers × 50 URLs × 8 attempts each ⇒ exactly 50 rows and exactly
one `seen_count = 1` winner per URL.

### 5.2 `listing_crawl` / `listing_snapshot` (D-6, FR-34)

`listing_crawl`: `id`, `vertical`, `source_name`, `listing_url`, `status`
(`in_progress | completed | aborted`), `item_count`, `started_at`, `completed_at`, `run_id`,
`error`.
`listing_snapshot`: `PRIMARY KEY (crawl_id, normalized_url)`, `item_url`, `position`,
`title`, `observed_at`. Snapshots cascade-delete with their crawl.

**Only a `completed` crawl is a valid baseline.** An aborted or in-flight crawl saw only
part of the listing, so using it as a baseline would flag every not-yet-scrolled item as
"new" — the exact false-positive class FR-34 warns about. The constraint
`status='completed' ⇒ completed_at IS NOT NULL` makes the distinction expressible and
non-forgeable.

"New since the last completed crawl of this listing":

```sql
SELECT s.normalized_url, s.item_url
  FROM listing_snapshot s
 WHERE s.crawl_id = :this_crawl
   AND s.normalized_url NOT IN (
       SELECT p.normalized_url FROM listing_snapshot p
        WHERE p.crawl_id = (SELECT id FROM listing_crawl
                             WHERE listing_url = :listing_url
                               AND status = 'completed'
                               AND id < :this_crawl
                             ORDER BY completed_at DESC, id DESC
                             LIMIT 1));
```

Every record dated this way carries `date_confidence='heuristic'` (FR-35). If there is **no
prior completed crawl**, the subquery is empty and every item looks new — the backend must
treat "no baseline yet" as *not* a freshness signal, and either skip the heuristic or
quarantine under the 24 h rule. The schema cannot decide that for you.

**Verified:** two completed crawls plus one aborted crawl in between ⇒ the query returns
exactly the 2 genuinely new URLs and the aborted crawl is not chosen as the baseline.

---

## 6. Raw storage and quarantine

### 6.1 `raw_document` (D-7, FR-60)

Columns: `id`, `url`, `normalized_url`, `vertical`, `source_name`, `run_id`, `fetch_method`
(`httpx | playwright | api | feed`), `http_status`, `content_type`, `request_headers` (JSON,
redacted), `response_headers` (JSON), `fetched_at`, `content_hash`, `byte_size`, `storage`
(`inline | file`), `body`, `body_path`, `extractor_name`, `extractor_version`,
`extraction_meta` (JSON).

**Storage approach and its size implications.** Bodies below `RAW_INLINE_MAX_BYTES`
(recommended default **1 MiB**) are stored `inline` in `body`; larger bodies are written to
disk and referenced by `body_path` (a path relative to the raw-document root), with
`storage='file'`. SQLite keeps oversized TEXT values on *overflow pages* linked from the
row, so a 400 KB HTML body costs nothing to any query that does not `SELECT body` — and
because raw payloads live in their own table, record-table scans never touch those pages at
all. That is the reason the split exists. Rough budget: a few hundred records per category
at ~200 KB of HTML ≈ a few hundred MB of database file; at 500 k records the file-based
branch (or a periodic prune of `raw_document` rows older than N days) becomes mandatory.
Re-extraction reads `raw_document` and performs **zero network calls**.

### 6.2 `quarantine` (D-8)

Columns: `id`, `reason`, `detail` (required), `intended_record_type`, `attempted_url`
(**unconstrained on purpose**), `vertical`, `source_name`, `payload` (JSON, required),
`raw_document_id`, `run_id`, `quarantined_at`.

`reason` ∈ `source_url_gate` (FR-1) | `freshness_24h` (FR-36) | `duplicate` (FR-37) |
`schema_validation` (FR-5) | `pricing_rule_missing` (FR-97) | `other`.

Two deliberate properties:

- **Exempt from the FR-1 CHECK.** Holding a bad URL is the point. Stated here so it does not
  read as an oversight.
- **Rows can never be deleted.** The `quarantine_no_delete` trigger aborts any `DELETE`, and
  no foreign key cascades into this table. Dropped data is evidence that the guards work
  (NFR-26), so "silently discarded" is impossible at the storage layer, not just by
  convention.

Counts for FR-82 come from the `quarantine_summary` view (by reason × record type × source).

---

## 7. Observability tables

### 7.1 `entity_mapping_log` (D-9) — a graded output tab, not a debug log

The export is a **straight SELECT with no join**:

```sql
SELECT raw_string, canonical_name, method, confidence, record_type, source_url, decided_at
  FROM entity_mapping_log
 ORDER BY decided_at;
```

`canonical_name` is stored denormalized as text precisely so this holds. Audit columns not
part of the tab: `entity_id`, `matched_key`, `threshold`, `field_name`, `run_id`.

- `method` ∈ `exact | fuzzy | unresolved`; `confidence` ∈ [0.0, 1.0].
- `method='unresolved'` ⟺ `canonical_name IS NULL`; `method='exact'` ⇒ `confidence = 1.0`.
- **Every** decision is written, including unresolved ones (FR-6, AC-10).
- Filtering by method and by confidence range is indexed (FR-80).

### 7.2 `llm_call` + `llm_rung_counter` (D-10)

**Decision: a per-call event table plus an aggregate view — not stored counters.** AC-6/AC-7
require that an individual fall-through (rung N → N+1) and an individual 413/truncation
event be pullable as evidence, which pre-aggregation destroys. The FR-78 dashboard and the
`architecture.pdf` §10.2 numbers both read `llm_rung_counter`, so there is exactly one
source of truth and the two can never disagree.

`llm_call` columns: `run_id`, `rung_index` (0-based position in the parsed `LLM_CHAIN`),
`chain_spec` (e.g. `gemini:gemini-2.5-flash`), `provider`, `model`, `target_schema`,
`attempt` (retry number *within* the rung), `outcome`, `http_status`, `fell_through`,
`next_rung_index`, `truncated`, `input_chars`, `input_tokens_est`, `output_chars`,
`context_limit`, `truncation_meta` (JSON), `latency_ms`, `backoff_ms`, `error_detail`,
`source_url`, `raw_document_id`, `started_at`.

`outcome` ∈ `success | rate_limited` (429) | `context_overflow` (413) |
`validation_rejected` | `provider_error` | `timeout` | `skipped` (no credential).

Evidence queries:

```sql
-- FR-78 dashboard: per-rung counters for a run, in chain order
SELECT * FROM llm_rung_counter WHERE run_id = ? ORDER BY rung_index;
-- AC-6: a specific fall-through event
SELECT * FROM llm_call WHERE run_id=? AND fell_through=1 ORDER BY started_at LIMIT 1;
-- AC-7: a specific 413 / truncation event
SELECT * FROM llm_call WHERE run_id=? AND truncated=1 ORDER BY started_at LIMIT 1;
```

Volume note: one row per provider attempt. At demo scale this is thousands of rows. At 500 k
records it is millions — prune or roll up `llm_call` older than the current run window; the
view will follow automatically.

### 7.3 `block_incident` (D-11 / FR-68)

`source_name`, `vertical`, `url`, `request_method`, `request_headers` (redacted JSON),
`fetch_method`, `http_status`, `response_headers` (JSON), `response_body`, `body_bytes`,
`body_truncated`, `block_signal` (`http_403 | http_429 | captcha | waf_challenge |
tls_fingerprint | empty_body | timeout | connection_refused | other`),
`what_was_attempted` (required), `outcome` (required), `mitigation_note`, `run_id`,
`occurred_at`.

`response_body` is TEXT stored inline so a full WAF challenge page fits verbatim — one row
must contain enough to write the AC-11 incident up without consulting logs.

### 7.4 `run`, `source_status`, `run_source_stat` (D-12)

`run` — `run_id` (TEXT PK, app-generated uuid4/ULID), `phase`
(`phase1 | phase2 | entity_resolution | export | all`), `vertical`, `stage`, `state`
(`running | completed | failed | stopped`), `trigger_source` (`cli | api | scheduler`),
`started_at`, `ended_at`, `config_snapshot` (JSON, **secrets redacted**), `host`, `pid`,
`error`.

`source_status` — one row per `(source_name, vertical)`: `state`
(`idle | running | blocked | failed | done`), `enabled`, `last_run_id`, `last_run_at`,
`last_success_at`, `last_error`, `last_error_at`, lifetime counters
(`items_discovered`, `items_extracted`, `items_dropped_stale`, `items_deduped`,
`items_quarantined`) and last-run counters (`last_run_items_*`), `updated_at`.

The FR-77 grid is one query with **no application-side aggregation**:

```sql
SELECT source_name, vertical, state, last_run_items_discovered, last_run_items_extracted,
       last_run_items_dropped_stale, last_run_items_deduped, last_run_at, last_error
  FROM source_status ORDER BY vertical, source_name;
```

The three states stay distinguishable (FR-29 / AC-8):

| Situation | How it reads |
|---|---|
| never ran | `last_run_at IS NULL` and `state='idle'` |
| **ran and produced 0** (We Work Remotely) | `last_run_at IS NOT NULL`, `state='done'`, `last_run_items_extracted = 0` |
| failed | `state='failed'` with `last_error` |
| blocked | `state='blocked'`, with a `block_incident` row as evidence |

`run_source_stat` — `(run_id, source_name, vertical)` PK with the same counters per run,
for the FR-38/FR-89 "counts together with the run window" reporting.

### 7.5 `scrape_state` (D-4)

One row per `(vertical, source_name, stage, scope)` where `scope` is the resumable unit
(a listing URL, an arXiv category, a feed URL; `''` = the source as a whole, never NULL).
Columns: `status` (`in_progress | completed | failed`), `cursor` (opaque API cursor / page
token / arXiv `start` offset), `page_number`, `last_item_url`, `items_seen`, `state_json`
(anything else the scraper needs), `run_id`, `started_at`, `last_progress_at`,
`completed_at`, `last_error`.

Checkpoint write is an upsert on the unique key. On restart, the resume query is:

```sql
SELECT * FROM scrape_state
 WHERE vertical = ? AND stage = ? AND status <> 'completed';
```

Each vertical resumes independently (FR-7). Combined with the queue (completed URLs are
already `done`, so they are never re-handed-out) this is what makes AC-5 demonstrable.

---

## 8. Concurrency configuration and its ceiling (D-15)

**Configuration**

| Setting | Value | Where |
|---|---|---|
| `journal_mode` | `WAL` | persistent in the file; set once by the migrator |
| `busy_timeout` | `5000` ms | every connection |
| `foreign_keys` | `ON` | every connection (SQLite defaults to OFF) |
| `synchronous` | `NORMAL` | every connection (safe under WAL) |
| `trusted_schema` | `OFF` | every connection |

**Transaction-scope guidance for writers**

1. Open connections with `isolation_level=None` (autocommit) and manage transactions
   explicitly. Python's implicit transaction handling holds write locks longer than needed.
2. **Never hold a write transaction across an `await`.** No network call, no LLM call, no
   Playwright action inside a transaction. Fetch first, then write.
3. Batch discovery enqueues in one explicit `BEGIN … COMMIT` (hundreds of inserts in one
   transaction is far cheaper than hundreds of transactions), but keep the batch bounded
   (~1 000 rows) so no writer starves.
4. **These operations must remain single-statement atomic and must never be reimplemented
   as read-then-write:** the queue claim, the queue reap, the `seen_urls` first-see claim,
   and every record upsert.
5. Readers (the dashboard/API process) need no special handling: under WAL, readers never
   block writers and writers never block readers.
6. `sqlite3.Connection` objects are not shareable across threads — one connection per
   worker/thread/process.

**The known ceiling.** SQLite serializes **writers**: exactly one write transaction at a
time across the whole file. Reads scale freely under WAL, but the write path is a single
lane. At the demo scale (hundreds of rows per category, 8–16 workers) this is comfortably
sufficient — measured below with zero lock failures. It becomes the bottleneck when
sustained write concurrency exceeds roughly a few thousand small writes per second, or when
worker processes run on more than one machine (a shared SQLite file over a network
filesystem is not safe and is not supported).

**Measured:** 6 OS processes × 1 000 queue rows and 8 threads × 200 rows, plus 8 threads ×
400 concurrent `seen_urls` claims — zero `database is locked` errors, zero double-takes.

**What changes at Postgres:** writers stop serializing (MVCC, row-level locks), the claim
gains `FOR UPDATE SKIP LOCKED` so concurrent claims never even contend on the same row, and
worker processes may span machines. See §9.

---

## 9. Postgres migration notes

The schema is deliberately portable. What must change, and nothing else:

| SQLite construct | Postgres equivalent |
|---|---|
| `INTEGER PRIMARY KEY` | `BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY` |
| `TEXT` UTC ISO-8601 datetimes | `TIMESTAMPTZ` (the encoding was chosen so a cast is a straight `::timestamptz`) |
| `INTEGER` 0/1 + CHECK | `BOOLEAN` |
| `TEXT` + `CHECK (col IN (...))` | keep as-is, or promote to `CREATE TYPE … AS ENUM` |
| `TEXT` JSON + `json_valid()` | `JSONB` |
| `strftime('%Y-%m-%dT%H:%M:%fZ','now')` | `now() AT TIME ZONE 'utc'` |
| `STRICT` | not needed — Postgres is always strictly typed |
| camelCase columns (`entityName`, `collectedAt`, `pricingModel`, …) | **must be double-quoted**; Postgres folds unquoted identifiers to lower case. `job."date"` is already quoted here for the same reason |
| Partial indexes (`… WHERE state='pending'`) | identical syntax, identical behaviour |
| `RAISE(ABORT, …)` triggers (`quarantine_no_delete`, `work_queue_legal_transition`, the two entity-collision triggers) | `BEFORE` trigger functions raising an exception — or, for quarantine, simply `REVOKE DELETE … FROM` the application role |
| `INSERT … ON CONFLICT … DO UPDATE/NOTHING` | identical (Postgres is where the syntax came from) |
| Views (`work_queue_depth`, `llm_rung_counter`, `quarantine_summary`, `entity_lookup`) | identical; `llm_rung_counter` becomes a candidate `MATERIALIZED VIEW` at volume |

**The queue claim is the migration's centrepiece and it barely changes:**

```sql
-- Postgres
UPDATE work_queue SET state='in_progress', lease_owner=$1,
       leased_until = now() + interval '300 seconds',
       attempts = attempts + 1, updated_at = now()
 WHERE id = (SELECT id FROM work_queue
              WHERE state='pending' AND vertical=$2 AND attempts < max_attempts
              ORDER BY priority DESC, enqueued_at
              FOR UPDATE SKIP LOCKED           -- <-- the only added clause
              LIMIT 1)
RETURNING id, url, normalized_url, source_name, payload, attempts;
```

`SKIP LOCKED` replaces SQLite's write serialization as the anti-double-take mechanism, and
concurrent claimers stop contending on the same head row — which is precisely the property
that lets the extraction stage scale horizontally past one machine (FR-88 §10.1, NFR-5). The
`seen_urls` unique constraint plays the same role for distributed dedup (FR-88 §10.3).

Nothing in this schema depends on `rowid`, on dynamic typing, or on SQLite-only functions
outside of the datetime helper and the trigger bodies listed above.

---

## 10. Index list and rationale (D-14)

No index exists without a named query that uses it.

| Index | Table | Query it serves |
|---|---|---|
| `idx_work_queue_claim` *(partial: `state='pending'`)* | `work_queue` | the claim statement §4.4 — filter by vertical, order by `priority DESC, enqueued_at`. Partial so it stays small as `done` rows accumulate (NFR-5). **Verified: used, with no temp B-tree sort** |
| `idx_work_queue_expired_lease` *(partial: `state='in_progress'`)* | `work_queue` | the reaper §4.5. **Verified: used as a covering index** |
| `idx_work_queue_depth` | `work_queue` | FR-79 depth by vertical × state, incl. leased-but-expired (`leased_until` carried in the index) |
| `idx_work_queue_source` | `work_queue` | per-source progress; operator requeue of a source's failures |
| `ux_seen_urls_content` *(partial unique)* | `seen_urls` | FR-37 content-hash dedup; partial so unfetched rows don't collide |
| `idx_seen_urls_disposition` | `seen_urls` | FR-77 `items_deduped` per vertical |
| `idx_startup_explorer` / `idx_product_explorer` | `startup`, `product` | FR-81 explorer default sort by `collectedAt DESC` |
| `idx_news_published`, `idx_job_date` | `news`, `job` | FR-36 24 h freshness window + explorer sort by date |
| `idx_*_source` (5 record tables) | records | FR-77 per-source counts and per-source browsing |
| `idx_product_pricing` | `product` | **FR-101** filter the Products table by `pricing_source` / `pricingModel` |
| `idx_news_confidence`, `idx_job_confidence` | `news`, `job` | FR-35 filter to heuristic-dated records |
| `idx_startup_entity`, `idx_product_startup`, `idx_job_company` | records | FR-55 lookups by canonical entity name |
| `idx_research_paper_stars` *(partial: has repo)* | `research_paper` | FR-18/19 star-ranked paper views |
| `idx_quarantine_reason`, `idx_quarantine_time`, `idx_quarantine_source` | `quarantine` | FR-82 counts by reason × record type, recency, per-source |
| `idx_entity_map_method`, `idx_entity_map_confidence` | `entity_mapping_log` | FR-80 filter by method and confidence range |
| `idx_entity_map_time`, `idx_entity_map_raw` | `entity_mapping_log` | export ordering; "what happened to this raw string?" |
| `idx_llm_call_run_rung` | `llm_call` | FR-78 per-run per-rung counters |
| `idx_llm_call_fallthrough` *(partial)* / `idx_llm_call_truncated` *(partial)* | `llm_call` | AC-6 / AC-7 single-event evidence pulls |
| `idx_llm_call_time` | `llm_call` | recent-activity feed |
| `idx_listing_crawl_baseline` *(partial: `status='completed'`)* | `listing_crawl` | FR-34 "most recent completed crawl of this listing" |
| `idx_listing_snapshot_url` | `listing_snapshot` | the anti-join behind the heuristic |
| `idx_raw_document_url`, `idx_raw_document_source` | `raw_document` | FR-60 re-extraction lookup; per-source raw volume |
| `idx_source_status_vertical` | `source_status` | FR-77 grid ordering |
| `idx_run_started`, `idx_run_active` *(partial)* | `run` | FR-75 recent runs / "is anything running" |
| `idx_scrape_state_resume` | `scrape_state` | AC-5 "what is unfinished for this vertical" |
| `idx_entity_alias_entity` | `entity_alias` | list an entity's aliases |
| `idx_run_source_stat_source` | `run_source_stat` | per-source history across runs |

Unique constraints (§3.4) create their own indexes and are not repeated above.

---

## 11. Reference data: canonical entities (D-13)

`db/seeds/0001_entities.sql` is **versioned reference data, not code** — a human is expected
to review and amend it in a diff. Applied with `python db/migrate.py --db <path> --seed`.

- **76 canonical entities, 142 aliases** (the brief asked for ~50; the extra coverage is
  free and improves the FR-51 hit rate).
- Format: two temp tables (`seed_entity`, `seed_alias`) of literal rows, then two upserts.
  Adding an entity is one line; adding a missed spelling is one line.
- **Idempotent**: entities upsert on `normalized_name`; aliases insert-if-absent. Verified —
  applying the seed twice leaves 76/142. Removing a line does **not** delete the row;
  deletion is a deliberate human action, not a re-seed side effect.

**Normalization contract — the resolver must implement exactly this**, or the FR-51 exact
layer will silently miss:

1. NFKC unicode normalization
2. casefold to lower case
3. trim, then collapse every run of whitespace to a single space
4. strip a single leading/trailing run of `. , ' " ( ) [ ]`

Nothing else. Legal suffixes (`Inc.`, `Ltd`) and domains are **not** stripped — those
variants are carried as explicit aliases, so the mapping stays reviewable data rather than
hidden logic.

**Lookup (FR-51) — one indexed query over canonical names *and* aliases:**

```sql
SELECT canonical_name, entity_id, key_kind FROM entity_lookup WHERE normalized_key = ?;
```

Each arm of the view is a unique-index equality probe. The fuzzy layer (FR-52) should scan
this same view so exact and fuzzy match against an identical candidate set and can never
disagree about what exists. Guaranteed to return **at most one row** (§3.3).

---

## 12. Verification performed

Against a fresh database, on this machine, with `python db/migrate.py`:

| Check | Result |
|---|---|
| 6 migrations apply to an empty database | pass |
| Re-run on the existing database | pass — no error, no duplicated objects, ledger shows each migration once |
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | empty |
| Seed applied, then applied again | 76 entities / 142 aliases both times; 0 ambiguous lookup keys |
| FR-1 CHECK on all five tables | 8 malformed URL classes + NULL rejected on each of the 5 tables; valid URLs accepted |
| Pricing invariant | `UNKNOWN`+derived, concrete tier+`unknown`, and bogus `pricing_source` all rejected |
| Quarantine | accepts an empty URL; `DELETE` aborted by trigger; non-JSON payload rejected |
| Queue — idempotent enqueue | 200 URLs enqueued twice ⇒ 200 rows |
| Queue — atomic claim, 8 threads | 200 rows, 200 unique claims, 0 double-takes, 0 lock errors |
| Queue — atomic claim, **6 OS processes** | 1 000 rows, 1 000 unique claims, 0 double-takes, 0 lock errors |
| Queue — expired lease | reaped to `pending`; reclaim increments `attempts`; live lease not stealable; exhausted row retired to `failed` |
| Queue — illegal transitions | `pending→done`, `done→pending`, `in_progress` without lease all rejected |
| Queue — index plans | claim uses `idx_work_queue_claim` (no temp sort); reap uses covering `idx_work_queue_expired_lease` |
| `seen_urls` — 8 concurrent workers | exactly one winner per URL; 50 rows from 400 attempts; hash collision rejected |
| Listing heuristic | returns exactly the new URLs; the aborted crawl is not used as a baseline; snapshots cascade |
| `entity_mapping_log` | unresolved-with-name and resolved-without-name both rejected; export SELECT returns all three methods |
| LLM telemetry | `llm_rung_counter` returns per-rung counters in chain order; individual fall-through and truncation events pullable |
| `source_status` | "done without running" and "failed without an error" rejected; the three states stay distinct |
| `scrape_state` | checkpoint upserts in place and is readable on restart |
| All tables `STRICT` | pass |

Not verified here (out of this layer's scope, and owned by the backend): seed-data
*semantics*, ORM-level integrity tests, and application behaviour tests.
