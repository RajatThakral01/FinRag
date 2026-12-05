/**
 * Source passages that hold a table ("| Net sales | $391,035 | …") are rendered as a real table
 * with the cited cells highlighted (QA Phase E, D-10). Citation quotes come from the model and
 * may be a whole row, a cell, or a figure written differently ("$391,035 million").
 */

export type SourceBlock = { kind: 'text'; text: string } | { kind: 'table'; rows: string[][] }

const SEPARATOR = /^\s*\|?[\s:|-]+\|?\s*$/

function cells(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((c) => c.trim())
}

/** Split a passage into prose and pipe-table blocks. */
export function splitBlocks(text: string): SourceBlock[] {
  const out: SourceBlock[] = []
  let prose: string[] = []
  let rows: string[][] = []
  const flushProse = () => {
    if (prose.join('').trim()) out.push({ kind: 'text', text: prose.join('\n').trim() })
    prose = []
  }
  const flushTable = () => {
    if (rows.length) out.push({ kind: 'table', rows })
    rows = []
  }
  for (const line of text.split('\n')) {
    if (line.trim().startsWith('|')) {
      flushProse()
      if (!SEPARATOR.test(line)) rows.push(cells(line))
    } else {
      flushTable()
      prose.push(line)
    }
  }
  flushProse()
  flushTable()
  return out
}

/** Numbers in a quote or figure, as digit strings without separators ("391035", "46.2"). */
export function numbersIn(s: string): string[] {
  return [...s.matchAll(/\d[\d,]*(?:\.\d+)?/g)]
    .map((m) => m[0].replace(/,/g, ''))
    .filter((n) => n.replace('.', '').length >= 2 && !/^(19|20)\d{2}$/.test(n))
}

function cellNumber(cell: string): string | null {
  const m = cell.match(/\d[\d,]*(?:\.\d+)?/)
  return m ? m[0].replace(/,/g, '') : null
}

/**
 * Which cells to highlight: a cell is cited when its number appears in a quote (or a figure) and
 * its row label or another number of the same row also appears in that quote, or when the quote
 * is just that one number. Returns "row:col" keys.
 */
export function citedCells(rows: string[][], quotes: string[]): Set<string> {
  const hits = new Set<string>()
  for (const q of quotes) {
    const nums = new Set(numbersIn(q))
    if (nums.size === 0) continue
    const low = q.toLowerCase()
    rows.forEach((row, r) => {
      const label = (row[0] ?? '')
        .toLowerCase()
        .replace(/[^a-z0-9 ]/g, '')
        .trim()
      const labelHit = label.length > 2 && low.includes(label)
      const rowNums = row.slice(1).map(cellNumber)
      const matches = rowNums.map((n) => (n !== null && nums.has(n) ? 1 : 0) as number)
      const count = matches.reduce((a, b) => a + b, 0)
      if (count === 0) return
      if (labelHit || count >= 2 || nums.size === 1) {
        matches.forEach((m, i) => m && hits.add(`${r}:${i + 1}`))
        if (labelHit) hits.add(`${r}:0`)
      }
    })
  }
  return hits
}

/** Format an XBRL fact like the backend's facts document (app/retrieval/facts.py). */
export function formatFact(value: number, unit: string): string {
  if (unit === 'USD/shares') {
    let text = Math.abs(value).toFixed(4).replace(/0+$/, '')
    if ((text.split('.')[1] ?? '').length < 2) text = Math.abs(value).toFixed(2)
    return `${value < 0 ? '-' : ''}$${text}`
  }
  if (unit === 'shares') return `${Math.round(value / 1e6).toLocaleString('en-US')} million shares`
  const body = `$${Math.round(Math.abs(value) / 1e6).toLocaleString('en-US')} million`
  return value < 0 ? `-${body}` : body
}

/** "xbrl-AAPL-2023-2024" → ticker and year range. */
export function parseXbrlId(id: string): { ticker: string; from: number; to: number } | null {
  const m = id.match(/^xbrl-([A-Z0-9.-]+?)-(\d{4})-(\d{4})$/)
  return m ? { ticker: m[1], from: Number(m[2]), to: Number(m[3]) } : null
}
