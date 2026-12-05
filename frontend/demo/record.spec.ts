/// <reference lib="dom" />
import { expect, test, type Page } from '@playwright/test'

/*
 * The 90-second demo from docs/DEMO_SCRIPT.md, driven at human pace with on-screen captions.
 * Every answer shown is generated live by the running server; nothing is mocked.
 *   DEMO_TICKER   company added in scene 2 (default SBUX; must not be indexed yet)
 *   DEMO_QUESTION comparison asked in scene 3
 *   DEMO_CAPTIONS=0 to record without captions (add your own in the editor)
 */
const TICKER = process.env.DEMO_TICKER ?? 'SBUX'
const QUESTION =
  process.env.DEMO_QUESTION ?? 'Compare Apple and Microsoft revenue growth over the last three fiscal years'
const CAPTIONS = process.env.DEMO_CAPTIONS !== '0'

async function caption(page: Page, text: string, ms = 2500) {
  if (CAPTIONS) {
    await page.evaluate((t) => {
      let el = document.getElementById('demo-caption')
      if (!el) {
        el = document.createElement('div')
        el.id = 'demo-caption'
        el.style.cssText =
          'position:fixed;left:50%;bottom:32px;transform:translateX(-50%);z-index:2147483647;' +
          'max-width:900px;padding:12px 22px;border-radius:14px;background:rgba(10,10,12,.86);color:#fff;' +
          'font:500 20px/1.35 system-ui,sans-serif;text-align:center;box-shadow:0 8px 30px rgba(0,0,0,.35);' +
          'pointer-events:none;transition:opacity .25s'
        document.body.appendChild(el)
      }
      el.textContent = t
      el.style.opacity = t ? '1' : '0'
    }, text)
  }
  await page.waitForTimeout(ms)
}

async function type(page: Page, selector: Parameters<Page['getByRole']>, text: string) {
  await page.getByRole(...selector).pressSequentially(text, { delay: 45 })
}

test('product demo', async ({ page }) => {
  // 1. The promise
  await page.goto('/')
  await caption(page, 'FinRAG: answers from SEC filings, with every figure checked', 3500)
  await page.mouse.wheel(0, 700)
  await caption(page, 'Every sentence cites its source. Every number is verified before you see it.', 3000)

  // 2. Any company, one click
  await page.goto('/app/library')
  await caption(page, 'Add any US public company. Its 10-Ks and XBRL data come straight from SEC EDGAR.', 2000)
  await type(page, ['textbox', { name: 'Search SEC companies' }], TICKER)
  const add = page.getByRole('button', { name: 'Add', exact: true }).first()
  await add.waitFor({ timeout: 20_000 })
  await page.waitForTimeout(800)
  await add.click()
  await expect(page.getByRole('progressbar', { name: `Indexing ${TICKER}` })).toBeVisible({ timeout: 30_000 })
  await caption(
    page,
    'Indexing runs in the background (about a minute per filing). Let’s ask a question meanwhile.',
    4000,
  )

  // 3. Ask a comparison
  await page.goto('/app')
  await caption(page, '', 300)
  await type(page, ['textbox', { name: 'Your question' }], QUESTION)
  await page.getByRole('button', { name: 'Send question' }).click()
  await caption(page, 'Each stage streams live: plan, search, answer, verify.', 1000)
  const firstCitation = page.getByRole('button', { name: /^Source 1:/ }).first()
  await firstCitation.waitFor({ timeout: 120_000 })
  await caption(page, '', 500)

  // 4. The chart and the verification
  const chart = page.locator('.recharts-surface').first()
  if (await chart.isVisible()) {
    await chart.scrollIntoViewIfNeeded()
    await caption(page, 'Charts come from the companies’ own XBRL data, not from the model.', 3000)
  }
  await caption(
    page,
    'Growth rates are computed in code. The badge lists every figure and where it was verified.',
    3500,
  )

  // 5. Check the source
  await firstCitation.scrollIntoViewIfNeeded()
  await firstCitation.click()
  await expect(page.getByRole('complementary', { name: 'Evidence' })).toBeVisible()
  await caption(
    page,
    'Click any citation: the exact passage, highlighted in the filing, with a link to the SEC original.',
    4500,
  )

  // 6. Explore without asking
  await page.goto('/app/c/AAPL')
  await caption(page, 'Company pages and comparisons are built from XBRL data. No model call needed.', 3500)
  await page.mouse.wheel(0, 600)
  await caption(page, 'FinRAG: trustworthy answers from primary sources.', 3500)
  await caption(page, '', 500)
})
