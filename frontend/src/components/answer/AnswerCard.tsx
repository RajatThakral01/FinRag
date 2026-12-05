import {
  AlertTriangle,
  ArrowUpRight,
  Ban,
  CornerDownRight,
  Database,
  FileSearch,
  History,
  Plus,
  RotateCcw,
  Sparkles,
  Timer,
  Zap,
} from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { AnswerView } from '@/lib/answer'
import { sourceLabel } from '@/lib/answer'
import { formatCost, formatMs } from '@/lib/format'
import { citationTarget, useEvidence } from '@/hooks/evidence'
import type { PendingAsk } from '@/hooks/ask'
import { useAddCompany, useMe } from '@/hooks/queries'
import { Badge } from '@/components/ui/primitives'
import { Button } from '@/components/ui/button'
import { useToast } from '@/components/ui/toast'
import { errorMessage } from '@/lib/api'
import { cn } from '@/lib/utils'
import { AnswerMarkdown } from './AnswerMarkdown'
import { ChartCard } from './ChartCard'
import { StageTimeline } from './StageTimeline'
import { hasVerification, VerificationBadge, VerificationDetails } from './Verification'

function Question({ text, resolved }: { text: string; resolved?: string }) {
  return (
    <div className="mb-4">
      <h2 className="text-[17px] leading-snug font-semibold tracking-tight text-fg">{text}</h2>
      {resolved && resolved !== text && (
        <p className="mt-1.5 flex items-center gap-1.5 text-[13px] text-fg-subtle">
          <CornerDownRight className="size-3.5" aria-hidden />
          Interpreted as “{resolved}”
        </p>
      )}
    </div>
  )
}

const NOTICE: Record<string, { icon: typeof Ban; tone: 'warn' | 'neutral' | 'bad'; title: string }> = {
  refusal: { icon: Ban, tone: 'neutral', title: 'Outside what FinRAG covers' },
  withheld: { icon: AlertTriangle, tone: 'bad', title: 'Answer withheld — figures failed verification' },
  no_evidence: { icon: FileSearch, tone: 'warn', title: 'No supporting passages found' },
}

function AddCompanies({ tickers }: { tickers: string[] }) {
  const add = useAddCompany()
  const me = useMe()
  const { toast } = useToast()
  const [queued, setQueued] = useState<string[]>([])
  if (!me.data?.can_ingest) return null
  return (
    <div className="mt-4 flex flex-wrap gap-2">
      {tickers.map((t) =>
        queued.includes(t) ? (
          <Button key={t} variant="outline" size="sm" asChild>
            <Link to="/app/library">Indexing {t} — view progress</Link>
          </Button>
        ) : (
          <Button
            key={t}
            size="sm"
            disabled={add.isPending}
            onClick={() =>
              add.mutate(
                { ticker: t },
                {
                  onSuccess: () => {
                    setQueued((q) => [...q, t])
                    toast({
                      tone: 'success',
                      title: `Adding ${t}`,
                      description: 'Indexing its 10-Ks takes about a minute per filing.',
                    })
                  },
                  onError: (e) => toast({ tone: 'error', title: `Couldn't add ${t}`, description: errorMessage(e) }),
                },
              )
            }
          >
            <Plus /> Add {t}
          </Button>
        ),
      )}
    </div>
  )
}

function Sources({ answer }: { answer: AnswerView }) {
  const { open } = useEvidence()
  if (!answer.citations.length) return null
  return (
    <div className="mt-5">
      <p className="mb-2 text-xs font-medium tracking-wide text-fg-subtle uppercase">Sources</p>
      <ol className="grid gap-1.5 sm:grid-cols-2">
        {answer.citations.map((c) => (
          <li key={c.n}>
            <button
              onClick={() => open(citationTarget(c, answer.citations))}
              className="group flex w-full items-center gap-2.5 rounded-lg border border-border bg-surface px-2.5 py-2 text-left text-[13px] transition-colors hover:border-accent/40 hover:bg-accent-soft/40"
            >
              <span className="flex h-5 min-w-5 items-center justify-center rounded bg-accent-soft font-mono text-[11px] font-semibold text-accent">
                {c.n}
              </span>
              <span className="min-w-0 flex-1 truncate text-fg-muted group-hover:text-fg">{sourceLabel(c)}</span>
              {c.chunk_type === 'xbrl' ? (
                <Database className="size-3.5 shrink-0 text-fg-subtle" aria-label="Structured data" />
              ) : (
                <ArrowUpRight className="size-3.5 shrink-0 text-fg-subtle" aria-hidden />
              )}
            </button>
          </li>
        ))}
      </ol>
    </div>
  )
}

function Meta({ answer, showTrace, onTrace }: { answer: AnswerView; showTrace: boolean; onTrace: () => void }) {
  const u = answer.usage
  const v = answer.verification
  const [open, setOpen] = useState(false)
  const expandable = hasVerification(v) && (v.figures.length > 0 || answer.computations.length > 0)
  return (
    <div className="mt-5 border-t border-border pt-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-fg-subtle">
        {hasVerification(v) && (
          <VerificationBadge verification={v} expandable={expandable} open={open} onToggle={() => setOpen((o) => !o)} />
        )}
        <div className="ml-auto flex items-center gap-3 tabular">
          {answer.replayed ? (
            <span
              className="inline-flex items-center gap-1 text-warn"
              title="Today's usage budget is spent, so this verified answer to the same question was shown from history"
            >
              <History className="size-3.5" aria-hidden /> from history
            </span>
          ) : (
            answer.cacheHit && (
              <span
                className="inline-flex items-center gap-1"
                title="Retrieval reused from a recent identical question"
              >
                <Zap className="size-3.5" aria-hidden /> cached
              </span>
            )
          )}
          {u && (
            <button
              onClick={onTrace}
              className="no-print inline-flex items-center gap-1 rounded hover:text-fg"
              aria-expanded={showTrace}
              title="Show trace"
            >
              {/* the visible text is the accessible name; "trace" is added for screen readers (D-21) */}
              <Timer className="size-3.5" aria-hidden />
              {formatMs(u.latency_ms)} · {formatCost(u.cost_usd)}
              <span className="sr-only"> · show trace</span>
            </button>
          )}
        </div>
      </div>
      {open && hasVerification(v) && (
        <VerificationDetails verification={v} citations={answer.citations} computations={answer.computations} />
      )}
    </div>
  )
}

function Trace({ answer }: { answer: AnswerView }) {
  const u = answer.usage
  if (!u) return null
  const max = Math.max(1, ...u.by_node.map((n) => n.latency_ms))
  return (
    <div className="mt-3 animate-fade-in rounded-xl border border-border bg-surface-2/50 p-4 text-[13px]">
      <p className="mb-3 text-xs font-medium tracking-wide text-fg-subtle uppercase">Trace — model calls</p>
      <div className="space-y-2">
        {u.by_node.map((n, i) => (
          <div key={i} className="grid grid-cols-[90px_1fr_auto] items-center gap-3 tabular">
            <span className="truncate font-mono text-fg-muted">{n.node}</span>
            <div className="h-1.5 overflow-hidden rounded-full bg-surface-3">
              <div className="h-full rounded-full bg-accent" style={{ width: `${(n.latency_ms / max) * 100}%` }} />
            </div>
            <span className="text-right text-fg-subtle">
              {formatMs(n.latency_ms)} · {n.input_tokens.toLocaleString()}→{n.output_tokens.toLocaleString()} tok
              {n.effort ? ` · ${n.effort}` : ''}
            </span>
          </div>
        ))}
      </div>
      <p className="mt-3 text-fg-subtle tabular">
        {u.llm_calls} calls · {u.input_tokens.toLocaleString()} input / {u.output_tokens.toLocaleString()} output tokens
        · {formatCost(u.cost_usd)} · {formatMs(u.latency_ms)} end to end
      </p>
    </div>
  )
}

export function AnswerCard({
  answer,
  followups,
  onFollowup,
}: {
  answer: AnswerView
  followups?: string[]
  onFollowup?: (q: string) => void
}) {
  const [trace, setTrace] = useState(false)
  const notice = NOTICE[answer.source]
  return (
    <article className="scroll-mt-16 animate-fade-in rounded-2xl border border-border bg-surface p-5 shadow-card sm:p-6">
      <Question text={answer.question} resolved={answer.resolvedQuestion} />
      {notice && (
        <Badge tone={notice.tone} className="mb-3 h-6 px-2 text-[12px]">
          <notice.icon aria-hidden /> {notice.title}
        </Badge>
      )}
      {answer.source === 'direct' && (
        <Badge tone="accent" className="mb-3 h-6 px-2 text-[12px]">
          <Sparkles aria-hidden /> General knowledge — not from filings
        </Badge>
      )}
      <AnswerMarkdown text={answer.answer} citations={answer.citations} />
      {answer.error && answer.source === 'generated' && (
        <p className="mt-3 flex items-start gap-2 rounded-lg bg-warn-soft px-3 py-2 text-[13px] text-warn">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden /> {answer.error}
        </p>
      )}
      {answer.suggestedTickers.length > 0 && <AddCompanies tickers={answer.suggestedTickers} />}
      {answer.chart && (
        <div className="mt-5">
          <ChartCard chart={answer.chart} />
        </div>
      )}
      <Sources answer={answer} />
      <Meta answer={answer} showTrace={trace} onTrace={() => setTrace((t) => !t)} />
      {trace && <Trace answer={answer} />}
      {followups && followups.length > 0 && onFollowup && (
        <div className="no-print mt-5 flex flex-wrap gap-2">
          {followups.map((q) => (
            <button
              key={q}
              onClick={() => onFollowup(q)}
              className="rounded-full border border-border bg-surface px-3 py-1.5 text-left text-[13px] text-fg-muted transition-colors hover:border-accent/40 hover:text-fg"
            >
              {q}
            </button>
          ))}
        </div>
      )}
    </article>
  )
}

const ERROR_COPY: Record<string, { title: string; action?: { to: string; label: string } }> = {
  quota_exceeded: {
    title: "You've reached today's limit",
    action: { to: '/app/settings', label: 'Create a free account' },
  },
  budget_exceeded: { title: "Today's usage budget is spent" },
  rate_limited: { title: 'Slow down a little' },
  llm_not_configured: { title: 'The model is not configured' },
  llm_unavailable: { title: 'The model is unavailable' },
  offline: { title: "Can't reach the server" },
}

export function PendingCard({
  pending,
  onRetry,
  onDismiss,
}: {
  pending: PendingAsk
  onRetry: () => void
  onDismiss: () => void
}) {
  const err = pending.error
  const copy = err ? (ERROR_COPY[err.code] ?? { title: 'Something went wrong' }) : null
  return (
    <article
      className={cn(
        'scroll-mt-16 animate-fade-in rounded-2xl border bg-surface p-5 shadow-card sm:p-6',
        err ? 'border-bad/30' : 'border-accent/30',
      )}
      aria-busy={!err}
    >
      <Question text={pending.question} />
      {err && copy ? (
        <div role="alert">
          <p className="font-medium text-bad">{copy.title}</p>
          <p className="mt-1 text-sm text-fg-muted">{err.message}</p>
          <div className="mt-4 flex gap-2">
            {copy.action && err.message.includes('account') ? (
              <Button size="sm" asChild>
                <Link to={copy.action.to}>{copy.action.label}</Link>
              </Button>
            ) : (
              <Button size="sm" onClick={onRetry}>
                <RotateCcw /> Try again
              </Button>
            )}
            <Button size="sm" variant="ghost" onClick={onDismiss}>
              Dismiss
            </Button>
          </div>
        </div>
      ) : (
        <>
          <StageTimeline stages={pending.stages} startedAt={pending.startedAt} />
          {pending.chart && (
            <div className="mt-5 opacity-80">
              <ChartCard chart={pending.chart} />
            </div>
          )}
        </>
      )}
    </article>
  )
}
