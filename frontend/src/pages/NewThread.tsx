import { ArrowRight, Building2, FileUp, ShieldCheck } from 'lucide-react'
import { useMemo } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Composer } from '@/components/composer/Composer'
import { useCompanies, useSessions } from '@/hooks/queries'
import { useStartThread } from '@/hooks/useStartThread'
import { relativeTime } from '@/lib/utils'
import { isUnreachable } from '@/lib/api'
import { threadTitle } from '@/lib/format'

function examples(tickers: string[]): string[] {
  const has = (t: string) => tickers.includes(t)
  const out: string[] = []
  if (has('AAPL')) out.push("How did Apple's gross margin change from fiscal 2023 to 2024, and why?")
  if (has('NVDA')) out.push("What drove NVIDIA's data center revenue growth in its latest fiscal year?")
  if (has('MSFT') && has('GOOGL')) out.push('Compare Microsoft and Alphabet on R&D spending as a share of revenue.')
  if (has('TSLA')) out.push('What are the main risk factors Tesla lists about its supply chain?')
  if (has('AMZN')) out.push("What was Amazon's free cash flow over the last three years?")
  if (out.length < 3 && tickers[0]) out.push(`What was ${tickers[0]}'s revenue in its most recent fiscal year?`)
  return out.slice(0, 4)
}

export default function NewThread() {
  const location = useLocation()
  const { start, starting } = useStartThread()
  const companies = useCompanies()
  const sessions = useSessions()
  const prefill = (location.state as { question?: string } | null)?.question ?? ''
  const list = useMemo(() => examples((companies.data ?? []).map((c) => c.ticker)), [companies.data])

  const covered = companies.data ?? []
  return (
    <div className="mx-auto flex min-h-full max-w-3xl flex-col px-4 pt-[12vh] pb-10 sm:px-6">
      <h1 className="text-center text-3xl font-semibold tracking-tight sm:text-4xl">What do you want to know?</h1>
      <p className="mx-auto mt-3 max-w-xl text-center text-[15px] text-fg-muted">
        Ask about revenue, margins, cash flow, risks or strategy. Every answer cites the exact passage in the 10-K, and
        every figure is checked against the source.
      </p>
      <div className="mt-8">
        <Composer onSubmit={start} busy={starting} autoFocus initial={prefill} />
      </div>

      {list.length > 0 && (
        <div className="mt-6 grid gap-2 sm:grid-cols-2">
          {list.map((q) => (
            <button
              key={q}
              onClick={() => start(q)}
              disabled={starting}
              className="group flex items-start gap-3 rounded-xl border border-border bg-surface p-3.5 text-left text-sm text-fg-muted transition-colors hover:border-accent/40 hover:text-fg"
            >
              <span className="flex-1">{q}</span>
              <ArrowRight
                className="mt-0.5 size-4 shrink-0 text-fg-subtle transition-transform group-hover:translate-x-0.5 group-hover:text-accent"
                aria-hidden
              />
            </button>
          ))}
        </div>
      )}

      <div className="mt-10 grid gap-3 text-[13px] text-fg-muted sm:grid-cols-3">
        <Link to="/app/companies" className="flex items-center gap-2.5 rounded-xl p-3 hover:bg-surface-2">
          <Building2 className="size-4 shrink-0 text-accent" aria-hidden />
          <span>
            {!companies.data && isUnreachable(companies.error) ? (
              <b className="font-medium text-warn">Can't reach the server</b>
            ) : !companies.data ? (
              'Loading companies…'
            ) : (
              <>
                <b className="font-medium text-fg">{covered.length} companies</b> indexed
              </>
            )}
            {covered.length > 0 &&
              ` · ${covered
                .slice(0, 4)
                .map((c) => c.ticker)
                .join(', ')}${covered.length > 4 ? '…' : ''}`}
          </span>
        </Link>
        <Link to="/app/library" className="flex items-center gap-2.5 rounded-xl p-3 hover:bg-surface-2">
          <FileUp className="size-4 shrink-0 text-accent" aria-hidden />
          <span>Add any SEC company or upload your own documents</span>
        </Link>
        <div className="flex items-center gap-2.5 rounded-xl p-3">
          <ShieldCheck className="size-4 shrink-0 text-good" aria-hidden />
          <span>Figures verified against sources before you see them</span>
        </div>
      </div>

      {(sessions.data ?? []).length > 0 && (
        <div className="mt-10">
          <p className="mb-2 text-xs font-medium tracking-wide text-fg-subtle uppercase">Recent threads</p>
          <ul className="divide-y divide-border rounded-xl border border-border bg-surface">
            {sessions.data!.slice(0, 5).map((s) => (
              <li key={s.session_id}>
                <Link
                  to={`/app/s/${s.session_id}`}
                  className="flex items-center justify-between gap-3 px-4 py-3 text-sm hover:bg-surface-2/60"
                >
                  <span className="truncate">{threadTitle(s.title)}</span>
                  <span className="shrink-0 text-xs text-fg-subtle">{relativeTime(s.last_active)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
