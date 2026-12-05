/**
 * Small fetch wrapper for the UniPulse REST API.
 *
 * Every backend error has the shape {error_code, message, details}; it is
 * turned into an ApiError so pages can show `err.message` directly.
 * The browser never sees an API key: it only holds the user's session token.
 */

const TOKEN_KEY = 'unipulse.token'

export class ApiError extends Error {
  status: number
  code: string
  details: Record<string, unknown>

  constructor(status: number, code: string, message: string, details: Record<string, unknown>) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
  }

  /** Field-level validation messages joined for display. */
  get fieldMessages(): string {
    const fields = this.details.fields as { field: string; message: string }[] | undefined
    return fields?.map((f) => `${f.field || 'request'}: ${f.message}`).join('; ') ?? ''
  }
}

// sessionStorage is per tab: two tabs can be signed in as two different
// users, which is how the live-collaboration demo runs in one browser.
export function getToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string | null): void {
  if (token) sessionStorage.setItem(TOKEN_KEY, token)
  else sessionStorage.removeItem(TOKEN_KEY)
}

let onUnauthorized: () => void = () => {}

/** Register what to do when the server says the session is no longer valid. */
export function setUnauthorizedHandler(handler: () => void): void {
  onUnauthorized = handler
}

type Query = Record<string, string | number | boolean | null | undefined>

function withQuery(path: string, query?: Query): string {
  if (!query) return path
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== '' && value !== false) {
      params.set(key, String(value))
    }
  }
  const qs = params.toString()
  return qs ? `${path}?${qs}` : path
}

/** Call the API; resolves with parsed JSON (or undefined for 204). */
export async function api<T>(
  path: string,
  options: { method?: string; body?: unknown; query?: Query } = {},
): Promise<T> {
  const headers: Record<string, string> = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'

  let response: Response
  try {
    response = await fetch(withQuery(path, options.query), {
      method: options.method ?? 'GET',
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    })
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', 'Cannot reach the server. Is the backend running?', {})
  }

  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const err = new ApiError(
      response.status,
      data?.error_code ?? 'HTTP_ERROR',
      data?.message ?? `Request failed (${response.status}).`,
      data?.details ?? {},
    )
    if (response.status === 401 && token) onUnauthorized()
    throw err
  }
  return data as T
}

/** Human-readable text for any error thrown by `api`. */
export function errorText(err: unknown): string {
  if (err instanceof ApiError) {
    const fields = err.fieldMessages
    return fields ? `${err.message} (${fields})` : err.message
  }
  return err instanceof Error ? err.message : 'Something went wrong.'
}
