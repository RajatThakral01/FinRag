import { Check } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { Stage } from '@/hooks/ask'
import { formatMs } from '@/lib/format'
import { cn } from '@/lib/utils'

/** Live view of the pipeline: one row per stage reported over SSE. */
export function StageTimeline({ stages, startedAt }: { stages: Stage[]; startedAt: number }) {
  const [now, setNow] = useState(() => performance.now())
  useEffect(() => {
    const t = setInterval(() => setNow(performance.now()), 100)
    return () => clearInterval(t)
  }, [])
  const rows = stages.length ? stages : [{ stage: 'starting', label: 'Starting', detail: '', at: 0 }]
  return (
    <div aria-live="polite" className="space-y-0">
      <ol className="relative">
        {rows.map((s, i) => {
          const current = i === rows.length - 1
          const ended = current ? now - startedAt : rows[i + 1].at
          return (
            <li key={`${s.stage}-${i}`} className="relative flex gap-3 pb-3 last:pb-0 animate-fade-in">
              {i < rows.length - 1 && (
                <span className="absolute top-5 left-[9px] h-[calc(100%-12px)] w-px bg-border" aria-hidden />
              )}
              <span
                className={cn(
                  'relative z-10 mt-0.5 flex size-[19px] shrink-0 items-center justify-center rounded-full border',
                  current ? 'border-accent bg-accent-soft' : 'border-good/30 bg-good-soft',
                )}
              >
                {current ? (
                  <span className="size-2 animate-pulse-dot rounded-full bg-accent" />
                ) : (
                  <Check className="size-3 text-good" strokeWidth={3} />
                )}
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex items-baseline justify-between gap-3">
                  <p className={cn('text-sm', current ? 'font-medium text-fg' : 'text-fg-muted')}>{s.label}…</p>
                  <span className="font-mono text-[11px] text-fg-subtle tabular">{formatMs(ended - s.at)}</span>
                </div>
                {s.detail && <p className="mt-0.5 truncate text-[13px] text-fg-subtle">{s.detail}</p>}
              </div>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
