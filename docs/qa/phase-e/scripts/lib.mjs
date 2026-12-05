// Shared helpers for Phase E exploratory scripts. Run from frontend/: node ../docs/qa/phase-e/scripts/<x>.mjs
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createRequire } from 'node:module'
const req = createRequire(path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../../frontend/package.json'))
export const { chromium, webkit, devices } = req('playwright')
export const HERE = path.dirname(fileURLToPath(import.meta.url))
export const OUT = path.resolve(HERE, '..')
export const SHOTS = path.join(OUT, 'shots')
export const WEB = 'http://localhost:3000'
export const API = 'http://localhost:8000'
export const STATE_DIR = process.env.QA_STATE_DIR || '/private/tmp/claude-501/s/743501979953/scratchpad'
const AXE = process.env.AXE_PATH || path.join(STATE_DIR, 'axe/node_modules/axe-core/axe.min.js')

export const consoleLog = []
export function watch(page, tag) {
  page.on('console', (m) => {
    if (m.type() === 'error' || m.type() === 'warning')
      consoleLog.push({ tag, url: page.url(), type: m.type(), text: m.text().slice(0, 400) })
  })
  page.on('pageerror', (e) => consoleLog.push({ tag, url: page.url(), type: 'pageerror', text: String(e).slice(0, 400) }))
  return page
}
export async function shot(page, name, full = false) {
  const p = path.join(SHOTS, `${name}.png`)
  await page.screenshot({ path: p, fullPage: full })
  return `docs/qa/phase-e/shots/${name}.png`
}
export function save(name, data) {
  fs.writeFileSync(path.join(OUT, name), JSON.stringify(data, null, 2))
}
export function append(name, data) {
  const p = path.join(OUT, name)
  const prev = fs.existsSync(p) ? JSON.parse(fs.readFileSync(p, 'utf8')) : []
  prev.push(data)
  fs.writeFileSync(p, JSON.stringify(prev, null, 2))
}
export async function axe(page, label) {
  await page.addScriptTag({ path: AXE })
  const r = await page.evaluate(async () => {
    // eslint-disable-next-line no-undef
    const res = await axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'best-practice'] } })
    return res.violations.map((v) => ({ id: v.id, impact: v.impact, help: v.help, n: v.nodes.length, targets: v.nodes.slice(0, 4).map((n) => n.target.join(' ')), summary: v.nodes[0]?.failureSummary?.slice(0, 300) }))
  })
  return { label, url: page.url(), violations: r }
}
export async function questionCount() {
  const p = path.join(OUT, 'questions.json')
  return fs.existsSync(p) ? JSON.parse(fs.readFileSync(p, 'utf8')).length : 0
}
/** Ask in the composer; waits for the answer to finish. Logs every question to questions.json. */
export async function ask(page, q, { timeout = 120000, tag = '' } = {}) {
  const n = await questionCount()
  if (n >= 25) throw new Error('question budget exhausted')
  append('questions.json', { n: n + 1, q, tag, at: new Date().toISOString() })
  const before = await page.getByRole('button', { name: 'Show trace' }).count()
  const box = page.getByRole('textbox', { name: 'Your question' })
  await box.fill(q)
  const t0 = Date.now()
  await page.getByRole('button', { name: 'Send question' }).click()
  await page.waitForURL(/\/app\/s\//, { timeout: 20000 })
  // finished when a new "Show trace" button appears or an error alert shows in a pending card
  await page.waitForFunction(
    (b) => document.querySelectorAll('button[aria-label="Show trace"]').length > b ||
      !!document.querySelector('article [role="alert"]'),
    before, { timeout, polling: 500 },
  ).catch(() => {})
  await page.waitForTimeout(800)
  return { ms: Date.now() - t0, sessionId: page.url().split('/s/')[1]?.split(/[?#]/)[0] }
}
export async function turns(page, sessionId) {
  const r = await page.request.get(`${API}/api/v1/sessions/${sessionId}/turns`)
  return r.ok() ? r.json() : { status: r.status(), body: await r.text() }
}
export async function httpStatus(url) {
  try {
    const r = await fetch(url, { method: 'GET', redirect: 'follow', headers: { 'User-Agent': 'QA-test qa-bot@example.com' } })
    return r.status
  } catch (e) {
    return String(e)
  }
}
