import {
  ArrowRight,
  Calculator,
  Database,
  FileSearch,
  FileUp,
  Layers,
  Moon,
  Quote,
  ShieldCheck,
  Sparkles,
  Sun,
  Terminal,
} from 'lucide-react'
import { lazy, Suspense } from 'react'
import { Link } from 'react-router-dom'
import { SiteFooter } from '@/components/landing/SiteFooter'
import { Logo } from '@/components/layout/Logo'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/primitives'
import { useShowcase, useStats } from '@/hooks/queries'
import { useStartThread } from '@/hooks/useStartThread'
import { useTheme } from '@/hooks/useTheme'
import { SCORECARD, SCORECARD_DATE } from '@/content/scorecard'

const Showcase = lazy(() => import('@/components/landing/Showcase'))

const DEMO = "How did Apple's gross margin change from fiscal 2023 to 2024, and what drove it?"

const STEPS = [
  {
    icon: Sparkles,
    title: 'Plan',
    text: 'Claude reads the question: which companies, which fiscal years, what kind of answer.',
  },
  {
    icon: FileSearch,
    title: 'Retrieve',
    text: 'Vector and full-text search over the right 10-Ks, fused and re-ranked.',
  },
  { icon: Database, title: 'Add the facts', text: 'Exact figures from the company’s XBRL filings join the evidence.' },
  {
    icon: Quote,
    title: 'Answer with citations',
    text: 'Every claim cites the passage it came from, down to the quoted span.',
  },
  {
    icon: ShieldCheck,
    title: 'Verify',
    text: 'Code checks every figure against the sources. Unsupported numbers never ship.',
  },
]

const FEATURES = [
  {
    icon: ShieldCheck,
    title: 'Verified, not just cited',
    text: 'A badge on every answer shows how many figures were found in the sources — and which one, if any, wasn’t.',
  },
  {
    icon: Quote,
    title: 'Click through to the line',
    text: 'Citations open the filing passage with the quoted text highlighted, plus a link to the 10-K on SEC.gov.',
  },
  {
    icon: Calculator,
    title: 'Math done in code',
    text: 'Growth rates, margins and ratios are computed by a calculator tool, never estimated by the model.',
  },
  {
    icon: Layers,
    title: 'Any SEC company',
    text: 'Type a ticker: its last annual reports and XBRL financials are indexed in about a minute per filing.',
  },
  {
    icon: FileUp,
    title: 'Your own documents',
    text: 'Upload reports, transcripts or notes and ask across them and the filings in one thread.',
  },
  {
    icon: Terminal,
    title: 'API included',
    text: 'Everything in the app is a documented REST API with streaming, API keys and typed clients.',
  },
]

const STACK = [
  {
    group: 'AI',
    items: 'Claude Haiku 5.5 via the Anthropic API — structured planning, native citations, a calculator tool',
    why: 'fast and inexpensive enough for a public demo; citations come from the API, not from prompt tricks',
  },
  {
    group: 'Retrieval',
    items: 'pgvector HNSW + Postgres full-text, reciprocal-rank fusion, a local cross-encoder reranker',
    why: 'exact terms (“diluted EPS”) and meaning both matter in filings; reranking runs on the server for free',
  },
  {
    group: 'Data',
    items: 'SEC EDGAR 10-K HTML parsed to sections and tables, XBRL company facts, a Postgres job queue',
    why: 'the source of truth, structured; one database to host, back up and migrate',
  },
  {
    group: 'Product',
    items: 'FastAPI with Server-Sent Events, React 19, TypeScript, Tailwind, TanStack Query, Recharts',
    why: 'the pipeline streams its stages live; the UI is typed end to end from the OpenAPI schema',
  },
  {
    group: 'Operations',
    items: 'One Docker image, GitHub Actions with end-to-end and nightly answer-quality gates, alerts, backups',
    why: 'deployable by one person and safe to leave running in public with a spending cap',
  },
]

function Stat({ value, label, failed }: { value: number | undefined; label: string; failed?: boolean }) {
  return (
    <div>
      {failed && value === undefined ? (
        <p className="text-3xl font-semibold tracking-tight text-fg-subtle" title="Couldn't load this figure">
          —
        </p>
      ) : value === undefined ? (
        <Skeleton className="mb-1 h-8 w-20" />
      ) : (
        <p className="text-3xl font-semibold tracking-tight tabular">{value.toLocaleString()}</p>
      )}
      <p className="text-sm text-fg-muted">{label}</p>
    </div>
  )
}

export default function Landing() {
  const stats = useStats()
  const showcase = useShowcase()
  const { start, starting } = useStartThread()
  const { theme, toggle } = useTheme()
  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-20 border-b border-border/60 bg-bg/80 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center gap-4 px-5 py-3">
          <Logo />
          <nav className="ml-6 hidden gap-6 text-sm text-fg-muted md:flex" aria-label="Sections">
            <a href="#how" className="hover:text-fg">
              How it works
            </a>
            {Boolean(showcase.data?.length) && (
              <a href="#example" className="hover:text-fg">
                Example
              </a>
            )}
            <a href="#features" className="hover:text-fg">
              Features
            </a>
            <a href="#results" className="hover:text-fg">
              Results
            </a>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <Button variant="ghost" size="icon" onClick={toggle} aria-label="Toggle theme">
              {theme === 'dark' ? <Sun /> : <Moon />}
            </Button>
            <Button asChild>
              <Link to="/app">
                Open app <ArrowRight />
              </Link>
            </Button>
          </div>
        </div>
      </header>

      <main>
        <section className="relative overflow-hidden">
          <div
            aria-hidden
            className="pointer-events-none absolute inset-0 -z-10 opacity-70 [background:radial-gradient(60%_50%_at_50%_0%,var(--accent-soft),transparent_70%)]"
          />
          <div className="mx-auto max-w-4xl px-5 pt-20 pb-16 text-center sm:pt-28">
            <p className="mx-auto mb-5 inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1 text-xs text-fg-muted">
              <ShieldCheck className="size-3.5 text-good" aria-hidden /> Every figure checked against the source
            </p>
            <h1 className="text-4xl leading-[1.08] font-semibold tracking-tight sm:text-6xl">
              Answers from SEC filings
              <br />
              <span className="text-accent">you can verify.</span>
            </h1>
            <p className="mx-auto mt-6 max-w-2xl text-lg text-fg-muted">
              Ask about any public company’s revenue, margins, cash flow, risks or strategy. FinRAG reads the 10-K,
              cites the exact passage, does the math in code, and tells you which numbers it checked.
            </p>
            <div className="mt-9 flex flex-col items-center justify-center gap-3 sm:flex-row">
              <Button size="lg" onClick={() => start(DEMO)} disabled={starting}>
                Try it: “Apple’s gross margin, 2023 vs 2024” <ArrowRight />
              </Button>
              <Button size="lg" variant="outline" asChild>
                <Link to="/app">Ask your own question</Link>
              </Button>
            </div>
            <div className="mx-auto mt-16 grid max-w-3xl grid-cols-2 gap-8 text-left sm:grid-cols-4">
              <Stat value={stats.data?.companies} label="companies indexed" failed={stats.isError} />
              <Stat value={stats.data?.filings} label="annual reports" failed={stats.isError} />
              <Stat value={stats.data?.passages} label="searchable passages" failed={stats.isError} />
              <Stat value={stats.data?.facts} label="XBRL data points" failed={stats.isError} />
            </div>
          </div>
        </section>

        {Boolean(showcase.data?.length) && (
          <Suspense fallback={null}>
            <Showcase items={showcase.data!} />
          </Suspense>
        )}

        <section id="how" className="border-t border-border bg-surface/60 py-20">
          <div className="mx-auto max-w-6xl px-5">
            <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">How an answer is made</h2>
            <p className="mt-2 max-w-2xl text-fg-muted">
              The same five stages stream live in the app while you wait — nothing is hidden.
            </p>
            <ol className="mt-10 grid gap-4 md:grid-cols-5">
              {STEPS.map((s, i) => (
                <li key={s.title} className="relative rounded-2xl border border-border bg-surface p-5">
                  <div className="flex items-center gap-3">
                    <span className="flex size-9 items-center justify-center rounded-xl bg-accent-soft text-accent">
                      <s.icon className="size-4" aria-hidden />
                    </span>
                    <span className="font-mono text-xs text-fg-subtle">0{i + 1}</span>
                  </div>
                  <h3 className="mt-4 font-semibold">{s.title}</h3>
                  <p className="mt-1.5 text-sm text-fg-muted">{s.text}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="features" className="py-20">
          <div className="mx-auto max-w-6xl px-5">
            <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">
              Built for answers you can put in a memo
            </h2>
            <div className="mt-10 grid gap-x-10 gap-y-9 sm:grid-cols-2 lg:grid-cols-3">
              {FEATURES.map((f) => (
                <div key={f.title}>
                  <f.icon className="size-5 text-accent" aria-hidden />
                  <h3 className="mt-3 font-semibold">{f.title}</h3>
                  <p className="mt-1.5 text-sm leading-6 text-fg-muted">{f.text}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section id="results" className="border-t border-border bg-surface/60 py-20">
          <div className="mx-auto max-w-6xl px-5">
            <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">Measured, not claimed</h2>
            <p className="mt-2 max-w-2xl text-fg-muted">
              Results on a golden set of questions with known answers, generated from the latest evaluation run (
              {SCORECARD_DATE}), not typed in by hand.
            </p>
            <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {SCORECARD.map((s) => (
                <div key={s.label} className="rounded-2xl border border-border bg-surface p-5">
                  <p className="text-3xl font-semibold tracking-tight text-accent tabular">{s.value}</p>
                  <p className="mt-2 text-sm font-medium">{s.label}</p>
                  <p className="mt-1 text-xs text-fg-subtle">{s.detail}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section id="stack" className="py-20">
          <div className="mx-auto max-w-6xl px-5">
            <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">Built with</h2>
            <p className="mt-2 max-w-2xl text-fg-muted">Each part chosen for a reason you can defend to a client.</p>
            <dl className="mt-10 divide-y divide-border rounded-2xl border border-border bg-surface">
              {STACK.map((s) => (
                <div key={s.group} className="grid gap-1 px-5 py-4 md:grid-cols-[140px_1fr_1fr] md:gap-6">
                  <dt className="text-sm font-semibold">{s.group}</dt>
                  <dd className="text-sm text-fg">{s.items}</dd>
                  <dd className="text-sm text-fg-muted">{s.why}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>

        <section className="border-t border-border py-20">
          <div className="mx-auto max-w-3xl px-5 text-center">
            <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">Ask your first question</h2>
            <p className="mt-2 text-fg-muted">No sign-up needed. Create a free account later to keep your work.</p>
            <Button size="lg" className="mt-7" asChild>
              <Link to="/app">
                Open FinRAG <ArrowRight />
              </Link>
            </Button>
          </div>
        </section>
      </main>

      <SiteFooter />
    </div>
  )
}
