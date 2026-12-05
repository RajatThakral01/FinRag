import type { Citation } from '@/lib/api'
import { sourceLabel } from '@/lib/answer'
import { citationTarget, useEvidence } from '@/hooks/evidence'
import { Tip } from '@/components/ui/overlay'
import { cn } from '@/lib/utils'

export function CitationChip({ citation, siblings }: { citation: Citation; siblings: Citation[] }) {
  const { open, target } = useEvidence()
  const active = target?.chunkId === citation.chunk_id
  const quote = citation.quotes?.[0]
  return (
    <Tip
      content={
        <div className="space-y-1.5">
          <p className="font-medium text-fg-muted">{sourceLabel(citation)}</p>
          {quote ? (
            <p className="line-clamp-5 text-fg">“{quote}”</p>
          ) : (
            <p className="text-fg-subtle">Open the source passage</p>
          )}
        </div>
      }
    >
      <button
        type="button"
        onClick={() => open(citationTarget(citation, siblings))}
        aria-label={`Source ${citation.n}: ${sourceLabel(citation)}`}
        className={cn(
          'mx-0.5 inline-flex h-[18px] min-w-[18px] -translate-y-px cursor-pointer items-center justify-center rounded-[5px] px-1 align-middle font-mono text-[11px] font-semibold tabular transition-colors',
          active ? 'bg-accent text-accent-fg' : 'bg-accent-soft text-accent hover:bg-accent hover:text-accent-fg',
        )}
      >
        {citation.n}
      </button>
    </Tip>
  )
}
