import type { Chart, ChunkSource, Citation, Computation, QueryResponse, TurnOut, Usage, Verification } from './api'
import { stripCitations } from './citations'

/** One answered question, whether it came from history (TurnOut) or a live response. */
export type AnswerView = {
  key: string
  question: string
  resolvedQuestion: string
  answer: string
  source: string // generated | direct | refusal | withheld | no_evidence | ''
  error: string | null
  route: string
  tickers: string[]
  citations: Citation[]
  computations: Computation[]
  verification: Verification | null
  chunkSources: ChunkSource[]
  chart: Chart | null
  usage: Usage | null
  confidence: string | null
  cacheHit: boolean
  replayed: boolean
  suggestedTickers: string[]
  createdAt: string | null
}

export function fromTurn(t: TurnOut): AnswerView {
  const d = t.details
  return {
    key: `turn-${t.turn_id}`,
    question: t.raw_question,
    resolvedQuestion: t.resolved_question,
    answer: t.final_answer,
    source: d.answer_source ?? 'generated',
    error: t.error_message,
    route: t.route,
    tickers: t.companies,
    citations: d.citations ?? [],
    computations: d.computations ?? [],
    verification: d.verification ?? null,
    chunkSources: d.chunk_sources ?? [],
    chart: d.chart ?? null,
    usage: d.usage ?? null,
    confidence: d.confidence ?? null,
    cacheHit: Boolean(d.cache_hit),
    replayed: Boolean(d.replayed),
    suggestedTickers: d.suggested_tickers ?? [],
    createdAt: t.created_at,
  }
}

export function fromResponse(r: QueryResponse, key: string): AnswerView {
  return {
    key,
    question: r.raw_question,
    resolvedQuestion: r.resolved_question,
    answer: r.final_answer,
    source: r.answer_source,
    error: r.error_message,
    route: r.route,
    tickers: r.tickers,
    citations: r.citations,
    computations: r.computations,
    verification: r.verification,
    chunkSources: r.chunk_sources,
    chart: r.chart ?? null,
    usage: r.usage,
    confidence: r.confidence,
    cacheHit: r.cache_hit,
    replayed: Boolean(r.replayed),
    suggestedTickers: r.suggested_tickers ?? [],
    createdAt: new Date().toISOString(),
  }
}

/** Build a TurnOut from a live response so the thread cache can be updated without a refetch. */
export function responseToTurn(r: QueryResponse, turnNumber: number): TurnOut {
  return {
    turn_id: -Date.now(),
    turn_number: turnNumber,
    raw_question: r.raw_question,
    resolved_question: r.resolved_question,
    route: r.route,
    companies: r.tickers,
    final_answer: r.final_answer,
    error_message: r.error_message,
    details: {
      answer_source: r.answer_source,
      citations: r.citations,
      computations: r.computations,
      verification: r.verification,
      confidence: r.confidence,
      chunk_sources: r.chunk_sources,
      cache_hit: r.cache_hit,
      replayed: r.replayed,
      chart: r.chart,
      suggested_tickers: r.suggested_tickers,
      usage: r.usage,
    },
    created_at: new Date().toISOString(),
  }
}

export function sourceLabel(c: {
  company?: string | null
  ticker?: string | null
  fiscal_year?: number | null
  section_name?: string | null
  table_name?: string | null
  chunk_type?: string | null
}): string {
  if (c.chunk_type === 'xbrl') return `${c.ticker} · SEC XBRL financial data`
  const where = c.table_name || c.section_name || ''
  const head = c.ticker ? `${c.ticker}${c.fiscal_year ? ` FY${c.fiscal_year}` : ''}` : c.company || 'Document'
  return where ? `${head} · ${where}` : head
}

export function threadToMarkdown(title: string, answers: AnswerView[]): string {
  const lines = [`# ${title}`, '', `_Exported from FinRAG on ${new Date().toLocaleDateString()}_`, '']
  for (const a of answers) {
    lines.push(`## ${a.question}`, '')
    if (a.resolvedQuestion && a.resolvedQuestion !== a.question)
      lines.push(`> Interpreted as: ${a.resolvedQuestion}`, '')
    lines.push(a.answer.trim(), '')
    if (a.verification?.status && a.verification.status !== 'not_applicable') {
      const v = a.verification
      lines.push(
        `**Verification:** ${v.status} — ${v.verified + v.computed}/${v.total} figures checked against sources`,
        '',
      )
    }
    if (a.citations.length) {
      lines.push('**Sources**', '')
      for (const c of a.citations) {
        const link = c.source_url ? ` — ${c.source_url}` : ''
        lines.push(`${c.n}. ${c.company} — ${sourceLabel(c)}${link}`)
        for (const q of c.quotes ?? []) lines.push(`   > “${stripCitations(q)}”`)
      }
      lines.push('')
    }
  }
  return lines.join('\n')
}
