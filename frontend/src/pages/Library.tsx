import { useQueryClient } from '@tanstack/react-query'
import { AlertCircle, CheckCircle2, FileText, Plus, Search, Trash2, UploadCloud } from 'lucide-react'
import { useEffect, useRef, useState, type DragEvent } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { Badge, Card, EmptyState, Input, PageHeader, Spinner } from '@/components/ui/primitives'
import { useToast } from '@/components/ui/toast'
import {
  qk,
  useAddCompany,
  useDeleteDocument,
  useDocuments,
  useEdgarSearch,
  useJobs,
  useMe,
  useUploadDocument,
} from '@/hooks/queries'
import { errorMessage, type JobOut } from '@/lib/api'
import { cn, relativeTime } from '@/lib/utils'

function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

function JobRow({ job }: { job: JobOut }) {
  const ticker = String(job.payload.ticker ?? '')
  const active = job.status === 'queued' || job.status === 'running'
  return (
    <li className="px-4 py-3">
      <div className="flex items-center gap-3 text-sm">
        {active ? (
          <Spinner />
        ) : job.status === 'succeeded' ? (
          <CheckCircle2 className="size-4 text-good" />
        ) : (
          <AlertCircle className="size-4 text-bad" />
        )}
        <span className="font-mono text-xs font-semibold">{ticker}</span>
        <span className="min-w-0 flex-1 truncate text-fg-muted">
          {job.status === 'failed' ? (job.error?.split('\n')[0] ?? 'Failed') : job.message || job.stage}
        </span>
        {job.status === 'succeeded' ? (
          <Link to={`/app/c/${ticker}`} className="text-[13px] font-medium text-accent hover:underline">
            View
          </Link>
        ) : (
          <span className="text-xs text-fg-subtle">{relativeTime(job.created_at)}</span>
        )}
      </div>
      {active && (
        <div
          className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface-3"
          role="progressbar"
          aria-valuenow={Math.round(job.progress * 100)}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label={`Indexing ${ticker}`}
        >
          <div
            className="h-full rounded-full bg-accent transition-[width] duration-500"
            style={{ width: `${Math.max(4, job.progress * 100)}%` }}
          />
        </div>
      )}
    </li>
  )
}

function AddCompany() {
  const location = useLocation()
  const [q, setQ] = useState((location.state as { ticker?: string } | null)?.ticker ?? '')
  const [years, setYears] = useState(3)
  const debounced = useDebounced(q)
  const results = useEdgarSearch(debounced)
  const add = useAddCompany()
  const jobs = useJobs()
  const me = useMe()
  const qc = useQueryClient()
  const { toast } = useToast()
  const companyJobs = (jobs.data ?? []).filter((j) => j.kind === 'ingest_company').slice(0, 8)

  // refresh company lists when an ingestion finishes
  const done = companyJobs
    .filter((j) => j.status === 'succeeded')
    .map((j) => j.id)
    .join()
  useEffect(() => {
    if (done) {
      qc.invalidateQueries({ queryKey: qk.companies })
      qc.invalidateQueries({ queryKey: qk.stats })
    }
  }, [done, qc])

  if (me.data && !me.data.can_ingest)
    return (
      <Card className="p-5 text-sm text-fg-muted">
        Adding companies is limited to administrators on this server. Ask an admin to add the company you need.
      </Card>
    )

  return (
    <Card className="overflow-hidden">
      <div className="p-5">
        <h2 className="font-semibold">Add a company</h2>
        <p className="mt-1 text-[13px] text-fg-muted">
          Search any SEC registrant. Its latest 10-Ks and XBRL financials are indexed in the background (about a minute
          per filing).
        </p>
        <div className="mt-4 flex gap-2">
          <div className="relative flex-1">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-fg-subtle"
              aria-hidden
            />
            <Input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Ticker or company name, e.g. INTC or Costco"
              className="pl-9"
              aria-label="Search SEC companies"
            />
          </div>
          <select
            value={years}
            onChange={(e) => setYears(Number(e.target.value))}
            aria-label="Years of filings"
            className="h-9 rounded-lg border border-border bg-surface px-2.5 text-sm"
          >
            {[1, 3, 5, 10].map((y) => (
              <option key={y} value={y}>
                {y} year{y > 1 ? 's' : ''}
              </option>
            ))}
          </select>
        </div>
        {debounced && (
          <ul className="mt-3 divide-y divide-border rounded-xl border border-border">
            {results.isError ? (
              <li className="px-4 py-3 text-sm text-bad">{errorMessage(results.error)}</li>
            ) : results.isLoading ? (
              <li className="px-4 py-3">
                <Spinner />
              </li>
            ) : !results.data?.length ? (
              <li className="px-4 py-3 text-sm text-fg-muted">No SEC registrant matches “{debounced}”.</li>
            ) : (
              results.data.map((r) => (
                <li key={r.cik} className="flex items-center gap-3 px-4 py-2.5 text-sm">
                  <span className="w-14 font-mono text-xs font-semibold text-accent">{r.ticker}</span>
                  <span className="min-w-0 flex-1 truncate">{r.name}</span>
                  {r.indexed ? (
                    <Badge tone="good">Indexed</Badge>
                  ) : (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={add.isPending}
                      onClick={() =>
                        add.mutate(
                          { ticker: r.ticker, years },
                          {
                            onSuccess: () => {
                              setQ('')
                              toast({
                                tone: 'success',
                                title: `Indexing ${r.ticker}`,
                                description: 'Progress is shown below.',
                              })
                            },
                            onError: (e) =>
                              toast({ tone: 'error', title: `Couldn't add ${r.ticker}`, description: errorMessage(e) }),
                          },
                        )
                      }
                    >
                      <Plus /> Add
                    </Button>
                  )}
                </li>
              ))
            )}
          </ul>
        )}
      </div>
      {companyJobs.length > 0 && (
        <div className="border-t border-border">
          <p className="px-4 pt-3 text-xs font-medium tracking-wide text-fg-subtle uppercase">Recent indexing</p>
          <ul className="divide-y divide-border">
            {companyJobs.map((j) => (
              <JobRow key={j.id} job={j} />
            ))}
          </ul>
        </div>
      )}
    </Card>
  )
}

const ACCEPT = '.pdf,.html,.htm,.txt,.md,.markdown'

function Documents() {
  const docs = useDocuments()
  const upload = useUploadDocument()
  const remove = useDeleteDocument()
  const { toast } = useToast()
  const input = useRef<HTMLInputElement>(null)
  const [drag, setDrag] = useState(false)

  function send(files: FileList | null) {
    for (const f of Array.from(files ?? [])) {
      upload.mutate(f, {
        onSuccess: () =>
          toast({ tone: 'success', title: `Uploaded ${f.name}`, description: 'Indexing now — usually a few seconds.' }),
        onError: (e) => toast({ tone: 'error', title: `Couldn't upload ${f.name}`, description: errorMessage(e) }),
      })
    }
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setDrag(false)
    send(e.dataTransfer.files)
  }

  return (
    <Card className="overflow-hidden">
      <div className="p-5">
        <h2 className="font-semibold">Your documents</h2>
        <p className="mt-1 text-[13px] text-fg-muted">
          Upload reports, transcripts or notes (PDF, HTML, TXT, Markdown — up to 20 MB). They're private to you; attach
          them to a thread with the <b className="font-medium">Documents</b> button in the composer.
        </p>
        <button
          type="button"
          onClick={() => input.current?.click()}
          onDragOver={(e) => (e.preventDefault(), setDrag(true))}
          onDragLeave={() => setDrag(false)}
          onDrop={onDrop}
          className={cn(
            'mt-4 flex w-full flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-8 text-sm transition-colors',
            drag ? 'border-accent bg-accent-soft/50' : 'border-border hover:border-border-strong hover:bg-surface-2/50',
          )}
        >
          {upload.isPending ? (
            <Spinner className="size-6" />
          ) : (
            <UploadCloud className="size-6 text-fg-subtle" aria-hidden />
          )}
          <span className="mt-2 font-medium">Drop files here or click to upload</span>
          <span className="mt-0.5 text-xs text-fg-subtle">PDF · HTML · TXT · MD</span>
        </button>
        <input
          ref={input}
          type="file"
          accept={ACCEPT}
          multiple
          hidden
          onChange={(e) => (send(e.target.files), (e.target.value = ''))}
        />
      </div>
      {docs.data && docs.data.length > 0 ? (
        <ul className="divide-y divide-border border-t border-border">
          {docs.data.map((d) => (
            <li key={d.id} className="flex items-center gap-3 px-5 py-3 text-sm">
              <FileText className="size-4 shrink-0 text-fg-subtle" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{d.title}</p>
                <p className={cn('truncate text-xs', d.status === 'failed' ? 'text-bad' : 'text-fg-subtle')}>
                  {d.status === 'failed'
                    ? d.error
                    : d.status === 'processing'
                      ? 'Indexing…'
                      : `${d.chunks} passages · ${relativeTime(d.created_at)}`}
                </p>
              </div>
              {d.status === 'processing' && <Spinner />}
              {d.status === 'ready' && <Badge tone="good">Ready</Badge>}
              <Button
                variant="ghost"
                size="icon-sm"
                onClick={() => remove.mutate(d.id)}
                aria-label={`Delete ${d.title}`}
              >
                <Trash2 />
              </Button>
            </li>
          ))}
        </ul>
      ) : docs.isSuccess ? (
        <EmptyState
          className="border-t border-border py-8"
          title="No documents yet"
          description="Your uploads will appear here."
        />
      ) : null}
    </Card>
  )
}

export default function Library() {
  return (
    <div>
      <PageHeader
        title="Library"
        description="What FinRAG can search: SEC companies for everyone, and your own private documents."
      />
      <div className="grid gap-6 p-6 md:p-8 xl:grid-cols-2">
        <AddCompany />
        <Documents />
      </div>
    </div>
  )
}
