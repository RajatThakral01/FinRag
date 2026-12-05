import { chromium, devices, watch, shot, save, consoleLog, WEB, API, STATE_DIR } from './lib.mjs'
import { deleteMyData } from './lib_delete.mjs'
const SHARE = process.env.SHARE, THREAD = process.env.THREAD
const b = await chromium.launch()
const out = {}
for (const acct of ['acct1', 'acct2']) {
  const ctx = await b.newContext({ ...devices['Desktop Chrome'], storageState: `${STATE_DIR}/${acct}.json` })
  const page = watch(await ctx.newPage(), `delete-${acct}`)
  out[acct] = { me: await (await page.request.get(`${API}/api/v1/me`)).json(), docs: (await (await page.request.get(`${API}/api/v1/documents`)).json()).length }
  out[acct].delete = await deleteMyData(page, `e4-${acct}`)
  out[acct].meAfter = await (await page.request.get(`${API}/api/v1/me`)).json()
  out[acct].docsAfter = (await (await page.request.get(`${API}/api/v1/documents`)).json()).length
  if (acct === 'acct1') {
    const st = await (await page.request.get(`${API}/api/v1/shared/${SHARE.split('/shared/')[1]}`)).status()
    out.shareApiAfter = st
    const ctx2 = await b.newContext({ ...devices['Desktop Chrome'] }); const p2 = watch(await ctx2.newPage(), 'share-after-delete')
    await p2.goto(SHARE, { waitUntil: 'networkidle' }); await p2.waitForTimeout(1500)
    out.shareAfter = (await p2.locator('body').innerText()).slice(0, 300); out.shareAfterShot = await shot(p2, 'e4-share-after-delete')
    await ctx2.close()
    await page.goto(`${WEB}/app/s/${THREAD}`, { waitUntil: 'networkidle' }); await page.waitForTimeout(1500)
    out.threadAfter = (await page.locator('main').innerText()).slice(0, 300)
    // sign-in with the deleted account must fail
    const { EMAIL1, PW } = JSON.parse((await import('node:fs')).readFileSync(`${STATE_DIR}/accounts.json`, 'utf8'))
    const r = await page.request.post(`${API}/api/v1/auth/login`, { data: { email: EMAIL1, password: PW } })
    out.loginAfterDelete = { status: r.status(), body: (await r.text()).slice(0, 200) }
    // the new visitor identity created during these checks has no data; wipe it as well
    out.acct1FollowUp = await (await page.request.get(`${API}/api/v1/sessions`)).json()
  }
  await ctx.close()
}
save('e4-delete.json', { out, consoleLog })
console.log(JSON.stringify(out, null, 1)); console.log('console', JSON.stringify(consoleLog))
await b.close()
