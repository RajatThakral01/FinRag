/** Deterministic follow-up suggestions from what the last answer was about (no extra LLM call). */

export type FollowupInput = {
  question: string
  tickers: string[]
  route: string
  answerSource: string
  hasChart: boolean
  allTickers: string[]
}

const PEERS: Record<string, string[]> = {
  AAPL: ['MSFT', 'GOOGL'],
  MSFT: ['GOOGL', 'AMZN'],
  GOOGL: ['META', 'MSFT'],
  META: ['GOOGL', 'NFLX'],
  AMZN: ['MSFT', 'GOOGL'],
  NVDA: ['AMD', 'INTC'],
  TSLA: ['AAPL', 'NVDA'],
  NFLX: ['META', 'GOOGL'],
  ADBE: ['MSFT', 'GOOGL'],
}

export function suggestFollowups(input: FollowupInput, limit = 3): string[] {
  const { tickers, question, answerSource, allTickers } = input
  if (answerSource !== 'generated' || tickers.length === 0) return []
  const q = question.toLowerCase()
  const t = tickers[0]
  const out: string[] = []
  if (tickers.length === 1) {
    if (!/trend|over the (last|past)|years|since/.test(q))
      out.push(`How has ${t}'s revenue changed over the last three years?`)
    if (!/margin/.test(q)) out.push(`What was ${t}'s operating margin, and why did it change?`)
    const peer = (PEERS[t] ?? allTickers).find((p) => p !== t && allTickers.includes(p))
    if (peer) out.push(`Compare ${t} and ${peer} on net income and free cash flow.`)
    if (!/risk/.test(q)) out.push(`What are the main risk factors ${t} highlights?`)
  } else {
    out.push(`Which of ${tickers.join(' and ')} grew revenue faster, and why?`)
    out.push(`Compare R&D spending as a share of revenue for ${tickers.join(' and ')}.`)
  }
  if (!/why|drove|driver/.test(q)) out.push(`What drove the change, according to management?`)
  return out.slice(0, limit)
}
