import { useLlmChain, useLlmRungCounters } from "@/lib/queries"
import { Badge } from "@/components/ui/badge"
import { EmptyState } from "@/components/EmptyState"
import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"
import { ArrowDown } from "lucide-react"
import type { LLMRungCounter } from "@/lib/types"

interface AggregatedRung {
  attempts: number
  successes: number
  rate_limited_429: number
  context_overflow_413: number
  validation_rejected: number
  fell_through: number
}

function aggregate(rows: LLMRungCounter[], rungIndex: number): AggregatedRung {
  const forRung = rows.filter((r) => r.rung_index === rungIndex)
  return forRung.reduce<AggregatedRung>(
    (acc, r) => ({
      attempts: acc.attempts + (r.attempts ?? 0),
      successes: acc.successes + (r.successes ?? 0),
      rate_limited_429: acc.rate_limited_429 + (r.rate_limited_429 ?? 0),
      context_overflow_413: acc.context_overflow_413 + (r.context_overflow_413 ?? 0),
      validation_rejected: acc.validation_rejected + (r.validation_rejected ?? 0),
      fell_through: acc.fell_through + (r.fell_through ?? 0),
    }),
    { attempts: 0, successes: 0, rate_limited_429: 0, context_overflow_413: 0, validation_rejected: 0, fell_through: 0 },
  )
}

// F-7: the LLM fallback chain, in rung order, with live per-rung counters.
// A rung with attempts=0 but fell_through>0 downstream is exactly the
// "watch fall-through happening" moment the PRD calls out — the visual
// emphasis is on the fell_through count and the connecting arrow, not just
// a flat counter list.
export function ProviderChainPanel({ runId }: { runId?: string }) {
  const chain = useLlmChain()
  const counters = useLlmRungCounters(runId)

  if (chain.isLoading || counters.isLoading) {
    return <Skeleton className="h-48 w-full" />
  }
  if (chain.isError || !chain.data) {
    return <EmptyState title="Could not load the LLM chain" description="GET /api/llm/chain failed." />
  }
  if (chain.data.rungs.length === 0) {
    return <EmptyState title="No LLM chain configured" description="LLM_CHAIN is empty." />
  }

  const rows = counters.data?.items ?? []

  return (
    <div className="flex flex-col gap-0.5">
      {chain.data.rungs.map((rung, idx) => {
        const active = chain.data.rungs_active.includes(rung)
        const agg = aggregate(rows, idx)
        const maxBar = Math.max(agg.attempts, 1)
        return (
          <div key={rung}>
            <div
              className={cn(
                "flex flex-col gap-1.5 rounded-md border p-2.5",
                active ? "border-border bg-card" : "border-dashed border-border bg-muted/40 opacity-70",
              )}
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs font-semibold">
                    rung {idx + 1}: {rung}
                  </span>
                  {active ? (
                    <Badge variant="default">usable</Badge>
                  ) : (
                    <Badge variant="outline">no credential — skipped</Badge>
                  )}
                </div>
                <span className="text-xs text-muted-foreground">{agg.attempts} attempts</span>
              </div>
              <div className="flex h-2 w-full overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full bg-emerald-500"
                  style={{ width: `${(agg.successes / maxBar) * 100}%` }}
                  title={`${agg.successes} successes`}
                />
                <div
                  className="h-full bg-amber-500"
                  style={{ width: `${(agg.rate_limited_429 / maxBar) * 100}%` }}
                  title={`${agg.rate_limited_429} rate limited (429)`}
                />
                <div
                  className="h-full bg-orange-500"
                  style={{ width: `${(agg.context_overflow_413 / maxBar) * 100}%` }}
                  title={`${agg.context_overflow_413} context overflow (413)`}
                />
                <div
                  className="h-full bg-red-500"
                  style={{ width: `${(agg.validation_rejected / maxBar) * 100}%` }}
                  title={`${agg.validation_rejected} validation rejected`}
                />
              </div>
              <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-muted-foreground">
                <span>successes: {agg.successes}</span>
                <span className={agg.rate_limited_429 > 0 ? "font-medium text-amber-600 dark:text-amber-400" : undefined}>
                  429s: {agg.rate_limited_429}
                </span>
                <span className={agg.context_overflow_413 > 0 ? "font-medium text-orange-600 dark:text-orange-400" : undefined}>
                  413s: {agg.context_overflow_413}
                </span>
                <span>validation rejected: {agg.validation_rejected}</span>
                <span className={agg.fell_through > 0 ? "font-semibold text-red-600 dark:text-red-400" : undefined}>
                  fell through: {agg.fell_through}
                </span>
              </div>
            </div>
            {idx < chain.data.rungs.length - 1 && (
              <div className="flex justify-center py-0.5">
                <ArrowDown
                  className={cn(
                    "size-4",
                    agg.fell_through > 0 ? "text-red-500" : "text-muted-foreground/40",
                  )}
                />
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
