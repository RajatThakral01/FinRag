/** Minimal Server-Sent Events reader for POST requests (EventSource only supports GET). */

export type SseEvent = { event: string; data: unknown }

/** Split a buffer into complete events; returns [events, remainder]. */
export function parseSse(buffer: string): [SseEvent[], string] {
  const events: SseEvent[] = []
  const normalized = buffer.replace(/\r\n/g, '\n')
  const blocks = normalized.split('\n\n')
  const rest = blocks.pop() ?? ''
  for (const block of blocks) {
    let event = 'message'
    const data: string[] = []
    for (const line of block.split('\n')) {
      if (!line || line.startsWith(':')) continue
      const i = line.indexOf(':')
      const field = i === -1 ? line : line.slice(0, i)
      const value = i === -1 ? '' : line.slice(i + 1).replace(/^ /, '')
      if (field === 'event') event = value
      else if (field === 'data') data.push(value)
    }
    if (!data.length) continue
    const raw = data.join('\n')
    let parsed: unknown = raw
    try {
      parsed = JSON.parse(raw)
    } catch {
      /* keep as text */
    }
    events.push({ event, data: parsed })
  }
  return [events, rest]
}

export async function* readSse(response: Response): AsyncGenerator<SseEvent> {
  if (!response.body) return
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const [events, rest] = parseSse(buffer)
    buffer = rest
    yield* events
  }
  const [events] = parseSse(buffer + '\n\n')
  yield* events
}
