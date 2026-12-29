// [INV-33] [CAP-TXN-INLINE-EDIT] [CAP-TXN-KEYBOARD] The posting editor in real Chromium and WebKit (S1058,
// A-transactions TS16; Part A "Amount with cost or price", Δ15 / Q4, R2-T12; board 3's C), on the gallery's table in
// cell mode with its five investment transactions first (`/dev/gallery/table?mode=cell&invest=1`: #1 sells 10 VTI
// {210.00 USD, 2024-01-03} @@ 2,300.00 USD). Keyboard only: Enter opens it on the Amount, the units typed show the
// new price of one unit as they are typed (Q4: the total stays), Tab walks every field and stays in the editor, Enter
// keeps the units only; ⌘E opens it from another cell of the line; Esc keeps nothing; a line booked as two lots says
// so. Axe with the editor open. "Last change" (`#change`) is the kept edit the page received.
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { shortcutKeys } from '../keys'
import { quietDevClient } from './devClient'

// the columns (aria-colindex): 1 the checkbox, 2 #, 3 Date, 4 Payee, 5 Narration, 6 Account, 7 Amount, 8 Currency
const PAYEE = 4
const AMOUNT = 7

async function openInvest(page: Page): Promise<void> {
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  await quietDevClient(page)
  await page.goto('/dev/gallery/table?blocks=20&mode=cell&invest=1')
  await expect(page.getByRole('grid', { name: 'Transactions' })).toBeVisible()
  const button = page.getByRole('button', { name: 'Columns', exact: true })
  await button.focus()
  await page.keyboard.press('Tab')
  await expect.poll(() => focusAt(page)).toEqual({ n: '1', line: 0, col: 1 })
}
/** What has focus: a cell (its block number, line and column), or the editor's field by its name. */
const focusAt = (page: Page) =>
  page.evaluate(() => {
    const el = document.activeElement
    const td = el?.closest('td')
    const body = el?.closest('tbody')
    const tr = el?.closest('tr')
    if (el == null || td == null || body == null || tr == null) {
      const named = el?.getAttribute('aria-labelledby')
      const label = el instanceof HTMLInputElement ? el.labels?.[0]?.textContent : null
      const name =
        named == null
          ? (el?.getAttribute('aria-label') ?? label)
          : named
              .split(' ')
              .map((id) => document.getElementById(id)?.textContent.trim() ?? '')
              .join(' ')
      // a button's own words, its key hint (aria-hidden) aside
      const own = el?.cloneNode(true) as Element | undefined
      own?.querySelectorAll('[aria-hidden="true"]').forEach((n) => {
        n.remove()
      })
      return { field: name?.trim() ?? own?.textContent.trim() ?? null }
    }
    const first: (Element | undefined)[] = [...(body.querySelector('tr')?.querySelectorAll('td') ?? [])]
    return {
      n: first[1]?.textContent.trim() ?? '',
      line: [...body.querySelectorAll('tr')].indexOf(tr),
      col: Number(td.getAttribute('aria-colindex')),
    }
  })
const right = async (page: Page, n: number) => {
  for (let i = 0; i < n; i++) await page.keyboard.press('ArrowRight')
}
const editor = (page: Page) => page.getByRole('dialog', { name: 'Posting: Assets:Broker:VTI' })
const change = (page: Page) => page.locator('#change')

test.describe('[INV-33] S1058: the posting editor, keyboard only', () => {
  test('Enter opens it; the price of one unit follows the units (Q4); Tab stays inside; Enter keeps the units', async ({
    page,
  }) => {
    await openInvest(page)
    await right(page, AMOUNT - 1)
    await expect.poll(() => focusAt(page)).toEqual({ n: '1', line: 0, col: AMOUNT })
    await page.keyboard.press('Enter')
    await expect(editor(page)).toBeVisible()
    await expect.poll(() => focusAt(page)).toEqual({ field: 'Units' })
    await expect(editor(page)).toContainText('Reads as: −10 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD')
    await expect(editor(page)).toContainText('≈ 230.00 USD each (not written)')
    await checkA11y(page)

    await page.keyboard.type('-5')
    await expect(editor(page)).toContainText('≈ 460.00 USD each (not written)')
    await expect(editor(page)).toContainText('Reads as: −5 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD')

    // Tab walks every field in board 3's order and stays in the editor
    const order: unknown[] = []
    for (let i = 0; i < 11; i++) {
      await page.keyboard.press('Tab')
      order.push(await focusAt(page))
    }
    expect(order).toEqual([
      { field: 'Commodity: VTI' },
      { field: 'Per unit {}' },
      { field: 'Cost Per unit' },
      { field: 'Cost currency: USD' },
      { field: 'Cost Date' },
      { field: 'Choose a date for Cost date' },
      { field: 'Cost Label' },
      { field: 'Total @@' },
      { field: 'Price Total' },
      { field: 'Price currency: USD' },
      { field: 'Cancel' },
    ])
    await page.keyboard.press('Tab')
    await expect.poll(() => focusAt(page)).toEqual({ field: 'Done' })
    await page.keyboard.press('Tab')
    await expect.poll(() => focusAt(page)).toEqual({ field: 'Units' })

    await page.keyboard.press('Enter')
    await expect(editor(page)).toBeHidden()
    await expect(change(page)).toHaveText('amount of v0 line 1: −5 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD')
    await expect.poll(() => focusAt(page)).toEqual({ n: '1', line: 1, col: AMOUNT })
    // the kept edit shows: the total stayed as written
    await expect(page.getByRole('row').filter({ hasText: 'Sell 10 VTI' }).first()).toContainText(
      '{210.00 USD, 2024-01-03} @@ 2,300.00 USD',
    )
  })

  test('⌘E opens it from another cell of the line; Esc keeps nothing; two lots say so', async ({ page }) => {
    await openInvest(page)
    const mod = (await shortcutKeys(page)).mod
    await right(page, PAYEE - 1)
    await page.keyboard.press(`${mod}+e`)
    await expect(editor(page)).toBeVisible()
    await page.keyboard.type('-1')
    await page.keyboard.press('Escape')
    await expect(editor(page)).toBeHidden()
    await expect(change(page)).toHaveText('none')
    await expect.poll(() => focusAt(page)).toEqual({ n: '1', line: 0, col: AMOUNT })

    // #4 sold from two lots: its written units are not known, the editor says so
    for (let i = 0; i < 7; i++) await page.keyboard.press('ArrowDown')
    await expect.poll(() => focusAt(page)).toEqual({ n: '4', line: 0, col: AMOUNT })
    await page.keyboard.press('Enter')
    await expect(page.getByRole('alert')).toHaveText(
      'This line was read as 2 rows, so its amount as written is not known here. Change it in the ledger file.',
    )
    await checkA11y(page)
    await page.keyboard.press('Escape')
    await expect(page.getByRole('alert')).toBeHidden()
    await expect(change(page)).toHaveText('none')
  })

  // --- fix round 1 (verifier round 1 and the finance red team, head da3ad30e)

  test('V1: 1,5 typed then a press outside keeps nothing; the editor stays with the box marked', async ({ page }) => {
    await openInvest(page)
    await right(page, AMOUNT - 1)
    await page.keyboard.press('Enter')
    await expect(editor(page)).toBeVisible()
    await page.keyboard.type('1,5')
    await page.mouse.click(5, 5)
    await expect(editor(page).getByRole('alert')).toHaveText('Correct the marked field first.')
    await expect(editor(page).getByRole('textbox', { name: 'Units' })).toHaveAttribute('aria-invalid', 'true')
    await expect.poll(() => focusAt(page)).toEqual({ field: 'Units' })
    await expect(change(page)).toHaveText('none')
    await page.keyboard.press('Escape')
    await expect(editor(page)).toBeHidden()
    await expect(change(page)).toHaveText('none')
  })

  test('V2: a cost date typed then a press outside is kept', async ({ page }) => {
    await openInvest(page)
    await right(page, AMOUNT - 1)
    await page.keyboard.press('Enter')
    await page.keyboard.type('-5')
    await editor(page).getByRole('textbox', { name: 'Cost Date' }).click()
    await page.keyboard.press('ControlOrMeta+a')
    await page.keyboard.type('2024-01-05')
    await page.mouse.click(5, 5)
    await expect(editor(page)).toBeHidden()
    await expect(change(page)).toHaveText('amount of v0 line 1: −5 VTI {210.00 USD, 2024-01-05} @@ 2,300.00 USD')
  })

  test('Alt+↓ opens the cost date’s calendar; Esc closes only it; the commodity list closes alone too', async ({
    page,
  }) => {
    await openInvest(page)
    await right(page, AMOUNT - 1)
    await page.keyboard.press('Enter')
    await editor(page).getByRole('textbox', { name: 'Cost Date' }).focus()
    await page.keyboard.press('Alt+ArrowDown')
    await expect(page.getByRole('dialog', { name: 'Choose a date for Cost date' })).toContainText('January 2024')
    await checkA11y(page)
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog', { name: 'Choose a date for Cost date' })).toBeHidden()
    await expect(editor(page)).toBeVisible()
    await expect.poll(() => focusAt(page)).toEqual({ field: 'Cost Date' })
    // the commodity list: Enter opens it, Esc closes only it, typing and Enter pick
    await editor(page).getByRole('button', { name: 'Commodity: VTI' }).focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('listbox', { name: 'Commodities' })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('listbox', { name: 'Commodities' })).toBeHidden()
    await expect(editor(page)).toBeVisible()
    await expect.poll(() => focusAt(page)).toEqual({ field: 'Commodity: VTI' })
    await page.keyboard.press('Enter')
    await page.keyboard.type('zen')
    await page.keyboard.press('Enter')
    await expect.poll(() => focusAt(page)).toEqual({ field: 'Commodity: ZEN-MULTIASSET-G' })
    await expect(editor(page)).toContainText('Reads as: −10 ZEN-MULTIASSET-G')
    await expect(change(page)).toHaveText('none')
  })

  test('the written cost and price on one line (1440 px); a split sale shows them once, as the whole line’s', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 1000 })
    await openInvest(page)
    const sale = page.getByText('{210.00 USD, 2024-01-03} @@ 2,300.00 USD', { exact: true })
    await expect(sale).toBeVisible()
    const box = await sale.boundingBox()
    const lineHeight = await sale.evaluate((el) => Number.parseFloat(getComputedStyle(el).lineHeight))
    expect(box?.height).toBeLessThanOrEqual(lineHeight + 1)
    // #4: −10 VTI {} @@ 2,300.00 USD booked as −4 and −6: once, marked, on the first lot's row
    await expect(page.getByText('whole line: {} @@ 2,300.00 USD', { exact: true })).toHaveCount(1)
    await expect(page.getByText('{} @@ 2,300.00 USD', { exact: true })).toHaveCount(0)
  })

  // --- fix round 2 (verifier round 2, head 9a5df53c)

  test('A13: with a box refused, a double click on another Amount cell neither replaces nor moves the edit', async ({
    page,
  }) => {
    await openInvest(page)
    await right(page, AMOUNT - 1)
    await page.keyboard.press('Enter')
    await expect(editor(page)).toBeVisible()
    await page.keyboard.type('1,5')
    // an Amount cell well below the editor's panel (the verifier's repro, round 2)
    await page.locator('td[aria-colindex="7"]').nth(14).dblclick()
    await expect(editor(page)).toBeVisible()
    await expect(page.getByRole('dialog')).toHaveCount(1)
    await expect(editor(page).getByRole('textbox', { name: 'Units' })).toHaveValue('1,5')
    await expect(change(page)).toHaveText('none')
    // the box fixed, Enter keeps #1's edit and moves down from its line
    await editor(page).getByRole('textbox', { name: 'Units' }).fill('-5')
    await editor(page).getByRole('textbox', { name: 'Units' }).press('Enter')
    await expect(change(page)).toHaveText('amount of v0 line 1: −5 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD')
    await expect.poll(() => focusAt(page)).toEqual({ n: '1', line: 1, col: AMOUNT })
  })
})
