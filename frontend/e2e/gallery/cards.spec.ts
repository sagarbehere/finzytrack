// [INV-33] [EP-31] [L9-15] The DataTable's card layout in real Chromium and WebKit (S0249; S-U2 D7, board 3), on the
// gallery's cards page (`/dev/gallery/cards`, invented changes): under 640 px of the table's own width each change is
// a card with its checkbox and ⋯ always shown, and nothing passes the region's or the page's right edge (EP-31); the
// keys are the table's (one Tab stop, ↓, Space, Enter, `.`, Esc); a resize to a wide window brings the table back
// with focus on the same row, and back again. axe in both themes (the harness also runs it at the end).
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled } from '../keys'
import { quietDevClient } from './devClient'

async function openCards(page: Page, theme: 'light' | 'dark' = 'light'): Promise<void> {
  // the table's tests let the clock run (Vue's listener timestamps under a frozen clock; see table.spec.ts)
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  await quietDevClient(page)
  await page.goto(`/dev/gallery/cards?theme=${theme}`)
  await expect(page.getByRole('grid', { name: 'Changes' })).toBeVisible()
}

/** The `when` text of the change holding focus (the card's or the row's). */
const focusedWhen = (page: Page) =>
  page.evaluate(() => {
    const body = document.activeElement?.closest('tbody')
    return body?.textContent.match(/2026-11-\d\d \d\d:\d\d/)?.[0] ?? null
  })

/** Nothing on the page passes the window's right edge, and the region does not scroll sideways. The page's own parts
 * are checked (the toasts' empty host, outside `main`, is the toast library's). */
const fits = (page: Page) =>
  page.evaluate(() => {
    const region = document.querySelector('[role="region"][aria-label="Changes"]')
    const width = document.documentElement.clientWidth
    const past = [...document.querySelectorAll('main *')].filter((e) => e.getBoundingClientRect().right > width + 0.5)
    return {
      page: document.documentElement.scrollWidth <= width,
      region: region !== null && region.scrollWidth <= region.clientWidth,
      past: past.map((e) => e.tagName + '.' + e.className).slice(0, 3),
    }
  })

for (const width of [400, 360])
  test.describe(`at ${String(width)} px`, () => {
    test.use({ viewport: { width, height: 760 } })

    test('the list is cards with the checkbox and ⋯ on every card; nothing passes the right edge', async ({ page }) => {
      await openCards(page)
      const cards = page.locator('td.ft-card')
      await expect(cards.first()).toBeVisible()
      await expect(page.locator('thead')).toHaveCount(0)
      const count = await cards.count()
      expect(count).toBeGreaterThan(2)
      for (let i = 0; i < Math.min(count, 4); i++) {
        await expect(cards.nth(i).locator('.ft-cell-select')).toBeVisible()
        await expect(cards.nth(i).getByRole('button', { name: /^Actions for / })).toBeVisible()
      }
      // the first card: board 3's three lines (the meta line with its "·" separators, the summary, the pill)
      await expect(cards.first().locator('.ft-card-meta')).toContainText('Claude Desktop')
      await expect(cards.first()).toContainText('Add 3 transactions')
      await expect(cards.first()).toContainText('Liabilities:Card')
      expect(await fits(page)).toEqual({ page: true, region: true, past: [] })
    })

    test('keyboard only: one Tab stop, ↓, Space, Enter, `.` and Esc', async ({ page }) => {
      await openCards(page)
      await page.getByRole('heading', { name: 'Activity' }).focus()
      await page.keyboard.press('Tab')
      expect(await focusedWhen(page)).toBe('2026-11-28 23:59')
      await page.keyboard.press('ArrowDown')
      await expect.poll(() => focusedWhen(page)).toBe('2026-11-28 23:58')
      await page.keyboard.press(' ')
      await expect(page.locator('#selected')).toHaveText('1')
      await page.keyboard.press('Enter')
      await expect(page.locator('#opened')).toHaveText('#2')
      await page.keyboard.press('Shift+F10')
      const menu = page.getByRole('menu')
      await expect(menu).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(menu).toBeHidden()
      await expect.poll(() => focusedWhen(page)).toBe('2026-11-28 23:58')
      await page.keyboard.press('End')
      await expect.poll(() => focusedWhen(page)).not.toBe('2026-11-28 23:58')
      // Tab leaves the list in one step (the ⋯ and the checkbox are no Tab stops)
      await page.keyboard.press('Tab')
      expect(await page.evaluate(() => document.activeElement?.closest('table') === null)).toBe(true)
    })

    test('a tap on a card’s ⋯ opens its menu, a tap on its checkbox selects it', async ({ page }) => {
      await openCards(page)
      const second = page.locator('td.ft-card').nth(1)
      await second.locator('.ft-cell-select').click()
      await expect(page.locator('#selected')).toHaveText('1')
      await second.getByRole('button', { name: /^Actions for / }).click()
      await expect(page.getByRole('menu')).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(page.getByRole('menu')).toBeHidden()
    })
  })

test.describe('the layout follows the table’s width', () => {
  test('a resize brings the table back with focus on the same row, and the cards again', async ({ page }) => {
    await page.setViewportSize({ width: 400, height: 760 })
    await openCards(page)
    await page.getByRole('heading', { name: 'Activity' }).focus()
    await page.keyboard.press('Tab')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowDown')
    await expect.poll(() => focusedWhen(page)).toBe('2026-11-28 23:57')
    await page.setViewportSize({ width: 1200, height: 760 })
    await expect(page.locator('thead')).toHaveCount(1)
    await expect(page.locator('td.ft-card')).toHaveCount(0)
    await expect.poll(() => focusedWhen(page)).toBe('2026-11-28 23:57')
    await page.setViewportSize({ width: 400, height: 760 })
    await expect(page.locator('td.ft-card').first()).toBeVisible()
    await expect.poll(() => focusedWhen(page)).toBe('2026-11-28 23:57')
    await page.keyboard.press('ArrowDown')
    await expect.poll(() => focusedWhen(page)).toBe('2026-11-28 23:56')
  })
})

for (const theme of ['light', 'dark'] as const)
  test.describe(`[INV-18] axe, ${theme}`, () => {
    test.use({ viewport: { width: 400, height: 760 } })
    test(`the cards with one selected and one focused, ${theme}`, async ({ page }) => {
      await openCards(page, theme)
      await page.getByRole('heading', { name: 'Activity' }).focus()
      await page.keyboard.press('Tab')
      await page.keyboard.press(' ')
      await page.keyboard.press('ArrowDown')
      await settled(page)
      await checkA11y(page)
    })
  })
