import { describe, expect, it } from 'vitest'
import { ApiError, isUnreachable } from '@/lib/api'
import { threadTitle } from '@/lib/format'
import { citedCells, formatFact, numbersIn, parseXbrlId, splitBlocks } from '@/lib/sourceTable'

const PASSAGE = `Results of operations, in millions
| | 2024 | 2023 |
|---|---|---|
| Total net sales | $391,035 | $383,285 |
| Net income | $93,736 | $96,995 |
Net sales rose 2%.`

describe('splitBlocks', () => {
  it('separates prose from pipe tables and drops separator rows', () => {
    const blocks = splitBlocks(PASSAGE)
    expect(blocks.map((b) => b.kind)).toEqual(['text', 'table', 'text'])
    const table = blocks[1]
    expect(table.kind === 'table' && table.rows).toEqual([
      ['', '2024', '2023'],
      ['Total net sales', '$391,035', '$383,285'],
      ['Net income', '$93,736', '$96,995'],
    ])
  })
})

describe('citedCells', () => {
  const rows = [
    ['', '2024', '2023'],
    ['Total net sales', '$391,035', '$383,285'],
    ['Net income', '$93,736', '$96,995'],
  ]
  it('highlights the cells of a quoted row', () => {
    const hits = citedCells(rows, ['Total net sales | $391,035 | $383,285'])
    expect([...hits].sort()).toEqual(['1:0', '1:1', '1:2'])
  })
  it('highlights a single figure written with its unit', () => {
    expect([...citedCells(rows, ['$93,736 million'])]).toEqual(['2:1'])
  })
  it('ignores years and quotes without figures', () => {
    expect(citedCells(rows, ['fiscal 2024'])).toEqual(new Set())
    expect(numbersIn('in 2024 sales were $391,035 million')).toEqual(['391035'])
  })
})

describe('XBRL helpers', () => {
  it('parses source ids and formats facts like the backend', () => {
    expect(parseXbrlId('xbrl-AAPL-2023-2024')).toEqual({ ticker: 'AAPL', from: 2023, to: 2024 })
    expect(parseXbrlId('0000320193-24-000123-0132')).toBeNull()
    expect(formatFact(391035e6, 'USD')).toBe('$391,035 million')
    expect(formatFact(-2722e6, 'USD')).toBe('-$2,722 million')
    expect(formatFact(0.385, 'USD/shares')).toBe('$0.385')
    expect(formatFact(6.08, 'USD/shares')).toBe('$6.08')
  })
})

describe('threadTitle', () => {
  it('prefers the full question over a cut title', () => {
    const q = "How did NVIDIA's revenue grow from fiscal 2023 to fiscal 2025?"
    expect(threadTitle(q.slice(0, 50), q)).toBe(q)
  })
  it('marks a cut title with an ellipsis and names untitled threads', () => {
    expect(threadTitle('x'.repeat(50))).toBe(`${'x'.repeat(50)}…`)
    expect(threadTitle('Apple revenue')).toBe('Apple revenue')
    expect(threadTitle(null)).toBe('New thread')
    expect(threadTitle(null, 'What was Apple revenue?')).toBe('What was Apple revenue?')
  })
})

describe('isUnreachable', () => {
  it('distinguishes a down server from API errors', () => {
    expect(isUnreachable(new ApiError(0, 'offline', ''))).toBe(true)
    expect(isUnreachable(new ApiError(502, 'error', ''))).toBe(true)
    expect(isUnreachable(new ApiError(503, 'budget_exceeded', ''))).toBe(false)
    expect(isUnreachable(new ApiError(401, 'unauthorized', ''))).toBe(false)
  })
})
