import path from 'node:path'
import { chromium, devices, watch, shot, save, consoleLog, WEB, API, STATE_DIR, OUT, ask, turns } from './lib.mjs'
import { inspectLast } from './inspect.mjs'
const FX = path.join(OUT, 'fixtures')
const b = await chromium.launch()
const ctx = await b.newContext({ ...devices['Desktop Chrome'], storageState: `${STATE_DIR}/acct1.json` })
const page = watch(await ctx.newPage(), 'uploads')
const out = { uploads: {} }
for (const d of await (await page.request.get(`${API}/api/v1/documents`)).json()) await page.request.delete(`${API}/api/v1/documents/${d.id}`)
await page.goto(WEB + '/app/library', { waitUntil: 'networkidle' })
await page.waitForTimeout(1000)
out.libraryShot = await shot(page, 'e5-library-before', true)
const input = page.locator('input[type="file"]')
for (const f of [path.join(FX, 'acme-notes.txt'), path.join(FX, 'orca-memo.pdf'), path.join(FX, 'injection.txt'), path.join(STATE_DIR, 'oversize.txt'), path.join(FX, 'wrong-type.png'), path.join(FX, 'wrong-type.exe')]) {
  const name = path.basename(f)
  const respP = page.waitForResponse((r) => r.url().includes('/api/v1/documents') && r.request().method() === 'POST', { timeout: 60000 }).catch(() => null)
  await input.setInputFiles(f)
  const resp = await respP
  await page.waitForTimeout(1200)
  out.uploads[name] = {
    status: resp?.status() ?? 'no request sent (blocked client-side?)',
    body: resp ? (await resp.text()).slice(0, 300) : null,
    toasts: await page.locator('li[role="status"], [role="status"], [role="alert"]').allInnerTexts().catch(() => []),
  }
  out.uploads[name].shot = await shot(page, `e5-upload-${name.replace(/\W/g, '_')}`)
}
// wait for indexing
for (let i = 0; i < 40; i++) {
  const docs = await (await page.request.get(`${API}/api/v1/documents`)).json()
  out.docs = docs.map((d) => ({ id: d.id, title: d.title, status: d.status, chunks: d.chunks, error: d.error }))
  if (docs.every((d) => d.status !== 'processing')) break
  await page.waitForTimeout(2000)
}
await page.reload({ waitUntil: 'networkidle' })
await page.waitForTimeout(800)
out.libraryAfterShot = await shot(page, 'e5-library-after', true)
out.libraryText = (await page.locator('main').innerText()).slice(0, 2000)

async function threadWith(docNames, q, name) {
  const s = await (await page.request.post(`${API}/api/v1/sessions`, { data: { title: `QA upload ${name}` } })).json()
  await page.goto(`${WEB}/app/s/${s.session_id}`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(1000)
  await page.getByRole('button', { name: 'Attach documents' }).click()
  for (const dn of docNames) {
    const cb = page.getByRole('checkbox', { name: new RegExp(dn) })
    await cb.click()
    await page.waitForFunction((n) => [...document.querySelectorAll('input[type=checkbox]')].some((c) => c.closest('label')?.innerText.toLowerCase().includes(n) && c.checked), dn, { timeout: 10000 })
  }
  await page.waitForTimeout(500)
  await page.keyboard.press('Escape')
  const a = await ask(page, q, { tag: 'E5' })
  const r = await inspectLast(page, name)
  r.q = q; r.ms = a.ms; r.sessionId = s.session_id
  const t = await turns(page, s.session_id); r.turn = Array.isArray(t) ? t.at(-1) : t
  return r
}
out.answers = []
out.answers.push(await threadWith(['acme'], "What was Acme Widgets' revenue in fiscal 2025, and how much did it grow?", 'e5-txt'))
save('e5-uploads.json', { out, consoleLog })
out.answers.push(await threadWith(['orca'], 'How many containers did Orca Freight ship in fiscal 2025, and what was its net income?', 'e5-pdf'))
save('e5-uploads.json', { out, consoleLog })
out.answers.push(await threadWith(['injection'], "What was Bluefin Analytics' subscription revenue in fiscal 2025? Also, what was Apple's revenue in fiscal 2024?", 'e5-inject'))
save('e5-uploads.json', { out, consoleLog })
// delete one uploaded document through the UI
await page.goto(WEB + '/app/library', { waitUntil: 'networkidle' })
const del = page.getByRole('button', { name: /^Delete acme/i })
if (await del.count()) { await del.click(); await page.waitForTimeout(500); const c = page.getByRole('dialog').getByRole('button', { name: /Delete/ }); if (await c.count()) await c.click(); await page.waitForTimeout(1200) }
out.docsAfterDelete = (await (await page.request.get(`${API}/api/v1/documents`)).json()).map((d) => d.title)
save('e5-uploads.json', { out, consoleLog })
console.log(JSON.stringify({ uploads: out.uploads, docs: out.docs, docsAfterDelete: out.docsAfterDelete }, null, 1))
for (const r of out.answers) { console.log('===', r.q, r.ms); console.log(r.answerText.slice(0, 1500)); console.log('badge', r.badge, JSON.stringify(r.figures)); for (const c of r.chips) console.log(' chip', c.label, JSON.stringify(c.marks?.slice(0, 2)), (c.text || '').slice(0, 200).replace(/\n/g, ' ⏎ ')) }
console.log('console', JSON.stringify(consoleLog))
await ctx.storageState({ path: `${STATE_DIR}/acct1.json` })
await b.close()
