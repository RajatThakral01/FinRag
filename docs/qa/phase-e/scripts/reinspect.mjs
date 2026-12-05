import fs from 'node:fs'
import { chromium, devices, watch, save, consoleLog, WEB, STATE_DIR } from './lib.mjs'
import { inspectLast } from './inspect.mjs'
const [sid, name, engineName = 'chromium', dev = 'Desktop Chrome', state = `${STATE_DIR}/guest-chr.json`] = process.argv.slice(2)
const { webkit } = await import('./lib.mjs')
const b = await (engineName === 'webkit' ? webkit : chromium).launch()
const ctx = await b.newContext({ ...devices[dev], storageState: fs.existsSync(state) ? state : undefined })
const page = watch(await ctx.newPage(), name)
await page.goto(`${WEB}/app/s/${sid}`, { waitUntil: 'networkidle' })
await page.waitForSelector('article button[aria-label="Show trace"], article', { timeout: 20000 })
await page.waitForTimeout(1500)
const r = await inspectLast(page, name)
save(`${name}.json`, { r, consoleLog })
console.log(r.answerText.slice(0, 1500)); console.log('badge', r.badge, 'esc', r.panelClosedByEscape, JSON.stringify(r.figures))
for (const c of r.chips) console.log(' chip', c.label, c.loadMs + 'ms', '| xbrl', c.xbrl, '| marks', JSON.stringify(c.marks?.slice(0, 3)), '| links', JSON.stringify(c.linkStatus), '\n   panel:', (c.text || '').replace(/\n/g, ' ⏎ ').slice(0, 500))
console.log('console', JSON.stringify(consoleLog))
await b.close()
