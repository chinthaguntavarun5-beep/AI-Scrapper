import { ExternalLink } from "lucide-react"
import { truncate } from "@/lib/format"

// The single most important UI affordance in the app: every record row's
// traceable URL rendered as a real, clickable anchor to the actual source
// page (FR-1). Never render example.com, a placeholder, or plain text here.
export function SourceUrlLink({ url, maxChars = 46 }: { url: string | null | undefined; maxChars?: number }) {
  const valid = !!url && /^https?:\/\//i.test(url)
  if (!valid) {
    return <span className="text-xs font-medium text-destructive">invalid source_url</span>
  }
  return (
    <a
      href={url as string}
      target="_blank"
      rel="noreferrer noopener"
      onClick={(e) => e.stopPropagation()}
      className="inline-flex items-center gap-1 text-xs text-primary underline underline-offset-2 hover:text-primary/80"
      title={url as string}
    >
      {truncate(url, maxChars)}
      <ExternalLink className="size-3 shrink-0" />
    </a>
  )
}
