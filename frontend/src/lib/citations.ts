/**
 * Answers carry citation markers like "[1]" or "[1][3]" right after the sentence they support.
 * We turn them into markdown links with a `cite:` scheme so react-markdown hands them to the
 * CitationChip component.
 */

const MARKER = /\[(\d{1,2})\](?!\()/g

export function linkCitations(markdown: string, known: Set<number>): string {
  return markdown.replace(MARKER, (match, n: string) => (known.has(Number(n)) ? `[${n}](cite:${n})` : match))
}

export function citationNumbers(markdown: string): number[] {
  const out: number[] = []
  for (const m of markdown.matchAll(MARKER)) {
    const n = Number(m[1])
    if (!out.includes(n)) out.push(n)
  }
  return out
}

/** Text without markers (for exports and previews). */
export function stripCitations(markdown: string): string {
  return markdown.replace(MARKER, '').replace(/ +([.,;:])/g, '$1')
}

/** Escape a string for a RegExp. */
function escapeRe(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

export function escapeHtml(s: string): string {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
}

/**
 * Wrap quoted spans in <mark>. Input must already be HTML-escaped (see escapeHtml); quotes are
 * escaped here the same way so they still match. Quotes come from the model's citation and match the source
 * text, but whitespace may differ (tables, line breaks), so match flexibly.
 */
export function highlightQuotes(text: string, quotes: string[]): string {
  let out = text
  for (const q of quotes) {
    const words = escapeHtml(q).trim().split(/\s+/).filter(Boolean)
    if (words.length === 0) continue
    const pattern = new RegExp(words.map(escapeRe).join('[\\s|*]+'), 'i')
    const m = out.match(pattern)
    if (m && m.index !== undefined) {
      // inside a markdown table row, mark each cell separately so the table still parses
      const marked = m[0]
        .split('|')
        .map((seg) =>
          seg.replace(/^(\s*)(.*?)(\s*)$/s, (_, a: string, body: string, b: string) =>
            body ? `${a}<mark>${body}</mark>${b}` : seg,
          ),
        )
        .join('|')
      out = `${out.slice(0, m.index)}${marked}${out.slice(m.index + m[0].length)}`
    }
  }
  return out
}
