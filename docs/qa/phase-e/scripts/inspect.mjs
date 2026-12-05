import { shot, httpStatus } from './lib.mjs'
/** Inspect the last answer article: chips, evidence, SEC links, verification table. */
export async function inspectLast(page, name) {
  const art = page.locator('article').last()
  const r = { name }
  r.answerText = await art.innerText()
  r.shot = await shot(page, `${name}-answer`, true)
  const chips = art.locator('button[aria-label^="Source "]')
  const nChips = await chips.count()
  r.chips = []
  for (let i = 0; i < nChips; i++) {
    const chip = chips.nth(i)
    const label = await chip.getAttribute('aria-label')
    // sentence containing the chip
    const sentence = await chip.evaluate((el) => {
      const p = el.closest('p,li,td') ?? el.parentElement
      return p ? p.innerText.slice(0, 400) : ''
    })
    await chip.scrollIntoViewIfNeeded()
    await chip.click()
    const panel = page.getByRole('complementary', { name: 'Evidence' })
    await panel.waitFor({ timeout: 10000 }).catch(() => {})
    const t0 = Date.now()
    await page.waitForFunction(() => {
      const el = document.querySelector('aside[aria-label="Evidence"]')
      return el && (el.querySelector('a[href]') || el.innerText.includes('SEC XBRL') || el.querySelector('[role="alert"]'))
    }, null, { timeout: 20000 }).catch(() => {})
    const loadMs = Date.now() - t0
    await page.waitForTimeout(700)
    const info = await panel.evaluate((el) => ({
      text: el.innerText.slice(0, 1500),
      marks: [...el.querySelectorAll('mark')].map((m) => m.innerText.slice(0, 200)),
      links: [...el.querySelectorAll('a[href]')].map((a) => a.href),
      xbrl: el.innerText.includes('SEC XBRL financial data'),
    })).catch((e) => ({ error: String(e) }))
    info.linkStatus = {}
    for (const l of info.links ?? []) info.linkStatus[l] = await httpStatus(l)
    if (i < 3) info.shot = await shot(page, `${name}-chip${i + 1}`)
    r.chips.push({ label, sentence, loadMs, ...info })
  }
  // escape closes
  await page.keyboard.press('Escape')
  await page.waitForTimeout(300)
  r.panelClosedByEscape = (await page.getByRole('complementary', { name: 'Evidence' }).count()) === 0
  // verification badge
  const badge = art.locator('button[aria-expanded]').filter({ hasText: /figures|verif/i }).first()
  if (await badge.count()) {
    r.badge = await badge.innerText()
    if (await badge.isEnabled()) {
      await badge.click()
      await page.waitForTimeout(400)
      r.figures = await art.locator('table tr').evaluateAll((trs) => trs.map((tr) => [...tr.querySelectorAll('td')].map((td) => td.innerText.trim())))
      r.computations = await art.locator('li').filter({ has: page.locator('p.font-mono') }).allInnerTexts().catch(() => [])
      r.verifShot = await shot(page, `${name}-verification`, true)
    }
  } else r.badge = null
  return r
}
