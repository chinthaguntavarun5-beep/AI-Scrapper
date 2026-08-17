// Date/number formatting helpers.
//
// Per docs/api-contract.md "Datetimes": everything except run.started_at /
// run.ended_at is UTC ISO-8601-with-Z, read straight through. run lifecycle
// timestamps are Unix epoch seconds as a float. Keep the two paths distinct
// rather than guessing a shape.

export function formatIso(iso: string | null | undefined): string {
  if (!iso) return "—"
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  })
}

export function formatEpochSeconds(secs: number | null | undefined): string {
  if (secs === null || secs === undefined) return "—"
  return formatIso(new Date(secs * 1000).toISOString())
}

export function relativeFromIso(iso: string | null | undefined): string {
  if (!iso) return "never"
  const d = new Date(iso).getTime()
  if (Number.isNaN(d)) return iso
  const diffMs = Date.now() - d
  const diffSec = Math.round(diffMs / 1000)
  if (diffSec < 5) return "just now"
  if (diffSec < 60) return `${diffSec}s ago`
  const diffMin = Math.round(diffSec / 60)
  if (diffMin < 60) return `${diffMin}m ago`
  const diffHr = Math.round(diffMin / 60)
  if (diffHr < 24) return `${diffHr}h ago`
  const diffDay = Math.round(diffHr / 24)
  return `${diffDay}d ago`
}

export function durationBetween(startSecs: number | null, endSecs: number | null): string {
  if (startSecs === null) return "—"
  const end = endSecs ?? Date.now() / 1000
  const secs = Math.max(0, Math.round(end - startSecs))
  if (secs < 60) return `${secs}s`
  const m = Math.floor(secs / 60)
  const s = secs % 60
  if (m < 60) return `${m}m ${s}s`
  const h = Math.floor(m / 60)
  return `${h}h ${m % 60}m`
}

export function formatNumber(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—"
  return n.toLocaleString()
}

export function truncate(s: string | null | undefined, max = 80): string {
  if (!s) return ""
  return s.length > max ? `${s.slice(0, max)}…` : s
}

// Defense-in-depth only — B-core is the actual guarantee (secrets are
// pre-redacted before they ever reach logs/pipeline.log per the contract).
// This exists so the UI never renders a credential value even if one
// somehow slipped through, per NFR-21 / F-5.
const SECRET_LIKE = /\b((?:api|secret|access|bearer)[-_]?key\s*[:=]\s*)([A-Za-z0-9_\-./+]{12,})/gi

export function redactSecrets(s: string): string {
  return s.replace(SECRET_LIKE, "$1[redacted]")
}
