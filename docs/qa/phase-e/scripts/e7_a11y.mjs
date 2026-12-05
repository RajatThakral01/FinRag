import { chromium, devices, watch, shot, save, consoleLog, WEB, STATE_DIR, axe, ask } from './lib.mjs'
const THREAD = process.env.THREAD
const b = await chromium.launch()
const out = { axe: [], keyboard: {} }
for (const theme of ['light', 'dark']) {
  const ctx = await b.newContext({ ...devices['Desktop Chrome'], storageState: `${STATE_DIR}/acct1.json` })
  await ctx.addInitScript((t) => localStorage.setItem('finrag-theme', t), theme)
  const page = watch(await ctx.newPage(), `axe-${theme}`)
  for (const [k, u] of [['landing', '/'], ['app-home', '/app'], ['thread', `/app/s/${THREAD}`], ['company', '/app/c/AAPL'], ['compare', '/app/compare?t=AAPL,MSFT&m=revenue'], ['settings', '/app/settings'], ['library', '/app/library'], ['shared', process.env.SHARE_PATH]]) {
    await page.goto(WEB + u, { waitUntil: 'networkidle' }); await page.waitForTimeout(1500)
    if (k === 'thread') {
      // include the evidence panel and verification details in the scan
      const badge = page.locator('article').last().locator('button[aria-expanded]').filter({ hasText: /figures/ }).first()
      if (await badge.count()) await badge.click()
      await page.locator('article button[aria-label^="Source "]').nth(1).click(); await page.waitForTimeout(2000)
    }
    const r = await axe(page, `${k}-${theme}`)
    out.axe.push(r)
    if (theme === 'dark') await shot(page, `e7-${k}-dark`)
  }
  await ctx.close()
}
// keyboard-only
const ctx = await b.newContext({ ...devices['Desktop Chrome'], storageState: `${STATE_DIR}/acct1.json` })
const page = watch(await ctx.newPage(), 'keyboard')
const focusInfo = () => page.evaluate(() => {
  const el = document.activeElement
  if (!el || el === document.body) return { tag: 'body' }
  const cs = getComputedStyle(el)
  const name = el.getAttribute('aria-label') || el.innerText?.trim().slice(0, 40) || el.getAttribute('placeholder') || el.getAttribute('title') || ''
  const visible = el.matches(':focus-visible') && ((cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0) || (cs.boxShadow && cs.boxShadow !== 'none'))
  const inDialog = !!el.closest('[role="dialog"]')
  return { tag: el.tagName.toLowerCase(), role: el.getAttribute('role'), name, visible, outline: `${cs.outlineStyle} ${cs.outlineWidth}`, shadow: cs.boxShadow.slice(0, 60), inDialog }
})
await page.goto(WEB + '/app', { waitUntil: 'networkidle' }); await page.waitForTimeout(1000)
await page.locator('body').click({ position: { x: 1270, y: 700 } })
const stops = []
for (let i = 0; i < 25; i++) { await page.keyboard.press('Tab'); stops.push(await focusInfo()) }
out.keyboard.appTabOrder = stops
await page.keyboard.press('Tab')
out.keyboard.focusShot = await shot(page, 'e7-focus-visible')
// command palette
await page.keyboard.press('Control+k'); await page.waitForTimeout(600)
let dlg = await page.getByRole('dialog').count()
if (!dlg) { await page.keyboard.press('Meta+k'); await page.waitForTimeout(600); dlg = await page.getByRole('dialog').count() }
out.keyboard.paletteOpens = dlg > 0
if (dlg) {
  out.keyboard.paletteFocus = await focusInfo()
  const trap = []; for (let i = 0; i < 12; i++) { await page.keyboard.press('Tab'); trap.push((await focusInfo()).inDialog) }
  out.keyboard.paletteTrap = trap
  await page.keyboard.press('Escape'); await page.waitForTimeout(400)
  out.keyboard.paletteClosedByEsc = (await page.getByRole('dialog').count()) === 0
}
// thread page: chips by keyboard
await page.goto(`${WEB}/app/s/${THREAD}`, { waitUntil: 'networkidle' }); await page.waitForTimeout(1500)
let reached = null
for (let i = 0; i < 60; i++) { await page.keyboard.press('Tab'); const f = await focusInfo(); if (/^Source \d/.test(f.name)) { reached = { i, ...f }; break } }
out.keyboard.chipReached = reached
if (reached) {
  await page.keyboard.press('Enter'); await page.waitForTimeout(2000)
  out.keyboard.panelOpenedByEnter = await page.getByRole('complementary', { name: 'Evidence' }).isVisible().catch(() => false)
  out.keyboard.focusAfterOpen = await focusInfo()
  await page.keyboard.press('Escape'); await page.waitForTimeout(500)
  out.keyboard.panelClosedByEsc = (await page.getByRole('complementary', { name: 'Evidence' }).count()) === 0
  out.keyboard.focusAfterEsc = await focusInfo()
}
// rename dialog via sidebar thread options (keyboard)
await page.locator('aside li a[href^="/app/s/"]').first().focus()
await page.keyboard.press('Tab'); await page.waitForTimeout(200)
out.keyboard.optionsButtonReachable = await focusInfo()
await page.keyboard.press('Enter'); await page.waitForTimeout(400)
out.keyboard.menuItems = await page.getByRole('menuitem').allInnerTexts()
await page.keyboard.press('Enter'); await page.waitForTimeout(500) // first item = Rename
out.keyboard.renameDialog = await page.getByRole('dialog').count() > 0
if (out.keyboard.renameDialog) {
  out.keyboard.renameFocus = await focusInfo()
  const trap = []; for (let i = 0; i < 10; i++) { await page.keyboard.press('Tab'); trap.push((await focusInfo()).inDialog) }
  out.keyboard.renameTrap = trap
  await page.keyboard.press('Escape'); await page.waitForTimeout(400)
  out.keyboard.renameClosedByEsc = (await page.getByRole('dialog').count()) === 0
  out.keyboard.focusAfterRenameEsc = await focusInfo()
}
// delete dialog in settings (open by keyboard, do NOT confirm)
await page.goto(WEB + '/app/settings', { waitUntil: 'networkidle' }); await page.waitForTimeout(800)
await page.getByRole('button', { name: 'Delete everything' }).focus(); await page.keyboard.press('Enter'); await page.waitForTimeout(500)
out.keyboard.deleteDialogFocus = await focusInfo()
const trap = []; for (let i = 0; i < 12; i++) { await page.keyboard.press('Tab'); trap.push((await focusInfo()).inDialog) }
out.keyboard.deleteTrap = trap
out.keyboard.deleteDialogShot = await shot(page, 'e7-delete-dialog')
await page.keyboard.press('Escape'); await page.waitForTimeout(400)
out.keyboard.deleteClosedByEsc = (await page.getByRole('dialog').count()) === 0
out.keyboard.focusAfterDeleteEsc = await focusInfo()
// keyboard-only ask (one question)
if (process.env.KB_ASK) {
  await page.goto(WEB + '/app', { waitUntil: 'networkidle' }); await page.waitForTimeout(800)
  await page.locator('body').click({ position: { x: 1270, y: 700 } })
  let ok = false
  for (let i = 0; i < 20; i++) { await page.keyboard.press('Tab'); const f = await focusInfo(); if (f.tag === 'textarea') { ok = true; break } }
  out.keyboard.composerReachedByTab = ok
  const { append, questionCount } = await import('./lib.mjs')
  append('questions.json', { n: (await questionCount()) + 1, q: process.env.KB_ASK, tag: 'E7 keyboard' })
  await page.keyboard.type(process.env.KB_ASK); await page.keyboard.press('Enter')
  await page.waitForURL(/\/app\/s\//, { timeout: 20000 })
  await page.waitForSelector('button[aria-label="Show trace"]', { timeout: 120000 }).catch(() => {})
  await page.waitForTimeout(1000)
  out.keyboard.kbAnswer = await page.locator('article').last().innerText()
  out.keyboard.kbShot = await shot(page, 'e7-keyboard-answer', true)
  out.keyboard.kbSession = page.url()
}
// 200% zoom reflow check on thread
await page.setViewportSize({ width: 640, height: 400 })
await page.goto(`${WEB}/app/s/${THREAD}`, { waitUntil: 'networkidle' }); await page.waitForTimeout(1200)
out.keyboard.zoomOverflowX = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
out.keyboard.zoomShot = await shot(page, 'e7-zoom-200')
save('e7-a11y.json', { out, consoleLog })
for (const r of out.axe) console.log(r.label, JSON.stringify(r.violations.map((v) => `${v.impact}:${v.id}(${v.n})`)))
console.log(JSON.stringify(out.keyboard, null, 1).slice(0, 9000))
console.log('console', JSON.stringify(consoleLog).slice(0, 2000))
await b.close()
