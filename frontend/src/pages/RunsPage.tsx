import { useState } from "react"
import { Link } from "react-router-dom"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { RunStatusBadge } from "@/components/StateBadge"
import { EmptyState } from "@/components/EmptyState"
import { Skeleton } from "@/components/ui/skeleton"
import { FilterBar, FilterField } from "@/components/FilterBar"
import { useRuns } from "@/lib/queries"
import { durationBetween, formatEpochSeconds } from "@/lib/format"
import { VERTICALS } from "@/lib/verticals"

export function RunsPage() {
  const [vertical, setVertical] = useState<string>("all")
  const { data, isLoading, isError } = useRuns({ vertical: vertical === "all" ? undefined : vertical, limit: 100 })

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-lg font-semibold">Run history</h1>

      <FilterBar>
        <FilterField label="vertical">
          <Select value={vertical} onValueChange={setVertical}>
            <SelectTrigger className="h-8 w-44">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">all</SelectItem>
              {VERTICALS.map((v) => (
                <SelectItem key={v.vertical} value={v.vertical}>
                  {v.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </FilterField>
      </FilterBar>

      {isLoading && <Skeleton className="h-64 w-full" />}
      {isError && <EmptyState title="Could not load runs" description="GET /api/runs failed." />}
      {!isLoading && !isError && (data?.items.length ?? 0) === 0 && (
        <EmptyState title="No runs yet" description="Start a phase from the Dashboard to see history here." />
      )}
      {!isLoading && !isError && (data?.items.length ?? 0) > 0 && (
        <div className="overflow-x-auto rounded-md border border-border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>vertical</TableHead>
                <TableHead>phase</TableHead>
                <TableHead>status</TableHead>
                <TableHead>started</TableHead>
                <TableHead>duration</TableHead>
                <TableHead>run_id</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data!.items.map((run) => (
                <TableRow key={run.run_id} className="hover:bg-muted/50">
                  <TableCell className="capitalize">
                    <Link to={`/runs/${run.run_id}`} className="font-medium underline underline-offset-2">
                      {run.vertical}
                    </Link>
                  </TableCell>
                  <TableCell>{run.phase}</TableCell>
                  <TableCell>
                    <RunStatusBadge status={run.status} />
                  </TableCell>
                  <TableCell className="text-xs">{formatEpochSeconds(run.started_at)}</TableCell>
                  <TableCell className="text-xs tabular-nums">
                    {durationBetween(run.started_at, run.ended_at)}
                  </TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground">{run.run_id}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  )
}
