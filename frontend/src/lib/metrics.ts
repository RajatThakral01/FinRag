import type { FactPoint, FactsOut } from './api'
import { change } from './format'

export const KPI_METRICS = ['revenue', 'net_income', 'operating_income', 'free_cash_flow', 'eps_diluted'] as const

/** The default metric list for pickers, in a sensible reading order. */
export const METRIC_ORDER = [
  'revenue',
  'gross_profit',
  'operating_income',
  'net_income',
  'eps_diluted',
  'operating_cash_flow',
  'free_cash_flow',
  'capex',
  'research_and_development',
  'sga',
  'cost_of_revenue',
  'cash',
  'total_assets',
  'total_liabilities',
  'stockholders_equity',
  'long_term_debt',
  'diluted_shares',
]

export function latest(series: FactPoint[] | undefined): FactPoint | undefined {
  return series?.length ? series[series.length - 1] : undefined
}

export function previous(series: FactPoint[] | undefined): FactPoint | undefined {
  return series && series.length > 1 ? series[series.length - 2] : undefined
}

export function yoy(series: FactPoint[] | undefined): number | null {
  return change(latest(series)?.value, previous(series)?.value)
}

/** Operating margin per fiscal year, in percent. */
export function marginSeries(facts: FactsOut, numerator = 'operating_income'): FactPoint[] {
  const rev = new Map((facts.series.revenue ?? []).map((p) => [p.fiscal_year, p]))
  return (facts.series[numerator] ?? [])
    .filter((p) => rev.get(p.fiscal_year)?.value)
    .map((p) => ({ ...p, unit: '%', value: (p.value / rev.get(p.fiscal_year)!.value) * 100 }))
}

export function toSeries(name: string, points: FactPoint[] | undefined) {
  return { name, points: (points ?? []).map((p) => ({ x: `FY${p.fiscal_year}`, y: p.value })) }
}

export type Range = '5Y' | '10Y' | 'All'
export const RANGES: Range[] = ['5Y', '10Y', 'All']

/** Keep the last N fiscal years (relative to the latest year across all given points). */
export function inRange<T extends { fiscal_year: number }>(points: T[], range: Range, latestYear?: number): T[] {
  if (range === 'All' || !points.length) return points
  const last = latestYear ?? Math.max(...points.map((p) => p.fiscal_year))
  const n = range === '5Y' ? 5 : 10
  return points.filter((p) => p.fiscal_year > last - n)
}
