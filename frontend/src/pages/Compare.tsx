import { useQueries } from '@tanstack/react-query'
import { Download, GitCompareArrows } from 'lucide-react'
import { lazy, Suspense, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { Card, EmptyState, PageHeader, Skeleton } from '@/components/ui/primitives'
import { qk, useCompanies } from '@/hooks/queries'
import { client, unwrap, type FactsOut } from '@/lib/api'
import { toCsv } from '@/lib/chart'
import { formatValue } from '@/lib/format'
import { inRange, marginSeries, METRIC_ORDER, RANGES, toSeries, type Range } from '@/lib/metrics'
import { Segmented } from '@/components/ui/segmented'
import { cn, download } from '@/lib/utils'

const MetricChart = lazy(() => import('@/components/charts/MetricChart').then((m) => ({ default: m.MetricChart })))

const MAX = 4
const DERIVED: Record<string, string> = { operating_margin: 'Operating margin', net_margin: 'Net margin' }

function pointsFor(f: FactsOut, metric: string) {
  if (metric === 'operating_margin') return marginSeries(f, 'operating_income')
  if (metric === 'net_margin') return marginSeries(f, 'net_income')
  return f.series[metric] ?? []
}

export default function Compare() {
  const companies = useCompanies()
  const [params, setParams] = useSearchParams()
  const all = companies.data ?? []
  const selected = (
    params.get('t') ??
    all
      .slice(0, 3)
      .map((c) => c.ticker)
      .join(',')
  )
    .split(',')
    .filter(Boolean)
  const metric = params.get('m') ?? 'revenue'
  const range = (params.get('r') as Range | null) ?? '5Y'

  const facts = useQueries({
    queries: selected.map((t) => ({
      queryKey: qk.facts(t),
      queryFn: () => unwrap(client.GET('/api/v1/companies/{ticker}/facts', { params: { path: { ticker: t } } })),
      staleTime: 5 * 60_000,
    })),
  })

  const loaded = facts.map((q) => q.data).filter((f): f is FactsOut => Boolean(f))
  const labels = loaded[0]?.labels ?? {}
  const series = useMemo(() => {
    const raw = loaded.map((f) => ({ t: f.ticker, pts: pointsFor(f, metric) }))
    const latestYear = Math.max(0, ...raw.flatMap((r) => r.pts.map((p) => p.fiscal_year)))
    return raw.map((r) => toSeries(r.t, inRange(r.pts, range, latestYear))).filter((s) => s.points.length)
  }, [loaded, metric, range])
  const unit = metric in DERIVED ? '%' : (loaded.map((f) => f.series[metric]?.[0]?.unit).find(Boolean) ?? 'USD')
  const years = [...new Set(series.flatMap((s) => s.points.map((p) => p.x)))].sort()
  const label = DERIVED[metric] ?? labels[metric] ?? metric

  function toggle(t: string) {
    const next = selected.includes(t) ? selected.filter((x) => x !== t) : [...selected, t].slice(-MAX)
    params.set('t', next.join(','))
    setParams(params, { replace: true })
  }

  return (
    <div>
      <PageHeader
        title="Compare"
        description="Line up companies on any reported metric — straight from their XBRL filings."
      />
      <div className="space-y-6 p-6 md:p-8">
        {companies.isLoading ? (
          <Skeleton className="h-10 w-full" />
        ) : all.length < 2 ? (
          <EmptyState icon={<GitCompareArrows />} title="Add at least two companies to compare" />
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2">
              {all.map((c) => (
                <button
                  key={c.ticker}
                  onClick={() => toggle(c.ticker)}
                  aria-pressed={selected.includes(c.ticker)}
                  className={cn(
                    'rounded-lg border px-3 py-1.5 font-mono text-xs font-semibold transition-colors',
                    selected.includes(c.ticker)
                      ? 'border-accent bg-accent-soft text-accent'
                      : 'border-border text-fg-muted hover:text-fg',
                  )}
                >
                  {c.ticker}
                </button>
              ))}
              <select
                value={metric}
                onChange={(e) => {
                  params.set('m', e.target.value)
                  setParams(params, { replace: true })
                }}
                aria-label="Metric"
                className="ml-auto h-9 rounded-lg border border-border bg-surface px-3 text-sm"
              >
                {METRIC_ORDER.map((m) => (
                  <option key={m} value={m}>
                    {labels[m] ?? m}
                  </option>
                ))}
                {Object.entries(DERIVED).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </div>

            <Card className="p-5">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="font-semibold">{label}</h2>
                <div className="flex items-center gap-2">
                  <Segmented
                    label="Period"
                    value={range}
                    options={RANGES}
                    onChange={(r) => {
                      params.set('r', r)
                      setParams(params, { replace: true })
                    }}
                  />
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={!series.length}
                    onClick={() => download(`compare-${metric}.csv`, toCsv(series, unit), 'text/csv')}
                  >
                    <Download /> CSV
                  </Button>
                </div>
              </div>
              {facts.some((q) => q.isLoading) ? (
                <Skeleton className="h-[320px] w-full" />
              ) : series.length ? (
                <Suspense fallback={<Skeleton className="h-[320px] w-full" />}>
                  <MetricChart series={series} unit={unit} kind="bar" height={320} label={`${label} by company`} />
                </Suspense>
              ) : (
                <p className="py-16 text-center text-sm text-fg-muted">Pick companies above to compare.</p>
              )}
            </Card>

            {series.length > 0 && (
              <Card className="overflow-x-auto">
                <table className="w-full text-sm tabular">
                  <thead>
                    <tr className="border-b border-border text-left text-xs text-fg-subtle">
                      <th className="px-5 py-2.5 font-medium">Company</th>
                      {years.map((y) => (
                        <th key={y} className="px-5 py-2.5 text-right font-medium">
                          {y}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {series.map((s) => (
                      <tr key={s.name} className="border-b border-border last:border-0">
                        <td className="px-5 py-2.5 font-mono text-xs font-semibold">{s.name}</td>
                        {years.map((y) => {
                          const p = s.points.find((x) => x.x === y)
                          return (
                            <td key={y} className="px-5 py-2.5 text-right">
                              {p ? formatValue(p.y, unit) : <span className="text-fg-subtle">—</span>}
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="border-t border-border px-5 py-2.5 text-xs text-fg-subtle">
                  Fiscal years follow each company's own calendar (e.g. Apple's ends in September, Microsoft's in June).
                </p>
              </Card>
            )}
          </>
        )}
      </div>
    </div>
  )
}
