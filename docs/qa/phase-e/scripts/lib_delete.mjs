import { API, WEB, shot } from './lib.mjs'
/** Settings → Delete everything → type "delete" → Delete permanently. Returns observations. */
export async function deleteMyData(page, name) {
  await page.goto(WEB + '/app/settings', { waitUntil: 'networkidle' })
  await page.waitForTimeout(800)
  const before = await (await page.request.get(`${API}/api/v1/sessions`)).json()
  await page.getByRole('button', { name: 'Delete everything' }).click()
  const dialog = page.getByRole('dialog')
  const confirm = dialog.getByRole('button', { name: 'Delete permanently' })
  const disabledBefore = await confirm.isDisabled()
  const dialogText = await dialog.innerText()
  await dialog.getByLabel('Confirmation').fill('delete')
  await confirm.click()
  await page.waitForTimeout(2000)
  const url = page.url()
  const toasts = (await page.locator('[role="status"]').allInnerTexts().catch(() => [])).filter(Boolean)
  const s = await shot(page, `${name}-after-delete`)
  const after = await (await page.request.get(`${API}/api/v1/sessions`)).json()
  return { threadsBefore: before.length, threadsAfter: Array.isArray(after) ? after.length : after, disabledBefore, dialogText, url, toasts, shot: s }
}
