import { useMemo, useState } from "react"
import { useNavigate, useParams } from "react-router-dom"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Badge } from "@/components/ui/badge"
import { FilterBar, FilterField } from "@/components/FilterBar"
import { DataTable, type DataTableColumn } from "@/components/DataTable"
import { SourceUrlLink } from "@/components/SourceUrlLink"
import { RecordDetailDrawer, type DetailField } from "@/components/RecordDetailDrawer"
import { DateConfidenceBadge, MethodBadge, ConfidenceBadge } from "@/components/ConfidenceBadge"
import { useRecords, useEntityMappings, type RecordFilters, type EntityMappingFilters } from "@/lib/queries"
import { formatIso, formatNumber } from "@/lib/format"
import { EXPLORE_TABS, type ExploreSlug } from "@/lib/verticals"
import type {
  EntityMappingRow,
  JobRecord,
  NewsRecord,
  ProductRecord,
  RecordCategory,
  ResearchPaperRecord,
  ResolutionMethod,
  StartupRecord,
} from "@/lib/types"

export function ExplorePage() {
  const { category } = useParams<{ category: string }>()
  const navigate = useNavigate()
  const slug = (EXPLORE_TABS.find((t) => t.slug === category)?.slug ?? "startup") as ExploreSlug

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-lg font-semibold">Data explorer</h1>
      <Tabs value={slug} onValueChange={(v) => navigate(`/explore/${v}`)}>
        <TabsList>
          {EXPLORE_TABS.map((t) => (
            <TabsTrigger key={t.slug} value={t.slug}>
              {t.label}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      {slug === "entity-mappings" ? <EntityMappingTab /> : <CategoryTab slug={slug} />}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Generic fields-for-drawer builder
// ---------------------------------------------------------------------------

function toDetailFields(row: Record<string, unknown>, hide: string[] = []): DetailField[] {
  return Object.entries(row)
    .filter(([k]) => !hide.includes(k))
    .map(([k, v]) => ({
      label: k,
      value: v === null || v === undefined ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v),
    }))
}

// ---------------------------------------------------------------------------
// Category tabs (startup / product / research_paper / job / news)
// ---------------------------------------------------------------------------

function CategoryTab({ slug }: { slug: Exclude<ExploreSlug, "entity-mappings"> }) {
  const [page, setPage] = useState(1)
  const [q, setQ] = useState("")
  const [source, setSource] = useState("")
  const [since, setSince] = useState("")
  const [dateConfidence, setDateConfidence] = useState<string>("all")
  const [pricingSource, setPricingSource] = useState<string>("all")
  const [selected, setSelected] = useState<Record<string, unknown> | null>(null)

  const pageSize = 25
  const filters: RecordFilters = useMemo(
    () => ({
      page,
      page_size: pageSize,
      q: q || undefined,
      source: source || undefined,
      since: since ? new Date(since).toISOString() : undefined,
      date_confidence:
        (slug === "job" || slug === "news") && dateConfidence !== "all" ? dateConfidence : undefined,
      pricing_source: slug === "product" && pricingSource !== "all" ? pricingSource : undefined,
    }),
    [page, q, source, since, dateConfidence, pricingSource, slug],
  )

  const { data, isLoading, isError, error } = useRecords<Record<string, unknown>>(
    slug as RecordCategory,
    filters,
  )

  const columns = useMemo(() => buildColumns(slug), [slug])
  const urlKey = slug === "research_paper" ? "paper_url" : "source_url"

  const handleFilterChange = () => setPage(1)

  return (
    <div className="flex flex-col gap-3">
      <FilterBar>
        <FilterField label="search (q)">
          <Input
            className="h-8 w-56"
            placeholder="substring search"
            value={q}
            onChange={(e) => {
              setQ(e.target.value)
              handleFilterChange()
            }}
          />
        </FilterField>
        <FilterField label="source">
          <Input
            className="h-8 w-40"
            placeholder="exact source_name"
            value={source}
            onChange={(e) => {
              setSource(e.target.value)
              handleFilterChange()
            }}
          />
        </FilterField>
        <FilterField label="since">
          <Input
            className="h-8 w-40"
            type="date"
            value={since}
            onChange={(e) => {
              setSince(e.target.value)
              handleFilterChange()
            }}
          />
        </FilterField>
        {(slug === "job" || slug === "news") && (
          <FilterField label="date_confidence">
            <Select
              value={dateConfidence}
              onValueChange={(v) => {
                setDateConfidence(v)
                handleFilterChange()
              }}
            >
              <SelectTrigger className="h-8 w-40">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">all</SelectItem>
                <SelectItem value="confirmed">confirmed</SelectItem>
                <SelectItem value="heuristic">heuristic</SelectItem>
              </SelectContent>
            </Select>
          </FilterField>
        )}
        {slug === "product" && (
          <FilterField label="pricing_source">
            <Select
              value={pricingSource}
              onValueChange={(v) => {
                setPricingSource(v)
                handleFilterChange()
              }}
            >
              <SelectTrigger className="h-8 w-48">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">all</SelectItem>
                <SelectItem value="stated">stated</SelectItem>
                <SelectItem value="derived">derived:*</SelectItem>
                <SelectItem value="unknown">unknown</SelectItem>
              </SelectContent>
            </Select>
          </FilterField>
        )}
      </FilterBar>

      {slug === "news" && data && "note" in data && (data as { note?: string }).note && (
        <p className="rounded bg-blue-50 p-2 text-xs text-blue-800 dark:bg-blue-950 dark:text-blue-300">
          {(data as { note: string }).note}
        </p>
      )}

      <DataTable
        columns={columns}
        rows={data?.items ?? []}
        rowKey={(row) => String(row[urlKey] ?? JSON.stringify(row))}
        isLoading={isLoading}
        isError={isError}
        errorMessage={error?.message}
        page={page}
        pageSize={pageSize}
        total={data?.total ?? 0}
        totalPages={data?.total_pages ?? 0}
        onPageChange={setPage}
        onRowClick={(row) => setSelected(row)}
        emptyTitle="No records match these filters"
        emptyDescription="A genuine zero — try widening the filters or confirm a run has populated this category yet."
      />

      {selected && (
        <RecordDetailDrawer
          open={!!selected}
          onOpenChange={(o) => !o && setSelected(null)}
          title={String(selected.entityName ?? selected.startupName ?? selected.title ?? selected.company ?? "record")}
          sourceUrl={String(selected[urlKey] ?? "")}
          sourceUrlLabel={urlKey}
          fields={toDetailFields(selected)}
        />
      )}
    </div>
  )
}

function buildColumns(slug: Exclude<ExploreSlug, "entity-mappings">): DataTableColumn<Record<string, unknown>>[] {
  switch (slug) {
    case "startup":
      return [
        { key: "entityName", header: "entity", render: (r) => (r as StartupRecord).entityName },
        { key: "source_name", header: "source", render: (r) => (r as StartupRecord).source_name },
        {
          key: "employeeCount",
          header: "employees",
          render: (r) => (r as StartupRecord).employeeCount ?? "UNKNOWN",
        },
        { key: "collectedAt", header: "collected", render: (r) => formatIso((r as StartupRecord).collectedAt) },
        { key: "source_url", header: "source_url", render: (r) => <SourceUrlLink url={(r as StartupRecord).source_url} /> },
      ]
    case "product":
      return [
        { key: "startupName", header: "product / startup", render: (r) => (r as ProductRecord).startupName },
        {
          key: "pricingModel",
          header: "pricingModel",
          render: (r) => <Badge variant="outline">{(r as ProductRecord).pricingModel}</Badge>,
        },
        {
          key: "pricing_source",
          header: "pricing_source",
          render: (r) => {
            const v = (r as ProductRecord).pricing_source
            const tone = v === "stated" ? "default" : v === "unknown" ? "outline" : "secondary"
            return <Badge variant={tone}>{v}</Badge>
          },
        },
        { key: "source_name", header: "source", render: (r) => (r as ProductRecord).source_name },
        { key: "collectedAt", header: "collected", render: (r) => formatIso((r as ProductRecord).collectedAt) },
        { key: "source_url", header: "source_url", render: (r) => <SourceUrlLink url={(r as ProductRecord).source_url} /> },
      ]
    case "research_paper":
      return [
        { key: "title", header: "title", render: (r) => (r as ResearchPaperRecord).title },
        {
          key: "github_stars",
          header: "github ★",
          render: (r) => {
            const rec = r as ResearchPaperRecord
            return rec.github_url ? formatNumber(rec.github_stars) : "no repo"
          },
        },
        {
          key: "published_date",
          header: "published",
          render: (r) => formatIso((r as ResearchPaperRecord).published_date),
        },
        { key: "paper_url", header: "paper_url", render: (r) => <SourceUrlLink url={(r as ResearchPaperRecord).paper_url} /> },
      ]
    case "job":
      return [
        { key: "company", header: "company", render: (r) => (r as JobRecord).company },
        { key: "role_family", header: "role_family", render: (r) => (r as JobRecord).role_family },
        {
          key: "is_remote",
          header: "remote",
          render: (r) => ((r as JobRecord).is_remote ? "yes" : "no"),
        },
        { key: "date", header: "date", render: (r) => formatIso((r as JobRecord).date) },
        {
          key: "date_confidence",
          header: "date_confidence",
          render: (r) => <DateConfidenceBadge value={(r as JobRecord).date_confidence} />,
        },
        { key: "source_url", header: "source_url", render: (r) => <SourceUrlLink url={(r as JobRecord).source_url} /> },
      ]
    case "news":
      return [
        { key: "title", header: "title", render: (r) => (r as NewsRecord).title },
        {
          key: "published_date",
          header: "published",
          render: (r) => formatIso((r as NewsRecord).published_date),
        },
        {
          key: "date_confidence",
          header: "date_confidence",
          render: (r) => <DateConfidenceBadge value={(r as NewsRecord).date_confidence} />,
        },
        {
          key: "full_text",
          header: "full_text (local, chars)",
          render: (r) => formatNumber((r as NewsRecord).full_text?.length ?? 0),
        },
        { key: "source_url", header: "source_url", render: (r) => <SourceUrlLink url={(r as NewsRecord).source_url} /> },
      ]
  }
}

// ---------------------------------------------------------------------------
// Entity Mapping Log tab
// ---------------------------------------------------------------------------

function EntityMappingTab() {
  const [page, setPage] = useState(1)
  const [method, setMethod] = useState<string>("all")
  const [q, setQ] = useState("")
  const [minConfidence, setMinConfidence] = useState("")
  const [maxConfidence, setMaxConfidence] = useState("")
  const [selected, setSelected] = useState<EntityMappingRow | null>(null)

  const pageSize = 50
  const filters: EntityMappingFilters = useMemo(
    () => ({
      page,
      page_size: pageSize,
      method: method === "all" ? undefined : (method as ResolutionMethod),
      q: q || undefined,
      min_confidence: minConfidence ? Number(minConfidence) : undefined,
      max_confidence: maxConfidence ? Number(maxConfidence) : undefined,
    }),
    [page, method, q, minConfidence, maxConfidence],
  )

  const { data, isLoading, isError, error } = useEntityMappings(filters)

  const columns: DataTableColumn<EntityMappingRow>[] = [
    { key: "raw_string", header: "raw string", render: (r) => r.raw_string },
    {
      key: "canonical_name",
      header: "canonical name",
      render: (r) => r.canonical_name ?? <span className="italic text-muted-foreground">unresolved</span>,
    },
    { key: "method", header: "method", render: (r) => <MethodBadge value={r.method} /> },
    { key: "confidence", header: "confidence", render: (r) => <ConfidenceBadge value={r.confidence} /> },
    { key: "record_type", header: "record type", render: (r) => r.record_type },
    { key: "decided_at", header: "decided at", render: (r) => formatIso(r.decided_at) },
    { key: "source_url", header: "source_url", render: (r) => <SourceUrlLink url={r.source_url} /> },
  ]

  return (
    <div className="flex flex-col gap-3">
      <FilterBar>
        <FilterField label="method">
          <Select
            value={method}
            onValueChange={(v) => {
              setMethod(v)
              setPage(1)
            }}
          >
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
        <FilterField label="search (raw / canonical)">
          <Input
            className="h-8 w-56"
            value={q}
            onChange={(e) => {
              setQ(e.target.value)
              setPage(1)
            }}
          />
        </FilterField>
        <FilterField label="min confidence">
          <Input
            className="h-8 w-24"
            type="number"
            min={0}
            max={1}
            step={0.05}
            value={minConfidence}
            onChange={(e) => {
              setMinConfidence(e.target.value)
              setPage(1)
            }}
          />
        </FilterField>
        <FilterField label="max confidence">
          <Input
            className="h-8 w-24"
            type="number"
            min={0}
            max={1}
            step={0.05}
            value={maxConfidence}
            onChange={(e) => {
              setMaxConfidence(e.target.value)
              setPage(1)
            }}
          />
        </FilterField>
        {method === "unresolved" && (
          <p className="text-xs text-muted-foreground">
            Showing raw strings the resolver refused to merge — confirm none of these should have matched a
            canonical entity (UF-8).
          </p>
        )}
      </FilterBar>

      <DataTable
        columns={columns}
        rows={data?.items ?? []}
        rowKey={(r) => `${r.raw_string}-${r.decided_at}-${r.field_name ?? ""}`}
        isLoading={isLoading}
        isError={isError}
        errorMessage={error?.message}
        page={page}
        pageSize={pageSize}
        total={data?.total ?? 0}
        totalPages={data?.total_pages ?? 0}
        onPageChange={setPage}
        onRowClick={(r) => setSelected(r)}
        emptyTitle="No entity mapping decisions match these filters"
      />

      {selected && (
        <RecordDetailDrawer
          open={!!selected}
          onOpenChange={(o) => !o && setSelected(null)}
          title={`${selected.raw_string} → ${selected.canonical_name ?? "unresolved"}`}
          sourceUrl={selected.source_url}
          fields={toDetailFields(selected as unknown as Record<string, unknown>)}
        />
      )}
    </div>
  )
}

