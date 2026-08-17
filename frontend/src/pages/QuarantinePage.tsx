import { useState } from "react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { Skeleton } from "@/components/ui/skeleton"
import { EmptyState } from "@/components/EmptyState"
import { FilterBar, FilterField } from "@/components/FilterBar"
import { DataTable, type DataTableColumn } from "@/components/DataTable"
import { RecordDetailDrawer, type DetailField } from "@/components/RecordDetailDrawer"
import { StatTile } from "@/components/StatTile"
import { useQuarantineSummary, useQuarantineItems } from "@/lib/queries"
import { formatIso, formatNumber } from "@/lib/format"
import type { QuarantineItem, QuarantineReason } from "@/lib/types"

const REASONS: { value: QuarantineReason; label: string }[] = [
  { value: "source_url_gate", label: "source_url gate (FR-1)" },
  { value: "freshness_24h", label: "freshness 24h (FR-36)" },
  { value: "duplicate", label: "duplicate (FR-37)" },
  { value: "schema_validation", label: "schema validation" },
  { value: "pricing_rule_missing", label: "pricing rule missing" },
  { value: "other", label: "other" },
]

export function QuarantinePage() {
  const [reason, setReason] = useState<string>("all")
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState<QuarantineItem | null>(null)

  const summary = useQuarantineSummary()
  const pageSize = 25
  const items = useQuarantineItems({
    reason: reason === "all" ? undefined : (reason as QuarantineReason),
    page,
    page_size: pageSize,
  })

  const totalByReason = new Map<string, number>()
  for (const row of summary.data?.items ?? []) {
    totalByReason.set(row.reason, (totalByReason.get(row.reason) ?? 0) + row.n)
  }
  const grandTotal = Array.from(totalByReason.values()).reduce((a, b) => a + b, 0)

  const columns: DataTableColumn<QuarantineItem>[] = [
    { key: "reason", header: "reason", render: (r) => <Badge variant="outline">{r.reason}</Badge> },
    { key: "intended_record_type", header: "intended type", render: (r) => r.intended_record_type },
    { key: "vertical", header: "vertical", render: (r) => r.vertical },
    { key: "source_name", header: "source", render: (r) => r.source_name },
    {
      key: "attempted_url",
      header: "attempted url",
      className: "max-w-[260px] truncate",
      render: (r) => r.attempted_url || <span className="italic text-muted-foreground">none captured</span>,
    },
    { key: "detail", header: "detail", className: "max-w-[260px] truncate", render: (r) => r.detail ?? "—" },
    { key: "quarantined_at", header: "quarantined at", render: (r) => formatIso(r.quarantined_at) },
  ]

  const detailFields = (row: QuarantineItem): DetailField[] => {
    let payload: unknown = row.payload
    try {
      payload = JSON.parse(row.payload)
    } catch {
      // leave as raw text
    }
    return [
      { label: "id", value: row.id },
      { label: "reason", value: row.reason },
      { label: "detail", value: row.detail ?? "—" },
      { label: "intended_record_type", value: row.intended_record_type },
      { label: "vertical", value: row.vertical },
      { label: "source_name", value: row.source_name },
      { label: "run_id", value: row.run_id ?? "—" },
      { label: "quarantined_at", value: formatIso(row.quarantined_at) },
      { label: "attempted payload", value: <pre className="whitespace-pre-wrap break-all">{JSON.stringify(payload, null, 2)}</pre> },
    ]
  }

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-lg font-semibold">Quarantine</h1>
        <p className="max-w-2xl text-sm text-muted-foreground">
          Records rejected by the source_url gate, the 24h freshness filter, or duplicate detection never
          reach a record table. They are captured here instead of being silently dropped — a populated
          quarantine (or a genuine zero) is evidence that these guards work (FR-82, NFR-26).
        </p>
      </div>

      {summary.isLoading && <Skeleton className="h-20 w-full" />}
      {summary.isError && <EmptyState title="Could not load quarantine summary" />}
      {summary.data && (
        <div className="grid grid-cols-4 gap-3">
          <StatTile label="total quarantined" value={formatNumber(grandTotal)} />
          {REASONS.map((r) => (
            <StatTile key={r.value} label={r.label} value={formatNumber(totalByReason.get(r.value) ?? 0)} />
          ))}
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Quarantined records</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <FilterBar>
            <FilterField label="reason">
              <Select
                value={reason}
                onValueChange={(v) => {
                  setReason(v)
                  setPage(1)
                }}
              >
                <SelectTrigger className="h-8 w-64">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">all</SelectItem>
                  {REASONS.map((r) => (
                    <SelectItem key={r.value} value={r.value}>
                      {r.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FilterField>
          </FilterBar>

          <DataTable
            columns={columns}
            rows={items.data?.items ?? []}
            rowKey={(r) => r.id}
            isLoading={items.isLoading}
            isError={items.isError}
            errorMessage={items.error?.message}
            page={page}
            pageSize={pageSize}
            total={items.data?.total ?? 0}
            totalPages={items.data?.total_pages ?? 0}
            onPageChange={setPage}
            onRowClick={setSelected}
            emptyTitle="0 quarantined for this filter"
            emptyDescription="A meaningful zero — no records were rejected under this reason in this scope."
          />
        </CardContent>
      </Card>

      {selected && (
        <RecordDetailDrawer
          open={!!selected}
          onOpenChange={(o) => !o && setSelected(null)}
          title={`Quarantined ${selected.intended_record_type} — ${selected.reason}`}
          sourceUrl={selected.attempted_url}
          sourceUrlLabel="attempted_url"
          fields={detailFields(selected)}
        />
      )}
    </div>
  )
}
