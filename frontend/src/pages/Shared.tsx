import { useQuery } from '@tanstack/react-query'
import { ArrowRight } from 'lucide-react'
import { lazy, Suspense, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { AnswerCard } from '@/components/answer/AnswerCard'
import { Logo } from '@/components/layout/Logo'
import { Button } from '@/components/ui/button'
import { EmptyState, Skeleton } from '@/components/ui/primitives'
import { EvidenceProvider, useEvidence } from '@/hooks/evidence'
import { qk } from '@/hooks/queries'
import { fromTurn } from '@/lib/answer'
import { client, unwrap } from '@/lib/api'
import { formatDate, threadTitle } from '@/lib/format'

const EvidencePanel = lazy(() =>
  import('@/components/evidence/EvidencePanel').then((m) => ({ default: m.EvidencePanel })),
)

function Content() {
  const { token = '' } = useParams()
  const thread = useQuery({
    queryKey: qk.shared(token),
    queryFn: () => unwrap(client.GET('/api/v1/shared/{token}', { params: { path: { token } } })),
    retry: false,
  })
  const { target } = useEvidence()
  const [wide, setWide] = useState(() => window.matchMedia('(min-width: 1024px)').matches)
  useEffect(() => {
    const mq = window.matchMedia('(min-width: 1024px)')
    const on = () => setWide(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])

  return (
    <div className="flex h-dvh flex-col">
      <header className="flex items-center gap-3 border-b border-border bg-surface px-5 py-3">
        <Logo />
        <span className="hidden text-sm text-fg-subtle sm:inline">Shared research thread · read-only</span>
        <Button size="sm" className="ml-auto" asChild>
          <Link to="/app">
            Ask your own question <ArrowRight />
          </Link>
        </Button>
      </header>
      <div className="flex min-h-0 flex-1">
        <main id="main" tabIndex={-1} className="min-w-0 flex-1 overflow-y-auto scrollbar-thin focus:outline-none">
          <div className="mx-auto max-w-3xl space-y-5 px-4 py-8 sm:px-6">
            {thread.isLoading ? (
              <Skeleton className="h-64 w-full" />
            ) : thread.isError ? (
              <EmptyState title="This link doesn't work" description="It may have been revoked by its owner." />
            ) : (
              <>
                <div className="mb-2">
                  <h1 className="text-2xl font-semibold tracking-tight break-words">
                    {thread.data!.title || thread.data!.turns[0]
                      ? threadTitle(thread.data!.title, thread.data!.turns[0]?.raw_question)
                      : 'Research thread'}
                  </h1>
                  <p className="mt-1 text-sm text-fg-subtle">{formatDate(thread.data!.created_at)}</p>
                </div>
                {thread.data!.turns.map((t) => (
                  <AnswerCard key={t.turn_id} answer={fromTurn(t)} />
                ))}
              </>
            )}
          </div>
        </main>
        {target && (
          <div
            className={
              wide
                ? 'w-[min(460px,40vw)] shrink-0 border-l border-border'
                : 'fixed inset-x-0 bottom-0 z-40 h-[75dvh] rounded-t-2xl border-t border-border shadow-card'
            }
          >
            <Suspense fallback={null}>
              <EvidencePanel />
            </Suspense>
          </div>
        )}
      </div>
    </div>
  )
}

export default function Shared() {
  return (
    <EvidenceProvider>
      <Content />
    </EvidenceProvider>
  )
}
