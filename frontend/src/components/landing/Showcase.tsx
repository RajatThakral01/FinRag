import { ArrowRight } from 'lucide-react'
import { lazy, Suspense, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { AnswerCard } from '@/components/answer/AnswerCard'
import { EvidenceProvider, useEvidence } from '@/hooks/evidence'
import type { S } from '@/lib/api'
import { fromTurn } from '@/lib/answer'
import { cn } from '@/lib/utils'

const EvidencePanel = lazy(() =>
  import('@/components/evidence/EvidencePanel').then((m) => ({ default: m.EvidencePanel })),
)

type Item = S['ShowcaseItem']

function Panel() {
  const { target } = useEvidence()
  if (!target) return null
  return (
    <div className="fixed inset-x-0 bottom-0 z-40 h-[75dvh] rounded-t-2xl border-t border-border shadow-card lg:inset-x-auto lg:top-0 lg:right-0 lg:h-dvh lg:w-[460px] lg:rounded-none lg:border-t-0 lg:border-l">
      <Suspense fallback={null}>
        <EvidencePanel />
      </Suspense>
    </div>
  )
}

function Body({ items }: { items: Item[] }) {
  const [active, setActive] = useState(0)
  const { close } = useEvidence()
  useEffect(() => close(), [active, close])
  const item = items[Math.min(active, items.length - 1)]
  return (
    <>
      {items.length > 1 && (
        <div role="tablist" aria-label="Example answers" className="mb-4 flex flex-wrap gap-2">
          {items.map((it, i) => (
            <button
              key={it.token}
              role="tab"
              aria-selected={i === active}
              onClick={() => setActive(i)}
              className={cn(
                'max-w-xs truncate rounded-full border px-3 py-1.5 text-[13px]',
                i === active
                  ? 'border-accent/40 bg-accent-soft text-accent'
                  : 'border-border text-fg-muted hover:text-fg',
              )}
            >
              {it.turn.raw_question}
            </button>
          ))}
        </div>
      )}
      <AnswerCard answer={fromTurn(item.turn)} />
      <Link
        to={`/shared/${item.token}`}
        className="mt-4 inline-flex items-center gap-1.5 text-sm text-accent hover:underline"
      >
        Open the full thread <ArrowRight className="size-4" aria-hidden />
      </Link>
      <Panel />
    </>
  )
}

/** Real answers that an admin featured (GET /showcase). Rendered only when there are some. */
export default function Showcase({ items }: { items: Item[] }) {
  return (
    <section id="example" className="border-t border-border py-20">
      <div className="mx-auto max-w-3xl px-5">
        <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">A real answer, unedited</h2>
        <p className="mt-2 mb-8 text-fg-muted">
          Hover a citation to see the quoted line, click it to open the filing passage, and expand the badge to see
          every figure that was checked.
        </p>
        <EvidenceProvider>
          <Body items={items} />
        </EvidenceProvider>
      </div>
    </section>
  )
}
