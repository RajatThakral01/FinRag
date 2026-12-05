import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { client, unwrap } from '@/lib/api'
import type { JobOut } from '@/lib/api'

export const qk = {
  me: ['me'] as const,
  usage: ['usage'] as const,
  sessions: ['sessions'] as const,
  turns: (id: string) => ['turns', id] as const,
  sessionDocs: (id: string) => ['session-docs', id] as const,
  companies: ['companies'] as const,
  company: (t: string) => ['company', t] as const,
  facts: (t: string) => ['facts', t] as const,
  jobs: ['jobs'] as const,
  documents: ['documents'] as const,
  apiKeys: ['api-keys'] as const,
  stats: ['stats'] as const,
  chunkContext: (id: string) => ['chunk-context', id] as const,
  search: (q: string) => ['edgar-search', q] as const,
  shared: (t: string) => ['shared', t] as const,
  metrics: (days: number) => ['admin-metrics', days] as const,
  showcase: ['showcase'] as const,
}

export const useMe = () =>
  useQuery({ queryKey: qk.me, queryFn: () => unwrap(client.GET('/api/v1/me')), staleTime: 60_000 })

export const useUsage = () => useQuery({ queryKey: qk.usage, queryFn: () => unwrap(client.GET('/api/v1/usage')) })

export const useSessions = () =>
  useQuery({ queryKey: qk.sessions, queryFn: () => unwrap(client.GET('/api/v1/sessions')) })

export const useTurns = (sessionId: string | undefined) =>
  useQuery({
    queryKey: qk.turns(sessionId ?? ''),
    queryFn: () =>
      unwrap(client.GET('/api/v1/sessions/{session_id}/turns', { params: { path: { session_id: sessionId! } } })),
    enabled: Boolean(sessionId),
  })

export const useSessionDocuments = (sessionId: string | undefined) =>
  useQuery({
    queryKey: qk.sessionDocs(sessionId ?? ''),
    queryFn: () =>
      unwrap(client.GET('/api/v1/sessions/{session_id}/documents', { params: { path: { session_id: sessionId! } } })),
    enabled: Boolean(sessionId),
  })

export const useCompanies = () =>
  useQuery({ queryKey: qk.companies, queryFn: () => unwrap(client.GET('/api/v1/companies')), staleTime: 30_000 })

export const useCompany = (ticker: string) =>
  useQuery({
    queryKey: qk.company(ticker),
    queryFn: () => unwrap(client.GET('/api/v1/companies/{ticker}', { params: { path: { ticker } } })),
    retry: (n, e) => (e as { status?: number }).status !== 404 && n < 2,
  })

export const useFacts = (ticker: string | undefined) =>
  useQuery({
    queryKey: qk.facts(ticker ?? ''),
    queryFn: () => unwrap(client.GET('/api/v1/companies/{ticker}/facts', { params: { path: { ticker: ticker! } } })),
    enabled: Boolean(ticker),
    staleTime: 5 * 60_000,
  })

const isActive = (j: JobOut) => j.status === 'queued' || j.status === 'running'

export const useJobs = () =>
  useQuery({
    queryKey: qk.jobs,
    queryFn: () => unwrap(client.GET('/api/v1/jobs')),
    refetchInterval: (q) => ((q.state.data ?? []).some(isActive) ? 1500 : false),
  })

export const useDocuments = () =>
  useQuery({
    queryKey: qk.documents,
    queryFn: () => unwrap(client.GET('/api/v1/documents')),
    refetchInterval: (q) => ((q.state.data ?? []).some((d) => d.status === 'processing') ? 2000 : false),
  })

export const useApiKeys = (enabled: boolean) =>
  useQuery({ queryKey: qk.apiKeys, queryFn: () => unwrap(client.GET('/api/v1/api-keys')), enabled })

export const useStats = () =>
  useQuery({ queryKey: qk.stats, queryFn: () => unwrap(client.GET('/api/v1/stats')), staleTime: 60_000 })

export const useShowcase = () =>
  useQuery({ queryKey: qk.showcase, queryFn: () => unwrap(client.GET('/api/v1/showcase')), staleTime: 60_000 })

export const useChunkContext = (chunkId: string | null) =>
  useQuery({
    queryKey: qk.chunkContext(chunkId ?? ''),
    queryFn: () =>
      unwrap(
        client.GET('/api/v1/chunks/{chunk_id}/context', {
          params: { path: { chunk_id: chunkId! }, query: { before: 2, after: 2 } },
        }),
      ),
    enabled: Boolean(chunkId),
    staleTime: Infinity,
  })

export const useEdgarSearch = (q: string) =>
  useQuery({
    queryKey: qk.search(q),
    queryFn: () => unwrap(client.GET('/api/v1/companies/search', { params: { query: { q } } })),
    enabled: q.trim().length > 0,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  })

export const useMetrics = (days: number, enabled: boolean) =>
  useQuery({
    queryKey: qk.metrics(days),
    queryFn: () => unwrap(client.GET('/api/v1/admin/metrics', { params: { query: { days } } })),
    enabled,
    refetchInterval: 60_000,
  })

// ── mutations ────────────────────────────────────────────────────────────────

export function useCreateSession() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (title?: string) => unwrap(client.POST('/api/v1/sessions', { body: title ? { title } : {} })),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.sessions }),
  })
}

export function useRenameSession() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      unwrap(
        client.PUT('/api/v1/sessions/{session_id}/title', { params: { path: { session_id: id } }, body: { title } }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.sessions }),
  })
}

export function useDeleteSession() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(client.DELETE('/api/v1/sessions/{session_id}', { params: { path: { session_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.sessions }),
  })
}

export function useShareSession() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, share }: { id: string; share: boolean }) => {
      const opts = { params: { path: { session_id: id } } }
      if (share) return (await unwrap(client.POST('/api/v1/sessions/{session_id}/share', opts))).token
      await unwrap(client.DELETE('/api/v1/sessions/{session_id}/share', opts))
      return null
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.sessions }),
  })
}

export function useAttachDocuments(sessionId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (ids: number[]) =>
      unwrap(
        client.PUT('/api/v1/sessions/{session_id}/documents', {
          params: { path: { session_id: sessionId } },
          body: { document_ids: ids },
        }),
      ),
    onSuccess: (docs) => qc.setQueryData(qk.sessionDocs(sessionId), docs),
  })
}

export function useAddCompany() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ ticker, years = 3 }: { ticker: string; years?: number }) =>
      unwrap(client.POST('/api/v1/companies', { body: { ticker, years, force: false } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.jobs }),
  })
}

export function useDeleteCompany() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (ticker: string) =>
      unwrap(client.DELETE('/api/v1/companies/{ticker}', { params: { path: { ticker } } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: qk.companies })
      qc.invalidateQueries({ queryKey: qk.stats })
    },
  })
}

export function useUploadDocument() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData()
      form.append('file', file)
      return unwrap(
        client.POST('/api/v1/documents', {
          // openapi-fetch serializes FormData as-is
          body: form as unknown as { file: string },
          bodySerializer: (b) => b as unknown as FormData,
        }),
      )
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.documents }),
  })
}

export function useDeleteDocument() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) =>
      unwrap(client.DELETE('/api/v1/documents/{document_id}', { params: { path: { document_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.documents }),
  })
}

export function useAuth() {
  const qc = useQueryClient()
  const refresh = () => qc.invalidateQueries()
  return {
    register: useMutation({
      mutationFn: (body: { email: string; password: string }) => unwrap(client.POST('/api/v1/auth/register', { body })),
      onSuccess: refresh,
    }),
    login: useMutation({
      mutationFn: (body: { email: string; password: string }) => unwrap(client.POST('/api/v1/auth/login', { body })),
      onSuccess: refresh,
    }),
    logout: useMutation({
      mutationFn: () => unwrap(client.POST('/api/v1/auth/logout')),
      onSuccess: () => {
        qc.clear()
        refresh()
      },
    }),
  }
}

export function useApiKeyMutations() {
  const qc = useQueryClient()
  return {
    create: useMutation({
      mutationFn: (name: string) => unwrap(client.POST('/api/v1/api-keys', { body: { name } })),
      onSuccess: () => qc.invalidateQueries({ queryKey: qk.apiKeys }),
    }),
    remove: useMutation({
      mutationFn: (id: number) =>
        unwrap(client.DELETE('/api/v1/api-keys/{key_id}', { params: { path: { key_id: id } } })),
      onSuccess: () => qc.invalidateQueries({ queryKey: qk.apiKeys }),
    }),
  }
}

export function useRetryJob() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (jobId: number) =>
      unwrap(client.POST('/api/v1/jobs/{job_id}/retry', { params: { path: { job_id: jobId } } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: qk.jobs })
      qc.invalidateQueries({ queryKey: ['admin-metrics'] })
    },
  })
}

export function useFeatureSession() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, feature }: { id: string; feature: boolean }) => {
      const params = { params: { path: { session_id: id } } }
      if (feature) await unwrap(client.POST('/api/v1/sessions/{session_id}/feature', params))
      else await unwrap(client.DELETE('/api/v1/sessions/{session_id}/feature', params))
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: qk.sessions })
      qc.invalidateQueries({ queryKey: qk.showcase })
    },
  })
}

export function useDeleteMe() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(client.DELETE('/api/v1/me')),
    onSuccess: () => qc.clear(),
  })
}
