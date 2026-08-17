// Thin fetch wrapper over the frozen API contract (docs/api-contract.md).
// - Base is always relative "/api" (proxied to the backend by Vite in dev,
//   see vite.config.ts) — never a hardcoded absolute origin.
// - Every non-2xx response is unwrapped from the {"error":{code,message,details}}
//   envelope into a thrown ApiError so react-query's `error` state works for
//   every call, without each component needing to know the envelope shape.
// - A network failure (backend not running at all) is surfaced as ApiError
//   with code "network_error" so the UI can render an explicit
//   "API unreachable" state instead of an infinite spinner.

const API_BASE = "/api"

export class ApiError extends Error {
  code: string
  status: number
  details: Record<string, unknown>

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message)
    this.name = "ApiError"
    this.status = status
    this.code = code
    this.details = details
  }

  get isUnreachable() {
    return this.code === "network_error"
  }
}

async function request<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const url = path.startsWith("/health") ? path : `${API_BASE}${path}`
  let res: Response
  try {
    res = await fetch(url, {
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      ...init,
    })
  } catch (err) {
    throw new ApiError(
      0,
      "network_error",
      err instanceof Error ? err.message : "network request failed",
      {},
    )
  }

  if (res.status === 202 || res.status === 200) {
    if (res.status === 202 && res.headers.get("content-length") === "0") {
      return undefined as T
    }
    try {
      return (await res.json()) as T
    } catch {
      return undefined as T
    }
  }

  // Non-2xx: unwrap the error envelope.
  let body: ApiErrorBodyShape | null = null
  try {
    body = await res.json()
  } catch {
    // no body / not JSON
  }
  if (body?.error) {
    throw new ApiError(res.status, body.error.code, body.error.message, body.error.details ?? {})
  }
  throw new ApiError(res.status, "unknown_error", res.statusText || "request failed", {})
}

interface ApiErrorBodyShape {
  error?: { code: string; message: string; details?: Record<string, unknown> }
}

function qs(params?: Record<string, unknown>): string {
  if (!params) return ""
  const usp = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue
    usp.set(k, String(v))
  }
  const s = usp.toString()
  return s ? `?${s}` : ""
}

export const api = {
  get: <T>(path: string, params?: Record<string, unknown>) =>
    request<T>(`${path}${qs(params)}`),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body !== undefined ? JSON.stringify(body) : undefined }),
  health: () => request<{ status: string; time: string }>("/health"),
}

export { qs }
