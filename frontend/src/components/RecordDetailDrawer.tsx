import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog"
import { ScrollArea } from "@/components/ui/scroll-area"
import { ExternalLink } from "lucide-react"

export interface DetailField {
  label: string
  value: React.ReactNode
}

// The row-detail drawer. Per FR-1/AC-14 this is where the traceable
// `source_url` (or `paper_url`) gets its most prominent rendering as a real
// clickable anchor — treat this affordance as load-bearing, not decorative.
export function RecordDetailDrawer({
  open,
  onOpenChange,
  title,
  sourceUrl,
  sourceUrlLabel = "source_url",
  fields,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  sourceUrl: string | null | undefined
  sourceUrlLabel?: string
  fields: DetailField[]
}) {
  const validUrl = !!sourceUrl && /^https?:\/\//i.test(sourceUrl)

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[85vh] max-w-2xl">
        <DialogHeader>
          <DialogTitle className="break-words">{title}</DialogTitle>
          <DialogDescription asChild>
            <div>
              {validUrl ? (
                <a
                  href={sourceUrl as string}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="inline-flex items-center gap-1 text-sm font-medium text-primary underline underline-offset-2"
                >
                  {sourceUrlLabel}: {sourceUrl}
                  <ExternalLink className="size-3.5 shrink-0" />
                </a>
              ) : (
                <span className="text-sm font-medium text-destructive">
                  {sourceUrlLabel} missing or invalid — this record should never have reached this view (FR-1)
                </span>
              )}
            </div>
          </DialogDescription>
        </DialogHeader>
        <ScrollArea className="max-h-[60vh] pr-4">
          <dl className="grid grid-cols-[minmax(120px,auto)_1fr] gap-x-4 gap-y-2 text-sm">
            {fields.map((f) => (
              <div key={f.label} className="contents">
                <dt className="text-muted-foreground">{f.label}</dt>
                <dd className="break-words font-mono text-xs">{f.value}</dd>
              </div>
            ))}
          </dl>
        </ScrollArea>
      </DialogContent>
    </Dialog>
  )
}
