import { useCallback, useEffect, useRef, useState } from "react"

// useEventSource — a small wrapper around the browser's native EventSource for
// the two SSE endpoints in docs/api-contract.md (`GET /api/events`,
// `GET /api/runs/{id}/events`).
//
// Reconnect / byte-offset semantics are handled entirely by the browser:
// EventSource tracks the last `id:` line it received and automatically sends
// it back as the `Last-Event-ID` request header on reconnect. The contract's
// `id:` is a byte offset into logs/pipeline.log, and the backend honors
// Last-Event-ID by resuming the tail from that offset with no replay — so we
// don't need to manage the offset ourselves, only surface connection state
// and keep a bounded client-side buffer.
//
// Heartbeat comment lines (`: heartbeat`) carry no id/event/data and are
// ignored natively by EventSource.

export interface LogEvent {
  ts: string
  level: string
  logger: string
  message: string
  [k: string]: unknown
}

export type SseConnectionState = "connecting" | "open" | "reconnecting" | "error"

export interface UseEventSourceOptions {
  maxBuffer?: number
  /** If false, the source is not opened (e.g. filters not ready yet). */
  enabled?: boolean
}

export function useEventSource(url: string | null, opts: UseEventSourceOptions = {}) {
  const { maxBuffer = 3000, enabled = true } = opts
  const [events, setEvents] = useState<LogEvent[]>([])
  const [state, setState] = useState<SseConnectionState>("connecting")
  const openedOnceRef = useRef(false)

  useEffect(() => {
    if (!url || !enabled) return
    setEvents([])
    openedOnceRef.current = false
    setState("connecting")

    const es = new EventSource(url)

    const onLog = (ev: MessageEvent) => {
      let data: LogEvent | null = null
      try {
        data = JSON.parse(ev.data) as LogEvent
      } catch {
        return // malformed line — never crash the console over one bad line
      }
      setEvents((prev) => {
        const next = prev.length >= maxBuffer ? prev.slice(prev.length - maxBuffer + 1) : prev.slice()
        next.push(data as LogEvent)
        return next
      })
    }

    es.addEventListener("log", onLog)
    es.onopen = () => {
      openedOnceRef.current = true
      setState("open")
    }
    es.onerror = () => {
      setState(openedOnceRef.current ? "reconnecting" : "error")
    }

    return () => {
      es.removeEventListener("log", onLog)
      es.close()
    }
  }, [url, enabled, maxBuffer])

  const clear = useCallback(() => setEvents([]), [])

  return { events, state, clear }
}
