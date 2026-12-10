const TOKEN_KEY = 'opsdesk.token'
const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? '/api/v1'

export class ApiError extends Error {
  status: number
  code: string
  fields?: Record<string, unknown> | null
  constructor(status: number, code: string, message: string, fields?: Record<string, unknown> | null) {
    super(message)
    this.status = status
    this.code = code
    this.fields = fields
  }
}

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
}

type Query = Record<string, string | number | boolean | undefined | null>

function qs(params?: Query) {
  if (!params) return ''
  const s = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') s.set(k, String(v))
  })
  const out = s.toString()
  return out ? `?${out}` : ''
}

async function request<T>(method: string, path: string, body?: unknown, params?: Query): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const token = tokenStore.get()
  if (token) headers.Authorization = `Token ${token}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch(`${BASE}${path}${qs(params)}`, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined })
  } catch {
    throw new ApiError(0, 'network_error', 'Cannot reach the OpsDesk API. Is the backend running?')
  }
  if (res.status === 204) return undefined as T
  let data: unknown = null
  try {
    data = await res.json()
  } catch {
    /* non-JSON */
  }
  if (!res.ok) {
    const err = (data as { error?: { code?: string; message?: string; fields?: Record<string, unknown> } } | null)?.error
    if (res.status === 401 && path !== '/auth/login') {
      tokenStore.clear()
      window.dispatchEvent(new Event('opsdesk:unauthorized'))
    }
    let message = err?.message ?? `Request failed (${res.status})`
    if (err?.fields) {
      const first = Object.entries(err.fields)[0]
      if (first) message = `${first[0]}: ${Array.isArray(first[1]) ? first[1][0] : String(first[1])}`
    }
    throw new ApiError(res.status, err?.code ?? 'error', message, err?.fields)
  }
  return data as T
}

/** Download a streamed export (CSV/JSONL) with the auth header and save it via a temporary link. */
async function download(path: string, params?: Query): Promise<{ rows: number; filename: string }> {
  const headers: Record<string, string> = {}
  const token = tokenStore.get()
  if (token) headers.Authorization = `Token ${token}`
  const res = await fetch(`${BASE}${path}${qs(params)}`, { headers })
  if (!res.ok) throw new ApiError(res.status, 'export_failed', `Export failed (${res.status})`)
  const blob = await res.blob()
  const cd = res.headers.get('Content-Disposition') ?? ''
  const filename = /filename="([^"]+)"/.exec(cd)?.[1] ?? 'opsdesk-export.csv'
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
  return { rows: Number(res.headers.get('X-Total-Rows') ?? 0), filename }
}

/** Unauthenticated request for the token-link portal (no session token is sent). */
async function publicRequest<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { method, headers: { Accept: 'application/json', ...(body ? { 'Content-Type': 'application/json' } : {}) }, body: body ? JSON.stringify(body) : undefined })
  const data = await res.json().catch(() => null)
  if (!res.ok) throw new ApiError(res.status, data?.error?.code ?? 'error', data?.error?.message ?? `Request failed (${res.status})`)
  return data as T
}

export const api = {
  download,
  public: publicRequest,
  get: <T>(path: string, params?: Query) => request<T>('GET', path, undefined, params),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body ?? {}),
  patch: <T>(path: string, body: unknown) => request<T>('PATCH', path, body),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
  del: <T>(path: string) => request<T>('DELETE', path),
}
