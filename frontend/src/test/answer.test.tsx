import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { AnswerCard } from '@/components/answer/AnswerCard'
import { TooltipProvider } from '@/components/ui/overlay'
import { ToastProvider } from '@/components/ui/toast'
import { EvidenceProvider, useEvidence } from '@/hooks/evidence'
import type { AnswerView } from '@/lib/answer'

const answer: AnswerView = {
  key: 'a',
  question: 'What was Apple gross margin?',
  resolvedQuestion: 'What was Apple gross margin?',
  answer: 'Gross margin was **46.2%**.[1]',
  source: 'generated',
  error: null,
  route: 'retrieve',
  tickers: ['AAPL'],
  citations: [
    {
      n: 1,
      chunk_id: 'acc-1',
      company: 'Apple Inc.',
      ticker: 'AAPL',
      fiscal_year: 2024,
      table_name: 'Gross Margin',
      quotes: ['46.2%'],
    },
  ],
  computations: [],
  verification: {
    status: 'partial',
    total: 2,
    verified: 1,
    computed: 0,
    unverified: 1,
    figures: [
      { text: '46.2%', kind: 'percent', value: 46.2, status: 'verified', source: 'acc-1' },
      { text: '9%', kind: 'percent', value: 9, status: 'unverified' },
    ],
  },
  chunkSources: [],
  chart: null,
  usage: {
    llm_calls: 2,
    input_tokens: 10,
    output_tokens: 5,
    cost_usd: 0.001,
    llm_latency_ms: 900,
    latency_ms: 1200,
    by_node: [],
  },
  confidence: 'high',
  cacheHit: false,
  replayed: false,
  suggestedTickers: [],
  createdAt: null,
}

function Probe() {
  const { target } = useEvidence()
  return <p data-testid="target">{target?.chunkId ?? 'none'}</p>
}

function renderCard(a: AnswerView, onFollowup = vi.fn()) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <TooltipProvider>
          <ToastProvider>
            <EvidenceProvider>
              <AnswerCard answer={a} followups={['Compare with MSFT']} onFollowup={onFollowup} />
              <Probe />
            </EvidenceProvider>
          </ToastProvider>
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('AnswerCard', () => {
  it('renders the answer with a citation chip that opens the evidence panel', () => {
    renderCard(answer)
    expect(screen.getByRole('heading', { name: answer.question })).toBeInTheDocument()
    const chip = screen.getByRole('button', { name: /^Source 1: AAPL FY2024/ })
    fireEvent.click(chip)
    expect(screen.getByTestId('target')).toHaveTextContent('acc-1')
  })

  it('shows partial verification and lists the figure that failed', () => {
    renderCard(answer)
    const badge = screen.getByRole('button', { name: /1\/2 figures verified/ })
    fireEvent.click(badge)
    expect(screen.getByText('Not found')).toBeInTheDocument()
    expect(screen.getByText('9%')).toBeInTheDocument()
  })

  it('labels refusals and sends follow-ups', () => {
    const onFollowup = vi.fn()
    renderCard({ ...answer, source: 'refusal', verification: null, citations: [], answer: 'Not covered.' }, onFollowup)
    expect(screen.getByText('Outside what FinRAG covers')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Compare with MSFT' }))
    expect(onFollowup).toHaveBeenCalledWith('Compare with MSFT')
  })
})
