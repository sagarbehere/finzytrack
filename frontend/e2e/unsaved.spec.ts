// [BL-0097] [CAP-UI-UNSAVED-GUARD] [INV-33] The lost-edits notice in the real shell (S0202; failure-modes W1): when
// the last run left the flag `ft/v1/app/unsaved` (the page had unsaved edits when the window closed, reloaded or
// crashed), the next start says so once in the notice band, naming the workspace (owner, 2026-12-01: "Name the
// workspace"), and forgets the flag; Dismiss (by keyboard) closes it, and the start after that says nothing. Whether
// the page writes the flag while edits are unsaved is the unit tests' (no M2 page holds a form yet).
import { checkA11y, expect, test } from './harness/fixtures'

test('[BL-0097] the next start says that unsaved changes in the workspace were lost, once', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto('/accounts')
  const band = page.getByRole('status').filter({ hasText: 'were lost' })
  await expect(page.getByRole('navigation', { name: 'Main' })).toBeVisible()
  await expect(band).toHaveCount(0)
  await page.evaluate(() => {
    window.localStorage.setItem('ft/v1/app/unsaved', JSON.stringify({ workspace: 'Home Books' }))
  })
  await page.reload()
  await expect(band).toHaveText(
    /Unsaved changes in Home Books were lost\.\s+The window was closed or reloaded before they were saved\./,
  )
  expect(await page.evaluate(() => window.localStorage.getItem('ft/v1/app/unsaved'))).toBeNull()
  await checkA11y(page)
  await band.getByRole('button', { name: 'Dismiss' }).focus()
  await page.keyboard.press('Enter')
  await expect(band).toHaveCount(0)
  await page.reload()
  await expect(page.getByRole('navigation', { name: 'Main' })).toBeVisible()
  await expect(band).toHaveCount(0)
})
