import { ArrowUp, FileText, Paperclip, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { Popover } from 'radix-ui'
import { Link } from 'react-router-dom'
import { useCompanies, useDocuments, useUsage } from '@/hooks/queries'
import type { DocumentOut } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Tip } from '@/components/ui/overlay'
import { useToast } from '@/components/ui/toast'
import { cn } from '@/lib/utils'

/** Same limit as the API (QueryRequest.question). */
const MAX_QUESTION = 4000

type Props = {
  onSubmit: (question: string) => void
  busy?: boolean
  placeholder?: string
  autoFocus?: boolean
  /** documents attached to the thread (null = attaching not available, e.g. before a thread exists) */
  attached?: DocumentOut[] | null
  onAttach?: (ids: number[]) => void
  initial?: string
}

/** Text after the last "@" before the caret, if the user is typing a mention. */
function mentionQuery(value: string, caret: number): { start: number; q: string } | null {
  const before = value.slice(0, caret)
  const m = before.match(/(?:^|\s)@([\w.\- ]{0,24})$/)
  if (!m) return null
  return { start: caret - m[1].length - 1, q: m[1].toLowerCase() }
}

export function Composer({ onSubmit, busy, placeholder, autoFocus, attached, onAttach, initial = '' }: Props) {
  const [value, setValue] = useState(initial)
  const [caret, setCaret] = useState(0)
  const [active, setActive] = useState(0)
  const ref = useRef<HTMLTextAreaElement>(null)
  const companies = useCompanies()
  const usage = useUsage()
  const { toast } = useToast()

  useEffect(() => setValue(initial), [initial])

  // auto-size
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`
  }, [value])

  const mention = mentionQuery(value, caret)
  const options = useMemo(() => {
    if (!mention) return []
    return (companies.data ?? [])
      .filter((c) => c.ticker.toLowerCase().startsWith(mention.q) || c.name.toLowerCase().includes(mention.q))
      .slice(0, 6)
  }, [mention, companies.data])

  const remaining = usage.data?.remaining
  const outOfQuota = remaining === 0
  const disabled = busy || outOfQuota || !value.trim()

  function pick(i: number) {
    const c = options[i]
    if (!c || !mention) return
    const name = c.name.replace(/,? (Inc|Corp|Corporation|Incorporated|Co)\.?$/i, '')
    const next = `${value.slice(0, mention.start)}${name} ${value.slice(caret)}`
    setValue(next)
    const pos = mention.start + name.length + 1
    requestAnimationFrame(() => {
      ref.current?.setSelectionRange(pos, pos)
      setCaret(pos)
    })
  }

  function submit() {
    if (disabled) return
    if (!navigator.onLine) {
      // keep the question so nothing is lost (QA E D-06)
      toast({
        tone: 'error',
        title: 'You’re offline',
        description: 'Your question is still here. Send it again when you’re back online.',
      })
      return
    }
    onSubmit(value.trim())
    setValue('')
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (options.length) {
      if (e.key === 'ArrowDown') return (e.preventDefault(), setActive((a) => (a + 1) % options.length))
      if (e.key === 'ArrowUp') return (e.preventDefault(), setActive((a) => (a - 1 + options.length) % options.length))
      if (e.key === 'Enter' || e.key === 'Tab') return (e.preventDefault(), pick(active))
      if (e.key === 'Escape') return setCaret(0)
    }
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
  }

  return (
    <div className="relative">
      {options.length > 0 && (
        <ul
          role="listbox"
          aria-label="Companies"
          className="absolute bottom-full left-0 z-20 mb-2 w-72 overflow-hidden rounded-xl border border-border bg-surface p-1 shadow-card"
        >
          {options.map((c, i) => (
            <li
              key={c.ticker}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => (e.preventDefault(), pick(i))}
              onMouseEnter={() => setActive(i)}
              className={cn(
                'flex cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm',
                i === active && 'bg-surface-2',
              )}
            >
              <span className="w-12 font-mono text-xs font-semibold text-accent">{c.ticker}</span>
              <span className="truncate">{c.name}</span>
            </li>
          ))}
        </ul>
      )}

      <div className="rounded-2xl border border-border bg-surface shadow-card transition-colors focus-within:border-accent/50 focus-within:ring-4 focus-within:ring-accent/10">
        {attached && attached.length > 0 && (
          <div className="flex flex-wrap gap-1.5 px-3 pt-3">
            {attached.map((d) => (
              <span
                key={d.id}
                className="inline-flex items-center gap-1.5 rounded-lg bg-surface-2 py-1 pr-1 pl-2 text-xs"
              >
                <FileText className="size-3.5 text-fg-subtle" aria-hidden />
                <span className="max-w-[160px] truncate">{d.title}</span>
                {onAttach && (
                  <button
                    onClick={() => onAttach(attached.filter((x) => x.id !== d.id).map((x) => x.id))}
                    className="rounded p-0.5 text-fg-subtle hover:bg-surface-3 hover:text-fg"
                    aria-label={`Detach ${d.title}`}
                  >
                    <X className="size-3" />
                  </button>
                )}
              </span>
            ))}
          </div>
        )}
        <textarea
          ref={ref}
          value={value}
          rows={1}
          maxLength={MAX_QUESTION}
          aria-describedby={value.length > MAX_QUESTION * 0.85 ? 'composer-count' : undefined}
          autoFocus={autoFocus}
          onChange={(e) => {
            setValue(e.target.value)
            setCaret(e.target.selectionStart)
            setActive(0)
          }}
          onSelect={(e) => setCaret(e.currentTarget.selectionStart)}
          onKeyDown={onKeyDown}
          placeholder={
            outOfQuota
              ? "You've used today's questions."
              : (placeholder ?? 'Ask about any indexed company… (type @ to pick one)')
          }
          aria-label="Your question"
          disabled={outOfQuota}
          className="block max-h-[220px] w-full resize-none bg-transparent px-4 pt-3.5 pb-2 text-[15px] leading-6 placeholder:text-fg-subtle focus:outline-none disabled:cursor-not-allowed"
        />
        <div className="flex items-center gap-2 px-2.5 pb-2.5">
          {attached !== undefined && attached !== null && onAttach && (
            <AttachPicker attached={attached} onAttach={onAttach} />
          )}
          <span id="composer-count" className="ml-auto text-xs text-fg-subtle tabular">
            {value.length > MAX_QUESTION * 0.85 ? (
              `${value.length.toLocaleString()} / ${MAX_QUESTION.toLocaleString()} characters`
            ) : outOfQuota ? (
              <Link to="/app/settings" className="text-accent hover:underline">
                Create an account for more
              </Link>
            ) : remaining !== undefined && remaining !== null && remaining <= 5 ? (
              `${remaining} question${remaining === 1 ? '' : 's'} left today`
            ) : (
              <span className="hidden sm:inline">Enter to send · Shift+Enter for a new line</span>
            )}
          </span>
          <Button size="icon" className="rounded-xl" disabled={disabled} onClick={submit} aria-label="Send question">
            <ArrowUp />
          </Button>
        </div>
      </div>
    </div>
  )
}

function AttachPicker({ attached, onAttach }: { attached: DocumentOut[]; onAttach: (ids: number[]) => void }) {
  const docs = useDocuments()
  const ready = (docs.data ?? []).filter((d) => d.status === 'ready')
  const ids = new Set(attached.map((d) => d.id))
  return (
    <Popover.Root>
      <Tip content="Search your own documents in this thread">
        <Popover.Trigger asChild>
          <Button variant="ghost" size="sm" className="h-8 px-2 text-fg-muted" aria-label="Attach documents">
            <Paperclip /> <span className="hidden sm:inline">Documents</span>
          </Button>
        </Popover.Trigger>
      </Tip>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="start"
          sideOffset={8}
          className="z-50 w-80 rounded-xl border border-border bg-surface p-2 shadow-card data-[state=open]:animate-fade-in"
        >
          <p className="px-2 pt-1 pb-2 text-xs font-medium text-fg-subtle">Search these documents in this thread</p>
          {ready.length === 0 ? (
            <p className="px-2 pb-2 text-sm text-fg-muted">
              No documents yet.{' '}
              <Link to="/app/library" className="text-accent hover:underline">
                Upload a PDF, HTML or text file
              </Link>
              .
            </p>
          ) : (
            <ul className="max-h-64 overflow-y-auto">
              {ready.map((d) => (
                <li key={d.id}>
                  <label className="flex cursor-pointer items-center gap-2.5 rounded-lg px-2 py-2 text-sm hover:bg-surface-2">
                    <input
                      type="checkbox"
                      checked={ids.has(d.id)}
                      onChange={(e) => onAttach(e.target.checked ? [...ids, d.id] : [...ids].filter((x) => x !== d.id))}
                      className="accent-[var(--accent)]"
                    />
                    <span className="truncate">{d.title}</span>
                    <span className="ml-auto text-xs text-fg-subtle">{d.chunks} passages</span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  )
}
