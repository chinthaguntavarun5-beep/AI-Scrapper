import { useMemo, useState } from "react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { EmptyState } from "@/components/EmptyState"
import { FilterBar, FilterField } from "@/components/FilterBar"
import { MethodBadge } from "@/components/ConfidenceBadge"
import { useEntityMappings } from "@/lib/queries"
import { formatNumber } from "@/lib/format"
import type { ResolutionMethod } from "@/lib/types"

const BUCKETS = Array.from({ length: 10 }, (_, i) => i / 10) // 0.0..0.9

export function EntitiesPage() {
  const [method, setMethod] = useState<string>("all")
  const [unresolvedOnly, setUnresolvedOnly] = useState(false)

  const effectiveMethod = unresolvedOnly ? "unresolved" : method === "all" ? undefined : (method as ResolutionMethod)

  const { data, isLoading, isError } = useEntityMappings({
    method: effectiveMethod,
    page: 1,
    page_size: 200,
  })

  const rows = data?.items ?? []

  const histogram = useMemo(() => {
    const counts = BUCKETS.map(() => 0)
    for (const r of rows) {
      const idx = Math.min(9, Math.floor(r.confidence * 10))
      counts[idx] += 1
    }
    return counts
  }, [rows])

  const canonicalGroups = useMemo(() => {
    const map = new Map<string, { count: number; aliases: Set<string>; methods: Set<string> }>()
    for (const r of rows) {
      if (!r.canonical_name) continue
      const entry = map.get(r.canonical_name) ?? { count: 0, aliases: new Set(), methods: new Set() }
      entry.count += 1
      entry.aliases.add(r.raw_string)
      entry.methods.add(r.method)
      map.set(r.canonical_name, entry)
    }
    return Array.from(map.entries()).sort((a, b) => b[1].count - a[1].count)
  }, [rows])

  const maxHist = Math.max(...histogram, 1)

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-lg font-semibold">Entities</h1>
      <p className="max-w-2xl text-sm text-muted-foreground">
        Derived from <code className="font-mono text-xs">GET /api/entity-mappings</code> (most recent 200
        decisions matching the current filter) — the canonical list and histogram below are a client-side
        aggregation of that page, not a separate backend endpoint.
      </p>

      <FilterBar>
        <FilterField label="method">
          <Select value={method} onValueChange={setMethod} disabled={unresolvedOnly}>
            <SelectTrigger className="h-8 w-40">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">all</SelectItem>
              <SelectItem value="exact">exact</SelectItem>
              <SelectItem value="fuzzy">fuzzy</SelectItem>
              <SelectItem value="unresolved">unresolved</SelectItem>
            </SelectContent>
          </Select>
        </FilterField>
        <FilterField label="unresolved only">
          <Button
            size="sm"
            variant={unresolvedOnly ? "default" : "outline"}
            onClick={() => setUnresolvedOnly((v) => !v)}
          >
            {unresolvedOnly ? "showing unresolved only" : "show unresolved only"}
          </Button>
        </FilterField>
      </FilterBar>

      {isLoading && <Skeleton className="h-64 w-full" />}
      {isError && <EmptyState title="Could not load entity mappings" />}

      {!isLoading && !isError && (
        <div className="grid grid-cols-2 gap-4">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Confidence histogram ({rows.length} decisions)</CardTitle>
            </CardHeader>
            <CardContent>
              {rows.length === 0 ? (
                <EmptyState title="No decisions in this filter" />
              ) : (
                <div className="flex h-40 items-end gap-1">
                  {histogram.map((count, i) => (
                    <div key={i} className="flex flex-1 flex-col items-center gap-1">
                      <div
                        className="w-full rounded-t bg-primary"
                        style={{ height: `${(count / maxHist) * 100}%`, minHeight: count > 0 ? 2 : 0 }}
                        title={`${BUCKETS[i].toFixed(1)}–${(BUCKETS[i] + 0.1).toFixed(1)}: ${count}`}
                      />
                      <span className="text-[9px] text-muted-foreground">{BUCKETS[i].toFixed(1)}</span>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Canonical entity list ({canonicalGroups.length})</CardTitle>
            </CardHeader>
            <CardContent className="max-h-72 overflow-y-auto">
              {canonicalGroups.length === 0 ? (
                <EmptyState title="No resolved canonical entities in this filter" />
              ) : (
                <ul className="flex flex-col gap-2 text-sm">
                  {canonicalGroups.map(([name, entry]) => (
                    <li key={name} className="flex items-start justify-between gap-2 border-b border-border pb-1.5">
                      <div>
                        <p className="font-medium">{name}</p>
                        <p className="text-xs text-muted-foreground">
                          aliases: {Array.from(entry.aliases).join(", ")}
                        </p>
                      </div>
                      <div className="flex shrink-0 flex-col items-end gap-1">
                        <span className="text-xs tabular-nums text-muted-foreground">
                          {formatNumber(entry.count)}×
                        </span>
                        <div className="flex gap-1">
                          {Array.from(entry.methods).map((m) => (
                            <MethodBadge key={m} value={m} />
                          ))}
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
