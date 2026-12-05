import createClient from 'openapi-fetch'
import type { components, paths } from '@/api/schema'

export type S = components['schemas']
export type QueryResponse = S['QueryResponse']
export type TurnOut = S['TurnOut']
export type Citation = S['Citation']
export type Verification = S['Verification']
export type Chart = S['Chart']
export type Computation = S['Computation']
export type ChunkSource = S['ChunkSource']
export type Usage = S['Usage']
export type CompanyOut = S['CompanyOut']
export type CompanyDetail = S['CompanyDetail']
export type FactPoint = S['FactPoint']
export type FactsOut = S['FactsOut']
export type JobOut = S['JobOut']
export type DocumentOut = S['DocumentOut']
export type UserOut = S['UserOut']
export type UsageOut = S['UsageOut']
export type SessionOut = S['SessionOut']
export type ChunkOut = S['ChunkOut']
export type ChunkContext = S['ChunkContext']
export type ApiKeyOut = S['ApiKeyOut']
export type ApiKeyCreated = S['ApiKeyCreated']
export type RegistrantOut = S['RegistrantOut']
export type Stats = S['Stats']
export type SharedThread = S['SharedThread']
export type Metrics = S['Metrics']

// Production builds are served by the API itself, so requests stay on the same origin.
export const API_ORIGIN: string =
  import.meta.env.VITE_API_BASE_URL ?? (import.meta.env.PROD ? '' : 'http://localhost:8000')
/** Absolute origin for display (curl examples, docs links). */
export const PUBLIC_API_ORIGIN: string = API_ORIGIN || (typeof window !== 'undefined' ? window.location.origin : '')

export class ApiError extends Error {
  status: number
  code: string
  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

const OFFLINE = new ApiError(0, 'offline', "Can't reach the FinRAG server. Check that the API is running.")

async function guardedFetch(input: Request): Promise<Response> {
  try {
    return await fetch(input)
  } catch {
    throw OFFLINE
  }
}

export const client = createClient<paths>({
  baseUrl: API_ORIGIN,
  credentials: 'include', // the API identifies visitors with an httpOnly cookie
  fetch: guardedFetch,
})

type ErrorEnvelope = { error?: { code?: string; message?: string } }

export function toApiError(status: number, body: unknown): ApiError {
  const err = (body as ErrorEnvelope | undefined)?.error
  return new ApiError(status, err?.code ?? 'error', err?.message ?? `Request failed (${status})`)
}

/** Unwrap an openapi-fetch result: the data, or a thrown ApiError. */
export async function unwrap<T>(call: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<T> {
  const { data, error, response } = await call
  if (!response.ok || error !== undefined) throw toApiError(response.status, error)
  return data as T
}

/** The API can't be reached: network failure, or a proxy/gateway error in front of it (D-13). */
export function isUnreachable(e: unknown): boolean {
  if (!(e instanceof ApiError)) return false
  if (e.status === 0 || e.status === 502 || e.status === 504) return true
  // a 503 from our own API carries a code (budget, model key, database); a proxy's has none
  return e.status === 503 && e.code === 'error'
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError || e instanceof Error) return e.message
  return 'Something went wrong.'
}
