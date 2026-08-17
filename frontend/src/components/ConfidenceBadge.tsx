import { Badge } from "@/components/ui/badge"
import type { DateConfidence, ResolutionMethod } from "@/lib/types"

export function DateConfidenceBadge({ value }: { value: DateConfidence | string }) {
  const confirmed = value === "confirmed"
  return (
    <Badge variant={confirmed ? "default" : "secondary"} className="whitespace-nowrap">
      {confirmed ? "confirmed" : "heuristic"}
    </Badge>
  )
}

export function MethodBadge({ value }: { value: ResolutionMethod | string }) {
  const variant = value === "exact" ? "default" : value === "fuzzy" ? "secondary" : "outline"
  return <Badge variant={variant}>{value}</Badge>
}

export function ConfidenceBadge({ value }: { value: number }) {
  const pct = Math.round(value * 100)
  const tone = pct >= 90 ? "default" : pct >= 70 ? "secondary" : "outline"
  return <Badge variant={tone}>{pct}%</Badge>
}
