// Types mirrored 1:1 from docs/api-contract.md. Field names are contractual —
// do not rename, reshape, or flatten anything returned by the API.

export interface ApiErrorBody {
  error: {
    code: string
    message: string
    details: Record<string, unknown>
  }
}

export interface Paginated<T> {
  items: T[]
  page: number
  page_size: number
  total: number
  total_pages: number
}

export interface ItemsOnly<T> {
  items: T[]
}

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------

export interface ConfigResponse {
  llm_chain: string[]
  llm_rungs_active: string[]
  credentials: Record<string, boolean>
  product_hunt_active: boolean
  github_star_mode: string
  sheets_export_active: boolean
  robots_overrides: { host: string; justification: string }[]
  discovery_workers: number
  extraction_workers: number
  max_concurrency_per_domain: number
  news_excerpt_chars: number
  request_timeout_seconds: number
  env_loaded_from_dotenv: boolean
}

// ---------------------------------------------------------------------------
// Sources
// ---------------------------------------------------------------------------

export type SourceState = "idle" | "running" | "blocked" | "failed" | "done"

export interface RobotsPosture {
  host: string
  override: boolean
  justification: string
}

export interface BlockIncidentSummary {
  source_name: string
  vertical: string
  block_signal: string
  occurred_at: string
  [k: string]: unknown
}

export interface SourceStatus {
  source_name: string
  vertical: string
  state: SourceState
  enabled: number
  last_run_id: string | null
  last_run_at: string | null
  last_success_at: string | null
  last_error: string | null
  last_error_at: string | null
  items_discovered: number
  items_extracted: number
  items_dropped_stale: number
  items_deduped: number
  items_quarantined: number
  last_run_items_discovered: number
  last_run_items_extracted: number
  last_run_items_dropped_stale: number
  last_run_items_deduped: number
  updated_at: string
  robots_posture: RobotsPosture | null
  last_incident: BlockIncidentSummary | null
}

// ---------------------------------------------------------------------------
// Runs
// ---------------------------------------------------------------------------

export type RunVertical = "startups" | "products" | "papers" | "news" | "jobs"
export type RunPhase = "phase1" | "phase2"

export type RunStatus =
  | "starting"
  | "running"
  | "stopping"
  | "completed"
  | "failed"
  | "stopped"

export interface RunObject {
  run_id: string
  api_run_id: string
  linked: boolean
  phase: string
  vertical: string
  status: RunStatus
  error: string | null
  result: Record<string, unknown> | null
  started_at: number | null
  ended_at: number | null
}

export interface StartRunRequest {
  phase: RunPhase
  vertical: RunVertical
  config_overrides?: Record<string, unknown>
}

// ---------------------------------------------------------------------------
// Queue
// ---------------------------------------------------------------------------

export type QueueState = "pending" | "in_progress" | "done" | "failed"

export interface QueueStatItem {
  vertical: string
  state: QueueState
  n: number
  n_lease_expired: number
}

export interface QueueItem {
  id: number
  vertical: string
  source_name: string
  url: string
  state: QueueState
  priority: number
  lease_owner: string | null
  leased_until: string | null
  attempts: number
  max_attempts: number
  last_error: string | null
  run_id: string | null
  enqueued_at: string
  updated_at: string
  completed_at: string | null
}

// ---------------------------------------------------------------------------
// LLM
// ---------------------------------------------------------------------------

export interface LLMChainResponse {
  rungs: string[]
  rungs_active: string[]
}

export interface LLMRungCounter {
  run_id: string | null
  rung_index: number
  provider: string
  model: string
  attempts: number
  successes: number
  rate_limited_429: number
  context_overflow_413: number
  validation_rejected: number
  fell_through: number
  [k: string]: unknown
}

export interface LLMStat {
  provider: string
  model: string
  ok: number
  rate_limited: number
  context_overflow: number
  validation_failed: number
  provider_error: number
  timeout: number
  skipped: number
  fell_through: number
  attempts: number
  p50_ms: number | null
  p95_ms: number | null
}

// ---------------------------------------------------------------------------
// Records
// ---------------------------------------------------------------------------

export type RecordCategory =
  | "startup"
  | "product"
  | "research_paper"
  | "job"
  | "news"

export interface StartupRecord {
  schemaVersion: string
  recordType: "STARTUP"
  source_name: string
  source_url: string
  entityName: string
  employeeCount: number | null
  collectedAt: string
  raw_document_id?: number | null
  run_id?: string | null
  entity_id?: number | null
  created_at?: string
  updated_at?: string
  [k: string]: unknown
}

export type PricingModel = "FREE" | "FREEMIUM" | "PAID" | "ENTERPRISE" | "UNKNOWN"
export type PricingSource = "stated" | `derived:${string}` | "unknown"

export interface ProductRecord {
  schemaVersion: string
  recordType: "PRODUCT"
  source_name: string
  source_url: string
  startupName: string
  pricingModel: PricingModel
  pricing_source: PricingSource
  collectedAt: string
  raw_document_id?: number | null
  run_id?: string | null
  entity_id?: number | null
  created_at?: string
  updated_at?: string
  [k: string]: unknown
}

export interface ResearchPaperRecord {
  schemaVersion: string
  recordType: "RESEARCH_PAPER"
  title: string
  authors: string[] | string
  paper_url: string
  github_url: string | null
  github_stars: number | null
  published_date: string
  raw_document_id?: number | null
  run_id?: string | null
  created_at?: string
  updated_at?: string
  [k: string]: unknown
}

export type DateConfidence = "confirmed" | "heuristic"

export interface JobRecord {
  schemaVersion: string
  recordType: "JOB"
  company: string
  date: string
  is_remote: number | boolean
  role_family: string
  source_url: string
  date_confidence: DateConfidence
  source_name?: string
  raw_document_id?: number | null
  run_id?: string | null
  entity_id?: number | null
  created_at?: string
  updated_at?: string
  [k: string]: unknown
}

export interface NewsRecord {
  schemaVersion: string
  recordType: "NEWS"
  title: string
  source_url: string
  published_date: string
  date_confidence: DateConfidence
  full_text: string
  summary: string | null
  source_name?: string
  raw_document_id?: number | null
  run_id?: string | null
  created_at?: string
  updated_at?: string
  [k: string]: unknown
}

export interface NewsListResponse extends Paginated<NewsRecord> {
  note: string
}

// ---------------------------------------------------------------------------
// Entity mapping log
// ---------------------------------------------------------------------------

export type ResolutionMethod = "exact" | "fuzzy" | "unresolved"

export interface EntityMappingRow {
  raw_string: string
  canonical_name: string | null
  method: ResolutionMethod
  confidence: number
  record_type: string
  source_url: string
  decided_at: string
  entity_id: number | null
  matched_key: string | null
  threshold: number | null
  field_name: string | null
  run_id: string | null
}

// ---------------------------------------------------------------------------
// Incidents
// ---------------------------------------------------------------------------

export interface Incident {
  source_name: string
  vertical: string
  url: string
  request_method: string
  request_headers: string | null
  fetch_method: string
  http_status: number | null
  response_headers: string | null
  response_body: string | null
  body_bytes: number | null
  body_truncated: number | boolean
  block_signal: string
  what_was_attempted: string
  outcome: string
  mitigation_note: string | null
  run_id: string | null
  occurred_at: string
}

// ---------------------------------------------------------------------------
// Quarantine
// ---------------------------------------------------------------------------

export type QuarantineReason =
  | "source_url_gate"
  | "freshness_24h"
  | "duplicate"
  | "schema_validation"
  | "pricing_rule_missing"
  | "other"

export interface QuarantineSummaryRow {
  reason: QuarantineReason
  record_type: string
  source: string
  n: number
  [k: string]: unknown
}

export interface QuarantineItem {
  id: number
  reason: QuarantineReason
  detail: string | null
  intended_record_type: string
  attempted_url: string | null
  vertical: string
  source_name: string
  payload: string
  raw_document_id: number | null
  run_id: string | null
  quarantined_at: string
}

// ---------------------------------------------------------------------------
// Export
// ---------------------------------------------------------------------------

export type ExportTarget = "csv" | "xlsx" | "sheets"
export type ExportStatus = "running" | "completed" | "completed_with_errors" | "failed"

export interface ExportJob {
  export_id: string
  targets: ExportTarget[]
  status: ExportStatus
  results: Record<string, unknown>
  errors: Record<string, string>
  started_at: number
  ended_at: number | null
}
