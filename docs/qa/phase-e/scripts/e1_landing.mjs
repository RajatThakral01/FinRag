import { chromium, webkit, devices, watch, shot, save, consoleLog, WEB, httpStatus } from './lib.mjs'

const configs = [
  ['chr', chromium, devices['Desktop Chrome']],
  ['wk', webkit, devices['Desktop Safari']],
  ['pixel7', chromium, devices['Pixel 7']],
  ['iphone13', webkit, devices['iPhone 13']],
]
const out = {}
for (const [name, engine, dev] of configs) {
  const b = await engine.launch()
  const ctx = await b.newContext({ ...dev })
  const page = watch(await ctx.newPage(), `landing-${name}`)
  const t0 = Date.now()
  await page.goto(WEB + '/', { waitUntil: 'networkidle' })
  const r = { loadMs: Date.now() - t0 }
  r.h1 = await page.locator('h1').first().innerText()
  r.overflowX = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  r.shot = await shot(page, `e1-landing-${name}`, true)
  if (name === 'chr') {
    r.text = (await page.locator('body').innerText()).slice(0, 4000)
    r.links = await page.$$eval('a[href]', (as) => [...new Set(as.map((a) => a.getAttribute('href')))])
    r.linkStatus = {}
    for (const h of r.links) {
      if (h.startsWith('#') || h.startsWith('mailto')) continue
      const url = h.startsWith('http') ? h : WEB + h
      if (url.startsWith(WEB)) {
        const p2 = watch(await ctx.newPage(), 'link')
        await p2.goto(url, { waitUntil: 'networkidle' })
        r.linkStatus[h] = (await p2.locator('body').innerText()).includes('404') ? 'shows 404' : 'ok: ' + (await p2.title())
        await p2.close()
      } else r.linkStatus[h] = await httpStatus(url)
    }
    // showcase tabs
    const tabs = page.getByRole('tab')
    r.tabs = await tabs.allInnerTexts()
    r.showcase = []
    for (let i = 0; i < (await tabs.count()); i++) {
      await tabs.nth(i).click()
      await page.waitForTimeout(400)
      r.showcase.push((await page.locator('#example').innerText().catch(() => '')).slice(0, 2500))
    }
    if (await tabs.count()) r.showcaseShot = await shot(page, 'e1-showcase-chr')
    // theme toggle
    const before = await page.evaluate(() => document.documentElement.className)
    await page.getByRole('button', { name: 'Toggle theme' }).first().click()
    const after = await page.evaluate(() => document.documentElement.className)
    await page.reload({ waitUntil: 'networkidle' })
    r.theme = { before, after, afterReload: await page.evaluate(() => document.documentElement.className) }
    r.darkShot = await shot(page, 'e1-landing-chr-toggled')
    // back
    await page.getByRole('button', { name: 'Toggle theme' }).first().click()
    // to app
    await page.getByRole('link', { name: /Ask your own question/ }).first().click()
    await page.waitForURL(/\/app$/)
    await page.waitForLoadState('networkidle')
    r.appText = (await page.locator('main').innerText()).slice(0, 2000)
    r.appShot = await shot(page, 'e1-app-home-chr')
  }
  if (name === 'pixel7' || name === 'iphone13') {
    await page.goto(WEB + '/app', { waitUntil: 'networkidle' })
    r.appOverflowX = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    r.appShot = await shot(page, `e1-app-home-${name}`)
  }
  out[name] = r
  await b.close()
}
save('e1-landing.json', { out, consoleLog })
console.log(JSON.stringify({ ...out, chr: { ...out.chr, text: undefined, showcase: out.chr.showcase?.map((s) => s.slice(0, 300)) } }, null, 1))
console.log('console:', JSON.stringify(consoleLog, null, 1))
