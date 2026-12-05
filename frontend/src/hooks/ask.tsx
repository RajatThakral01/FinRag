import { useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react'
import { API_ORIGIN, ApiError, toApiError, type Chart, type QueryResponse, type TurnOut } from '@/lib/api'
import { responseToTurn } from '@/lib/answer'
import { readSse } from '@/lib/sse'
import { qk } from './queries'

export type Stage = { stage: string; label: string; detail: string; at: number }

export type PendingAsk = {
  question: string
  stages: Stage[]
  startedAt: number
  chart: Chart | null
  error: ApiError | null
}

type AskApi = {
  pending: Record<string, PendingAsk>
  ask: (sessionId: string, question: string) => Promise<void>
  dismiss: (sessionId: string) => void
}

const Ctx = createContext<AskApi | null>(null)

/** Runs questions over SSE; keeps in-flight state per thread so navigation doesn't lose it. */
export function AskProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const [pending, setPending] = useState<Record<string, PendingAsk>>({})
  const inflight = useRef(new Set<string>())

  const patch = useCallback((id: string, fn: (p: PendingAsk) => PendingAsk) => {
    setPending((all) => (all[id] ? { ...all, [id]: fn(all[id]) } : all))
  }, [])

  const dismiss = useCallback((id: string) => {
    setPending((all) => {
      const rest = { ...all }
      delete rest[id]
      return rest
    })
  }, [])

  const ask = useCallback(
    async (sessionId: string, question: string) => {
      if (inflight.current.has(sessionId)) return
      inflight.current.add(sessionId)
      const started = performance.now()
      setPending((all) => ({
        ...all,
        [sessionId]: { question, stages: [], startedAt: started, chart: null, error: null },
      }))
      const fail = (error: ApiError) => patch(sessionId, (p) => ({ ...p, error }))
      try {
        let res: Response
        try {
          res = await fetch(`${API_ORIGIN}/api/v1/sessions/${encodeURIComponent(sessionId)}/query/stream`, {
            method: 'POST',
            credentials: 'include',
            headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
            body: JSON.stringify({ question }),
          })
        } catch {
          return fail(new ApiError(0, 'offline', "Can't reach the FinRAG server. Check your connection and try again."))
        }
        if (!res.ok) {
          const body = await res.json().catch(() => undefined)
          return fail(toApiError(res.status, body))
        }
        let answered = false
        for await (const ev of readSse(res)) {
          if (ev.event === 'stage') {
            const s = ev.data as Omit<Stage, 'at'>
            patch(sessionId, (p) => ({ ...p, stages: [...p.stages, { ...s, at: performance.now() - started }] }))
          } else if (ev.event === 'chart') {
            patch(sessionId, (p) => ({ ...p, chart: ev.data as Chart }))
          } else if (ev.event === 'answer') {
            answered = true
            const r = ev.data as QueryResponse
            qc.setQueryData<TurnOut[]>(qk.turns(sessionId), (turns = []) => [
              ...turns,
              responseToTurn(r, turns.length + 1),
            ])
          } else if (ev.event === 'error') {
            const e = ev.data as { code: string; message: string }
            return fail(new ApiError(500, e.code, e.message))
          }
        }
        if (!answered) return fail(new ApiError(0, 'interrupted', 'The answer was interrupted. Please try again.'))
        dismiss(sessionId)
      } finally {
        inflight.current.delete(sessionId)
        qc.invalidateQueries({ queryKey: qk.sessions })
        qc.invalidateQueries({ queryKey: qk.usage })
      }
    },
    [qc, patch, dismiss],
  )

  const value = useMemo(() => ({ pending, ask, dismiss }), [pending, ask, dismiss])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useAsk() {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('useAsk outside AskProvider')
  return ctx
}
