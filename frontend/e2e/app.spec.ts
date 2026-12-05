import { expect, test } from '@playwright/test'

// Fixture data: Apple and Microsoft (backend/tests/e2e/fixtures.json); no model key configured.

test('landing shows live corpus stats and leads into the app @phone', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('SEC filings')
  await expect(page.getByText('annual reports', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'Ask your own question' }).click()
  await expect(page).toHaveURL(/\/app$/)
  await expect(page.getByRole('textbox', { name: 'Your question' })).toBeVisible()
})

test('company page shows KPIs, history and filings', async ({ page }) => {
  await page.goto('/app/companies')
  await page.getByRole('link', { name: /Apple/ }).click()
  await expect(page).toHaveURL(/\/app\/c\/AAPL$/)
  await expect(page.getByRole('heading', { name: /Apple/ })).toBeVisible()
  await expect(page.getByText('Revenue').first()).toBeVisible()
  await expect(page.locator('.recharts-surface').first()).toBeVisible()
  await expect(page.getByRole('link', { name: '10-K' }).first()).toHaveAttribute('href', /sec\.gov/)
})

test('compare two companies on a metric', async ({ page }) => {
  await page.goto('/app/compare?t=AAPL,MSFT&m=revenue')
  await expect(page.locator('.recharts-surface').first()).toBeVisible()
  const table = page.getByRole('table')
  await expect(table).toContainText('AAPL')
  await expect(table).toContainText('MSFT')
})

test('asking without a model key shows the designed error, then share and export work', async ({ page, context }) => {
  await page.goto('/app')
  await page.getByRole('textbox', { name: 'Your question' }).fill("What was Apple's revenue in fiscal 2024?")
  await page.getByRole('button', { name: 'Send question' }).click()
  await expect(page).toHaveURL(/\/app\/s\//)
  await expect(page.getByText('The model is not configured')).toBeVisible()

  await page.getByRole('button', { name: 'Thread actions' }).click()
  const download = page.waitForEvent('download')
  await page.getByRole('menuitem', { name: 'Export Markdown' }).click()
  expect((await download).suggestedFilename()).toMatch(/\.md$/)

  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await page.getByRole('button', { name: 'Thread actions' }).click()
  await page.getByRole('menuitem', { name: /share link/ }).click()
  await expect(page.getByText('Share link copied')).toBeVisible()
  const sessions = await page.request.get('/api/v1/sessions')
  const [session] = await sessions.json()
  expect(session.shared).toBe(true)
})

test('shared links open read-only without an account', async ({ page, browser }) => {
  await page.goto('/app')
  const created = await page.request.post('/api/v1/sessions', { data: { title: 'Shared research' } })
  const { session_id } = await created.json()
  const shared = await page.request.post(`/api/v1/sessions/${session_id}/share`)
  const { token } = await shared.json()

  const stranger = await browser.newPage()
  await stranger.goto(`/shared/${token}`)
  await expect(stranger.getByRole('heading', { name: 'Shared research' })).toBeVisible()
  await expect(stranger.getByRole('textbox', { name: 'Your question' })).toHaveCount(0)
  await stranger.close()
})

test('create an account, sign out and sign back in', async ({ page }) => {
  const email = `e2e-${Date.now()}@example.com`
  await page.goto('/app/settings')
  await page.getByRole('tab', { name: 'Create account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('correct horse battery')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('main').getByText(email)).toBeVisible()

  await page.getByRole('button', { name: 'Sign out' }).click()
  await page.getByRole('tab', { name: 'Sign in' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('correct horse battery')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('main').getByText(email)).toBeVisible()
})

test('security headers are sent with the app', async ({ request }) => {
  const r = await request.get('/app')
  expect(r.headers()['content-security-policy']).toContain("frame-ancestors 'none'")
  expect(r.headers()['x-content-type-options']).toBe('nosniff')
  expect((await request.get('/ready')).status()).toBe(200)
})

test('legal pages are linked from the footer @phone', async ({ page }) => {
  await page.goto('/')
  // nothing featured in the fixture database: the showcase section and its nav link stay hidden
  await expect(page.locator('#example')).toHaveCount(0)
  await page.getByRole('contentinfo').getByRole('link', { name: 'Privacy' }).click()
  await expect(page).toHaveURL(/\/privacy$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Privacy' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'What we store' })).toBeVisible()
  await page.goto('/terms')
  await expect(page.getByRole('heading', { name: 'Not investment advice' })).toBeVisible()
})

test('delete my data removes threads and starts fresh', async ({ page }) => {
  await page.goto('/app')
  await page.request.post('/api/v1/sessions', { data: { title: 'To be deleted' } })
  expect(await (await page.request.get('/api/v1/sessions')).json()).toHaveLength(1)

  await page.goto('/app/settings')
  await page.getByRole('button', { name: 'Delete everything' }).click()
  const dialog = page.getByRole('dialog')
  const confirm = dialog.getByRole('button', { name: 'Delete permanently' })
  await expect(confirm).toBeDisabled()
  await dialog.getByLabel('Confirmation').fill('delete')
  await confirm.click()
  await expect(page.getByText('Your data was deleted')).toBeVisible()
  await expect(page).toHaveURL(/\/$/)
  expect(await (await page.request.get('/api/v1/sessions')).json()).toHaveLength(0)
})
