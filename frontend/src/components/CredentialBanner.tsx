import { useConfig } from "@/lib/queries"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Badge } from "@/components/ui/badge"
import { KeyRound } from "lucide-react"

const CREDENTIAL_EFFECT: Record<string, string> = {
  GEMINI_API_KEY: "disables the gemini rungs of the LLM fallback chain",
  GROQ_API_KEY: "disables the groq rungs of the LLM fallback chain",
  OPENROUTER_API_KEY: "openrouter:auto-free still works unauthenticated; a key raises its limits",
  DEEPSEEK_API_KEY: "config-only slot, not a runtime provider (no free tier) — absence is expected",
  GITHUB_TOKEN: "GitHub star lookups fall back to unauthenticated (60 req/hr)",
  PRODUCT_HUNT_TOKEN: "Product Hunt source is skipped entirely for the Products vertical",
  GOOGLE_SERVICE_ACCOUNT_JSON: "Google Sheets export is unverified/unavailable",
  GOOGLE_SHEET_ID: "Google Sheets export is unverified/unavailable",
}

// F-14: a persistent, always-truthful surface naming exactly which
// credentials are present/missing and what each missing one disables.
// Never renders a credential value (NFR-21) — booleans only, matching the
// contract's own /api/config shape.
export function CredentialBanner() {
  const { data, isError, isLoading } = useConfig()

  if (isLoading || isError || !data) {
    return null
  }

  const missing = Object.entries(data.credentials).filter(([, present]) => !present)
  const present = Object.entries(data.credentials).filter(([, present]) => present)

  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="inline-flex items-center gap-1.5 rounded-full border border-border px-2.5 py-1 text-xs text-muted-foreground hover:bg-muted"
        >
          <KeyRound className="size-3" />
          {missing.length} credential{missing.length === 1 ? "" : "s"} missing
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-96" align="end">
        <div className="flex flex-col gap-3 text-sm">
          <div>
            <p className="mb-1 font-medium">Missing credentials ({missing.length})</p>
            {missing.length === 0 ? (
              <p className="text-xs text-muted-foreground">None — every optional credential is present.</p>
            ) : (
              <ul className="flex flex-col gap-1.5">
                {missing.map(([name]) => (
                  <li key={name} className="flex flex-col gap-0.5">
                    <span className="flex items-center gap-1.5">
                      <Badge variant="outline" className="font-mono text-[10px]">
                        {name}
                      </Badge>
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {CREDENTIAL_EFFECT[name] ?? "effect not documented"}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <p className="mb-1 font-medium">Present ({present.length})</p>
            <div className="flex flex-wrap gap-1">
              {present.length === 0 ? (
                <span className="text-xs text-muted-foreground">None</span>
              ) : (
                present.map(([name]) => (
                  <Badge key={name} variant="secondary" className="font-mono text-[10px]">
                    {name}
                  </Badge>
                ))
              )}
            </div>
          </div>
          <p className="rounded-md bg-muted p-2 text-xs text-muted-foreground">
            Google Sheets export ({data.sheets_export_active ? "configured" : "unconfigured"}) is{" "}
            <strong>unverified</strong> until service-account credentials arrive (FR-73). CSV/XLSX export
            never requires credentials.
          </p>
        </div>
      </PopoverContent>
    </Popover>
  )
}
