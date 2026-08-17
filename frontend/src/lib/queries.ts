import { useQuery, useMutation, useQueryClient, type UseQueryOptions } from "@tanstack/react-query"
import { api } from "./api"
import type {
  ConfigResponse,
  EntityMappingRow,
  ExportJob,
  ExportTarget,
  Incident,
  ItemsOnly,
  LLMChainResponse,
  LLMRungCounter,
  LLMStat,
  Paginated,
  QueueItem,
  QueueState,
  QueueStatItem,
  QuarantineItem,
  QuarantineReason,
  QuarantineSummaryRow,
  RecordCategory,
  ResolutionMethod,
  RunObject,
  RunPhase,
  RunVertical,
  SourceStatus,
} from "./types"

// Centralized polling cadence for the live views (F-3).
export const POLL_MS = {
  health: 5000,
  runList: 4000,
  runActive: 2000,
  sources: 4000,
  queue: 3000,
  llm: 3000,
} as const

const RUN_TERMINAL: RunObject["status"][] = ["completed", "failed", "stopped"]

// ---------------------------------------------------------------------------
// Health — used app-wide to detect "API unreachable" (F-3 acceptance).
// ---------------------------------------------------------------------------

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: () => api.health(),
    refetchInterval: POLL_MS.health,
    retry: 1,
    staleTime: 0,
  })
}

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------

export function useConfig() {
  return useQuery({
    queryKey: ["config"],
    queryFn: () => api.get<ConfigResponse>("/config"),
    staleTime: 15000,
  })
}

// ---------------------------------------------------------------------------
// Sources
// ---------------------------------------------------------------------------

export function useSources(vertical?: string) {
  return useQuery({
    queryKey: ["sources", vertical ?? "all"],
    queryFn: () => api.get<ItemsOnly<SourceStatus>>("/sources", { vertical }),
    refetchInterval: POLL_MS.sources,
  })
}

// ---------------------------------------------------------------------------
// Runs
// ---------------------------------------------------------------------------

export function useRuns(filters: { phase?: string; vertical?: string; limit?: number } = {}) {
  return useQuery({
    queryKey: ["runs", filters],
    queryFn: () => api.get<ItemsOnly<RunObject>>("/runs", filters),
    refetchInterval: POLL_MS.runList,
  })
}

export function useRun(runId: string | undefined) {
  return useQuery({
    queryKey: ["run", runId],
    queryFn: () => api.get<RunObject>(`/runs/${runId}`),
    enabled: !!runId,
    refetchInterval: (query) => {
      const data = query.state.data as RunObject | undefined
      if (!data) return POLL_MS.runActive
      return RUN_TERMINAL.includes(data.status) ? false : POLL_MS.runActive
    },
  })
}

export function useStartRun() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { phase: RunPhase; vertical: RunVertical; config_overrides?: Record<string, unknown> }) =>
      api.post<RunObject>("/runs", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["runs"] })
      qc.invalidateQueries({ queryKey: ["sources"] })
    },
  })
}

export function useStopRun() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (runId: string) => api.post<RunObject>(`/runs/${runId}/stop`),
    onSuccess: (_data, runId) => {
      qc.invalidateQueries({ queryKey: ["runs"] })
      qc.invalidateQueries({ queryKey: ["run", runId] })
    },
  })
}

// ---------------------------------------------------------------------------
// Queue
// ---------------------------------------------------------------------------

export function useQueueStats(vertical?: string) {
  return useQuery({
    queryKey: ["queue-stats", vertical ?? "all"],
    queryFn: () => api.get<ItemsOnly<QueueStatItem>>("/queue/stats", { vertical }),
    refetchInterval: POLL_MS.queue,
  })
}

export function useQueueItems(filters: {
  state?: QueueState
  vertical?: string
  source_name?: string
  page?: number
  page_size?: number
}) {
  return useQuery({
    queryKey: ["queue-items", filters],
    queryFn: () => api.get<Paginated<QueueItem>>("/queue/items", filters),
    refetchInterval: POLL_MS.queue,
  })
}

export function useRetryQueue() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { vertical?: string; source_name?: string }) =>
      api.post<{ requeued: number }>("/queue/retry", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["queue-stats"] })
      qc.invalidateQueries({ queryKey: ["queue-items"] })
    },
  })
}

// ---------------------------------------------------------------------------
// LLM
// ---------------------------------------------------------------------------

export function useLlmChain() {
  return useQuery({
    queryKey: ["llm-chain"],
    queryFn: () => api.get<LLMChainResponse>("/llm/chain"),
    refetchInterval: POLL_MS.llm,
  })
}

export function useLlmRungCounters(runId?: string) {
  return useQuery({
    queryKey: ["llm-rung-counters", runId ?? "all"],
    queryFn: () => api.get<ItemsOnly<LLMRungCounter>>("/llm/rung-counters", { run_id: runId }),
    refetchInterval: POLL_MS.llm,
  })
}

export function useLlmStats(runId?: string) {
  return useQuery({
    queryKey: ["llm-stats", runId ?? "all"],
    queryFn: () => api.get<ItemsOnly<LLMStat>>("/llm/stats", { run_id: runId }),
    refetchInterval: POLL_MS.llm,
  })
}

// ---------------------------------------------------------------------------
// Records (the six explore tabs, five of which are these category endpoints)
// ---------------------------------------------------------------------------

export type RecordFilters = {
  page?: number
  page_size?: number
  q?: string
  source?: string
  since?: string
  date_confidence?: string
  pricing_source?: string
  sort?: string
}

export function useRecords<T>(category: RecordCategory, filters: RecordFilters) {
  return useQuery({
    queryKey: ["records", category, filters],
    queryFn: () => api.get<Paginated<T> & { note?: string }>(`/records/${category}`, filters),
  })
}

// ---------------------------------------------------------------------------
// Entity mapping log
// ---------------------------------------------------------------------------

export type EntityMappingFilters = {
  method?: ResolutionMethod
  q?: string
  run_id?: string
  min_confidence?: number
  max_confidence?: number
  page?: number
  page_size?: number
}

export function useEntityMappings(filters: EntityMappingFilters) {
  return useQuery({
    queryKey: ["entity-mappings", filters],
    queryFn: () => api.get<Paginated<EntityMappingRow>>("/entity-mappings", filters),
  })
}

// ---------------------------------------------------------------------------
// Incidents
// ---------------------------------------------------------------------------

export function useIncidents(filters: { vertical?: string; source_name?: string; page?: number; page_size?: number }) {
  return useQuery({
    queryKey: ["incidents", filters],
    queryFn: () => api.get<Paginated<Incident>>("/incidents", filters),
  })
}

// ---------------------------------------------------------------------------
// Quarantine
// ---------------------------------------------------------------------------

export function useQuarantineSummary() {
  return useQuery({
    queryKey: ["quarantine-summary"],
    queryFn: () => api.get<ItemsOnly<QuarantineSummaryRow>>("/quarantine/summary"),
    refetchInterval: POLL_MS.queue,
  })
}

export function useQuarantineItems(filters: {
  reason?: QuarantineReason
  vertical?: string
  source_name?: string
  intended_record_type?: string
  page?: number
  page_size?: number
}) {
  return useQuery({
    queryKey: ["quarantine-items", filters],
    queryFn: () => api.get<Paginated<QuarantineItem>>("/quarantine", filters),
  })
}

// ---------------------------------------------------------------------------
// Export
// ---------------------------------------------------------------------------

export function useStartExport() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (targets: ExportTarget[]) => api.post<ExportJob>("/export", { targets }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["export"] }),
  })
}

export function useExport(exportId: string | undefined) {
  return useQuery({
    queryKey: ["export", exportId],
    queryFn: () => api.get<ExportJob>(`/export/${exportId}`),
    enabled: !!exportId,
    refetchInterval: (query) => {
      const data = query.state.data as ExportJob | undefined
      if (!data) return 1500
      return data.status === "running" ? 1500 : false
    },
  })
}

// Re-exported for pages that want to compose their own query with shared
// defaults without importing @tanstack/react-query types directly.
export type { UseQueryOptions }
