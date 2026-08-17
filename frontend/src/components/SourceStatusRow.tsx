import { TableCell, TableRow } from "@/components/ui/table"
import { Badge } from "@/components/ui/badge"
import { SourceStateBadge } from "@/components/StateBadge"
import { formatNumber, relativeFromIso } from "@/lib/format"
import type { SourceStatus } from "@/lib/types"

const CREDENTIAL_HINT: Record<string, string> = {
  producthunt: "PRODUCT_HUNT_TOKEN",
  product_hunt: "PRODUCT_HUNT_TOKEN",
  github: "GITHUB_TOKEN (optional — works unauthenticated at 60 req/hr)",
}

// F-6: one row per configured source. Zero-yield, blocked, and never-run
// sources are rendered exactly like any other — no dimming, no hiding, no
// default filter that excludes them. "0" is a result the row must state
// plainly.
export function SourceStatusRow({ row }: { row: SourceStatus }) {
  const neverRan = row.last_run_at === null
  const credentialHint = Object.entries(CREDENTIAL_HINT).find(([key]) =>
    row.source_name.toLowerCase().includes(key),
  )?.[1]

  return (
    <TableRow>
      <TableCell className="font-medium">{row.source_name}</TableCell>
      <TableCell className="capitalize">{row.vertical}</TableCell>
      <TableCell>
        <SourceStateBadge state={row.state} />
      </TableCell>
      <TableCell className="tabular-nums">{formatNumber(row.last_run_items_discovered)}</TableCell>
      <TableCell className="tabular-nums">{formatNumber(row.last_run_items_extracted)}</TableCell>
      <TableCell className="tabular-nums">{formatNumber(row.last_run_items_dropped_stale)}</TableCell>
      <TableCell className="tabular-nums">{formatNumber(row.last_run_items_deduped)}</TableCell>
      <TableCell className="text-xs text-muted-foreground">
        {neverRan ? (
          <span className="font-medium text-muted-foreground">never ran</span>
        ) : (
          relativeFromIso(row.last_run_at)
        )}
      </TableCell>
      <TableCell className="max-w-[220px] text-xs text-destructive">
        {row.last_error ? row.last_error : "—"}
      </TableCell>
      <TableCell className="text-xs">
        {row.robots_posture?.override && (
          <Badge variant="outline" className="mb-1 block w-fit">
            robots override: {row.robots_posture.host}
          </Badge>
        )}
        {row.enabled === 0 && credentialHint && (
          <span className="text-amber-600 dark:text-amber-400">skipped — missing {credentialHint}</span>
        )}
      </TableCell>
    </TableRow>
  )
}
