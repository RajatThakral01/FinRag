/** Chart data helpers (kept apart from recharts so they load without the chart bundle). */

export type Series = { name: string; points: { x: string; y: number }[] }

/** Pivot series into recharts rows: [{x: 'FY2023', AAPL: 1, MSFT: 2}, …] sorted by x. */
export function toRows(series: Series[]): Record<string, string | number>[] {
  const byX = new Map<string, Record<string, string | number>>()
  for (const s of series) {
    for (const p of s.points) {
      const row = byX.get(p.x) ?? { x: p.x }
      row[s.name] = p.y
      byX.set(p.x, row)
    }
  }
  return [...byX.values()].sort((a, b) => String(a.x).localeCompare(String(b.x)))
}

export function toCsv(series: Series[], unit: string): string {
  const rows = toRows(series)
  const names = series.map((s) => s.name)
  const header = ['period', ...names.map((n) => `${n} (${unit})`)].join(',')
  return [header, ...rows.map((r) => [r.x, ...names.map((n) => r[n] ?? '')].join(','))].join('\n')
}

/** Render the chart's SVG to a PNG (for download). */
export async function chartToPng(container: HTMLElement, background: string): Promise<Blob | null> {
  const svg = container.querySelector('svg.recharts-surface') as SVGSVGElement | null
  if (!svg) return null
  const { width, height } = svg.getBoundingClientRect()
  const clone = svg.cloneNode(true) as SVGSVGElement
  // resolve CSS variables so the image looks the same outside the page
  const styles = getComputedStyle(document.documentElement)
  let markup = new XMLSerializer().serializeToString(clone)
  markup = markup.replace(/var\((--[a-z0-9-]+)\)/g, (_, name: string) => styles.getPropertyValue(name).trim() || '#888')
  const img = new Image()
  const url = URL.createObjectURL(new Blob([markup], { type: 'image/svg+xml' }))
  await new Promise((resolve, reject) => {
    img.onload = resolve
    img.onerror = reject
    img.src = url
  })
  const scale = 2
  const canvas = document.createElement('canvas')
  canvas.width = width * scale
  canvas.height = height * scale
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = background
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.scale(scale, scale)
  ctx.drawImage(img, 0, 0, width, height)
  URL.revokeObjectURL(url)
  return new Promise((resolve) => canvas.toBlob(resolve, 'image/png'))
}
