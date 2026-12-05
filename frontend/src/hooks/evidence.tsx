import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react'
import type { Citation } from '@/lib/api'

export type EvidenceTarget = {
  chunkId: string
  quotes: string[]
  label?: string
  sourceUrl?: string | null
  /** all citations of the answer, for prev/next navigation */
  siblings?: Citation[]
}

type EvidenceApi = {
  target: EvidenceTarget | null
  open: (t: EvidenceTarget) => void
  close: () => void
}

const Ctx = createContext<EvidenceApi | null>(null)

export function EvidenceProvider({ children }: { children: ReactNode }) {
  const [target, setTarget] = useState<EvidenceTarget | null>(null)
  const open = useCallback((t: EvidenceTarget) => setTarget(t), [])
  const close = useCallback(() => setTarget(null), [])
  const value = useMemo(() => ({ target, open, close }), [target, open, close])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useEvidence() {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('useEvidence outside EvidenceProvider')
  return ctx
}

export function citationTarget(c: Citation, siblings?: Citation[]): EvidenceTarget {
  return { chunkId: c.chunk_id, quotes: c.quotes ?? [], sourceUrl: c.source_url, siblings }
}
