import type { ReactNode } from "react"
import { NavLink } from "react-router-dom"
import { cn } from "@/lib/utils"
import { useHealth } from "@/lib/queries"
import { RunStateIndicator } from "./RunStateIndicator"
import { CredentialBanner } from "@/components/CredentialBanner"
import { WifiOff } from "lucide-react"

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/runs", label: "Runs" },
  { to: "/explore/startup", label: "Explore" },
  { to: "/entities", label: "Entities" },
  { to: "/sources", label: "Sources" },
  { to: "/quarantine", label: "Quarantine" },
  { to: "/export", label: "Export" },
]

export function AppShell({ children }: { children: ReactNode }) {
  const { data: health, error, isError } = useHealth()
  const unreachable = isError && (error as { isUnreachable?: boolean } | undefined)?.isUnreachable

  return (
    <div className="mx-auto flex min-h-screen min-w-[1280px] max-w-[1600px]">
      <aside className="flex w-56 shrink-0 flex-col gap-1 border-r border-border p-4">
        <div className="mb-4">
          <p className="text-sm font-semibold leading-tight">AI Intelligence Graph</p>
          <p className="text-xs text-muted-foreground">Ops dashboard</p>
        </div>
        <nav className="flex flex-col gap-0.5">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                cn(
                  "rounded-md px-2.5 py-1.5 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground",
                  isActive && "bg-muted text-foreground",
                )
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto flex items-center gap-1.5 pt-4 text-xs text-muted-foreground">
          <span className={cn("size-1.5 rounded-full", unreachable ? "bg-destructive" : "bg-emerald-500")} />
          {unreachable ? "API unreachable" : health ? "API connected" : "checking..."}
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between gap-3 border-b border-border px-6 py-3">
          <div className="flex items-center gap-2">
            <RunStateIndicator />
          </div>
          <div className="flex items-center gap-2">
            <CredentialBanner />
          </div>
        </header>
        <main className="flex-1 overflow-x-auto px-6 py-5">
          {unreachable ? (
            <div className="flex flex-col items-center justify-center gap-3 rounded-md border border-dashed border-destructive/50 bg-destructive/5 py-24 text-center">
              <WifiOff className="size-8 text-destructive" />
              <p className="text-lg font-semibold text-destructive">API unreachable</p>
              <p className="max-w-md text-sm text-muted-foreground">
                Could not reach the backend at <code className="font-mono">/api</code> /{" "}
                <code className="font-mono">/health</code>. Start the backend
                (<code className="font-mono">python run.py</code> in <code className="font-mono">backend/</code>)
                and this dashboard will reconnect automatically.
              </p>
            </div>
          ) : (
            children
          )}
        </main>
      </div>
    </div>
  )
}
