import { BarChart3, Download, LineChart as LineIcon } from 'lucide-react'
import { lazy, Suspense, useRef, useState } from 'react'
import type { Chart } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Tip } from '@/components/ui/overlay'
import { Skeleton } from '@/components/ui/primitives'
import { download } from '@/lib/utils'
import { chartToPng, toCsv } from '@/lib/chart'

const MetricChart = lazy(() => import('@/components/charts/MetricChart').then((m) => ({ default: m.MetricChart })))

export function ChartCard({ chart }: { chart: Chart }) {
  const [kind, setKind] = useState<'line' | 'bar'>(chart.series.length > 1 ? 'bar' : 'line')
  const ref = useRef<HTMLDivElement>(null)
  const slug = `${chart.metric}-${chart.series.map((s) => s.name).join('-')}`.toLowerCase()

  async function png() {
    if (!ref.current) return
    const bg = getComputedStyle(document.documentElement).getPropertyValue('--surface').trim()
    const blob = await chartToPng(ref.current, bg || '#fff')
    if (blob) download(`${slug}.png`, blob)
  }

  return (
    <div className="rounded-xl border border-border bg-surface p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <div>
          <p className="text-sm font-semibold">{chart.title}</p>
          <p className="text-xs text-fg-subtle">
            From SEC XBRL financial data · {chart.series.map((s) => s.name).join(', ')}
          </p>
        </div>
        <div className="no-print flex items-center gap-0.5">
          <Tip content={kind === 'line' ? 'Bar chart' : 'Line chart'}>
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={() => setKind(kind === 'line' ? 'bar' : 'line')}
              aria-label="Switch chart type"
            >
              {kind === 'line' ? <BarChart3 /> : <LineIcon />}
            </Button>
          </Tip>
          <Tip content="Download CSV">
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="Download CSV"
              onClick={() => download(`${slug}.csv`, toCsv(chart.series, chart.unit), 'text/csv')}
            >
              <Download />
            </Button>
          </Tip>
          <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={png}>
            PNG
          </Button>
        </div>
      </div>
      <div ref={ref}>
        <Suspense fallback={<Skeleton className="h-[240px] w-full" />}>
          <MetricChart
            series={chart.series}
            unit={chart.unit}
            kind={kind}
            height={240}
            label={`${chart.title} chart`}
          />
        </Suspense>
      </div>
    </div>
  )
}
