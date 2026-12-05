import { ArrowDownRight, ArrowUpRight, ExternalLink, MessageSquarePlus, Trash2 } from 'lucide-react'
import { lazy, Suspense, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { Card, EmptyState, ErrorState, PageHeader, Skeleton } from '@/components/ui/primitives'
import { Dialog } from '@/components/ui/overlay'
import { useToast } from '@/components/ui/toast'
import { useCompany, useDeleteCompany, useFacts, useMe } from '@/hooks/queries'
import { errorMessage, type FactsOut } from '@/lib/api'
import { fiscalYearEnd, formatDate, formatPercent, formatValue } from '@/lib/format'
import {
  inRange,
  KPI_METRICS,
  latest,
  marginSeries,
  METRIC_ORDER,
  RANGES,
  toSeries,
  yoy,
  type Range,
} from '@/lib/metrics'
import { Segmented } from '@/components/ui/segmented'
import { cn } from '@/lib/utils'

const MetricChart = lazy(() => import('@/components/charts/MetricChart').then((m) => ({ default: m.MetricChart })))

function Kpi({ label, value, delta, sub }: { label: string; value: string; delta: number | null; sub?: string }) {
  const up = delta !== null && delta >= 0
  return (
    <Card className="p-4">
      <p className="text-[13px] text-fg-muted">{label}</p>
      <p className="mt-1.5 text-2xl font-semibold tracking-tight tabular">{value}</p>
      <div className="mt-1 flex items-center gap-2 text-xs tabular">
        {delta !== null && (
          <span className={cn('inline-flex items-center gap-0.5 font-medium', up ? 'text-good' : 'text-bad')}>
            {up ? <ArrowUpRight className="size-3.5" /> : <ArrowDownRight className="size-3.5" />}
            {formatPercent(Math.abs(delta))}
          </span>
        )}
        {sub && <span className="text-fg-subtle">{sub}</span>}
      </div>
    </Card>
  )
}

function Kpis({ facts }: { facts: FactsOut }) {
  const margin = marginSeries(facts)
  const tiles: { key: string; label: string; value: string; delta: number | null; sub: string }[] = KPI_METRICS.filter(
    (m) => facts.series[m]?.length,
  ).map((m) => {
    const s = facts.series[m]
    const l = latest(s)!
    return {
      key: m,
      label: (facts.labels[m] ?? m).replace(/\s*\(.*\)$/, ''),
      value: formatValue(l.value, l.unit),
      delta: yoy(s),
      sub: `FY${l.fiscal_year} vs prior`,
    }
  })
  const lm = latest(margin)
  if (lm) {
    const prev = margin.at(-2)
    tiles.splice(2, 0, {
      key: 'margin',
      label: 'Operating margin',
      value: formatPercent(lm.value),
      delta: null,
      sub: prev
        ? `${lm.value >= prev.value ? '+' : '−'}${Math.abs(lm.value - prev.value).toFixed(1)} pts vs FY${prev.fiscal_year}`
        : `FY${lm.fiscal_year}`,
    })
  }
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
      {tiles.map((t) => (
        <Kpi key={t.key} label={t.label} value={t.value} delta={t.delta} sub={t.sub} />
      ))}
    </div>
  )
}

function Trend({ facts, ticker }: { facts: FactsOut; ticker: string }) {
  const available = METRIC_ORDER.filter((m) => facts.series[m]?.length)
  const [metric, setMetric] = useState(available[0] ?? 'revenue')
  const [range, setRange] = useState<Range>('10Y')
  const points = inRange((metric === 'operating_margin' ? marginSeries(facts) : facts.series[metric]) ?? [], range)
  const unit = metric === 'operating_margin' ? '%' : (points?.[0]?.unit ?? 'USD')
  return (
    <Card className="p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold">Financial history</h2>
        <div className="flex items-center gap-2">
          <Segmented label="Period" value={range} options={RANGES} onChange={setRange} />
          <select
            value={metric}
            onChange={(e) => setMetric(e.target.value)}
            aria-label="Metric"
            className="h-8 rounded-lg border border-border bg-surface px-2.5 text-sm"
          >
            {available.map((m) => (
              <option key={m} value={m}>
                {facts.labels[m] ?? m}
              </option>
            ))}
            {facts.series.operating_income && facts.series.revenue && (
              <option value="operating_margin">Operating margin</option>
            )}
          </select>
        </div>
      </div>
      <Suspense fallback={<Skeleton className="h-[280px] w-full" />}>
        <MetricChart
          series={[toSeries(ticker, points)]}
          unit={unit}
          kind="bar"
          height={280}
          label={`${ticker} ${metric} by fiscal year`}
        />
      </Suspense>
      <p className="mt-3 text-xs text-fg-subtle">
        Source: SEC XBRL company facts (as originally reported in each 10-K).
      </p>
    </Card>
  )
}

export default function Company() {
  const { ticker = '' } = useParams()
  const t = ticker.toUpperCase()
  const company = useCompany(t)
  const facts = useFacts(company.data ? t : undefined)
  const me = useMe()
  const remove = useDeleteCompany()
  const navigate = useNavigate()
  const { toast } = useToast()
  const [confirm, setConfirm] = useState(false)
  const short = useMemo(
    () => company.data?.name.replace(/,? (Inc|Corp|Corporation|Incorporated)\.?$/i, '') ?? t,
    [company.data, t],
  )

  if (company.isLoading)
    return (
      <div className="space-y-4 p-8">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-72 w-full" />
      </div>
    )
  if (company.isError)
    return (company.error as { status?: number }).status === 404 ? (
      <EmptyState
        title={`${t} isn't indexed`}
        description="Add it from the library — its last annual reports and financials are pulled from SEC EDGAR."
        action={
          <Button asChild>
            <Link to="/app/library" state={{ ticker: t }}>
              Add {t}
            </Link>
          </Button>
        }
      />
    ) : (
      <ErrorState message={errorMessage(company.error)} onRetry={() => company.refetch()} />
    )

  const c = company.data!
  return (
    <div>
      <PageHeader
        title={
          <span className="flex items-center gap-3">
            {c.name}
            <span className="rounded-md bg-accent-soft px-2 py-0.5 font-mono text-sm font-semibold text-accent">
              {c.ticker}
            </span>
          </span>
        }
        description={[c.sector, c.fiscal_year_end && `Fiscal year ends in ${fiscalYearEnd(c.fiscal_year_end)}`]
          .filter(Boolean)
          .join(' · ')}
        actions={
          <>
            {me.data?.can_ingest && (
              <Button variant="ghost" size="sm" onClick={() => setConfirm(true)} aria-label={`Remove ${c.ticker}`}>
                <Trash2 />
              </Button>
            )}
            <Button onClick={() => navigate('/app', { state: { question: `${short}: ` } })}>
              <MessageSquarePlus /> Ask about {short}
            </Button>
          </>
        }
      />
      <div className="space-y-6 p-6 md:p-8">
        {facts.isLoading ? (
          <Skeleton className="h-28 w-full" />
        ) : facts.data && Object.keys(facts.data.series).length ? (
          <>
            <Kpis facts={facts.data} />
            <Trend facts={facts.data} ticker={c.ticker} />
          </>
        ) : (
          <Card className="p-5 text-sm text-fg-muted">No XBRL financial data was found for this company.</Card>
        )}

        <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
          <Card className="overflow-hidden">
            <h2 className="border-b border-border px-5 py-3.5 font-semibold">Annual reports indexed</h2>
            <div className="overflow-x-auto">
              <table className="w-full text-sm tabular">
                <thead className="text-left text-xs text-fg-subtle">
                  <tr className="border-b border-border">
                    <th className="px-5 py-2 font-medium">Fiscal year</th>
                    <th className="px-5 py-2 font-medium">Period end</th>
                    <th className="px-5 py-2 font-medium">Filed</th>
                    <th className="px-5 py-2 text-right font-medium">Passages</th>
                    <th className="px-5 py-2" />
                  </tr>
                </thead>
                <tbody>
                  {c.filings.map((f) => (
                    <tr key={f.accession} className="border-b border-border last:border-0">
                      <td className="px-5 py-2.5 font-medium">FY{f.fiscal_year}</td>
                      <td className="px-5 py-2.5 text-fg-muted">{formatDate(f.period_end)}</td>
                      <td className="px-5 py-2.5 text-fg-muted">{formatDate(f.filed_at)}</td>
                      <td className="px-5 py-2.5 text-right text-fg-muted">{f.chunks.toLocaleString()}</td>
                      <td className="px-5 py-2.5 text-right">
                        {f.url && (
                          <a
                            href={f.url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-accent hover:underline"
                          >
                            10-K <ExternalLink className="size-3.5" aria-hidden />
                          </a>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <Card className="p-5">
            <h2 className="mb-3 font-semibold">What's covered</h2>
            <ul className="space-y-1.5 text-[13px]">
              {c.sections.slice(0, 10).map((s) => (
                <li key={s.section} className="flex justify-between gap-3">
                  <span className="truncate text-fg-muted">{s.section || 'Other'}</span>
                  <span className="text-fg-subtle tabular">{s.chunks}</span>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>

      <Dialog
        open={confirm}
        onOpenChange={setConfirm}
        title={`Remove ${c.ticker}?`}
        description="Its filings, passages and financial data are deleted. You can add it again later."
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirm(false)}>
            Cancel
          </Button>
          <Button
            variant="danger"
            disabled={remove.isPending}
            onClick={() =>
              remove.mutate(c.ticker, {
                onSuccess: () => {
                  toast({ tone: 'success', title: `${c.ticker} removed` })
                  navigate('/app/companies')
                },
                onError: (e) => toast({ tone: 'error', title: "Couldn't remove", description: errorMessage(e) }),
              })
            }
          >
            Remove
          </Button>
        </div>
      </Dialog>
    </div>
  )
}
