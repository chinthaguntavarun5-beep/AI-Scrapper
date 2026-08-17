import { useState } from "react"
import { toast } from "sonner"
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Skeleton } from "@/components/ui/skeleton"
import { useConfig, useExport, useStartExport } from "@/lib/queries"
import { formatEpochSeconds } from "@/lib/format"
import { ApiError } from "@/lib/api"
import type { ExportTarget } from "@/lib/types"
import { CheckCircle2, CircleAlert, Loader2 } from "lucide-react"

const ALL_TARGETS: { value: ExportTarget; label: string; credentialFree: boolean }[] = [
  { value: "csv", label: "CSV", credentialFree: true },
  { value: "xlsx", label: "XLSX", credentialFree: true },
  { value: "sheets", label: "Google Sheets (6 tabs)", credentialFree: false },
]

export function ExportPage() {
  const [targets, setTargets] = useState<ExportTarget[]>(["csv", "xlsx"])
  const [exportId, setExportId] = useState<string | undefined>(undefined)

  const config = useConfig()
  const startExport = useStartExport()
  const exportStatus = useExport(exportId)

  const toggle = (t: ExportTarget) => {
    setTargets((prev) => (prev.includes(t) ? prev.filter((x) => x !== t) : [...prev, t]))
  }

  const handleRun = () => {
    if (targets.length === 0) return
    startExport.mutate(targets, {
      onSuccess: (job) => {
        setExportId(job.export_id)
        toast.success("Export started", { description: job.export_id })
      },
      onError: (err) => {
        const message = err instanceof ApiError ? err.message : "export failed to start"
        toast.error("Could not start export", { description: message })
      },
    })
  }

  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-lg font-semibold">Export</h1>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Trigger export</CardTitle>
          <CardDescription>
            CSV/XLSX never require credentials and are idempotent to re-run (FR-71/FR-74). Both paths share
            one mapping (<code className="font-mono text-xs">export/mapping.py</code>), so the News excerpt
            truncation (FR-100) applies identically regardless of target (FR-72).
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-col gap-2">
            {ALL_TARGETS.map((t) => {
              const sheetsUnconfigured = t.value === "sheets" && config.data && !config.data.sheets_export_active
              return (
                <div key={t.value} className="flex items-center gap-2">
                  <Checkbox
                    id={`target-${t.value}`}
                    checked={targets.includes(t.value)}
                    onCheckedChange={() => toggle(t.value)}
                  />
                  <Label htmlFor={`target-${t.value}`} className="flex items-center gap-2 font-normal">
                    {t.label}
                    {t.credentialFree ? (
                      <Badge variant="secondary" className="text-[10px]">no credentials required</Badge>
                    ) : sheetsUnconfigured ? (
                      <Badge variant="outline" className="text-[10px] text-amber-600 dark:text-amber-400">
                        unverified — GOOGLE_SERVICE_ACCOUNT_JSON / GOOGLE_SHEET_ID not configured
                      </Badge>
                    ) : (
                      <Badge variant="secondary" className="text-[10px]">configured</Badge>
                    )}
                  </Label>
                </div>
              )
            })}
          </div>
          <div>
            <Button onClick={handleRun} disabled={targets.length === 0 || startExport.isPending}>
              {startExport.isPending ? (
                <>
                  <Loader2 className="size-3.5 animate-spin" /> Starting…
                </>
              ) : (
                "Run export"
              )}
            </Button>
          </div>
        </CardContent>
      </Card>

      {exportId && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Export status</CardTitle>
            <CardDescription className="font-mono text-xs">{exportId}</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            {exportStatus.isLoading && <Skeleton className="h-24 w-full" />}
            {exportStatus.data && (
              <>
                <div className="flex items-center gap-2 text-sm">
                  <StatusIcon status={exportStatus.data.status} />
                  <span className="font-medium capitalize">{exportStatus.data.status.replaceAll("_", " ")}</span>
                  <span className="text-xs text-muted-foreground">
                    started {formatEpochSeconds(exportStatus.data.started_at)}
                    {exportStatus.data.ended_at ? ` · ended ${formatEpochSeconds(exportStatus.data.ended_at)}` : ""}
                  </span>
                </div>

                <div className="grid grid-cols-3 gap-3">
                  {exportStatus.data.targets.map((t) => {
                    const result = exportStatus.data!.results[t]
                    const err = exportStatus.data!.errors[t]
                    return (
                      <div key={t} className="rounded-md border border-border p-3">
                        <p className="mb-1 font-medium uppercase">{t}</p>
                        {err ? (
                          <p className="flex items-start gap-1 text-xs text-destructive">
                            <CircleAlert className="mt-0.5 size-3.5 shrink-0" /> {err}
                          </p>
                        ) : result ? (
                          <pre className="max-h-32 overflow-auto whitespace-pre-wrap break-all font-mono text-[10px] text-muted-foreground">
                            {JSON.stringify(result, null, 2)}
                          </pre>
                        ) : (
                          <p className="text-xs text-muted-foreground">running…</p>
                        )}
                      </div>
                    )
                  })}
                </div>
              </>
            )}
            {exportStatus.isError && <p className="text-sm text-destructive">could not load export status</p>}
          </CardContent>
        </Card>
      )}
    </div>
  )
}

function StatusIcon({ status }: { status: string }) {
  if (status === "running") return <Loader2 className="size-4 animate-spin text-blue-600" />
  if (status === "completed") return <CheckCircle2 className="size-4 text-emerald-600" />
  if (status === "completed_with_errors") return <CircleAlert className="size-4 text-amber-600" />
  return <CircleAlert className="size-4 text-destructive" />
}
