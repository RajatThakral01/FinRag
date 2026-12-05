import { chromium, webkit, devices, watch, shot, save, consoleLog, WEB, ask, turns } from './lib.mjs'
import { deleteMyData } from './lib_delete.mjs'
const SHARE = process.env.SHARE
const out = {}
for (const [name, engine, dev, q] of [
  ['wk', webkit, 'Desktop Safari', "What was Tesla's total revenue and net income in fiscal 2025?"],
  ['pixel7', chromium, 'Pixel 7', "What was Meta's capital expenditure in its latest fiscal year?"],
]) {
  const b = await engine.launch()
  const ctx = await b.newContext({ ...devices[dev] })
  const page = watch(await ctx.newPage(), name)
  await page.goto(WEB + '/app', { waitUntil: 'networkidle' })
  const a = await ask(page, q, { tag: 'E1 ' + name })
  const r = { q, ms: a.ms }
  const art = page.locator('article').last()
  r.answerText = await art.innerText()
  r.overflowX = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  r.shot = await shot(page, `e1-${name}-answer`, true)
  const chip = art.locator('button[aria-label^="Source "]').first()
  if (await chip.count()) {
    await chip.scrollIntoViewIfNeeded(); await chip.click(); await page.waitForTimeout(2500)
    const panel = page.getByRole('complementary', { name: 'Evidence' })
    r.panelVisible = await panel.isVisible().catch(() => false)
    r.panelBox = await panel.boundingBox().catch(() => null)
    r.panelShot = await shot(page, `e1-${name}-evidence`)
    await page.getByRole('button', { name: 'Close evidence panel' }).click().catch((e) => (r.closeErr = String(e).slice(0, 200)))
    await page.waitForTimeout(500)
    r.panelClosed = (await page.getByRole('complementary', { name: 'Evidence' }).count()) === 0
  }
  const badge = art.locator('button[aria-expanded]').filter({ hasText: /figures|verif/i }).first()
  if (await badge.count()) { r.badge = await badge.innerText(); if (await badge.isEnabled()) { await badge.click(); await page.waitForTimeout(300); r.figures = await art.locator('table tr').evaluateAll((trs) => trs.map((tr) => [...tr.querySelectorAll('td')].map((td) => td.innerText.trim()))) } }
  const t = await turns(page, a.sessionId); r.turn = t.at?.(-1)
  r.cleanup = await deleteMyData(page, `e1-${name}`)
  out[name] = r
  await b.close()
}
// iPhone: open a shared thread and an evidence passage
{
  const b = await webkit.launch(); const ctx = await b.newContext({ ...devices['iPhone 13'] }); const page = watch(await ctx.newPage(), 'iphone13')
  await page.goto(SHARE, { waitUntil: 'networkidle' }); await page.waitForTimeout(1500)
  const r = { overflowX: await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), shot: await shot(page, 'e1-iphone13-shared', true) }
  const chip = page.locator('button[aria-label^="Source "]').nth(1)
  await chip.scrollIntoViewIfNeeded(); await chip.click(); await page.waitForTimeout(2500)
  r.panelVisible = await page.getByRole('complementary', { name: 'Evidence' }).isVisible().catch(() => false)
  r.panelShot = await shot(page, 'e1-iphone13-evidence')
  await page.goto(WEB + '/app/c/AAPL', { waitUntil: 'networkidle' }); await page.waitForTimeout(1500)
  r.companyOverflowX = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  r.companyShot = await shot(page, 'e1-iphone13-company', true)
  await page.goto(WEB + '/app/compare?t=AAPL,MSFT,GOOGL&m=revenue', { waitUntil: 'networkidle' }); await page.waitForTimeout(1500)
  r.compareOverflowX = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  r.compareShot = await shot(page, 'e1-iphone13-compare', true)
  out.iphone13 = r
  await b.close()
}
save('e1-cross.json', { out, consoleLog })
for (const [k, r] of Object.entries(out)) console.log('==', k, JSON.stringify({ ...r, answerText: r.answerText?.slice(0, 1500), turn: undefined }, null, 1))
console.log('console', JSON.stringify(consoleLog))
