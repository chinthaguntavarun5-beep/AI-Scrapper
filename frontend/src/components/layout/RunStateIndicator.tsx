import { Link } from "react-router-dom"
import { useRuns } from "@/lib/queries"
import { cn } from "@/lib/utils"
import { Loader2 } from "lucide-react"

// FR-75: current run state must be visible from every route. Lives in
// AppShell's header so it renders on every page regardless of which view is
// mounted.
export function RunStateIndicator() {
  const { data, isError } = useRuns({ limit: 50 })
  if (isError) return null

  const active = (data?.items ?? []).filter((r) =>
    ["starting", "running", "stopping"].includes(r.status),
  )

  if (active.length === 0) {
    return (
      <Link
        to="/runs"
        className="inline-flex items-center gap-1.5 rounded-full border border-border px-2.5 py-1 text-xs text-muted-foreground hover:bg-muted"
      >
        <span className="size-1.5 rounded-full bg-muted-foreground" />
        no active runs
      </Link>
    )
  }

  return (
    <Link
      to="/runs"
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border border-blue-300 bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-800",
        "dark:border-blue-800 dark:bg-blue-950 dark:text-blue-300",
      )}
    >
      <Loader2 className="size-3 animate-spin" />
      {active.length} run{active.length === 1 ? "" : "s"} active: {active.map((r) => r.vertical).join(", ")}
    </Link>
  )
}
