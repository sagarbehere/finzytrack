// [BL-0396] [INV-33] [INV-10] The DataTable wired to the list reads in real Chromium and WebKit (S0226; A-transactions.md
// Part B, B.1.3, B.1.4 "Paging", B.1.8, B.1.15 "Pages leaving at the top"), on the gallery's paged page
// (`/dev/gallery/paged`: the real API layer and QueryClient over an invented server; pages of 100, at most 3 held).
// Keyboard only: End reaches the last loaded row and the next page loads; pages leave at the top and come back, and
// the focused row stays where it is on screen within one row height; a failed next page shows "Could not load more."
// with Try again, reached by Tab; a stale cursor restarts with nothing shown; the footer draws the server's totals digit
// for digit, waits ("Totals · computing…") while they read and never holds the rows back (P10); with a server that
// answers in milliseconds (the desktop app's), a page that arrives within a key's scroll keeps the focused row in view
// (S1032). Must not pass: an error recorded for the app's toasts (`#recorded`), the stale strip for a failed next page,
// a jump of the view, the focused row off screen.
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled } from '../keys'
import { quietDevClient } from './devClient'

async function openPaged(
  page: Page,
  o: { blocks?: number; delay?: number; theme?: 'light' | 'dark'; totals?: 'slow' | 'fail' } = {},
) {
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z')) // the clock runs (BL-0398, as table.spec.ts)
  await quietDevClient(page)
  const q = `blocks=${String(o.blocks ?? 1000)}&delay=${String(o.delay ?? 150)}&theme=${o.theme ?? 'light'}`
  await page.goto(`/dev/gallery/paged?${q}${o.totals === undefined ? '' : `&totals=${o.totals}`}`)
  await expect(page.getByRole('grid', { name: 'Transactions' })).toBeVisible()
  await expect(page.getByText('Showing 100 of 1,000')).toBeVisible()
}

/** Tab from the last control before the table into the grid's one Tab stop. */
async function enterGrid(page: Page): Promise<void> {
  await page.getByRole('button', { name: 'Account filter' }).focus()
  await page.keyboard.press('Tab')
}

/** The `#` of the block holding focus (the first cell: this table has no checkbox column), or null. */
const focusedNumber = (page: Page) =>
  page.evaluate(() => {
    const body = document.activeElement?.closest('tbody')
    return body?.querySelector('tr td')?.textContent.trim() ?? null
  })
/** The focused block's top, in px from the top of the window. */
const focusedTop = (page: Page) =>
  page.evaluate(() => document.activeElement?.closest('tbody')?.getBoundingClientRect().top ?? Number.NaN)
const recorded = (page: Page) => page.locator('#recorded')

test.describe('[BL-0396] paging, keyboard only', () => {
  test('End loads the next page; pages leave at the top and come back; the focused row does not jump', async ({
    page,
  }) => {
    await openPaged(page, { delay: 1200 })
    await enterGrid(page)
    expect(await focusedNumber(page)).toBe('1')
    // End: the last loaded row; the next page loads (pages 1-2, then 1-3)
    for (const shown of ['200', '300']) {
      await page.keyboard.press('End')
      await expect(page.getByText(`Showing ${shown} of 1,000`)).toBeVisible()
    }
    // End again: row 300 is the last loaded; page 4 loads and page 1 leaves at the top (at most 3 pages held)
    await page.keyboard.press('End')
    await expect.poll(() => focusedNumber(page)).toBe('300')
    await expect(page.getByRole('status').filter({ hasText: 'Loading more…' })).toBeVisible()
    const before = await focusedTop(page)
    await expect(page.getByRole('status').filter({ hasText: 'Loading more…' })).toBeHidden()
    await expect(page.getByText('Showing 300 of 1,000')).toBeVisible()
    expect(Math.abs((await focusedTop(page)) - before)).toBeLessThanOrEqual(44)
    expect(await focusedNumber(page)).toBe('300')
    // Home: the first loaded row is 101 now; page 1 comes back and page 4 leaves; the row stays where it is
    await page.keyboard.press('Home')
    await expect.poll(() => focusedNumber(page)).toBe('101')
    await expect(page.getByRole('status').filter({ hasText: 'Loading more…' })).toBeVisible()
    const top = await focusedTop(page)
    await expect(page.getByRole('status').filter({ hasText: 'Loading more…' })).toBeHidden()
    expect(Math.abs((await focusedTop(page)) - top)).toBeLessThanOrEqual(44)
    expect(await focusedNumber(page)).toBe('101')
    await page.keyboard.press('Home')
    await expect.poll(() => focusedNumber(page)).toBe('1')
    await expect(recorded(page)).toHaveText('0')
  })

  test('a failed next page: "Could not load more." with Try again, reached by Tab; no toast, no stale strip', async ({
    page,
  }) => {
    await openPaged(page)
    await page.getByRole('button', { name: 'Fail the next page' }).click()
    await enterGrid(page)
    await page.keyboard.press('End')
    await expect(page.getByRole('status').filter({ hasText: 'Could not load more.' })).toBeVisible()
    await expect(page.getByText('Showing 100 of 1,000')).toBeVisible() // the loaded rows stay
    await expect(page.getByText(/Could not update/)).toHaveCount(0)
    await expect(recorded(page)).toHaveText('0')
    await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: 'Try again' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByText('Showing 200 of 1,000')).toBeVisible()
    await expect(page.getByRole('status').filter({ hasText: 'Could not load more.' })).toHaveCount(0)
  })

  test("verifier F4 (V3): Try again by keyboard leaves focus on the table's row, never on the page's body", async ({
    page,
  }) => {
    await openPaged(page)
    await page.getByRole('button', { name: 'Fail the next page' }).click()
    await enterGrid(page)
    await page.keyboard.press('End')
    await expect(page.getByRole('status').filter({ hasText: 'Could not load more.' })).toBeVisible()
    await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: 'Try again' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByText('Showing 200 of 1,000')).toBeVisible()
    await expect.poll(() => focusedNumber(page)).toBe('100') // the active row, where the user was
  })

  test('verifier F6: Payee sorts on the invented server (a press on its header)', async ({ page }) => {
    await openPaged(page)
    await page.getByRole('columnheader', { name: 'Payee' }).click()
    await expect(page.getByRole('columnheader', { name: /Payee/ })).toHaveAttribute('aria-sort', 'ascending')
    await expect(page.locator('table[role="grid"] tbody:not([aria-hidden]) tr td').nth(2)).toHaveText('City Power')
  })

  test('the ledger changed: the next page restarts with nothing shown; the footer follows the new generation', async ({
    page,
  }) => {
    await openPaged(page)
    await expect(page.locator('.ft-totals-root').first()).toBeVisible()
    await page.getByRole('button', { name: 'Change the ledger' }).click()
    await enterGrid(page)
    await page.keyboard.press('End')
    await expect(page.getByText('Showing 200 of 1,000')).toBeVisible()
    await expect(page.getByText(/Could not/)).toHaveCount(0)
    await expect(recorded(page)).toHaveText('0')
    // the rows were read again in one generation and the totals with them: the footer shows its numbers again
    await expect(page.locator('.ft-totals-root').first()).toBeVisible()
    expect(await focusedNumber(page)).toBe('100')
  })
})

test.describe('[BL-0396] the totals footer', () => {
  test('P10: the rows are drawn while the totals still read ("Totals · computing…")', async ({ page }) => {
    await openPaged(page, { totals: 'slow' })
    await expect(page.getByText('Totals · computing…')).toBeVisible()
    await expect(page.locator('.ft-totals-root')).toHaveCount(0)
    await expect(page.locator('.ft-totals-root').first()).toBeVisible({ timeout: 10_000 })
  })

  test("the server's totals, digit for digit; an account filter's headline", async ({ page }) => {
    await openPaged(page)
    const roots = page.locator('.ft-totals-root')
    await expect(roots).toHaveText([
      /^Assets\s+−8,214\.20 EUR\s+\+12\.50000000 VTI$/,
      /^Liabilities\s+−1,050\.40 EUR\s+−12\.00 USD$/,
      /^Expenses\s+\+9,264\.60 EUR\s+\+1,23,45,67,89,01,23,45,67,89,01,234\.567891 INR\s+\+12\.00 USD$/,
      /^Income\s+0\.00 EUR$/,
    ])
    await expect(page.locator('.ft-totals-count')).toHaveText('Totals for all 1,000 matching transactions, exact:')
    await expect(page.locator('.ft-totals-unbalanced')).toHaveText('1 unbalanced')
    // an account filter: its headline first
    await page.getByRole('button', { name: 'Account filter' }).click()
    await expect(page.locator('.ft-totals-account')).toHaveText(
      /^Expenses and sub-accounts, matching postings, whole filter:\s+\+38,912\.45 EUR\s+\+1,204\.10 USD$/,
      { timeout: 10_000 },
    )
  })

  test('a failed totals read: "Could not read the totals." with Try again; the rows stay', async ({ page }) => {
    await openPaged(page, { totals: 'fail' })
    await expect(page.getByText('Could not read the totals.')).toBeVisible()
    await expect(page.getByText('Showing 100 of 1,000')).toBeVisible()
    await expect(recorded(page)).toHaveText('0')
    await page
      .getByRole('group', { name: 'Totals for the whole filter' })
      .getByRole('button', { name: 'Try again' })
      .click()
    await expect(page.locator('.ft-totals-root').first()).toBeVisible()
  })

  test("verifier F4: the footer's Try again by keyboard leaves focus on the footer", async ({ page }) => {
    await openPaged(page, { totals: 'fail' })
    const footer = page.getByRole('group', { name: 'Totals for the whole filter' })
    await footer.getByRole('button', { name: 'Try again' }).focus()
    await page.keyboard.press('Enter')
    await expect(page.locator('.ft-totals-root').first()).toBeVisible()
    await expect(footer).toBeFocused()
  })

  for (const theme of ['light', 'dark'] as const)
    test(`axe: the end line and the footer, ${theme}`, async ({ page }) => {
      await openPaged(page, { theme })
      await page.getByRole('button', { name: 'Fail the next page' }).click()
      await enterGrid(page)
      await page.keyboard.press('End')
      await expect(page.getByRole('status').filter({ hasText: 'Could not load more.' })).toBeVisible()
      await expect(page.locator('.ft-totals-root').first()).toBeVisible()
      await checkA11y(page)
    })
})

// S1027 verifier round 1, F-1 (the verifier's repro, adopted): a page that comes back above the view while it is
// scrolled a little (not at 0) is no news: no "N new … ↑" line (the DataTable's `pageAboveBefore` guard; with it
// neutralised, the returning page read as "100 new transactions ↑").
test.describe('[BL-1067] a page coming back is no news (S1027)', () => {
  test('a page coming back while scrolled a little: no "new" line', async ({ page }) => {
    await openPaged(page, { delay: 400 })
    await page.getByRole('button', { name: 'Account filter' }).focus()
    await page.keyboard.press('Tab')
    for (const shown of ['200', '300']) {
      await page.keyboard.press('End')
      await expect(page.getByText(`Showing ${shown} of 1,000`)).toBeVisible()
    }
    await page.keyboard.press('End')
    const loading = page.getByRole('status').filter({ hasText: 'Loading more…' })
    await expect(loading).toBeVisible()
    await expect(loading).toBeHidden()
    // the first loaded row is 101 now (page 1 left at the top); a little scroll brings it back
    await page.getByRole('region', { name: 'Transactions' }).evaluate((e) => {
      e.scrollTop = 120
    })
    await expect(loading).toBeVisible()
    await expect(loading).toBeHidden()
    await settled(page)
    await expect(page.getByRole('button', { name: /new transactions? ↑/ })).toHaveCount(0)
  })
})

// S1032 fix round 1 (verifier F1; BL-1076): the desktop app's local server answers a page in milliseconds, so a page
// arrives, and another leaves at the top, while a key's scroll command is still under way. The command named its block
// by index, and every index shifted: the focused row ended a page or more off screen, and End ran on into more pages.
// Must not pass: the focused row out of view after End or while ↓ is held across a page boundary; more pages read than
// End asked for.
const focusedPlace = (page: Page) =>
  page.evaluate(() => {
    const body = document.activeElement?.closest('tbody')
    const region = document.querySelector('[role="region"][aria-label="Transactions"]')
    const box = region?.getBoundingClientRect()
    const r = body?.getBoundingClientRect()
    return {
      n: body?.querySelector('tr td')?.textContent.trim() ?? null,
      inView: r !== undefined && box !== undefined && r.bottom > box.top && r.top < box.bottom,
      top: r === undefined || box === undefined ? null : Math.round(r.top - box.top),
    }
  })
/** Home focuses the first loaded row: 101 when pages 2-4 are held (page 1 left when page 4 came, and no page beyond). */
async function firstLoadedIs101(page: Page): Promise<void> {
  await page.keyboard.press('Home')
  await expect.poll(() => focusedNumber(page)).toBe('101')
}

test.describe('[BL-1076] a page arrives within a key’s scroll (a fast server, S1032)', () => {
  for (const delay of [0, 30])
    test(`P7 at ${String(delay)} ms: End past the third page keeps the focused row in view and reads one page`, async ({
      page,
    }) => {
      await openPaged(page, { delay })
      await enterGrid(page)
      for (const shown of ['200', '300']) {
        await page.keyboard.press('End')
        await expect(page.getByText(`Showing ${shown} of 1,000`)).toBeVisible()
      }
      await settled(page)
      await page.keyboard.press('End')
      await expect.poll(() => focusedNumber(page)).toBe('300')
      // page 4 comes and page 1 leaves at the top
      await settled(page)
      await page.waitForTimeout(500)
      await settled(page)
      const at = await focusedPlace(page)
      expect(at.n).toBe('300')
      expect(at.inView, `the focused row is ${String(at.top)} px from the region's top`).toBe(true)
      // End asked for one page: pages 2-4 are held, no further page was read
      await expect(page.getByText('Showing 300 of 1,000')).toBeVisible()
      await firstLoadedIs101(page)
    })

  test('holding ↓ across a page boundary at 30 ms: the focused row stays in view', async ({ page }) => {
    await openPaged(page, { delay: 30 })
    await enterGrid(page)
    for (const shown of ['200', '300']) {
      await page.keyboard.press('End')
      await expect(page.getByText(`Showing ${shown} of 1,000`)).toBeVisible()
    }
    await settled(page)
    expect(await focusedNumber(page)).toBe('200')
    const out: string[] = []
    // past row 300, where page 4 is read and page 1 leaves at the top
    for (let i = 0; i < 110; i++) {
      await page.keyboard.press('ArrowDown')
      const at = await focusedPlace(page)
      if (!at.inView) out.push(`press ${String(i + 1)}: row ${String(at.n)} at ${String(at.top)} px`)
    }
    await settled(page)
    await page.waitForTimeout(500)
    await settled(page)
    const end = await focusedPlace(page)
    expect(out, 'the focused row out of view').toEqual([])
    expect(end.inView, `the focused row is ${String(end.top)} px from the region's top`).toBe(true)
    // the boundary was crossed: page 4 came and page 1 left (and nothing beyond)
    await firstLoadedIs101(page)
  })
})
