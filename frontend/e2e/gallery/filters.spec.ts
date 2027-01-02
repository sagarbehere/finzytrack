// [INV-33] [INV-07] [CAP-TXN-QUERY] [CAP-TXN-DEEPLINK] [CAP-UI-DATE-PRESETS] The filter bar and the drill link in real
// Chromium and WebKit (S0227; A-transactions.md Part A "Filter bar", Part B B.1.6, B.1.7, B.1.11), on the gallery's
// filters page (`/dev/gallery/filters/…`: the paged table over the invented list server, with a web history, so the
// URL is the address bar's and Back and Forward are the browser's). Keyboard only. "Last read:" is the list input the
// invented server last received: each flow checks that the read sends exactly what the bar shows. The clock is an
// instant after midnight UTC and before it in the projects' zone (America/Los_Angeles): "today" is the zone's.
// Invented data only (INV-23).
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled, shortcutKeys } from '../keys'
import { quietDevClient } from './devClient'

const WS = '0123456789abcdef'
// 2026-12-05T03:00Z is 2026-12-04 19:00 in Los Angeles: today is 2026-12-04 there, while UTC says 2026-12-05
const NOW = Date.parse('2026-12-05T03:00:00Z')

async function open(page: Page, at: 'transactions' | 'dashboards', query = '', theme: 'light' | 'dark' = 'light') {
  await page.clock.setSystemTime(NOW) // the clock runs (BL-0398, as table.spec.ts)
  await quietDevClient(page)
  const sep = query === '' ? '?' : '&'
  await page.goto(`/dev/gallery/filters/w/${WS}/${at}${query}${sep}blocks=300&delay=60&theme=${theme}`)
  const heading = at === 'dashboards' ? 'Dashboards' : 'Transactions'
  await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible()
}
/** The list input the invented server last received (a read the cache answered is not received). */
const read = async (page: Page): Promise<Record<string, unknown>> => {
  const text = (await page.locator('#last-read').textContent()) ?? 'none'
  return text === 'none' ? {} : (JSON.parse(text) as Record<string, unknown>)
}
/** The list input of the rows on screen (the read's key). */
const shown = async (page: Page): Promise<Record<string, unknown>> =>
  JSON.parse((await page.locator('#list-input').textContent()) ?? '{}') as Record<string, unknown>
const url = (page: Page) => Object.fromEntries(new URL(page.url()).searchParams)
const search = (page: Page) => page.getByRole('searchbox', { name: 'Search payee, narration, memo and metadata' })
const chips = (page: Page) => page.getByRole('search', { name: 'Filters' }).locator('.bg-chip')

test.describe('[INV-33] the filter bar, keyboard only', () => {
  test('opens on the last 90 days of the zone’s today, and reads exactly that (INV-07)', async ({ page }) => {
    await open(page, 'transactions')
    await expect(page.getByRole('button', { name: 'Last 90 days (more periods)' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    await expect(page.getByRole('textbox', { name: 'From', exact: true })).toHaveValue('2026-09-06')
    await expect(page.getByRole('textbox', { name: 'To', exact: true })).toHaveValue('2026-12-04')
    await expect
      .poll(() => read(page))
      .toEqual({
        date_from: '2026-09-06',
        date_to: '2026-12-04',
        direction: 'desc',
        sort: 'date',
      })
  })

  test('/ from the table reaches the text field; typing is one Back step; Enter returns to the table', async ({
    page,
  }) => {
    await open(page, 'transactions', '?period=all')
    const keys = await shortcutKeys(page)
    await expect(page.getByText(/^Showing 100 of/)).toBeVisible()
    await page.getByRole('button', { name: 'Account filter' }).focus()
    await page.keyboard.press('Tab') // the grid
    await page.keyboard.press(`${keys.mod}+KeyF`) // S1027: ⌘F, the retired `/`'s place
    await expect(search(page)).toBeFocused()
    await page.keyboard.type('Mar', { delay: 20 })
    await page.waitForTimeout(400) // a pause: the first entry
    await page.keyboard.type('ket', { delay: 20 })
    await expect.poll(() => url(page)['search']).toBe('Market')
    await expect.poll(async () => (await read(page))['text']).toBe('Market')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('grid', { name: 'Transactions' }).locator(':focus')).toHaveCount(1)
    // one Back step undoes the whole search
    await page.keyboard.press(`${keys.mod}+[`)
    await expect.poll(() => url(page)['search']).toBeUndefined()
    await expect(search(page)).toHaveValue('')
    // the rows of the input without the search: from the cache, so the server receives nothing new
    await expect.poll(async () => (await shown(page))['text']).toBeUndefined()
  })

  test('a preset by keys; More by ↓ and Enter; Back and Forward step through them', async ({ page }) => {
    await open(page, 'transactions')
    const keys = await shortcutKeys(page)
    await page.getByRole('button', { name: 'This month' }).focus()
    await page.keyboard.press('Enter')
    await expect.poll(() => url(page)['period']).toBe('mtd')
    await expect(page.getByRole('textbox', { name: 'From', exact: true })).toHaveValue('2026-12-01')
    await expect(page.getByRole('textbox', { name: 'To', exact: true })).toHaveValue('2026-12-04')
    await expect.poll(() => read(page)).toMatchObject({ date_from: '2026-12-01', date_to: '2026-12-04' })
    await page.getByRole('button', { name: 'More periods' }).focus()
    await page.keyboard.press('Enter')
    await page.keyboard.press('ArrowDown') // Last quarter
    await page.keyboard.press('Enter')
    await expect.poll(() => url(page)['period']).toBe('lastQuarter')
    await expect(page.getByRole('button', { name: 'Last quarter (more periods)' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    await expect(page.getByRole('button', { name: 'Last quarter (more periods)' })).toBeFocused()
    await expect.poll(() => read(page)).toMatchObject({ date_from: '2026-07-01', date_to: '2026-09-30' })
    await page.keyboard.press(`${keys.mod}+[`)
    await expect.poll(() => url(page)['period']).toBe('mtd')
    await expect(page.getByRole('button', { name: 'This month' })).toHaveAttribute('aria-pressed', 'true')
    await expect.poll(() => shown(page)).toMatchObject({ date_from: '2026-12-01', date_to: '2026-12-04' })
    await page.keyboard.press(`${keys.mod}+]`)
    await expect.poll(() => url(page)['period']).toBe('lastQuarter')
  })

  test('"+ Filter" adds an amount by keys; × removes it by keys; the read follows each', async ({ page }) => {
    await open(page, 'transactions', '?period=all')
    await page.getByRole('button', { name: 'Filter', exact: true }).focus()
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('dialog', { name: 'Filter' }) // named by its button (Reka)
    await expect(dialog).toBeVisible()
    await dialog.getByRole('button', { name: 'Amount' }).focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('textbox', { name: 'More than' })).toBeFocused()
    await page.keyboard.type('-5')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('alert')).toHaveText('Write an amount like 50 or 12.50, with no sign or commas.')
    await page.keyboard.press('Backspace')
    await page.keyboard.press('Backspace')
    await page.keyboard.type('50.00')
    await page.keyboard.press('Enter')
    await expect(chips(page)).toHaveText(['Amount > 50.00 (either sign)'])
    await expect(page.getByRole('button', { name: 'Filter', exact: true })).toBeFocused()
    await expect.poll(async () => (await read(page))['amount_min']).toBe('50.00')
    await page.getByRole('button', { name: 'Remove filter: Amount > 50.00 (either sign)' }).focus()
    await page.keyboard.press('Enter')
    await expect(chips(page)).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Filter', exact: true })).toBeFocused()
    // back to an input read before: its rows come from the cache
    await expect.poll(async () => (await shown(page))['amount_min']).toBeUndefined()
  })

  test('a link with a value the page cannot read: one toast names it; the rest is read', async ({ page }) => {
    await open(page, 'transactions', '?dateFrom=2026-02-30&tag=household&currency=EUR')
    await expect(
      page.getByText('This link had a filter the page could not read: dateFrom. It was left out.'),
    ).toBeVisible()
    await expect(chips(page)).toHaveText(['Tag #household', 'Currency EUR'])
    await expect(page.getByRole('textbox', { name: 'From', exact: true })).toHaveValue('')
    await expect(page.getByRole('textbox', { name: 'To', exact: true })).toHaveValue('2026-12-04')
    await expect
      .poll(() => read(page))
      .toEqual({
        currency: 'EUR',
        date_to: '2026-12-04',
        direction: 'desc',
        sort: 'date',
        tag: 'household',
      })
    // the toast's entrance has ended before the harness's axe check. The text above is found first in the toasts'
    // live region; the toast itself is drawn about a second later, and WebKit's axe measured its card mid-fade, so
    // wait for the card to be drawn fully opaque (its own and its ancestors' opacity)
    const card = page.locator('[data-sonner-toast] .bg-card')
    await expect(card).toHaveCount(1)
    await expect
      .poll(() =>
        card.evaluate((el) => {
          let o = 1
          for (let e: Element | null = el; e !== null; e = e.parentElement) o *= Number(getComputedStyle(e).opacity)
          return o
        }),
      )
      .toBe(1)
    await settled(page)
  })
})

test.describe('[INV-33] the drill link and its chip', () => {
  test('a figure opens Transactions with its filters and the From chip; × keeps the filters; Back returns focus', async ({
    page,
  }) => {
    await open(page, 'dashboards')
    const keys = await shortcutKeys(page)
    await page.getByRole('link', { name: /^Groceries/ }).focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('heading', { name: 'Transactions', level: 1 })).toBeVisible()
    await expect(chips(page)).toHaveText([
      'From: Spending · Groceries',
      'Account: Expenses:Food:Groceries (and sub-accounts)',
    ])
    await expect(page.getByRole('textbox', { name: 'From', exact: true })).toHaveValue('2026-11-01')
    await expect(page.getByRole('textbox', { name: 'To', exact: true })).toHaveValue('2026-11-30')
    await expect
      .poll(() => read(page))
      .toEqual({
        account: 'Expenses:Food:Groceries',
        account_match: 'subtree',
        date_from: '2026-11-01',
        date_to: '2026-11-30',
        direction: 'desc',
        sort: 'date',
      })
    await page.getByRole('button', { name: 'Remove From: Spending · Groceries' }).focus()
    await page.keyboard.press('Enter')
    await expect(chips(page)).toHaveText(['Account: Expenses:Food:Groceries (and sub-accounts)'])
    await expect.poll(() => url(page)['from']).toBeUndefined()
    await expect(
      page.getByRole('button', { name: 'Remove filter: Account: Expenses:Food:Groceries (and sub-accounts)' }),
    ).toBeFocused()
    // two Back steps: the chip's removal, then the drill-down; focus returns to the figure (S0224)
    await page.keyboard.press(`${keys.mod}+[`)
    await expect(chips(page)).toHaveCount(2)
    await page.keyboard.press(`${keys.mod}+[`)
    await expect(page.getByRole('heading', { name: 'Dashboards', level: 1 })).toBeVisible()
    await expect(page.getByRole('link', { name: /^Groceries/ })).toBeFocused()
  })
})

for (const theme of ['light', 'dark'] as const)
  test(`axe: the bar with chips, More and "+ Filter" open, ${theme}`, async ({ page }) => {
    await open(page, 'transactions', '?period=lastMonth&tag=household&from=Net%20worth', theme)
    await settled(page)
    await checkA11y(page)
    await page.getByRole('button', { name: 'Last month (more periods)' }).click()
    await expect(page.getByRole('dialog', { name: 'Last month (more periods)' })).toBeVisible()
    await settled(page)
    await checkA11y(page)
    await page.keyboard.press('Escape')
    await page.getByRole('button', { name: 'Filter', exact: true }).click()
    await page.getByRole('dialog', { name: 'Filter' }).getByRole('button', { name: 'Documents' }).click()
    await settled(page)
    await checkA11y(page)
  })

test.describe('phone width (visual-language §16, EP-31; verifier V8)', () => {
  test.use({ viewport: { width: 360, height: 760 } })
  test('the bar wraps: nothing in it reaches past the window, and the page does not scroll sideways', async ({
    page,
  }) => {
    await open(
      page,
      'transactions',
      '?period=lastQuarter&tag=household&amountGreaterThan=50&amountLessThan=200&from=Spending%20%C2%B7%20Groceries%20November',
    )
    await settled(page)
    const fit = await page.evaluate(() => {
      const bar = document.querySelector('[role="search"]')
      const rights = [...(bar?.querySelectorAll('*') ?? [])].map((e) => e.getBoundingClientRect().right)
      return { right: Math.max(...rights), width: window.innerWidth }
    })
    expect(fit.right).toBeLessThanOrEqual(fit.width)
  })
})

// S0314 (A-accounts.md MR3; board 1): the date boxes by keyboard only
test.describe('[INV-33] [CAP-UI-DATE-PRESETS] a typed range, keyboard only', () => {
  const from = (page: Page) => page.getByRole('textbox', { name: 'From', exact: true })
  const to = (page: Page) => page.getByRole('textbox', { name: 'To', exact: true })
  const anyPressed = (page: Page) =>
    page.getByRole('group', { name: 'Period' }).locator('button[aria-pressed="true"]').count()

  test('Tab reaches From; a typed date makes a range (no segment pressed); the URL and the read follow', async ({
    page,
  }) => {
    await open(page, 'transactions')
    await page.getByRole('button', { name: 'Last 90 days (more periods)' }).focus()
    await page.keyboard.press('Tab')
    await expect(from(page)).toBeFocused()
    await page.keyboard.press('ControlOrMeta+a')
    await page.keyboard.type('2026-10-01', { delay: 10 })
    await page.keyboard.press('Tab') // leaves the box: the date counts
    await expect(page.getByRole('button', { name: 'Choose a date for From' })).toBeFocused()
    await expect.poll(() => url(page)).toMatchObject({ dateFrom: '2026-10-01', dateTo: '2026-12-04' })
    expect(await anyPressed(page)).toBe(0)
    await expect.poll(() => read(page)).toMatchObject({ date_from: '2026-10-01', date_to: '2026-12-04' })
    await checkA11y(page)
  })

  test('a date that is not one, or a To before the From, is said in place and changes nothing', async ({ page }) => {
    await open(page, 'transactions', '?period=ytd')
    await to(page).focus()
    await page.keyboard.press('ControlOrMeta+a')
    await page.keyboard.type('2025-12-31')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('alert')).toHaveText('To must be on or after From.')
    await expect(to(page)).toHaveAttribute('aria-invalid', 'true')
    await page.keyboard.press('ControlOrMeta+a')
    await page.keyboard.type('31/12/2026')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('alert')).toHaveText('Write the date as YYYY-MM-DD, for example 2026-01-31.')
    expect(url(page)['period']).toBe('ytd')
    await checkA11y(page)
  })

  test('the calendar by keyboard: open, an arrow to the next day, Enter picks it; focus back in the box', async ({
    page,
  }) => {
    await open(page, 'transactions', '?period=mtd')
    await page.getByRole('button', { name: 'Choose a date for From' }).focus()
    await page.keyboard.press('Enter')
    // the calendar's day grid (Reka's `application`), inside the popover named for the From box
    const calendar = page.getByRole('application')
    await expect(calendar).toBeVisible()
    // the grid opens on the box's date (2026-12-01) with focus on it
    await expect(page.locator('[data-reka-calendar-cell-trigger]:focus')).toHaveText('1')
    await page.keyboard.press('ArrowRight')
    await page.keyboard.press('Enter')
    await expect(from(page)).toHaveValue('2026-12-02')
    await expect(from(page)).toBeFocused()
    await expect.poll(() => url(page)).toMatchObject({ dateFrom: '2026-12-02', dateTo: '2026-12-04' })
    // Esc closes it with focus on its button
    await page.getByRole('button', { name: 'Choose a date for From' }).focus()
    await page.keyboard.press('Enter')
    await expect(calendar).toBeVisible()
    await checkA11y(page)
    await page.keyboard.press('Escape')
    await expect(calendar).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Choose a date for From' })).toBeFocused()
  })
})
