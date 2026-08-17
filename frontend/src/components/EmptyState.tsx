import type { ReactNode } from "react"

// Per NFR-25/NFR-26: a genuine zero is a result, not something to design
// away. This component is for "nothing here, and here's exactly why" —
// never a mock row, never a "coming soon".
export function EmptyState({
  title,
  description,
  icon,
}: {
  title: string
  description?: string
  icon?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-1.5 rounded-md border border-dashed border-border py-10 text-center">
      {icon}
      <p className="text-sm font-medium text-foreground">{title}</p>
      {description && <p className="max-w-md text-sm text-muted-foreground">{description}</p>}
    </div>
  )
}
