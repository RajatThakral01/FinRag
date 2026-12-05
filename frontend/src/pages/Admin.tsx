import { Activity, RotateCcw, ShieldAlert } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Button } from '@/components/ui/button'
import { Badge, Card, EmptyState, ErrorState, PageHeader, Skeleton } from '@/components/ui/primitives'
import { Segmented } from '@/components/ui/segmented'
import { useToast } from '@/components/ui/toast'
import { useMe, useMetrics, useRetryJob } from '@/hooks/queries'
import { errorMessage, type Metrics } from '@/lib/api'
import { formatCost, formatMs, formatPercent } from '@/lib/format'
import { cn, relativeTime } from '@/lib/utils'

const RANGES = { '7D': 7, '14D': 14, '30D': 30, '90D': 90 } as const
type RangeKey = keyof typeof RANGES

const SOURCES = [
  { key: 'generated', label: 'Answered', color: 'var(--chart-1)' },
  { key: 'direct', label: 'Concept', color: 'var(--chart-2)' },
  { key: 'refusal', label: 'Out of scope', color: 'var(--fg-subtle)' },
  { key: 'no_evidence', label: 'No evidence', color: 'var(--chart-3)' },
  { key: 'withheld', label: 'Withheld', color: 'var(--chart-4)' },
  { key: 'error', label: 'Error', color: 'var(--bad)' },
] as const

const axis = { stroke: 'var(--fg-subtle)', fontSize: 12, tickLine: false, axisLine: false }
const tooltipStyle = {
  background: 'var(--surface)',
  border: '1px solid var(--border)',
  borderRadius: 10,
  fontSize: 12,
}
const dayLabel = (d: string) =>
  new Date(`${d}T00:00:00Z`).toLocaleDateString(undefined, { month: 'short', day: 'numeric', timeZone: 'UTC' })

function Kpi({
  label,
  value,
  hint,
  tone,
}: {
  label: string
  value: string
  hint?: string
  tone?: 'good' | 'warn' | 'bad'
}) {
  return (
    <Card className="p-4">
      <p className="text-xs font-medium text-fg-subtle">{label}</p>
      <p
        className={cn(
          'mt-1.5 text-2xl font-semibold tracking-tight tabular',
          tone === 'good' && 'text-good',
          tone === 'warn' && 'text-warn',
          tone === 'bad' && 'text-bad',
        )}
      >
        {value}
      </p>
      {hint && <p className="mt-1 text-xs text-fg-subtle tabular">{hint}</p>}
    </Card>
  )
}

function Kpis({ m }: { m: Metrics }) {
  const t = m.totals
  const b = m.budget
  const spentPct = b.daily_usd > 0 ? b.spent_today_usd / b.daily_usd : 0
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
      <Kpi
        label="Questions"
        value={t.questions.toLocaleString()}
        hint={`${t.active_visitors} visitors · ${t.accounts} accounts`}
      />
      <Kpi
        label="Figures verified"
        value={t.verified_rate == null ? '—' : formatPercent(t.verified_rate * 100, 0)}
        hint="of generated answers"
        tone={
          t.verified_rate == null
            ? undefined
            : t.verified_rate >= 0.9
              ? 'good'
              : t.verified_rate >= 0.7
                ? 'warn'
                : 'bad'
        }
      />
      <Kpi
        label="Latency p50 / p95"
        value={t.latency_p50_ms == null ? '—' : formatMs(t.latency_p50_ms)}
        hint={t.latency_p95_ms == null ? undefined : `p95 ${formatMs(t.latency_p95_ms)}`}
      />
      <Kpi
        label="Cache hits"
        value={t.cache_hit_rate == null ? '—' : formatPercent(t.cache_hit_rate * 100, 0)}
        hint={`${t.replayed} replayed over budget`}
      />
      <Kpi
        label="Spend today"
        value={formatCost(b.spent_today_usd)}
        hint={b.daily_usd > 0 ? `of ${formatCost(b.daily_usd)} budget` : 'no budget cap'}
        tone={spentPct >= 1 ? 'bad' : spentPct >= 0.8 ? 'warn' : undefined}
      />
      <Kpi
        label="Errors"
        value={t.errors.toLocaleString()}
        hint={`${formatCost(t.cost_usd)} spent in range`}
        tone={t.errors ? 'bad' : undefined}
      />
    </div>
  )
}

function QuestionsChart({ m }: { m: Metrics }) {
  const rows = m.series.map((d) => ({ day: dayLabel(d.day), ...d.answer_sources }))
  return (
    <Card className="p-4">
      <p className="mb-3 text-sm font-medium">Questions per day, by outcome</p>
      <ResponsiveContainer width="100%" height={240}>
        <BarChart data={rows} margin={{ top: 4, right: 4, bottom: 0, left: -16 }}>
          <CartesianGrid stroke="var(--border)" vertical={false} />
          <XAxis dataKey="day" {...axis} minTickGap={16} />
          <YAxis {...axis} allowDecimals={false} />
          <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'var(--surface-2)' }} />
          <Legend wrapperStyle={{ fontSize: 12 }} iconType="circle" iconSize={8} />
          {SOURCES.map((s) => (
            <Bar
              key={s.key}
              dataKey={s.key}
              name={s.label}
              stackId="q"
              fill={s.color}
              maxBarSize={28}
              isAnimationActive={false}
            />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </Card>
  )
}

function CostLatencyChart({ m }: { m: Metrics }) {
  const rows = m.series.map((d) => ({ day: dayLabel(d.day), cost: d.cost_usd, p95: d.latency_p95_ms }))
  return (
    <Card className="p-4">
      <p className="mb-3 text-sm font-medium">Model spend per day</p>
      <ResponsiveContainer width="100%" height={240}>
        <BarChart data={rows} margin={{ top: 4, right: 4, bottom: 0, left: -8 }}>
          <CartesianGrid stroke="var(--border)" vertical={false} />
          <XAxis dataKey="day" {...axis} minTickGap={16} />
          <YAxis {...axis} tickFormatter={(v: number) => `$${v.toFixed(2)}`} />
          <Tooltip
            contentStyle={tooltipStyle}
            cursor={{ fill: 'var(--surface-2)' }}
            formatter={(v) => [formatCost(Number(v)), 'Spend']}
          />
          <Bar dataKey="cost" name="Spend" fill="var(--chart-2)" maxBarSize={28} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </Card>
  )
}

function FailedJobs({ m }: { m: Metrics }) {
  const retry = useRetryJob()
  const { toast } = useToast()
  const counts = Object.entries(m.jobs)
  return (
    <Card className="p-4">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <p className="mr-auto text-sm font-medium">Ingestion jobs</p>
        {counts.map(([status, n]) => (
          <Badge key={status} tone={status === 'failed' ? 'bad' : status === 'succeeded' ? 'good' : 'neutral'}>
            {n} {status}
          </Badge>
        ))}
      </div>
      {!m.failed_jobs.length ? (
        <p className="text-sm text-fg-subtle">No failed jobs.</p>
      ) : (
        <ul className="divide-y divide-border">
          {m.failed_jobs.map((j) => (
            <li key={j.id} className="flex items-center gap-3 py-2.5 text-sm">
              <ShieldAlert className="size-4 shrink-0 text-bad" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="truncate">
                  <span className="font-mono text-xs text-fg-subtle">#{j.id}</span> {j.kind.replace('_', ' ')} —{' '}
                  {j.message}
                </p>
                <p className="text-xs text-fg-subtle">
                  {j.attempts} attempt{j.attempts === 1 ? '' : 's'}
                  {j.finished_at && ` · ${relativeTime(j.finished_at)}`}
                </p>
              </div>
              <Button
                variant="outline"
                size="sm"
                disabled={retry.isPending}
                onClick={() =>
                  retry.mutate(j.id, {
                    onSuccess: () => toast({ tone: 'success', title: `Job #${j.id} re-queued` }),
                    onError: (e) => toast({ tone: 'error', title: 'Retry failed', description: errorMessage(e) }),
                  })
                }
              >
                <RotateCcw /> Retry
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

export default function Admin() {
  const me = useMe()
  const [range, setRange] = useState<RangeKey>('14D')
  const isAdmin = me.data?.role === 'admin'
  const metrics = useMetrics(RANGES[range], isAdmin)

  if (me.isLoading) return null
  if (!isAdmin)
    return (
      <div className="p-6 md:p-8">
        <EmptyState
          icon={<ShieldAlert />}
          title="Admins only"
          description="Operations metrics are visible to administrators of this FinRAG server."
          action={
            <Button asChild variant="outline">
              <Link to="/app/settings">Go to settings</Link>
            </Button>
          }
        />
      </div>
    )

  return (
    <div>
      <PageHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Activity className="size-5 text-accent" aria-hidden /> Operations
          </span>
        }
        description="Usage, answer quality, latency and spend from every answered question."
        actions={
          <Segmented label="Range" value={range} options={Object.keys(RANGES) as RangeKey[]} onChange={setRange} />
        }
      />
      <div className="space-y-4 p-6 md:p-8">
        {metrics.isLoading ? (
          <>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
              {Array.from({ length: 6 }, (_, i) => (
                <Skeleton key={i} className="h-24" />
              ))}
            </div>
            <Skeleton className="h-72" />
          </>
        ) : metrics.isError || !metrics.data ? (
          <ErrorState message={errorMessage(metrics.error)} onRetry={() => metrics.refetch()} />
        ) : (
          <>
            <Kpis m={metrics.data} />
            <div className="grid gap-4 xl:grid-cols-2">
              <QuestionsChart m={metrics.data} />
              <CostLatencyChart m={metrics.data} />
            </div>
            <FailedJobs m={metrics.data} />
          </>
        )}
      </div>
    </div>
  )
}
