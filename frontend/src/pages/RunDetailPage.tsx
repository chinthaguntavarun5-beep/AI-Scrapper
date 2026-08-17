import { useParams, Link } from "react-router-dom"
import { toast } from "sonner"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { EmptyState } from "@/components/EmptyState"
import { RunStatusBadge, SourceStateBadge } from "@/components/StateBadge"
import { RunControlButton } from "@/components/RunControlButton"
import { LiveLogConsole } from "@/components/LiveLogConsole"
import { ProviderChainPanel } from "@/components/ProviderChainPanel"
import { useRun, useSources, useQueueItems, useRetryQueue } from "@/lib/queries"
import { durationBetween, formatEpochSeconds, formatNumber } from "@/lib/format"
import { ApiError } from "@/lib/api"
import { VERTICALS } from "@/lib/verticals"

export function RunDetailPage() {
  const { runId } = useParams<{ runId: string }>()
  const { data: run, isLoading, isError } = useRun(runId)
  const vertical = run?.vertical
  const sources = useSources(vertical)
  const failedQueue = useQueueItems({ state: "failed", vertical, page_size: 100 })
  const retry = useRetryQueue()

  if (isLoading) return <Skeleton className="h-96 w-full" />
  if (isError || !run) {
    return <EmptyState title="Run not found" description={`Could not load run ${runId}.`} />
  }

  const def = VERTICALS.find((v) => v.vertical === run.vertical)

  const handleRequeueAll = () => {
    retry.mutate(
      { vertical: run.vertical },
      {
        onSuccess: (res) => toast.success(`Requeued ${res.requeued} item(s)`),
        onError: (err) => {
          const message = err instanceof ApiError ? err.message : "requeue failed"
          toast.error("Requeue failed", { description: message })
        },
      },
    )
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-center justify-between">
        <div>
          <Link to="/runs" className="text-xs text-muted-foreground underline underline-offset-2">
            ← all runs
          </Link>
          <h1 className="text-lg font-semibold capitalize">
            {run.vertical} <span className="font-mono text-sm text-muted-foreground">({run.phase})</span>
          </h1>
        </div>
        <div className="flex items-center gap-2">
          <RunStatusBadge status={run.status} />
          {def && <RunControlButton def={def} latestRun={run} />}
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Timeline</CardTitle>
        </CardHeader>
        <CardContent className="grid grid-cols-4 gap-4 text-sm">
          <div>
            <p className="text-xs text-muted-foreground">run_id</p>
            <p className="break-all font-mono text-xs">{run.run_id}</p>
          </div>
          <div>
            <p className="text-xs text-muted-foreground">started</p>
            <p>{formatEpochSeconds(run.started_at)}</p>
          </div>
          <div>
            <p className="text-xs text-muted-foreground">ended</p>
            <p>{formatEpochSeconds(run.ended_at)}</p>
          </div>
          <div>
            <p className="text-xs text-muted-foreground">duration</p>
            <p className="tabular-nums">{durationBetween(run.started_at, run.ended_at)}</p>
          </div>
          {run.error && (
            <div className="col-span-4 rounded bg-destructive/10 p-2 text-xs text-destructive">{run.error}</div>
          )}
          {run.result && (
            <div className="col-span-4">
              <p className="mb-1 text-xs text-muted-foreground">result</p>
              <pre className="overflow-auto rounded bg-muted p-2 font-mono text-xs">
                {JSON.stringify(run.result, null, 2)}
              </pre>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Per-source breakdown ({run.vertical})</CardTitle>
        </CardHeader>
        <CardContent>
          {sources.isLoading && <Skeleton className="h-32 w-full" />}
          {sources.isError && <EmptyState title="Could not load source status" />}
          {sources.data && sources.data.items.length === 0 && (
            <EmptyState title="No sources configured for this vertical" />
          )}
          {sources.data && sources.data.items.length > 0 && (
            <div className="overflow-x-auto rounded-md border border-border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>source</TableHead>
                    <TableHead>state</TableHead>
                    <TableHead>discovered</TableHead>
                    <TableHead>extracted</TableHead>
                    <TableHead>dropped (24h)</TableHead>
                    <TableHead>deduped</TableHead>
                    <TableHead>last error</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {sources.data.items.map((s) => (
                    <TableRow key={s.source_name}>
                      <TableCell className="font-medium">{s.source_name}</TableCell>
                      <TableCell>
                        <SourceStateBadge state={s.state} />
                      </TableCell>
                      <TableCell className="tabular-nums">{formatNumber(s.last_run_items_discovered)}</TableCell>
                      <TableCell className="tabular-nums">{formatNumber(s.last_run_items_extracted)}</TableCell>
                      <TableCell className="tabular-nums">{formatNumber(s.last_run_items_dropped_stale)}</TableCell>
                      <TableCell className="tabular-nums">{formatNumber(s.last_run_items_deduped)}</TableCell>
                      <TableCell className="max-w-[220px] text-xs text-destructive">{s.last_error ?? "—"}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">LLM chain (this run)</CardTitle>
        </CardHeader>
        <CardContent>
          <ProviderChainPanel runId={run.run_id} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <CardTitle className="text-base">Failed queue items ({run.vertical})</CardTitle>
          <Button
            size="sm"
            variant="outline"
            disabled={retry.isPending || (failedQueue.data?.total ?? 0) === 0}
            onClick={handleRequeueAll}
          >
            Requeue all failed
          </Button>
        </CardHeader>
        <CardContent>
          {failedQueue.isLoading && <Skeleton className="h-32 w-full" />}
          {failedQueue.isError && <EmptyState title="Could not load queue items" />}
          {failedQueue.data && failedQueue.data.items.length === 0 && (
            <EmptyState title="No failed items" description="Nothing in the failed state for this vertical." />
          )}
          {failedQueue.data && failedQueue.data.items.length > 0 && (
            <div className="overflow-x-auto rounded-md border border-border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>source</TableHead>
                    <TableHead>url</TableHead>
                    <TableHead>attempts</TableHead>
                    <TableHead>last error</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {failedQueue.data.items.map((item) => (
                    <TableRow key={item.id}>
                      <TableCell>{item.source_name}</TableCell>
                      <TableCell className="max-w-[320px] truncate text-xs">{item.url}</TableCell>
                      <TableCell className="tabular-nums">
                        {item.attempts}/{item.max_attempts}
                      </TableCell>
                      <TableCell className="max-w-[280px] text-xs text-destructive">
                        {item.last_error ?? "—"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Log stream (best-effort scoped to this run)</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
          <p className="rounded bg-amber-50 p-2 text-xs text-amber-800 dark:bg-amber-950 dark:text-amber-300">
            Per-run scoping is best-effort keyword matching against each log line's logger/message text (the
            backend does not stamp run_id on every log line). If two runs of different verticals overlap, this
            stream is not perfectly hermetic — cross-check against the global Dashboard log if in doubt.
          </p>
          <LiveLogConsole streamUrl={`/api/runs/${run.run_id}/events`} />
        </CardContent>
      </Card>
    </div>
  )
}
