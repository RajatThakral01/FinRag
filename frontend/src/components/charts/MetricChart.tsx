import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  Bar,
  BarChart,
} from 'recharts'
import { formatValue } from '@/lib/format'
import { toRows, type Series } from '@/lib/chart'

const COLORS = ['var(--chart-1)', 'var(--chart-2)', 'var(--chart-3)', 'var(--chart-4)']

export function MetricChart({
  series,
  unit,
  kind = 'line',
  height = 260,
  label,
}: {
  series: Series[]
  unit: string
  kind?: 'line' | 'bar'
  height?: number
  label?: string
}) {
  const rows = toRows(series)
  const fmt = (v: number) => formatValue(v, unit)
  const axis = { stroke: 'var(--fg-subtle)', fontSize: 12, tickLine: false, axisLine: false }
  const tooltip = (
    <Tooltip
      cursor={{ stroke: 'var(--border-strong)', fill: 'var(--surface-2)' }}
      contentStyle={{
        background: 'var(--surface)',
        border: '1px solid var(--border)',
        borderRadius: 10,
        fontSize: 12,
        boxShadow: 'var(--shadow)',
      }}
      labelStyle={{ color: 'var(--fg-muted)', marginBottom: 4 }}
      itemStyle={{ color: 'var(--fg)', fontVariantNumeric: 'tabular-nums', padding: 0 }}
      formatter={(v) => formatValue(Number(v), unit, { precise: true })}
    />
  )
  const common = { data: rows, margin: { top: 8, right: 12, bottom: 0, left: 4 } }
  return (
    <div role="img" aria-label={label ?? 'Chart'} className="w-full tabular" style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        {kind === 'bar' ? (
          <BarChart {...common}>
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis dataKey="x" {...axis} />
            <YAxis tickFormatter={fmt} width={64} {...axis} />
            {tooltip}
            {series.length > 1 && <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12 }} />}
            {series.map((s, i) => (
              <Bar
                key={s.name}
                dataKey={s.name}
                fill={COLORS[i % COLORS.length]}
                radius={[4, 4, 0, 0]}
                maxBarSize={44}
                animationDuration={500}
              />
            ))}
          </BarChart>
        ) : (
          <LineChart {...common}>
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis dataKey="x" {...axis} />
            <YAxis tickFormatter={fmt} width={64} {...axis} />
            {tooltip}
            {series.length > 1 && <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12 }} />}
            {series.map((s, i) => (
              <Line
                key={s.name}
                type="monotone"
                dataKey={s.name}
                stroke={COLORS[i % COLORS.length]}
                strokeWidth={2.25}
                dot={{ r: 3, strokeWidth: 0, fill: COLORS[i % COLORS.length] }}
                activeDot={{ r: 5 }}
                connectNulls
                animationDuration={500}
              />
            ))}
          </LineChart>
        )}
      </ResponsiveContainer>
    </div>
  )
}
