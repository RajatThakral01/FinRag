import { chromium, devices, watch, shot, save, consoleLog, WEB, API, STATE_DIR, append, questionCount } from './lib.mjs'
const b = await chromium.launch()
const out = {}
const ctx = await b.newContext({ ...devices['Desktop Chrome'], storageState: `${STATE_DIR}/acct1.json` })
const page = watch(await ctx.newPage(), 'failures')
const txt = async () => (await page.locator('body').innerText()).slice(0, 700)

// E6-06 bad URLs
for (const [k, u] of [['root404', '/nope'], ['app404', '/app/nope'], ['thread404', '/app/s/00000000-0000-4000-8000-000000000000'], ['threadGarbage', '/app/s/not-a-uuid'], ['share404', '/shared/bogus-token']]) {
  await page.goto(WEB + u, { waitUntil: 'networkidle' }); await page.waitForTimeout(1200)
  out[k] = { text: await txt(), shot: await shot(page, `e6-${k}`) }
}
// E6-08 empty / whitespace question
await page.goto(WEB + '/app', { waitUntil: 'networkidle' })
await page.getByRole('textbox', { name: 'Your question' }).fill('   ')
out.emptySendDisabled = await page.getByRole('button', { name: 'Send question' }).isDisabled()
// E6-02 over-length
const long = 'What was Apple revenue? ' + 'x'.repeat(1100)
await page.getByRole('textbox', { name: 'Your question' }).fill(long)
out.longValueLength = (await page.getByRole('textbox', { name: 'Your question' }).inputValue()).length
out.longSendDisabled = await page.getByRole('button', { name: 'Send question' }).isDisabled()
out.longUiHint = await txt()
if (!out.longSendDisabled) {
  append('questions.json', { n: (await questionCount()) + 1, q: '(over-length 1124 chars, rejected before model)', tag: 'E6' })
  await page.getByRole('button', { name: 'Send question' }).click()
  await page.waitForTimeout(4000)
  out.longResult = { url: page.url(), alert: await page.locator('[role="alert"]').allInnerTexts(), toasts: await page.locator('[role="status"]').allInnerTexts() }
  out.longShot = await shot(page, 'e6-overlength')
}
// E6 mocked limit responses (UI rendering of quota / budget / rate-limit errors; server not touched)
for (const [k, status, code, message] of [
  ['quota', 429, 'quota_exceeded', "You've used today's 20 questions. Create a free account for a higher limit."],
  ['budget', 503, 'budget_exceeded', "The service has reached today's usage budget. New questions resume tomorrow; questions answered before can still be shown."],
  ['ratelimit', 429, 'rate_limited', 'Too many questions — try again in 42s.'],
]) {
  await page.route(/\/api\/v1\/sessions\/[^/]+\/query(\/stream)?$/, (r) => r.fulfill({ status, contentType: 'application/json', body: JSON.stringify({ error: { code, message, request_id: 'qa-mock' } }) }))
  await page.goto(WEB + '/app', { waitUntil: 'networkidle' })
  await page.getByRole('textbox', { name: 'Your question' }).fill(`QA mocked ${k} — not sent to the model`)
  await page.getByRole('button', { name: 'Send question' }).click()
  await page.waitForTimeout(3000)
  out[`mock_${k}`] = { url: page.url(), alert: await page.locator('[role="alert"]').allInnerTexts(), shot: await shot(page, `e6-mock-${k}`) }
  await page.unrouteAll({ behavior: 'ignoreErrors' })
}
// E6-03 offline
await page.goto(WEB + '/app', { waitUntil: 'networkidle' })
await ctx.setOffline(true)
await page.getByRole('textbox', { name: 'Your question' }).fill('QA offline test — should not reach the server')
await page.getByRole('button', { name: 'Send question' }).click()
await page.waitForTimeout(4000)
out.offlineAsk = { url: page.url(), alert: await page.locator('[role="alert"]').allInnerTexts(), toasts: (await page.locator('[role="status"]').allInnerTexts()).filter(Boolean), shot: await shot(page, 'e6-offline-ask') }
await page.getByRole('link', { name: 'Companies' }).first().click().catch(() => {})
await page.waitForTimeout(3000)
out.offlineCompanies = { url: page.url(), text: await txt(), shot: await shot(page, 'e6-offline-companies') }
await page.getByRole('link', { name: 'Compare' }).first().click().catch(() => {})
await page.waitForTimeout(3000)
out.offlineCompare = { text: await txt(), shot: await shot(page, 'e6-offline-compare') }
await ctx.setOffline(false)
await page.waitForTimeout(4000)
out.backOnline = { text: await txt(), shot: await shot(page, 'e6-back-online') }
// E6-05 API down (all API requests aborted)
await page.route(`${API}/**`, (r) => r.abort('connectionrefused'))
for (const [k, u] of [['apiDownCompany', '/app/c/AAPL'], ['apiDownThreadList', '/app'], ['apiDownSettings', '/app/settings'], ['apiDownLanding', '/']]) {
  await page.goto(WEB + u, { waitUntil: 'domcontentloaded' }); await page.waitForTimeout(5000)
  out[k] = { text: await txt(), shot: await shot(page, `e6-${k}`) }
}
await page.goto(WEB + '/app', { waitUntil: 'domcontentloaded' }); await page.waitForTimeout(1500)
await page.getByRole('textbox', { name: 'Your question' }).fill('QA api down test').catch(() => {})
await page.getByRole('button', { name: 'Send question' }).click().catch(() => {})
await page.waitForTimeout(4000)
out.apiDownAsk = { url: page.url(), alert: await page.locator('[role="alert"]').allInnerTexts(), toasts: (await page.locator('[role="status"]').allInnerTexts()).filter(Boolean), shot: await shot(page, 'e6-apiDown-ask') }
await page.unrouteAll({ behavior: 'ignoreErrors' })
// E6-04 slow network (3 s delay on API)
await page.route(`${API}/**`, async (r) => { await new Promise((res) => setTimeout(res, 3000)); await r.continue() })
await page.goto(WEB + '/app/c/NVDA', { waitUntil: 'domcontentloaded' }); await page.waitForTimeout(1500)
out.slowCompany = { skeletons: await page.locator('.animate-pulse, [class*="skeleton"]').count(), text: await txt(), shot: await shot(page, 'e6-slow-company') }
await page.waitForTimeout(8000)
out.slowCompanyLoaded = { shot: await shot(page, 'e6-slow-company-loaded'), text: (await txt()).slice(0, 200) }
await page.unrouteAll({ behavior: 'ignoreErrors' })
// cleanup any empty sessions created by the failed asks
out.sessions = (await (await page.request.get(`${API}/api/v1/sessions`)).json()).map((s) => ({ id: s.session_id, title: s.title }))
save('e6-failures.json', { out, consoleLog })
console.log(JSON.stringify(out, null, 1).slice(0, 12000))
console.log('console', JSON.stringify(consoleLog).slice(0, 4000))
await b.close()
