// [INV-33] [CAP-TXN-INLINE-EDIT] [CAP-TXN-KEYBOARD] The posting editor in real Chromium and WebKit (S1058,
// A-transactions TS16; Part A "Amount with cost or price", Δ15 / Q4, R2-T12; board 3's C), on the gallery's table in
// cell mode with its four investment transactions first (`/dev/gallery/table?mode=cell&invest=1`: #1 sells 10 VTI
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
        named == null ? (el?.getAttribute('aria-label') ?? label) : document.getElementById(named)?.textContent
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
      { field: 'Per unit' },
      { field: 'Cost currency: USD' },
      { field: 'Date' },
      { field: 'Choose a date for Cost date' },
      { field: 'Label' },
      { field: 'Total @@' },
      { field: 'Total' },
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
      'This line was booked as 2 lots, so its amount as written is not known here. Change it in the ledger file.',
    )
    await checkA11y(page)
    await page.keyboard.press('Escape')
    await expect(page.getByRole('alert')).toBeHidden()
    await expect(change(page)).toHaveText('none')
  })
})
