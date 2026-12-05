import Markdown, { defaultUrlTransform } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { Citation } from '@/lib/api'
import { linkCitations } from '@/lib/citations'
import { CitationChip } from './CitationChip'

export function AnswerMarkdown({ text, citations }: { text: string; citations: Citation[] }) {
  const byN = new Map(citations.map((c) => [c.n, c]))
  const md = linkCitations(text, new Set(byN.keys()))
  return (
    <div className="prose-answer">
      <Markdown
        remarkPlugins={[remarkGfm]}
        urlTransform={(url) => (url.startsWith('cite:') ? url : defaultUrlTransform(url))}
        components={{
          a: ({ href, children }) => {
            if (href?.startsWith('cite:')) {
              const c = byN.get(Number(href.slice(5)))
              return c ? <CitationChip citation={c} siblings={citations} /> : <>{children}</>
            }
            return (
              <a href={href} target="_blank" rel="noreferrer">
                {children}
              </a>
            )
          },
        }}
      >
        {md}
      </Markdown>
    </div>
  )
}
