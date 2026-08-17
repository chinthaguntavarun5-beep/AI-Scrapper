import { Link } from "react-router-dom"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { RunStatusBadge } from "@/components/StateBadge"
import { RunControlButton } from "@/components/RunControlButton"
import { useRuns } from "@/lib/queries"
import { relativeFromIso } from "@/lib/format"
import type { VerticalDef } from "@/lib/verticals"

export function PhaseCard({ def }: { def: VerticalDef }) {
  const { data, isLoading, isError } = useRuns({ vertical: def.vertical, limit: 5 })
  const latest = data?.items?.[0]

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-2 space-y-0 pb-2">
        <div>
          <CardTitle className="text-base">{def.label}</CardTitle>
          <CardDescription>{def.phase}</CardDescription>
        </div>
        {isLoading ? null : latest ? <RunStatusBadge status={latest.status} /> : (
          <Badge variant="outline">never run</Badge>
        )}
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="flex items-center justify-between text-xs text-muted-foreground">
          <span>
            {latest?.started_at
              ? `started ${relativeFromIso(new Date(latest.started_at * 1000).toISOString())}`
              : "no runs yet"}
          </span>
          <Link to="/runs" className="underline underline-offset-2 hover:text-foreground">
            history
          </Link>
        </div>

        {latest?.result && Object.keys(latest.result).length > 0 && (
          <div className="flex flex-wrap gap-1">
            {Object.entries(latest.result).map(([k, v]) => (
              <Badge key={k} variant="outline" className="font-mono text-[10px]">
                {k}: {String(v)}
              </Badge>
            ))}
          </div>
        )}

        {latest?.error && (
          <p className="rounded bg-destructive/10 p-1.5 text-xs text-destructive">{latest.error}</p>
        )}

        {isError && <p className="text-xs text-destructive">could not load run status</p>}

        <RunControlButton def={def} latestRun={latest} />
      </CardContent>
    </Card>
  )
}
