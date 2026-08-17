import { toast } from "sonner"
import { useQueueStats, useRetryQueue } from "@/lib/queries"
import { Skeleton } from "@/components/ui/skeleton"
import { EmptyState } from "@/components/EmptyState"
import { Button } from "@/components/ui/button"
import { formatNumber } from "@/lib/format"
import { ApiError } from "@/lib/api"
import type { QueueState } from "@/lib/types"

const STATE_ORDER: QueueState[] = ["pending", "in_progress", "done", "failed"]
const STATE_COLOR: Record<QueueState, string> = {
  pending: "bg-slate-400",
  in_progress: "bg-blue-500",
  done: "bg-emerald-500",
  failed: "bg-red-500",
}

// F-8: work-queue depth by state, per vertical, with leased-but-expired
// shown as its own figure (never folded into in_progress), plus the one
// permitted operator mutation — requeue of failed items (OQ-7).
export function QueueDepthChart({ vertical }: { vertical?: string }) {
  const { data, isLoading, isError } = useQueueStats(vertical)
  const retry = useRetryQueue()

  if (isLoading) return <Skeleton className="h-40 w-full" />
  if (isError || !data) {
    return <EmptyState title="Could not load queue stats" description="GET /api/queue/stats failed." />
  }
  if (data.items.length === 0) {
    return <EmptyState title="Queue is empty" description="No work_queue rows exist yet for this scope." />
  }

  const byVertical = new Map<string, { states: Record<string, number>; leaseExpired: number }>()
  for (const row of data.items) {
    const entry = byVertical.get(row.vertical) ?? { states: {}, leaseExpired: 0 }
    entry.states[row.state] = row.n
    entry.leaseExpired += row.n_lease_expired
    byVertical.set(row.vertical, entry)
  }

  const handleRequeue = (v: string) => {
    retry.mutate(
      { vertical: v },
      {
        onSuccess: (res) => toast.success(`Requeued ${res.requeued} item(s) for ${v}`),
        onError: (err) => {
          const message = err instanceof ApiError ? err.message : "requeue failed"
          toast.error(`Could not requeue ${v}`, { description: message })
        },
      },
    )
  }

  return (
    <div className="flex flex-col gap-3">
      {Array.from(byVertical.entries()).map(([v, entry]) => {
        const total = STATE_ORDER.reduce((s, st) => s + (entry.states[st] ?? 0), 0)
        return (
          <div key={v} className="flex flex-col gap-1.5 rounded-md border border-border p-2.5">
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium capitalize">{v}</span>
              <Button
                size="sm"
                variant="outline"
                disabled={retry.isPending || (entry.states.failed ?? 0) === 0}
                onClick={() => handleRequeue(v)}
              >
                Requeue failed ({formatNumber(entry.states.failed ?? 0)})
              </Button>
            </div>
            <div className="flex h-3 w-full overflow-hidden rounded-full bg-muted">
              {STATE_ORDER.map((st) => {
                const n = entry.states[st] ?? 0
                const pct = total > 0 ? (n / total) * 100 : 0
                return (
                  <div
                    key={st}
                    className={STATE_COLOR[st]}
                    style={{ width: `${pct}%` }}
                    title={`${st}: ${n}`}
                  />
                )
              })}
            </div>
            <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-muted-foreground">
              {STATE_ORDER.map((st) => (
                <span key={st}>
                  {st}: {formatNumber(entry.states[st] ?? 0)}
                </span>
              ))}
              <span className={entry.leaseExpired > 0 ? "font-medium text-amber-600 dark:text-amber-400" : undefined}>
                lease expired: {formatNumber(entry.leaseExpired)}
              </span>
            </div>
          </div>
        )
      })}
    </div>
  )
}
