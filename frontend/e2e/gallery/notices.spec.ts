// [CAP-NOTIFY-SERVER] [CAP-NOTIFY-PANEL] [INV-33] [INV-18] The notice band and the bell in real Chromium and WebKit
// (S0207, BL-0331; the owner's picks P1a, P3a, P4a, P5a of 2026-12-02), through the dev gallery's "Notices and the
// bell" section, keyboard only (no mouse event): "2 more notices" shows the rest in place and keeps focus; Show details
// opens the dialog of the first 100 errors with focus on Close, and Esc gives focus back; Dismiss moves focus to the
// next notice (S0212: the open's drive notices too); the bell's entries are one Tab stop, ↓ moves, Enter opens details in place. The harness runs axe on
// every page, in light and in dark.
import type { Locator, Page } from '@playwright/test'

import { expect, test } from '../harness/fixtures'
import { settled } from '../keys'
import { quietDevClient } from './devClient'

async function openGallery(page: Page, theme: 'light' | 'dark'): Promise<Locator> {
  // The dev server's client opens a WebSocket for hot reload; it is answered here, by a socket that reaches nothing
  // (the harness refuses every real WebSocket, INV-24), and the page is never reloaded.
  await quietDevClient(page)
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

    // S0212 (BL-0166): the open's drive notices share the band's three lines and its Dismiss (for the session)
    // S0212 fix round 2 (owner, 2026-12-03: "Data notices first (Recommended)"): the data notices rank first
    test('data notices first: load errors, the failed check, then Windows; the share folds; Dismiss by keyboard', async ({
      page,
    }) => {
      const section = await openGallery(page, theme)
      const share = specimen(section, 'g-notices-share')
      const lines = share.getByRole('status')
      await expect(lines).toHaveCount(3)
      await expect(lines.nth(0)).toContainText('Your ledger has 120 errors.')
      await expect(lines.nth(1)).toContainText('Finzytrack could not show the latest version of your ledger.')
      await expect(lines.nth(2)).toContainText("On Windows, Finzytrack can't replace a file in one safe step.")
      await expect(share.getByRole('button', { name: '1 more notice' })).toBeVisible()
      const windows = share.getByRole('button', { name: 'Dismiss' }).nth(2)
      await windows.focus()
      await page.keyboard.press('Enter')
      await expect(share).not.toContainText("On Windows, Finzytrack can't replace a file")
      await expect(lines.nth(2)).toContainText('Your ledger is on a network drive.')
      await expect(share.getByRole('button', { name: 'Dismiss' }).nth(2)).toBeFocused() // the share's took its place
      await expect(share.getByRole('button', { name: /more notice/ })).toHaveCount(0)
      const usb = specimen(section, 'g-notices-usb')
      await expect(usb.getByRole('status')).toContainText('This drive (for example a USB stick or network share)')
      await settled(page)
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

/** The right edges that pass `limit` (px) among `root`'s elements and itself: a clipped child counts, since a card that
 * hides its overflow would hide it from a scroll-width check (S0207 verifier F2). */
async function overflowing(root: Locator, limit: number): Promise<string[]> {
  return root.evaluate((el, max) => {
    const all = [el, ...el.querySelectorAll('*')]
    return all
      .filter((e) => e.getBoundingClientRect().width > 0 && e.getBoundingClientRect().right > max + 0.5)
      .map((e) => `${e.tagName.toLowerCase()} ${String(Math.round(e.getBoundingClientRect().right))}`)
  }, limit)
}

/** Lays the section out 400 px wide, as a phone's page would give it (the gallery's own sidebar keeps the page wider
 * than 400 px until BL-0363), and answers its right edge: nothing in it may pass it, so a line that needs more room
 * overflows instead of widening the section. */
const phoneWide = (root: Locator) =>
  root.evaluate((el) => {
    el.style.width = '400px'
    el.style.maxWidth = '400px'
    return el.getBoundingClientRect().right
  })

test.describe('[EP-31] the notices fit a phone', () => {
  test('at 400 px nothing in the section, the errors dialog or the bell popover passes its edge', async ({ page }) => {
    await page.setViewportSize({ width: 400, height: 800 })
    const section = await openGallery(page, 'light')
    expect(await overflowing(section, await phoneWide(section))).toEqual([])
    const width = await page.evaluate(() => window.innerWidth)
    await specimen(section, 'g-notices-one').getByRole('button', { name: 'Show details' }).click()
    const dialog = page.getByRole('dialog', { name: 'Ledger errors in Household' })
    await expect(dialog).toBeVisible()
    await settled(page)
    expect(await overflowing(dialog, width)).toEqual([])
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    await settled(page)
    // By keyboard: in WebKit a pointer click on the bell right after the dialog closed left the popover shut about
    // 1 time in 8 (first seen at load 4.96, S0207 round 2; cause not found); Enter opened it 20 times in 20.
    const bell = specimen(section, 'g-bell-button').getByRole('button', { name: /^Notifications/ })
    await bell.focus()
    await page.keyboard.press('Enter')
    const popover = page.getByRole('dialog', { name: 'Notifications' })
    await expect(popover).toBeVisible()
    await settled(page)
    expect(await overflowing(popover, width)).toEqual([])
  })

  // must-not-pass: a planted line wider than the section, inside a card that hides its overflow
  test('the check finds a planted 700 px line inside a card that hides its overflow', async ({ page }) => {
    await page.setViewportSize({ width: 400, height: 800 })
    const section = await openGallery(page, 'light')
    const right = await phoneWide(section)
    await specimen(section, 'g-notices-one').evaluate((el) => {
      const line = document.createElement('p')
      line.style.width = '700px'
      line.textContent = 'planted'
      el.append(line)
    })
    const found = await overflowing(section, right)
    expect(found.some((e) => e.startsWith('p '))).toBe(true)
  })
})
