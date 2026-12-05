import fs from 'node:fs'
import { chromium, devices, watch, shot, save, consoleLog, WEB, API, STATE_DIR } from './lib.mjs'
const b = await chromium.launch()
const out = {}
const EMAIL1 = `qa-phase-e-1-${Date.now()}@example.com`, EMAIL2 = `qa-phase-e-2-${Date.now()}@example.com`, PW = 'qa-phase-e-pass-123'
fs.writeFileSync(`${STATE_DIR}/accounts.json`, JSON.stringify({ EMAIL1, EMAIL2, PW }))
const ctx = await b.newContext({ ...devices['Desktop Chrome'], storageState: `${STATE_DIR}/guest-chr.json`, permissions: ['clipboard-read', 'clipboard-write'] })
const page = watch(await ctx.newPage(), 'acct1')
const before = await (await page.request.get(`${API}/api/v1/sessions`)).json()
out.guestThreads = before.map((s) => ({ id: s.session_id, title: s.title, shared: s.shared }))
out.guestMe = await (await page.request.get(`${API}/api/v1/me`)).json()
out.guestUsage = await (await page.request.get(`${API}/api/v1/usage`)).json()
await page.goto(WEB + '/app/settings', { waitUntil: 'networkidle' })
out.settingsGuestShot = await shot(page, 'e4-settings-guest', true)
out.usageText = await page.locator('main').innerText()
await page.getByRole('tab', { name: 'Create account' }).click()
// validation: bad email, short password
await page.getByLabel('Email').fill('not-an-email')
await page.getByLabel('Password').fill('short')
await page.getByRole('button', { name: 'Create account' }).click()
out.validation = {
  email: await page.getByLabel('Email').evaluate((e) => e.validationMessage),
  password: await page.getByLabel('Password').evaluate((e) => e.validationMessage),
}
// server-side: register via API with bad payload (does it validate?)
const bad = await page.request.post(`${API}/api/v1/auth/register`, { data: { email: 'x', password: 'short' } })
out.serverValidation = { status: bad.status(), body: (await bad.text()).slice(0, 400) }
await page.getByLabel('Email').fill(EMAIL1)
await page.getByLabel('Password').fill(PW)
await page.getByRole('button', { name: 'Create account' }).click()
await page.getByRole('main').getByText(EMAIL1).waitFor({ timeout: 15000 })
await page.waitForTimeout(800)
out.registeredShot = await shot(page, 'e4-settings-registered', true)
out.me1 = await (await page.request.get(`${API}/api/v1/me`)).json()
const after = await (await page.request.get(`${API}/api/v1/sessions`)).json()
out.threadsAfterRegister = after.map((s) => ({ id: s.session_id, title: s.title }))
out.sidebar = await page.getByRole('navigation', { name: 'Main' }).innerText().catch(() => '')
// duplicate registration
const dup = await page.request.post(`${API}/api/v1/auth/register`, { data: { email: EMAIL1, password: PW } })
out.duplicate = { status: dup.status(), body: (await dup.text()).slice(0, 300) }
// open the NVDA thread, rename, export, share
const nvda = after.find((s) => /NVIDIA/i.test(s.title ?? '')) ?? after[0]
out.shareThread = nvda.session_id
await page.goto(`${WEB}/app/s/${nvda.session_id}`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1500)
await page.getByRole('button', { name: 'Thread actions' }).click()
out.menu = await page.getByRole('menuitem').allInnerTexts()
const dl = page.waitForEvent('download', { timeout: 10000 }).catch(() => null)
await page.getByRole('menuitem', { name: /Export Markdown/ }).click()
const d = await dl
if (d) { const p = `${STATE_DIR}/export.md`; await d.saveAs(p); out.exportName = d.suggestedFilename(); out.export = fs.readFileSync(p, 'utf8').slice(0, 1500) }
await page.getByRole('button', { name: 'Thread actions' }).click()
await page.getByRole('menuitem', { name: /share link/ }).click()
await page.waitForTimeout(1000)
out.toast = await page.locator('[role="status"], [role="alert"]').allInnerTexts().catch(() => [])
out.shareUrl = await page.evaluate(() => navigator.clipboard.readText()).catch((e) => 'clipboard error ' + e)
out.threadShot = await shot(page, 'e4-thread-shared')
// rename via header title
const title = page.getByRole('textbox', { name: 'Thread title' })
if (await title.count()) { await title.click(); await title.fill('QA NVIDIA thread'); await title.press('Enter'); await page.waitForTimeout(800) }
else { const hdr = page.locator('header button, header h1').first(); out.renameHint = await hdr.innerText().catch(() => '') }
out.titlesAfterRename = (await (await page.request.get(`${API}/api/v1/sessions`)).json()).map((s) => s.title)
await ctx.storageState({ path: `${STATE_DIR}/acct1.json` })

// fresh context: shared link read-only
const anon = await b.newContext({ ...devices['Desktop Chrome'] })
const sp = watch(await anon.newPage(), 'shared-fresh')
await sp.goto(out.shareUrl, { waitUntil: 'networkidle' })
await sp.waitForTimeout(2000)
out.shared = { text: (await sp.locator('body').innerText()).slice(0, 1500), composer: await sp.getByRole('textbox', { name: 'Your question' }).count(), chips: await sp.locator('button[aria-label^="Source "]').count() }
if (out.shared.chips) {
  await sp.locator('button[aria-label^="Source "]').nth(1).click()
  await sp.waitForTimeout(2500)
  out.shared.evidence = (await sp.getByRole('complementary', { name: 'Evidence' }).innerText().catch((e) => 'no panel: ' + e)).slice(0, 400)
}
out.sharedShot = await shot(sp, 'e4-shared-readonly', true)
// can the stranger open the owner thread URL?
await sp.goto(`${WEB}/app/s/${nvda.session_id}`, { waitUntil: 'networkidle' })
await sp.waitForTimeout(2000)
out.strangerThread = (await sp.locator('main').innerText()).slice(0, 400)
out.strangerThreadShot = await shot(sp, 'e4-stranger-thread')
const t2 = await sp.request.get(`${API}/api/v1/sessions/${nvda.session_id}/turns`)
out.strangerTurnsApi = t2.status()
await anon.close()

// second account
const ctx2 = await b.newContext({ ...devices['Desktop Chrome'] })
const p2 = watch(await ctx2.newPage(), 'acct2')
await p2.goto(WEB + '/app/settings', { waitUntil: 'networkidle' })
await p2.getByRole('tab', { name: 'Create account' }).click()
await p2.getByLabel('Email').fill(EMAIL2)
await p2.getByLabel('Password').fill(PW)
await p2.getByRole('button', { name: 'Create account' }).click()
await p2.getByRole('main').getByText(EMAIL2).waitFor({ timeout: 15000 })
out.me2 = await (await p2.request.get(`${API}/api/v1/me`)).json()
await p2.goto(`${WEB}/app/s/${nvda.session_id}`, { waitUntil: 'networkidle' })
await p2.waitForTimeout(2000)
out.acct2Thread = (await p2.locator('main').innerText()).slice(0, 400)
out.acct2TurnsApi = (await p2.request.get(`${API}/api/v1/sessions/${nvda.session_id}/turns`)).status()
out.acct2Rename = (await p2.request.put(`${API}/api/v1/sessions/${nvda.session_id}/title`, { data: { title: 'hijack' } })).status()
out.acct2Share = (await p2.request.post(`${API}/api/v1/sessions/${nvda.session_id}/share`)).status()
out.acct2Delete = (await p2.request.delete(`${API}/api/v1/sessions/${nvda.session_id}`)).status()
// sign out and sign back in with wrong password
await p2.goto(WEB + '/app/settings', { waitUntil: 'networkidle' })
await p2.getByRole('button', { name: 'Sign out' }).click()
await p2.waitForTimeout(800)
await p2.getByRole('tab', { name: 'Sign in' }).click()
await p2.getByLabel('Email').fill(EMAIL2)
await p2.getByLabel('Password').fill('wrong-password-xyz')
await p2.getByRole('button', { name: 'Sign in' }).click()
await p2.waitForTimeout(1500)
out.wrongPw = await p2.locator('[role="alert"]').allInnerTexts()
out.wrongPwShot = await shot(p2, 'e4-wrong-password')
await p2.getByLabel('Password').fill(PW)
await p2.getByRole('button', { name: 'Sign in' }).click()
await p2.getByRole('main').getByText(EMAIL2).waitFor({ timeout: 15000 })
out.relogin = 'ok'
await ctx2.storageState({ path: `${STATE_DIR}/acct2.json` })
save('e4-account.json', { out, consoleLog })
console.log(JSON.stringify({ ...out, usageText: out.usageText.slice(0, 600) }, null, 1))
console.log('console', JSON.stringify(consoleLog))
await b.close()
