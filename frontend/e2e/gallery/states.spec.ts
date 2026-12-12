// [L9-14] [BL-0092] [BL-0352] [INV-33] [INV-18] The loading, empty and error states by keyboard alone, in real Chromium
// and WebKit (S0203), through the dev gallery's "Loading, empty and error states" section (the owner's picks on the
// batch 5 mock-up, 2026-12-01). No mouse event is sent. Pinned: Try again in a failed first read moves focus to the
// page's heading and back to Try again when it fails again; the stale strip's Try again; Clear filter, then focus on
// the filter field; the error dialog opens on Close, Tab goes Details, Copy diagnostics, (Reload), Close, Enter opens
// Details, Copy diagnostics either copies ("Diagnostics copied", focus kept) or shows the text selected (never both),
// Esc gives focus back; the section fits 400 px; axe passes in both themes with the dialog open.
import type { Locator, Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled } from '../keys'
import { quietDevClient } from './devClient'

async function openGallery(page: Page, theme: 'light' | 'dark' = 'light'): Promise<Locator> {
  // The dev server's client opens a WebSocket for hot reload; answered here by a socket that reaches nothing (the
  // harness refuses every real WebSocket, INV-24), and the page is never reloaded.
  await quietDevClient(page)
  await page.goto(`/dev/gallery?theme=${theme}`)
  const section = page.locator('section[aria-labelledby="g-states"]')
  await section.scrollIntoViewIfNeeded()
  return section
}

const specimen = (section: Locator, label: string) =>
  section.locator('section').filter({ has: section.page().getByText(label, { exact: true }) })
const dialog = (page: Page) => page.getByRole('alertdialog')

test.describe('[L9-14] [INV-33] a failed read, by keyboard', () => {
  test('Try again: focus to the heading while it reads, back to Try again when it fails again', async ({ page }) => {
    const section = await openGallery(page)
    const failed = specimen(section, 'First read failed')
    await expect(failed.getByRole('alert')).toContainText('The ledger engine stopped while working on this.')
    await expect(failed.getByRole('alert')).toContainText('Your ledger files are safe.')
    const tryAgain = failed.getByRole('button', { name: 'Try again' })
    await tryAgain.focus()
    await page.keyboard.press('Enter')
    await expect(failed.getByRole('heading', { name: 'Accounts' })).toBeFocused()
    await expect(failed.getByRole('button', { name: 'Try again' })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(failed.getByRole('button', { name: 'Copy diagnostics' })).toBeFocused()
  })

  test('the stale strip says the time the data was read and keeps it; Try again updates it', async ({ page }) => {
    const section = await openGallery(page)
    const stale = specimen(section, 'Update failed')
    await expect(stale.getByRole('alert')).toContainText(
      /Could not update the accounts\. Showing what was read at \d\d:\d\d\./,
    )
    await expect(stale.getByRole('cell', { name: 'Assets:Bank:Checking' })).toBeVisible()
    const tryAgain = stale.getByRole('button', { name: 'Try again' })
    await tryAgain.focus()
    await page.keyboard.press('Enter')
    await expect(stale.getByRole('alert')).toHaveCount(0)
    await expect(stale.getByRole('cell', { name: 'Assets:Bank:Checking' })).toBeVisible()
  })

  test('a re-read Try again cannot mend: the strip has the server words and Copy diagnostics, by keyboard', async ({
    page,
  }) => {
    const section = await openGallery(page)
    const stale = specimen(section, 'Update failed, no Try again')
    await expect(stale.getByRole('alert')).toContainText('Finzytrack received an answer it could not read.')
    await expect(stale.getByRole('button', { name: 'Try again' })).toHaveCount(0)
    await stale.getByRole('searchbox').focus()
    await page.keyboard.press('Tab')
    const copy = stale.getByRole('button', { name: 'Copy diagnostics' })
    await expect(copy).toBeFocused()
    await page.keyboard.press('Enter')
    const copied = page.getByText('Diagnostics copied')
    const shown = stale.getByRole('textbox', { name: 'Diagnostics' })
    await expect(copied.or(shown)).toBeVisible()
    if (await shown.isVisible()) {
      await expect(shown).toBeFocused()
      await expect(copied).toHaveCount(0)
    } else {
      await expect(copy).toBeFocused()
    }
    await settled(page)
  })

  test('Clear filter in the empty state, then focus on the filter field', async ({ page }) => {
    const section = await openGallery(page)
    const empty = specimen(section, 'Empty')
    await expect(empty).toContainText('No accounts match this filter.')
    const field = empty.getByRole('searchbox')
    await field.focus()
    await page.keyboard.press('Tab')
    await expect(empty.getByRole('button', { name: 'Clear filter' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(field).toBeFocused()
    await expect(field).toHaveValue('')
    await expect(empty.getByRole('cell', { name: 'Assets:Bank:Checking' })).toBeVisible()
  })

  test('the loading look says "Still working…" after the display delay, and the re-read shows its bar', async ({
    page,
  }) => {
    const section = await openGallery(page)
    await expect(specimen(section, 'Loading')).toContainText('Still working…')
    await expect(
      specimen(section, 'Updating').getByRole('progressbar', { name: 'Updating the accounts' }),
    ).toBeVisible()
    await expect(specimen(section, 'Updating').getByRole('status').first()).toHaveText('Updating…')
  })
})

test.describe('[BL-0352] [INV-33] [INV-16] the error dialog, by keyboard', () => {
  test('opens on Close; Tab order; Details by Enter; Copy diagnostics is honest; Esc gives focus back', async ({
    page,
  }) => {
    const section = await openGallery(page)
    const opener = section.getByRole('button', { name: 'Unexpected error' })
    await opener.focus()
    await page.keyboard.press('Enter')
    await expect(dialog(page)).toContainText('Something went wrong inside Finzytrack.')
    const close = dialog(page).getByRole('button', { name: 'Close' })
    await expect(close).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(dialog(page).getByRole('button', { name: 'Details' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(dialog(page).getByText('Correlation id: 019ad7a2-3f10-7c4e-9b21-5e8f0a6d4c13')).toBeVisible()
    await page.keyboard.press('Tab')
    const copy = dialog(page).getByRole('button', { name: 'Copy diagnostics' })
    await expect(copy).toBeFocused()
    await page.keyboard.press('Enter')
    const copied = page.getByText('Diagnostics copied')
    const shown = dialog(page).getByRole('textbox', { name: 'Diagnostics' })
    await expect(copied.or(shown)).toBeVisible()
    if (await shown.isVisible()) {
      await expect(shown).toBeFocused()
      await expect(copied).toHaveCount(0)
    } else {
      await expect(copy).toBeFocused()
    }
    await page.keyboard.press('Escape')
    await expect(dialog(page)).toBeHidden()
    await expect(opener).toBeFocused()
    await settled(page) // the info toast's entrance (axe runs on the page left open)
  })

  test('a conflict offers Reload between Copy diagnostics and Close', async ({ page }) => {
    const section = await openGallery(page)
    await section.getByRole('button', { name: 'Conflict' }).focus()
    await page.keyboard.press('Enter')
    await expect(dialog(page).getByRole('button', { name: 'Close' })).toBeFocused()
    await page.keyboard.press('Shift+Tab')
    await expect(dialog(page).getByRole('button', { name: 'Reload' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(dialog(page)).toBeHidden()
    await expect(section.getByRole('status').filter({ hasText: 'Reload pressed' })).toBeVisible()
  })
})

test.describe('[INV-18] [EP-31] the states pass axe and fit a phone', () => {
  for (const theme of ['light', 'dark'] as const) {
    test(`with the dialog open, ${theme}`, async ({ page }) => {
      const section = await openGallery(page, theme)
      await section.getByRole('button', { name: 'Unexpected error' }).focus()
      await page.keyboard.press('Enter')
      await expect(dialog(page)).toBeVisible()
      await settled(page)
      await checkA11y(page)
    })
  }

  test('the section fits 400 px without scrolling sideways', async ({ page }) => {
    await page.setViewportSize({ width: 400, height: 800 })
    const section = await openGallery(page)
    const fits = await section.evaluate((el) => el.scrollWidth <= el.clientWidth)
    expect(fits).toBe(true)
  })
})
