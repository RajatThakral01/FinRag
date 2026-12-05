import { ShieldAlert, ShieldCheck, ShieldQuestion, ChevronDown, Calculator } from 'lucide-react'
import type { Citation, Computation, Verification } from '@/lib/api'
import { Badge } from '@/components/ui/primitives'
import { citationTarget, useEvidence } from '@/hooks/evidence'
import { cn } from '@/lib/utils'

type Meta = { tone: 'good' | 'warn' | 'bad' | 'neutral'; icon: typeof ShieldCheck; label: (v: Verification) => string }

const STATUS: Record<string, Meta> = {
  verified: { tone: 'good', icon: ShieldCheck, label: (v) => `${v.verified + v.computed}/${v.total} figures verified` },
  partial: { tone: 'warn', icon: ShieldAlert, label: (v) => `${v.verified + v.computed}/${v.total} figures verified` },
  unverified: { tone: 'bad', icon: ShieldAlert, label: () => 'Figures could not be verified' },
  no_figures: { tone: 'neutral', icon: ShieldQuestion, label: () => 'No figures to verify' },
}

const FIGURE_STATUS: Record<string, { tone: 'good' | 'warn' | 'bad' | 'accent'; text: string }> = {
  verified: { tone: 'good', text: 'In source' },
  computed: { tone: 'accent', text: 'Calculated' },
  given: { tone: 'accent', text: 'From question' },
  unverified: { tone: 'bad', text: 'Not found' },
}

export function hasVerification(v: Verification | null): v is Verification {
  return Boolean(v?.status && v.status !== 'not_applicable')
}

export function VerificationBadge({
  verification,
  expandable,
  open,
  onToggle,
}: {
  verification: Verification
  expandable: boolean
  open: boolean
  onToggle: () => void
}) {
  const meta = STATUS[verification.status ?? 'no_figures'] ?? STATUS.no_figures
  const Icon = meta.icon
  return (
    <button
      type="button"
      disabled={!expandable}
      onClick={onToggle}
      aria-expanded={open}
      className="group inline-flex items-center gap-1.5 disabled:cursor-default"
    >
      <Badge tone={meta.tone} className="h-6 px-2 text-[12px]">
        <Icon aria-hidden />
        {meta.label(verification)}
      </Badge>
      {expandable && (
        <ChevronDown className={cn('size-3.5 text-fg-subtle transition-transform', open && 'rotate-180')} aria-hidden />
      )}
    </button>
  )
}

export function VerificationDetails({
  verification,
  citations,
  computations,
}: {
  verification: Verification
  citations: Citation[]
  computations: Computation[]
}) {
  const { open: openEvidence } = useEvidence()
  const byChunk = new Map(citations.map((c) => [c.chunk_id, c]))
  return (
    <div className="mt-3 animate-fade-in space-y-5 rounded-xl border border-border bg-surface-2/50 p-4">
      {verification.figures.length > 0 && (
        <div>
          <p className="mb-2 text-xs font-medium tracking-wide text-fg-subtle uppercase">Every figure in the answer</p>
          <table className="w-full text-[13px] tabular">
            <tbody>
              {verification.figures.map((f, i) => {
                const st = FIGURE_STATUS[f.status] ?? FIGURE_STATUS.unverified
                const cit = f.source ? byChunk.get(f.source) : undefined
                return (
                  <tr key={i} className="border-b border-border last:border-0">
                    <td className="py-1.5 pr-3 font-mono font-medium">{f.text}</td>
                    <td className="py-1.5 pr-3">
                      <Badge tone={st.tone}>{st.text}</Badge>
                    </td>
                    <td className="py-1.5 text-right text-fg-muted">
                      {cit ? (
                        <button
                          className="text-accent hover:underline"
                          onClick={() => openEvidence(citationTarget(cit, citations))}
                        >
                          Source [{cit.n}]
                        </button>
                      ) : f.source?.startsWith('compute:') ? (
                        `Calculation ${Number(f.source.split(':')[1]) + 1}`
                      ) : f.source ? (
                        // matched in a retrieved passage the answer didn't cite (QA Phase E, D-11)
                        <button
                          className="text-accent hover:underline"
                          onClick={() => openEvidence({ chunkId: f.source!, quotes: [f.text], siblings: citations })}
                        >
                          {f.source.startsWith('xbrl-') ? 'XBRL data' : 'Retrieved passage'}
                        </button>
                      ) : null}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      {computations.length > 0 && <Computations computations={computations} />}
    </div>
  )
}

export function Computations({ computations }: { computations: Computation[] }) {
  return (
    <div>
      <p className="mb-2 text-xs font-medium tracking-wide text-fg-subtle uppercase">
        Calculations (run in code, not by the model)
      </p>
      <ul className="space-y-2">
        {computations.map((c, i) => (
          <li key={i} className="flex items-start gap-2.5 text-[13px]">
            <Calculator className="mt-0.5 size-3.5 shrink-0 text-accent" aria-hidden />
            <div className="min-w-0">
              <p className="font-mono font-medium tabular break-words">{c.display}</p>
              <p className="mt-0.5 text-fg-muted">
                {c.inputs.map((inp) => inp.label).join(' · ')}
                {c.inputs_verified === false && <span className="ml-2 text-warn">inputs not all found in sources</span>}
              </p>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}
