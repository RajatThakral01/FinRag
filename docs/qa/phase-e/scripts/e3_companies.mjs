import { chromium, devices, watch, shot, save, consoleLog, WEB, API, httpStatus, STATE_DIR } from './lib.mjs'
const b = await chromium.launch()
const ctx = await b.newContext({ ...devices['Desktop Chrome'], storageState: `${STATE_DIR}/guest-chr.json` })
const page = watch(await ctx.newPage(), 'companies')
const out = { companies: null, pages: {}, compare: {} }
await page.goto(WEB + '/app/companies', { waitUntil: 'networkidle' })
await page.waitForTimeout(1000)
out.companies = (await page.locator('main').innerText()).slice(0, 3000)
out.companiesShot = await shot(page, 'e3-companies', true)

async function tooltips(selector = '.recharts-bar-rectangle') {
  const bars = page.locator(selector)
  const n = await bars.count()
  const tips = []
  for (let i = 0; i < n; i++) {
    const bb = await bars.nth(i).boundingBox()
    if (!bb || bb.height < 1) continue
    await page.mouse.move(bb.x + bb.width / 2, bb.y + Math.max(2, bb.height / 2))
    await page.waitForTimeout(250)
    tips.push((await page.locator('.recharts-tooltip-wrapper').first().innerText().catch(() => '')).replace(/\n/g, ' | '))
  }
  return [...new Set(tips)]
}
for (const t of ['AAPL', 'NVDA', 'NFLX', 'MSFT', 'TSLA']) {
  await page.goto(`${WEB}/app/c/${t}`, { waitUntil: 'networkidle' })
  await page.waitForSelector('.recharts-surface', { timeout: 20000 }).catch(() => {})
  await page.waitForTimeout(1200)
  const r = {}
  r.header = await page.locator('main h1').first().innerText().catch(() => '')
  r.kpis = await page.locator('main .grid').first().locator(':scope > div').allInnerTexts()
  r.revenueTips = await tooltips()
  r.shot = await shot(page, `e3-company-${t}`, true)
  if (t === 'NVDA' || t === 'NFLX') {
    await page.getByRole('combobox', { name: 'Metric' }).selectOption('eps_diluted')
    await page.waitForTimeout(800)
    r.epsTips = await tooltips()
    r.epsShot = await shot(page, `e3-company-${t}-eps`)
    await page.getByRole('combobox', { name: 'Metric' }).selectOption('operating_margin')
    await page.waitForTimeout(800)
    r.marginTips = await tooltips()
  }
  r.filingLinks = await page.locator('main a', { hasText: '10-K' }).evaluateAll((as) => as.map((a) => a.href))
  r.filingStatus = {}
  for (const l of r.filingLinks.slice(0, 3)) r.filingStatus[l] = await httpStatus(l)
  r.facts = await (await page.request.get(`${API}/api/v1/companies/${t}/facts`)).json()
  out.pages[t] = r
}
for (const [k, url] of [['rev', '/app/compare?t=AAPL,MSFT,GOOGL&m=revenue'], ['ni', '/app/compare?t=NVDA,NFLX&m=net_income'], ['eps', '/app/compare?t=NVDA,NFLX&m=eps_diluted']]) {
  await page.goto(WEB + url, { waitUntil: 'networkidle' })
  await page.waitForSelector('.recharts-surface', { timeout: 20000 }).catch(() => {})
  await page.waitForTimeout(1200)
  const r = {}
  r.table = await page.getByRole('table').evaluate((t) => [...t.querySelectorAll('tr')].map((tr) => [...tr.children].map((c) => c.innerText.trim()))).catch(() => null)
  r.tips = await tooltips()
  r.shot = await shot(page, `e3-compare-${k}`, true)
  out.compare[k] = r
}
// unknown ticker
await page.goto(WEB + '/app/c/ZZZZ', { waitUntil: 'networkidle' })
await page.waitForTimeout(1500)
out.unknown = await page.locator('main').innerText()
out.unknownShot = await shot(page, 'e3-company-unknown')
save('e3-companies.json', { out, consoleLog })
for (const [t, r] of Object.entries(out.pages)) {
  console.log('==', t, r.header); console.log(' KPIs:', JSON.stringify(r.kpis)); console.log(' rev tips:', JSON.stringify(r.revenueTips))
  if (r.epsTips) console.log(' eps tips:', JSON.stringify(r.epsTips), '\n margin tips:', JSON.stringify(r.marginTips))
  console.log(' filings:', JSON.stringify(r.filingStatus))
}
for (const [k, r] of Object.entries(out.compare)) console.log('== compare', k, JSON.stringify(r.table), '\n tips', JSON.stringify(r.tips))
console.log('unknown:', out.unknown.slice(0, 300)); console.log('console', JSON.stringify(consoleLog))
await b.close()
