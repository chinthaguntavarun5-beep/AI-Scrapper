import { useState } from "react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Table, TableBody, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { EmptyState } from "@/components/EmptyState"
import { FilterBar, FilterField } from "@/components/FilterBar"
import { SourceStatusRow } from "@/components/SourceStatusRow"
import { IncidentCard } from "@/components/IncidentCard"
import { useSources, useIncidents } from "@/lib/queries"
import { VERTICALS } from "@/lib/verticals"

export function SourcesPage() {
  const [vertical, setVertical] = useState<string>("all")
  const sources = useSources(vertical === "all" ? undefined : vertical)
  const incidents = useIncidents({ vertical: vertical === "all" ? undefined : vertical, page_size: 25 })

  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-lg font-semibold">Sources</h1>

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

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Per-source status</CardTitle>
        </CardHeader>
        <CardContent>
          {sources.isLoading && <Skeleton className="h-64 w-full" />}
          {sources.isError && <EmptyState title="Could not load sources" description="GET /api/sources failed." />}
          {sources.data && sources.data.items.length === 0 && (
            <EmptyState title="No sources configured" />
          )}
          {sources.data && sources.data.items.length > 0 && (
            <div className="overflow-x-auto rounded-md border border-border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>source</TableHead>
                    <TableHead>vertical</TableHead>
                    <TableHead>state</TableHead>
                    <TableHead>discovered</TableHead>
                    <TableHead>extracted</TableHead>
                    <TableHead>dropped (24h)</TableHead>
                    <TableHead>deduped</TableHead>
                    <TableHead>last run</TableHead>
                    <TableHead>last error</TableHead>
                    <TableHead>notes</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {sources.data.items.map((s) => (
                    <SourceStatusRow key={`${s.source_name}-${s.vertical}`} row={s} />
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Recent block incidents (FR-68/AC-11)</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {incidents.isLoading && <Skeleton className="h-32 w-full" />}
          {incidents.isError && <EmptyState title="Could not load incidents" />}
          {incidents.data && incidents.data.items.length === 0 && (
            <EmptyState
              title="No block incidents recorded"
              description="No observed captcha/WAF/bot-block responses yet for this scope."
            />
          )}
          {incidents.data?.items.map((inc, i) => (
            <IncidentCard key={`${inc.source_name}-${inc.occurred_at}-${i}`} incident={inc} />
          ))}
        </CardContent>
      </Card>
    </div>
  )
}
