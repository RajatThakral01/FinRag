/** Number formatting for financial figures (tabular, compact, unit-aware). */

export function isPerShare(unit: string): boolean {
  return /\/shares?$/i.test(unit) || unit === 'USD/share'
}

export function formatValue(value: number, unit = 'USD', opts: { precise?: boolean } = {}): string {
  if (!Number.isFinite(value)) return '—'
  if (isPerShare(unit)) return `$${value.toFixed(2)}`
  if (unit === '%' || unit === 'percent') return formatPercent(value)
  if (unit === 'shares') return compact(value, '')
  if (unit === 'USD') return compact(value, '$', opts.precise)
  return compact(value, '', opts.precise)
}

export function compact(value: number, prefix = '$', precise = false): string {
  const abs = Math.abs(value)
  const sign = value < 0 ? '−' : ''
  const digits = precise ? 2 : 1
  if (abs >= 1e12) return `${sign}${prefix}${(abs / 1e12).toFixed(digits)}T`
  if (abs >= 1e9) return `${sign}${prefix}${(abs / 1e9).toFixed(digits)}B`
  if (abs >= 1e6) return `${sign}${prefix}${(abs / 1e6).toFixed(digits)}M`
  if (abs >= 1e3) return `${sign}${prefix}${(abs / 1e3).toFixed(digits)}K`
  return `${sign}${prefix}${abs.toLocaleString(undefined, { maximumFractionDigits: 2 })}`
}

export function formatPercent(value: number, digits = 1): string {
  if (!Number.isFinite(value)) return '—'
  return `${value < 0 ? '−' : ''}${Math.abs(value).toFixed(digits)}%`
}

/** Year-over-year change in percent, or null when not meaningful. */
export function change(current: number | undefined, previous: number | undefined): number | null {
  if (current === undefined || previous === undefined || previous === 0) return null
  return ((current - previous) / Math.abs(previous)) * 100
}

export function fiscalYearLabel(fy: number | null | undefined): string {
  return fy ? `FY${fy}` : ''
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso)
  return d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}

export function formatCost(usd: number | undefined): string {
  if (usd === undefined) return '—'
  if (usd === 0) return '$0'
  return usd < 0.01 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(2)}`
}

export function formatMs(ms: number | undefined): string {
  if (ms === undefined) return '—'
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`
}

/** "0928" → "September" (the day shifts year to year for 52/53-week fiscal calendars). */
export function fiscalYearEnd(mmdd: string | null | undefined): string {
  if (!mmdd || mmdd.length !== 4) return ''
  return new Date(2000, Number(mmdd.slice(0, 2)) - 1, 1).toLocaleDateString(undefined, { month: 'long' })
}

/** Server-side titles are the first question cut to a fixed length. */
const TITLE_CUT = 50

/**
 * The title to show for a thread (D-18): the full first question when the stored title is a cut
 * of it, an ellipsis when it was cut and the question isn't known, "New thread" before any title.
 */
export function threadTitle(title?: string | null, question?: string | null): string {
  if (question && (!title || (question.startsWith(title) && question.length > title.length))) return question
  if (!title) return 'New thread'
  return title.length >= TITLE_CUT && !/[.?!…]$/.test(title) ? `${title.trimEnd()}…` : title
}
