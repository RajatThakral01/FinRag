import { ChevronLeft, ChevronRight, Database, ExternalLink, FileText, X } from 'lucide-react'
import { useEffect, useRef } from 'react'
import Markdown from 'react-markdown'
import rehypeRaw from 'rehype-raw'
import remarkGfm from 'remark-gfm'
import { useChunkContext, useFacts } from '@/hooks/queries'
import { citationTarget, useEvidence, type EvidenceTarget } from '@/hooks/evidence'
import type { ChunkOut } from '@/lib/api'
import { errorMessage } from '@/lib/api'
import { escapeHtml, highlightQuotes } from '@/lib/citations'
import { formatDate } from '@/lib/format'
import { citedCells, formatFact, parseXbrlId, splitBlocks } from '@/lib/sourceTable'
import { Button } from '@/components/ui/button'
import { Badge, ErrorState, Skeleton } from '@/components/ui/primitives'
import { cn } from '@/lib/utils'

/** Drop the context header line the chunker prepends ("Apple Inc. · 10-K FY2024 · …"). */
function body(text: string): string {
  const lines = text.split('\n')
  return lines.length > 1 && lines[0].includes(' · ') ? lines.slice(1).join('\n').trim() : text
}

function SourceTable({ rows, quotes }: { rows: string[][]; quotes: string[] }) {
  const cited = citedCells(rows, quotes)
  // header rows: leading rows whose value cells hold no figures (years and dates are headers)
  const isHeader = (r: string[]) =>
    r.slice(1).every((c) => !c || /^[A-Za-z ,.]*(\d{1,2},?\s*)?((19|20)\d{2})?[A-Za-z ,.]*$/.test(c))
  let head = 0
  while (head < rows.length - 1 && isHeader(rows[head])) head++
  const width = Math.max(...rows.map((r) => r.length))
  const pad = (r: string[]) => [...r, ...Array(width - r.length).fill('')]
  return (
    <div className="overflow-x-auto">
      <table>
        {head > 0 && (
          <thead>
            {rows.slice(0, head).map((r, i) => (
              <tr key={i}>
                {pad(r).map((c, j) => (
                  <th key={j} scope="col" className="font-medium text-fg-muted">
                    {c}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
        )}
        <tbody>
          {rows.slice(head).map((r, i) => {
            const ri = i + head
            const rowCited = pad(r).some((_, j) => cited.has(`${ri}:${j}`))
            return (
              <tr key={ri} className={cn(rowCited && 'bg-highlight/30')}>
                {pad(r).map((c, j) =>
                  cited.has(`${ri}:${j}`) ? (
                    <td key={j} data-cited>
                      <mark>{c}</mark>
                    </td>
                  ) : (
                    <td key={j}>{c}</td>
                  ),
                )}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function Passage({ chunk, quotes, focus }: { chunk: ChunkOut; quotes?: string[]; focus?: boolean }) {
  const ref = useRef<HTMLDivElement>(null)
  const q = focus ? (quotes ?? []) : []
  const blocks = splitBlocks(body(chunk.text))
  const rendered = blocks.map((b) =>
    b.kind === 'text'
      ? { ...b, html: highlightQuotes(escapeHtml(b.text), q) }
      : { ...b, hits: citedCells(b.rows, q).size },
  )
  const matched = rendered.some((b) => ('html' in b ? b.html.includes('<mark>') : b.hits > 0))
  useEffect(() => {
    if (!focus || !ref.current) return
    const mark = ref.current.querySelector('mark') ?? ref.current
    mark.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [focus, chunk.chunk_id])
  return (
    <div
      ref={ref}
      className={cn(
        'prose-source rounded-xl px-4 py-3',
        focus ? 'border border-accent/40 bg-accent-soft/30' : 'opacity-60 transition-opacity hover:opacity-100',
      )}
    >
      {focus && q.length > 0 && !matched && (
        <p className="mb-3 border-l-2 border-accent pl-3 text-[13px] text-fg-muted">
          <span className="font-medium">Cited:</span> {q[0].replace(/\s*\|\s*/g, ' · ')}
        </p>
      )}
      {rendered.map((b, i) =>
        'html' in b ? (
          <Markdown key={i} remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeRaw]}>
            {b.html}
          </Markdown>
        ) : (
          <SourceTable key={i} rows={b.rows} quotes={q} />
        ),
      )}
    </div>
  )
}

function XbrlTable({ chunkId, quotes }: { chunkId: string; quotes: string[] }) {
  const ref = useRef<HTMLDivElement>(null)
  const id = parseXbrlId(chunkId)
  const facts = useFacts(id?.ticker)
  useEffect(() => {
    ref.current?.querySelector('mark')?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [facts.data, chunkId])
  if (!id) return null
  if (facts.isLoading) return <Skeleton className="mt-4 h-40 w-full" />
  if (!facts.data) return null
  const years = Array.from({ length: id.to - id.from + 1 }, (_, i) => id.from + i)
  const rows: string[][] = [['Metric', ...years.map((y) => `FY${y}`)]]
  for (const [key, points] of Object.entries(facts.data.series)) {
    const byYear = new Map(points.map((p) => [p.fiscal_year, p]))
    if (!years.some((y) => byYear.has(y))) continue
    rows.push([
      facts.data.labels[key] ?? key,
      ...years.map((y) => {
        const p = byYear.get(y)
        return p ? formatFact(p.value, p.unit) : '—'
      }),
    ])
  }
  return (
    <div ref={ref} className="prose-source mt-4">
      <SourceTable rows={rows} quotes={quotes} />
    </div>
  )
}

function Header({ target }: { target: EvidenceTarget }) {
  const { open, close } = useEvidence()
  const sibs = target.siblings ?? []
  const i = sibs.findIndex((c) => c.chunk_id === target.chunkId)
  const go = (d: number) => {
    const next = sibs[i + d]
    if (next) open(citationTarget(next, sibs))
  }
  return (
    <div className="flex items-center gap-2 border-b border-border px-4 py-3">
      <FileText className="size-4 text-fg-subtle" aria-hidden />
      <h2 className="text-sm font-semibold">Evidence</h2>
      {i >= 0 && sibs.length > 1 && (
        <div className="ml-2 flex items-center gap-0.5 text-xs text-fg-subtle tabular">
          <Button variant="ghost" size="icon-sm" onClick={() => go(-1)} disabled={i === 0} aria-label="Previous source">
            <ChevronLeft />
          </Button>
          Source {sibs[i].n} of {sibs.length}
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={() => go(1)}
            disabled={i === sibs.length - 1}
            aria-label="Next source"
          >
            <ChevronRight />
          </Button>
        </div>
      )}
      <Button variant="ghost" size="icon-sm" className="ml-auto" onClick={close} aria-label="Close evidence panel">
        <X />
      </Button>
    </div>
  )
}

export function EvidencePanel() {
  const { target, close } = useEvidence()
  const xbrlId = target?.chunkId.startsWith('xbrl-') ?? false
  const ctx = useChunkContext(target && !xbrlId ? target.chunkId : null)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && close()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [close])

  if (!target) return null
  const meta = ctx.data?.chunk.metadata as Record<string, string | number | null> | undefined
  const isXbrl = xbrlId || meta?.chunk_type === 'xbrl'
  const sourceUrl = (meta?.source_url as string | undefined) || target.sourceUrl

  return (
    <aside aria-label="Evidence" className="flex h-full min-h-0 flex-col bg-surface">
      <Header target={target} />
      <div className="min-h-0 flex-1 overflow-y-auto scrollbar-thin">
        {isXbrl ? (
          <div className="p-5">
            <Badge tone="accent" className="mb-3">
              <Database aria-hidden /> SEC XBRL financial data
            </Badge>
            <p className="text-sm text-fg-muted">
              This source is the structured financial data the company filed with the SEC alongside its 10-K (XBRL
              “Company Facts”): exact reported values for each fiscal year, not text.
            </p>
            <XbrlTable chunkId={target.chunkId} quotes={target.quotes} />
            {sourceUrl && <SecLink url={sourceUrl} />}
          </div>
        ) : ctx.isLoading ? (
          <div className="space-y-3 p-5">
            <Skeleton className="h-4 w-2/3" />
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-40 w-full" />
          </div>
        ) : ctx.isError ? (
          <ErrorState message={errorMessage(ctx.error)} onRetry={() => ctx.refetch()} />
        ) : ctx.data ? (
          <div className="space-y-4 p-4">
            <div className="px-1">
              <p className="text-[15px] font-semibold">{String(meta?.company ?? meta?.document_title ?? '')}</p>
              <p className="mt-0.5 text-[13px] text-fg-muted">
                {[
                  meta?.kind === 'upload' ? 'Your document' : meta?.kind ? `Form ${meta.kind}` : null,
                  meta?.fiscal_year ? `FY${meta.fiscal_year}` : null,
                  meta?.period_end ? `period ended ${formatDate(String(meta.period_end))}` : null,
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </p>
              <p className="mt-2 text-[13px] text-fg-subtle">
                {[meta?.section_name, meta?.table_name].filter(Boolean).join(' › ')}
              </p>
              {sourceUrl && <SecLink url={sourceUrl} accession={meta?.accession as string | undefined} />}
            </div>
            {ctx.data.before.map((c) => (
              <Passage key={c.chunk_id} chunk={c} />
            ))}
            <Passage chunk={ctx.data.chunk} quotes={target.quotes} focus />
            {ctx.data.after.map((c) => (
              <Passage key={c.chunk_id} chunk={c} />
            ))}
          </div>
        ) : null}
      </div>
    </aside>
  )
}

function SecLink({ url, accession }: { url: string; accession?: string }) {
  return (
    <a
      href={url}
      target="_blank"
      rel="noreferrer"
      className="mt-3 inline-flex items-center gap-1.5 text-[13px] font-medium text-accent hover:underline"
    >
      Open the filing on SEC.gov <ExternalLink className="size-3.5" aria-hidden />
      {accession && <span className="font-normal text-fg-subtle">({accession})</span>}
    </a>
  )
}
