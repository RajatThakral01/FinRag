import { chromium, devices, watch, save, consoleLog, WEB, ask, turns, STATE_DIR } from './lib.mjs'
import { inspectLast } from './inspect.mjs'
const qs = (process.env.QS || '').split('||').filter(Boolean)
const b = await chromium.launch()
const statePath = `${STATE_DIR}/guest-chr.json`
import fs from 'node:fs'
const ctx = await b.newContext({ ...devices['Desktop Chrome'], storageState: fs.existsSync(statePath) ? statePath : undefined })
const page = watch(await ctx.newPage(), 'answers')
const results = []
let first = true
for (const [i, q] of qs.entries()) {
  if (first && process.env.START_URL) { await page.goto(process.env.START_URL, { waitUntil: 'networkidle' }); await page.waitForTimeout(1500) }
  else if (first || process.env.NEW_THREAD) await page.goto(WEB + '/app', { waitUntil: 'networkidle' })
  first = false
  const a = await ask(page, q, { tag: 'E2' })
  const name = `${process.env.PREFIX || 'e2'}-q${i + 1}`
  const r = await inspectLast(page, name)
  r.q = q; r.ms = a.ms; r.sessionId = a.sessionId
  const t = await turns(page, a.sessionId)
  r.turn = Array.isArray(t) ? t.at(-1) : t
  results.push(r)
  save(`${process.env.PREFIX || 'e2'}-answers.json`, { results, consoleLog })
}
await ctx.storageState({ path: statePath })
await b.close()
for (const r of results) {
  console.log('=== ', r.q, r.ms + 'ms', r.sessionId)
  console.log(r.answerText.slice(0, 2500))
  console.log('badge:', r.badge, 'escape closes:', r.panelClosedByEscape)
  console.log('figures:', JSON.stringify(r.figures))
  for (const c of r.chips) console.log(' chip', c.label, '| xbrl', c.xbrl, '| marks', JSON.stringify(c.marks?.slice(0, 2)), '| links', JSON.stringify(c.linkStatus), c.error ?? '')
}
console.log('console:', JSON.stringify(consoleLog))
