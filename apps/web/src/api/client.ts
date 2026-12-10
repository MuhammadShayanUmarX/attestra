import type { components } from './schema'

export type Schemas = components['schemas']
export type Project = Schemas['Project']
export type Audit = Schemas['Audit']
export type ApiErrorBody = Schemas['Error']

export type Me = Schemas['Me']

const TOKEN_KEY = 'attestra.token'

export const session = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (t: string) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
}

export class ApiError extends Error {
  readonly status: number
  readonly body: ApiErrorBody
  constructor(status: number, body: ApiErrorBody) {
    super(body.message)
    this.status = status
    this.body = body
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = session.get()
  const res = await fetch(`/v1${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init.headers,
    },
  })
  if (!res.ok) {
    const body = (await res.json().catch(() => ({ code: 'network', message: res.statusText }))) as ApiErrorBody
    if (res.status === 401) session.clear()
    throw new ApiError(res.status, body)
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export interface Page<T> {
  items: T[]
  next_cursor: string | null
}

export type Client = Schemas['Client']
export type Installation = Schemas['Installation']
export type GitRepo = Schemas['GitRepo']
export type ModelProvider = Schemas['ModelProvider']
export type ModelConnection = Schemas['ModelConnection']
export type Finding = Schemas['Finding']
export type AgentStep = Schemas['AgentStep']
export type RepoMap = Schemas['RepoMap']
export interface AuditEvent { seq: number; type: string; message: string; at: string }

export const newIdempotencyKey = () => crypto.randomUUID()
