import { Badge } from "@/components/ui/badge"
import { formatIso } from "@/lib/format"
import type { Incident } from "@/lib/types"

// FR-68/AC-11: at least one real observed block incident, documented with
// concrete evidence — what was requested, the actual response, what was
// tried. Rendered plainly, not summarized away.
export function IncidentCard({ incident }: { incident: Incident }) {
  return (
    <div className="flex flex-col gap-2 rounded-md border border-border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="destructive">{incident.block_signal}</Badge>
        <span className="text-sm font-medium">{incident.source_name}</span>
        <span className="text-xs capitalize text-muted-foreground">{incident.vertical}</span>
        <span className="ml-auto text-xs text-muted-foreground">{formatIso(incident.occurred_at)}</span>
      </div>
      <p className="break-all text-xs text-muted-foreground">
        <span className="font-medium text-foreground">requested:</span> {incident.request_method}{" "}
        {incident.url}
      </p>
      <p className="text-xs">
        <span className="font-medium">response:</span> HTTP {incident.http_status ?? "no response"}
        {incident.body_bytes !== null && ` · ${incident.body_bytes} bytes`}
        {incident.body_truncated ? " (truncated)" : ""}
      </p>
      <p className="text-xs">
        <span className="font-medium">attempted:</span> {incident.what_was_attempted}
      </p>
      <p className="text-xs">
        <span className="font-medium">outcome:</span> {incident.outcome}
      </p>
      {incident.mitigation_note && (
        <p className="text-xs text-muted-foreground">
          <span className="font-medium text-foreground">mitigation:</span> {incident.mitigation_note}
        </p>
      )}
      {incident.response_body && (
        <details className="text-xs">
          <summary className="cursor-pointer text-muted-foreground">captured response body</summary>
          <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap rounded bg-muted p-2 font-mono text-[10px]">
            {incident.response_body}
          </pre>
        </details>
      )}
    </div>
  )
}
