// Typed client for the Order Intake API. The JWT lives in sessionStorage.

export const API_URL = (import.meta.env.VITE_API_URL ?? 'http://localhost:8000').replace(/\/+$/, '')

export const ORDER_FIELDS = [
  'patient_first_name',
  'patient_last_name',
  'patient_dob',
  'provider_name',
  'provider_npi',
] as const

export type OrderField = (typeof ORDER_FIELDS)[number]

export interface Issue {
  field: string
  level: 'error' | 'warning'
  code: string
  message: string
}

export interface ConfirmedWarning extends Issue {
  confirmed_at: string
}

export interface Order {
  id: number
  status: 'complete' | 'needs_review'
  patient_first_name: string | null
  patient_last_name: string | null
  patient_dob: string | null // ISO date
  provider_name: string | null
  provider_npi: string | null
  issues: Issue[]
  confirmed_warnings: ConfirmedWarning[]
  extraction_notes: string | null
  source_filename: string | null
  page_count: number | null
  created_at: string
  updated_at: string
}

export type OrderValues = Partial<Record<OrderField, string | null>>

export interface OrderUpdate extends OrderValues {
  confirm_warnings?: OrderField[]
}

export interface User {
  id: number
  email: string
  created_at: string
}

export class ApiError extends Error {
  readonly status: number
  /** Field issues from a 422 on create/PATCH, if any. */
  readonly issues: Issue[]

  constructor(status: number, message: string, issues: Issue[] = []) {
    super(message)
    this.status = status
    this.issues = issues
  }
}

// --- token + 401 handling -------------------------------------------------------

const TOKEN_KEY = 'order-intake-token'

export const getToken = (): string | null => sessionStorage.getItem(TOKEN_KEY)
export const setToken = (token: string): void => sessionStorage.setItem(TOKEN_KEY, token)
export const clearToken = (): void => sessionStorage.removeItem(TOKEN_KEY)

let onUnauthorized: () => void = () => {}

/** Called when an authenticated request gets a 401 (expired or invalid session). */
export function setUnauthorizedHandler(handler: () => void): void {
  onUnauthorized = handler
}

// --- core request -----------------------------------------------------------------

function parseError(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return new ApiError(status, detail)
  if (detail && typeof detail === 'object' && 'issues' in detail) {
    const d = detail as { message?: string; issues: Issue[] }
    return new ApiError(status, d.message ?? 'Some fields are invalid', d.issues)
  }
  if (Array.isArray(detail)) {
    // FastAPI request validation errors.
    const msgs = detail.map((e: { msg?: string }) => e.msg).filter(Boolean)
    return new ApiError(status, msgs.join('; ') || 'Invalid request')
  }
  return new ApiError(status, `Request failed (HTTP ${status})`)
}

async function request<T>(path: string, init: RequestInit = {}, { auth = true } = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (auth && token) headers.set('Authorization', `Bearer ${token}`)

  let response: Response
  try {
    response = await fetch(`${API_URL}${path}`, { ...init, headers })
  } catch {
    throw new ApiError(0, `Cannot reach the API at ${API_URL}. Is the backend running?`)
  }

  if (response.status === 401 && auth) {
    clearToken()
    onUnauthorized()
  }
  if (response.status === 204) return undefined as T

  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) throw parseError(response.status, body)
  return body as T
}

const json = (method: string, data: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data),
})

// --- endpoints --------------------------------------------------------------------

export async function login(email: string, password: string): Promise<void> {
  const form = new URLSearchParams({ username: email, password })
  const token = await request<{ access_token: string }>('/auth/login', { method: 'POST', body: form }, { auth: false })
  setToken(token.access_token)
}

export const register = (email: string, password: string): Promise<User> =>
  request<User>('/auth/register', json('POST', { email, password }), { auth: false })

export const me = (): Promise<User> => request<User>('/auth/me')

export const listOrders = (limit = 100, offset = 0): Promise<Order[]> =>
  request<Order[]>(`/orders?limit=${limit}&offset=${offset}`)

export const getOrder = (id: number): Promise<Order> => request<Order>(`/orders/${id}`)

export const updateOrder = (id: number, update: OrderUpdate): Promise<Order> =>
  request<Order>(`/orders/${id}`, json('PATCH', update))

export const deleteOrder = (id: number): Promise<void> => request<void>(`/orders/${id}`, { method: 'DELETE' })

export function uploadOrder(file: File): Promise<Order> {
  const form = new FormData()
  form.append('file', file)
  return request<Order>('/orders/upload', { method: 'POST', body: form })
}
