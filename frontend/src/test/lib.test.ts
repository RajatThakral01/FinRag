import { describe, expect, it } from 'vitest'
import { fromTurn, threadToMarkdown } from '@/lib/answer'
import type { TurnOut } from '@/lib/api'
import { toCsv, toRows } from '@/lib/chart'
import { citationNumbers, escapeHtml, highlightQuotes, linkCitations, stripCitations } from '@/lib/citations'
import { suggestFollowups } from '@/lib/followups'
import { change, compact, fiscalYearEnd, formatPercent, formatValue } from '@/lib/format'
import { inRange } from '@/lib/metrics'
import { parseSse } from '@/lib/sse'

describe('citations', () => {
  it('links only known markers', () => {
    expect(linkCitations('Revenue rose.[1][3] See [7].', new Set([1, 3]))).toBe(
      'Revenue rose.[1](cite:1)[3](cite:3) See [7].',
    )
  })
  it('does not touch existing markdown links', () => {
    expect(linkCitations('[1](http://x)', new Set([1]))).toBe('[1](http://x)')
  })
  it('lists and strips markers', () => {
    expect(citationNumbers('a[2] b[1][2]')).toEqual([2, 1])
    expect(stripCitations('Margin was 46.2% [1].')).toBe('Margin was 46.2%.')
  })
  it('highlights quotes across whitespace differences', () => {
    const out = highlightQuotes('Net sales grew\nstrongly in 2024.', ['Net sales grew strongly'])
    expect(out).toBe('<mark>Net sales grew\nstrongly</mark> in 2024.')
  })
  it('highlights a table row cell by cell so the table still parses', () => {
    const row = '| Total gross margin percentage | 46.2% | 44.1% |'
    const out = highlightQuotes(row, ['Total gross margin percentage | 46.2% | 44.1%'])
    expect(out).toBe('| <mark>Total gross margin percentage</mark> | <mark>46.2%</mark> | <mark>44.1%</mark> |')
  })
  it('escapes HTML in sources before highlighting', () => {
    const text = escapeHtml('<script>x</script> R&D rose')
    expect(highlightQuotes(text, ['R&D rose'])).toBe('&lt;script&gt;x&lt;/script&gt; <mark>R&amp;D rose</mark>')
  })
})

describe('format', () => {
  it('formats money compactly with sign', () => {
    expect(compact(391_035_000_000)).toBe('$391.0B')
    expect(compact(-2_500_000)).toBe('−$2.5M')
    expect(formatValue(6.08, 'USD/shares')).toBe('$6.08')
    expect(formatValue(15_408_095_000, 'shares')).toBe('15.4B')
    expect(formatValue(46.24, '%')).toBe('46.2%')
  })
  it('computes change and percent', () => {
    expect(change(110, 100)).toBeCloseTo(10)
    expect(change(1, 0)).toBeNull()
    expect(formatPercent(-3.14)).toBe('−3.1%')
  })
  it('names the fiscal year-end month', () => {
    expect(fiscalYearEnd('0928')).toMatch(/September|Sept/)
    expect(fiscalYearEnd(null)).toBe('')
  })
})

describe('sse', () => {
  it('parses complete events and keeps the remainder', () => {
    const [events, rest] = parseSse(
      ': open\n\nevent: stage\ndata: {"stage":"planning"}\n\nevent: answer\ndata: {"final',
    )
    expect(events).toEqual([{ event: 'stage', data: { stage: 'planning' } }])
    expect(rest).toBe('event: answer\ndata: {"final')
  })
  it('handles CRLF and multi-line data', () => {
    const [events] = parseSse('event: done\r\ndata: {}\r\n\r\nevent: x\ndata: a\ndata: b\n\n')
    expect(events).toEqual([
      { event: 'done', data: {} },
      { event: 'x', data: 'a\nb' },
    ])
  })
})

describe('charts', () => {
  const series = [
    {
      name: 'AAPL',
      points: [
        { x: 'FY2023', y: 1 },
        { x: 'FY2024', y: 2 },
      ],
    },
    { name: 'MSFT', points: [{ x: 'FY2024', y: 3 }] },
  ]
  it('pivots series by period', () => {
    expect(toRows(series)).toEqual([
      { x: 'FY2023', AAPL: 1 },
      { x: 'FY2024', AAPL: 2, MSFT: 3 },
    ])
  })
  it('exports CSV with blanks for missing values', () => {
    expect(toCsv(series, 'USD')).toBe('period,AAPL (USD),MSFT (USD)\nFY2023,1,\nFY2024,2,3')
  })
  it('limits to a year range relative to the latest year', () => {
    const pts = [2015, 2020, 2021, 2024].map((fiscal_year) => ({ fiscal_year }))
    expect(inRange(pts, '5Y').map((p) => p.fiscal_year)).toEqual([2020, 2021, 2024])
    expect(inRange(pts, 'All')).toHaveLength(4)
  })
})

describe('follow-ups', () => {
  const base = {
    question: 'What was Apple revenue in 2024?',
    tickers: ['AAPL'],
    route: 'retrieve',
    answerSource: 'generated',
    hasChart: false,
    allTickers: ['AAPL', 'MSFT', 'GOOGL'],
  }
  it('suggests trend, margin and a peer comparison', () => {
    const s = suggestFollowups(base)
    expect(s).toHaveLength(3)
    expect(s.join(' ')).toContain('MSFT')
  })
  it('suggests nothing after refusals', () => {
    expect(suggestFollowups({ ...base, answerSource: 'refusal' })).toEqual([])
  })
})

describe('export', () => {
  it('renders a thread as Markdown with sources and verification', () => {
    const turn: TurnOut = {
      turn_id: 1,
      turn_number: 1,
      raw_question: 'Apple revenue?',
      resolved_question: 'Apple revenue FY2024?',
      route: 'retrieve',
      companies: ['AAPL'],
      final_answer: 'It was $391.0B.[1]',
      error_message: null,
      created_at: null,
      details: {
        answer_source: 'generated',
        replayed: false,
        citations: [
          {
            n: 1,
            chunk_id: 'c1',
            company: 'Apple Inc.',
            ticker: 'AAPL',
            fiscal_year: 2024,
            table_name: 'Income statement',
            source_url: 'https://sec.gov/x',
            quotes: ['Net sales 391,035'],
          },
        ],
        computations: [],
        chunk_sources: [],
        suggested_tickers: [],
        verification: { status: 'verified', total: 1, verified: 1, computed: 0, unverified: 0, figures: [] },
      },
    }
    const md = threadToMarkdown('Apple', [fromTurn(turn)])
    expect(md).toContain('## Apple revenue?')
    expect(md).toContain('> Interpreted as: Apple revenue FY2024?')
    expect(md).toContain('1/1 figures checked')
    expect(md).toContain('1. Apple Inc. — AAPL FY2024 · Income statement — https://sec.gov/x')
    expect(md).toContain('“Net sales 391,035”')
  })
})
