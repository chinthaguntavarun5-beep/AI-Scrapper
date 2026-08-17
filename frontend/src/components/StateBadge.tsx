import { cn } from "@/lib/utils"
import type { RunStatus, SourceState } from "@/lib/types"

const SOURCE_TONE: Record<SourceState, string> = {
  idle: "bg-muted text-muted-foreground border-border",
  running: "bg-blue-100 text-blue-800 border-blue-300 dark:bg-blue-950 dark:text-blue-300 dark:border-blue-800",
  blocked: "bg-red-100 text-red-800 border-red-300 dark:bg-red-950 dark:text-red-300 dark:border-red-800",
  failed: "bg-red-100 text-red-800 border-red-300 dark:bg-red-950 dark:text-red-300 dark:border-red-800",
  done: "bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950 dark:text-emerald-300 dark:border-emerald-800",
}

export function SourceStateBadge({ state }: { state: SourceState | string }) {
  const tone = SOURCE_TONE[state as SourceState] ?? "bg-muted text-muted-foreground border-border"
  return (
    <span className={cn("inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium capitalize", tone)}>
      {state}
    </span>
  )
}

const RUN_TONE: Record<RunStatus, string> = {
  starting: "bg-blue-100 text-blue-800 border-blue-300 dark:bg-blue-950 dark:text-blue-300 dark:border-blue-800",
  running: "bg-blue-100 text-blue-800 border-blue-300 dark:bg-blue-950 dark:text-blue-300 dark:border-blue-800",
  stopping: "bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950 dark:text-amber-300 dark:border-amber-800",
  completed: "bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950 dark:text-emerald-300 dark:border-emerald-800",
  failed: "bg-red-100 text-red-800 border-red-300 dark:bg-red-950 dark:text-red-300 dark:border-red-800",
  stopped: "bg-muted text-muted-foreground border-border",
}

export function RunStatusBadge({ status }: { status: RunStatus | string }) {
  const tone = RUN_TONE[status as RunStatus] ?? "bg-muted text-muted-foreground border-border"
  return (
    <span className={cn("inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium capitalize", tone)}>
      {status}
    </span>
  )
}
