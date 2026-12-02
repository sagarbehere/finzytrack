// [CAP-NOTIFY-SERVER] [CAP-NOTIFY-PANEL] [INV-33] [INV-18] The notice band and the bell in real Chromium and WebKit
// (S0207, BL-0331; the owner's picks P1a, P3a, P4a, P5a of 2026-12-02), through the dev gallery's "Notices and the
// bell" section, keyboard only (no mouse event): "2 more notices" shows the rest in place and keeps focus; Show details
// opens the dialog of the first 100 errors with focus on Close, and Esc gives focus back; Dismiss moves focus to the
// next notice; the bell's entries are one Tab stop, ↓ moves, Enter opens details in place. The harness runs axe on
// every page, in light and in dark.
import type { Locator, Page } from '@playwright/test'

import { expect, test } from '../harness/fixtures'
import { settled } from '../keys'

async function openGallery(page: Page, theme: 'light' | 'dark'): Promise<Locator> {
  // The dev server's client opens a WebSocket for hot reload; it is answered here, by a socket that reaches nothing
  // (the harness refuses every real WebSocket, INV-24), and the page is never reloaded.
  await page.routeWebSocket(/^ws:\/\/localhost:5299\//, () => undefined)
  await page.goto(`/dev/gallery?theme=${theme}`)
  const section = page.locator('section[aria-labelledby="g-notices"]')
  await section.scrollIntoViewIfNeeded()
  return section
}

const specimen = (section: Locator, id: string) => section.locator(`section[aria-labelledby="${id}"]`)

for (const theme of ['light', 'dark'] as const) {
  test.describe(`[INV-33] keyboard only (${theme})`, () => {
    test('"2 more notices" shows the rest in place and becomes "Show fewer"; focus stays', async ({ page }) => {
      const five = specimen(await openGallery(page, theme), 'g-notices-five')
      await expect(five.getByRole('status')).toHaveCount(3)
      const more = five.getByRole('button', { name: '2 more notices' })
      await more.focus()
      await page.keyboard.press('Enter')
      await expect(five.getByRole('status')).toHaveCount(5)
      const fewer = five.getByRole('button', { name: 'Show fewer' })
      await expect(fewer).toBeFocused()
      await expect(fewer).toHaveAttribute('aria-expanded', 'true')
      await page.keyboard.press('Enter')
      await expect(five.getByRole('status')).toHaveCount(3)
      await settled(page)
    })

    test('Show details opens the errors on Close; Tab reaches Copy; Esc gives focus back', async ({ page }) => {
      const one = specimen(await openGallery(page, theme), 'g-notices-one')
      const show = one.getByRole('button', { name: 'Show details' })
      await show.focus()
      await page.keyboard.press('Enter')
      const dialog = page.getByRole('dialog', { name: 'Ledger errors in Household' })
      await expect(dialog).toBeVisible()
      await expect(dialog).toContainText('Showing the first 100 of 120.')
      await expect(dialog.getByRole('listitem')).toHaveCount(100)
      await expect(dialog.locator('[data-slot="dialog-footer"]').getByRole('button', { name: 'Close' })).toBeFocused()
      await expect(dialog).not.toContainText('Learn more') // P2a
      await settled(page)
      await page.keyboard.press('Shift+Tab')
      await expect(dialog.getByRole('button', { name: 'Copy' })).toBeFocused()
      await page.keyboard.press('Escape')
      await expect(dialog).toHaveCount(0)
      await expect(show).toBeFocused()
    })

    test('Dismiss moves focus to the notice that took its place', async ({ page }) => {
      const three = specimen(await openGallery(page, theme), 'g-notices-three')
      await three.getByRole('button', { name: 'Show details' }).focus()
      await page.keyboard.press('Tab')
      await expect(three.getByRole('button', { name: 'Dismiss' }).first()).toBeFocused()
      await page.keyboard.press('Enter')
      await expect(three.getByRole('status')).toHaveCount(2)
      await expect(three.getByRole('button', { name: 'Dismiss' }).first()).toBeFocused()
      await expect(three.getByRole('status').first()).toContainText('Unsaved changes in Household were lost.')
    })

    test("the bell's entries are one Tab stop; ↓ moves; Enter opens details and marks it read", async ({ page }) => {
      const bell = specimen(await openGallery(page, theme), 'g-bell-unread')
      const entries = bell.getByRole('listitem').getByRole('button')
      await expect(entries).toHaveCount(4)
      await bell.getByRole('button', { name: 'Clear' }).focus()
      await page.keyboard.press('Tab')
      await expect(entries.first()).toBeFocused()
      await page.keyboard.press('ArrowDown')
      await expect(entries.nth(1)).toBeFocused()
      await page.keyboard.press('ArrowUp')
      await expect(entries.first()).toBeFocused()
      await page.keyboard.press('Enter')
      await expect(entries.first()).toHaveAttribute('aria-expanded', 'true')
      await expect(bell).toContainText('ENGINE_STOPPED')
      await expect(bell).toContainText('7f3a91c2')
      await expect(entries.first().locator('span').first()).not.toHaveClass(/font-semibold/) // read now
      await settled(page)
      await page.keyboard.press('Tab') // out of the list: the next specimen's Mark all as read or Clear
      await expect(entries.nth(1)).not.toBeFocused()
      await expect(entries.first()).not.toBeFocused()
    })
  })
}

test.describe('[EP-31] the notices fit a phone', () => {
  test('the section fits 400 px without scrolling sideways', async ({ page }) => {
    await page.setViewportSize({ width: 400, height: 800 })
    const section = await openGallery(page, 'light')
    const fits = await section.evaluate((el) => el.scrollWidth <= el.clientWidth)
    expect(fits).toBe(true)
  })
})
