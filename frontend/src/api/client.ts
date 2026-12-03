import type { z } from 'zod'

// Every call to the Strata API goes through here: the answer is checked against its schema before any page uses
// it, and every failure becomes an ApiError with a message that can be shown as it is.

export class ApiError extends Error {
  readonly status: number
  readonly reason: string | null // a machine-readable reason, e.g. "daily" or "two_step_needed"
  readonly resetsOn: string | null // for limits: the date the count starts again

  constructor(status: number, message: string, reason: string | null = null, resetsOn: string | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.reason = reason
    this.resetsOn = resetsOn
  }
}

export const NETWORK_PROBLEM = "We couldn't reach Strata. Check your connection and try again."
const UNEXPECTED = 'Something went wrong on our side. Please try again in a moment.'

// The server's address. On the live site the browser calls it directly (set by VITE_API_URL at build time), so
// the server sees each visitor's own network address; locally it is this site, which passes /api on to the server.
const API_BASE = (import.meta.env.VITE_API_URL as string | undefined) || window.location.origin

export function apiUrl(path: string): string {
  return new URL(path, API_BASE).toString()
}

// FastAPI answers errors as {"detail": "text"} or {"detail": {"message", "reason", "resets_on"}}
export function errorFrom(status: number, body: unknown): ApiError {
  const detail = body && typeof body === 'object' && 'detail' in body ? (body as { detail: unknown }).detail : null
  if (typeof detail === 'string') {
    return new ApiError(status, detail)
  }
  if (detail && typeof detail === 'object' && 'message' in detail) {
    const d = detail as { message?: unknown; reason?: unknown; resets_on?: unknown }
    return new ApiError(
      status,
      typeof d.message === 'string' ? d.message : UNEXPECTED,
      typeof d.reason === 'string' ? d.reason : null,
      typeof d.resets_on === 'string' ? d.resets_on : null,
    )
  }
  return new ApiError(status, UNEXPECTED)
}

export async function apiFetch<T>(path: string, schema: z.ZodType<T>, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(apiUrl(path), { ...init, headers: { Accept: 'application/json', ...init.headers } })
  } catch {
    throw new ApiError(0, NETWORK_PROBLEM)
  }
  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    throw errorFrom(response.status, body)
  }
  const parsed = schema.safeParse(body)
  if (!parsed.success) {
    // The server answered with something this page doesn't understand: never show half-checked data
    console.error('Unexpected answer from', path, parsed.error.issues)
    throw new ApiError(response.status, UNEXPECTED)
  }
  return parsed.data
}
