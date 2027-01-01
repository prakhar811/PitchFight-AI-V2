import { classifyStatus, type ApiError } from './apiError'
import { useAuthStore } from '../stores/authStore'

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api/v1'

// Sending a request again with the same key never does its work twice.
// Not crypto.randomUUID(), which browsers only offer over https or localhost.
export function newIdempotencyKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
}

// FastAPI's own error body is either {detail: "string"} or, for 422
// validation errors, {detail: [{loc, msg, type}, ...]} — normalize both
// into a single readable string rather than showing raw JSON.
function extractMessage(payload: unknown): string | null {
  if (payload === null || typeof payload !== 'object' || !('detail' in payload)) return null
  const detail = (payload as { detail: unknown }).detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0]
    if (first && typeof first === 'object' && 'msg' in first) {
      return String((first as { msg: unknown }).msg)
    }
  }
  return null
}

async function request<T>(
  path: string,
  options: {
    method?: string
    body?: unknown
    auth?: boolean
    idempotencyKey?: string
  } = {},
): Promise<T> {
  const { method = 'GET', body, auth = true, idempotencyKey } = options
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey

  if (auth) {
    const token = useAuthStore.getState().token
    if (token) headers.Authorization = `Bearer ${token}`
  }

  let response: Response
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    })
  } catch {
    const networkError: ApiError = {
      kind: 'network',
      status: null,
      message: 'Could not reach the server. Check your connection and try again.',
    }
    throw networkError
  }

  if (response.status === 204) {
    return undefined as T
  }

  const isJson = response.headers.get('content-type')?.includes('application/json')
  const payload = isJson ? await response.json().catch(() => null) : null

  if (!response.ok) {
    if (response.status === 401) {
      useAuthStore.getState().clear()
    }
    const apiError: ApiError = {
      kind: classifyStatus(response.status, (payload as { code?: unknown } | null)?.code),
      status: response.status,
      message: extractMessage(payload) ?? response.statusText ?? 'Something went wrong.',
      detail: payload,
    }
    throw apiError
  }

  return payload as T
}

export const apiClient = {
  get: <T>(path: string, options?: { auth?: boolean }) =>
    request<T>(path, { method: 'GET', auth: options?.auth }),
  post: <T>(
    path: string,
    body?: unknown,
    options?: { auth?: boolean; idempotencyKey?: string },
  ) => request<T>(path, { method: 'POST', body, ...options }),
  patch: <T>(path: string, body?: unknown, options?: { auth?: boolean }) =>
    request<T>(path, { method: 'PATCH', body, auth: options?.auth }),
}
