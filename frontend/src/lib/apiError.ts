// Discriminated-union API error model. Every screen switches on `kind`,
// never on the raw HTTP status or server error string — the Arena and
// other screens attach product-native copy per docs/Design/
// FRONTEND_V2_DESIGN_SYSTEM.md's API-client requirements, never surfacing
// a raw "503 Service Unavailable" to a user.

export type ApiErrorKind =
  | 'unauthorized' // 401 — caller should redirect to /auth
  | 'not_found' // 404
  | 'conflict' // 409
  | 'in_progress' // 409 — the same action is still running
  | 'rate_limited' // 429
  | 'validation' // 422
  | 'unavailable' // 503 — cold start / provider warming up
  | 'timeout' // 504 — model call took too long
  | 'network' // fetch itself failed (offline, DNS, CORS)
  | 'unknown'

export interface ApiError {
  kind: ApiErrorKind
  status: number | null
  message: string
  detail?: unknown
}

const STATUS_TO_KIND: Record<number, ApiErrorKind> = {
  401: 'unauthorized',
  404: 'not_found',
  409: 'conflict',
  422: 'validation',
  429: 'rate_limited',
  503: 'unavailable',
  504: 'timeout',
}

// `code` is in the body of some errors and says more than the status.
export function classifyStatus(status: number, code?: unknown): ApiErrorKind {
  if (code === 'operation_in_progress') return 'in_progress'
  return STATUS_TO_KIND[status] ?? 'unknown'
}

// Product-native copy for the two provider-latency statuses — never shown
// as "Service Unavailable" / "Gateway Timeout". Used by screens that call
// the model (Arena, Retry, Deal); other screens may show a plainer generic
// retry message for the same kinds.
export const ARENA_ERROR_COPY: Partial<Record<ApiErrorKind, string>> = {
  unavailable: 'The judge is entering the arena. This is taking a little longer than usual.',
  timeout: 'The judge is taking longer than expected. Your setup is safe — try again.',
}

// A founder's message is saved before the judge is asked, so it is safe after a
// server error. It isn't when the request was refused or never arrived.
export function isMessageSaved(error: unknown): boolean {
  return isApiError(error) && error.status !== null && error.status >= 500
}

// A 409 means the page was out of date. Sending the same text again could
// answer a question the founder hasn't read yet.
export function canSendAgain(error: unknown): boolean {
  return !isApiError(error) || error.kind !== 'conflict'
}

export function isApiError(value: unknown): value is ApiError {
  return typeof value === 'object' && value !== null && 'kind' in value && 'status' in value
}

// Maps FastAPI's 422 {detail: [{loc: ["body", "field_name"], msg}, ...]}
// shape to a flat {field_name: msg} map for inline form errors. Returns {}
// for anything else (no fields to blame, or a non-422 error).
export function fieldErrorsFromApiError(error: unknown): Record<string, string> {
  if (!isApiError(error) || error.kind !== 'validation') return {}
  const detail = (error.detail as { detail?: unknown } | undefined)?.detail
  if (!Array.isArray(detail)) return {}

  const fieldErrors: Record<string, string> = {}
  for (const item of detail) {
    if (!item || typeof item !== 'object' || !('loc' in item) || !('msg' in item)) continue
    const loc = (item as { loc: unknown[] }).loc
    const field = loc[loc.length - 1]
    if (typeof field === 'string') {
      fieldErrors[field] = String((item as { msg: unknown }).msg)
    }
  }
  return fieldErrors
}
