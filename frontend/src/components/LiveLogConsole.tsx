import { useEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"
import { useEventSource, type LogEvent } from "@/lib/sse"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import { redactSecrets } from "@/lib/format"
import { Copy, Pause, Play } from "lucide-react"

const LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR"] as const
type Level = (typeof LEVELS)[number]

const LEVEL_TONE: Record<string, string> = {
  DEBUG: "text-muted-foreground",
  INFO: "text-foreground",
  WARNING: "text-amber-600 dark:text-amber-400",
  ERROR: "text-red-600 dark:text-red-400",
}

const RENDER_WINDOW = 500 // avoid degrading after thousands of buffered lines

function buildUrl(base: string, levels: Level[], source: string): string {
  const params = new URLSearchParams()
  if (levels.length > 0 && levels.length < LEVELS.length) params.set("level", levels.join(","))
  if (source.trim()) params.set("source", source.trim())
  const qs = params.toString()
  return qs ? `${base}?${qs}` : base
}

// F-5: tails the SSE stream. Filtering by level/source is done server-side
// via query params (a filter change reconnects with a fresh EventSource,
// which is correct per the contract — filters are stream-scoped). The
// client-side render window is separate from the hook's retained buffer so
// "does not degrade after thousands of lines" holds even though the raw
// buffer keeps a few thousand for the copy button / scroll-back.
export function LiveLogConsole({ streamUrl }: { streamUrl: string }) {
  const [levels, setLevels] = useState<Level[]>([...LEVELS])
  const [source, setSource] = useState("")
  const [paused, setPaused] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)
  const bottomAnchorRef = useRef<HTMLDivElement>(null)

  const url = useMemo(() => buildUrl(streamUrl, levels, source), [streamUrl, levels, source])
  const { events, state, clear } = useEventSource(url, { maxBuffer: 3000 })

  useEffect(() => {
    if (!paused && bottomAnchorRef.current) {
      bottomAnchorRef.current.scrollIntoView({ block: "end" })
    }
  }, [events, paused])

  const handleScroll = () => {
    const el = containerRef.current
    if (!el) return
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight
    setPaused(distanceFromBottom > 60)
  }

  const toggleLevel = (lvl: Level) => {
    setLevels((prev) => (prev.includes(lvl) ? prev.filter((l) => l !== lvl) : [...prev, lvl]))
  }

  const visible = events.slice(-RENDER_WINDOW)

  const handleCopy = async () => {
    const text = events.map((e) => JSON.stringify(e)).join("\n")
    try {
      await navigator.clipboard.writeText(text)
      toast.success(`Copied ${events.length} log line(s)`)
    } catch {
      toast.error("Clipboard write failed")
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        {LEVELS.map((lvl) => (
          <button
            key={lvl}
            type="button"
            onClick={() => toggleLevel(lvl)}
            className={cn(
              "rounded-full border px-2 py-0.5 text-xs font-medium",
              levels.includes(lvl)
                ? "border-primary bg-primary text-primary-foreground"
                : "border-border text-muted-foreground",
            )}
          >
            {lvl}
          </button>
        ))}
        <Input
          placeholder="filter by logger substring (source=)"
          value={source}
          onChange={(e) => setSource(e.target.value)}
          className="h-7 w-64 text-xs"
        />
        <Badge variant={state === "open" ? "default" : state === "reconnecting" ? "secondary" : "outline"}>
          {state === "connecting" && "connecting…"}
          {state === "open" && "live"}
          {state === "reconnecting" && "reconnecting…"}
          {state === "error" && "connection error"}
        </Badge>
        <div className="ml-auto flex items-center gap-1.5">
          <Button size="sm" variant="outline" onClick={() => setPaused((p) => !p)}>
            {paused ? <Play className="size-3.5" /> : <Pause className="size-3.5" />}
            {paused ? "Resume" : "Pause"}
          </Button>
          <Button size="sm" variant="outline" onClick={handleCopy}>
            <Copy className="size-3.5" /> Copy
          </Button>
          <Button size="sm" variant="ghost" onClick={clear}>
            Clear
          </Button>
        </div>
      </div>
      <div
        ref={containerRef}
        onScroll={handleScroll}
        className="log-console h-96 overflow-y-auto rounded-md border border-border bg-black/95 p-2 font-mono text-xs text-slate-200"
      >
        {visible.length === 0 && (
          <p className="p-2 text-slate-500">
            {state === "open" ? "no log lines match the current filters yet" : "waiting for connection…"}
          </p>
        )}
        {visible.map((ev, i) => (
          <LogLine key={`${ev.ts}-${i}`} ev={ev} />
        ))}
        <div ref={bottomAnchorRef} />
      </div>
      {events.length > RENDER_WINDOW && (
        <p className="text-xs text-muted-foreground">
          showing last {RENDER_WINDOW} of {events.length} buffered lines — use Copy to export the full buffer
        </p>
      )}
    </div>
  )
}

function LogLine({ ev }: { ev: LogEvent }) {
  const tone = LEVEL_TONE[ev.level?.toUpperCase?.() ?? ""] ?? "text-slate-200"
  const extras = Object.entries(ev).filter(([k]) => !["ts", "level", "logger", "message"].includes(k))
  return (
    <div className="whitespace-pre-wrap break-all leading-5">
      <span className="text-slate-500">{ev.ts}</span>{" "}
      <span className={cn("font-semibold", tone)}>{ev.level}</span>{" "}
      <span className="text-cyan-400">{ev.logger}</span>{" "}
      <span>{redactSecrets(String(ev.message ?? ""))}</span>
      {extras.length > 0 && (
        <span className="text-slate-500">
          {" "}
          {redactSecrets(
            extras.map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`).join(" "),
          )}
        </span>
      )}
    </div>
  )
}
