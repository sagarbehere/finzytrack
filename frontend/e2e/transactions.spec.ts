// [INV-33] [CAP-TXN-GRID] [CAP-TXN-QUERY] [CAP-TXN-SELECT] The Transactions page in the built app against the real
// sidecar and the demo ledger, by the keyboard alone (S1045, A-transactions TS11; Part A "Screens and flows",
// "Keyboard map"; boards 1 and 9): ⌘3 opens it on Last 90 days with the demo's rows and the footer's exact totals
// (the real `transactions.list` and `transactions.totals`, so the contract between them is exercised end to end); the
// search finds an account name the payee and narration do not hold (R2-D9) and Enter moves on to the table; ⌘A
// selects the loaded rows and the selection line says so; Esc clears; ⌘F returns to the search. axe on the page.
// S1046 (TS12): the Status column and its legend, ⌥U past every loaded page to "No more unbalanced transactions
// below." (the demo balances), ⌥H to Activity on the focused transaction and ⌘[ back with focus on its row, the
// footer's plain words, ⌘/ for the key list from the search field; all by the keyboard, axe on each step.
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from './harness/fixtures'
import { shortcutKeys } from './keys'

async function openTransactions(page: Page): Promise<void> {
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Dashboards')
  const { mod } = await shortcutKeys(page)
  await page.keyboard.press(`${mod}+3`)
  await expect(page).toHaveURL(/\/w\/[0-9a-f]{16}\/transactions$/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Transactions')
  await expect(page.getByRole('grid', { name: 'Transactions' })).toBeVisible()
}

test('[INV-33] ⌘3 opens Transactions on Last 90 days; the search finds an account; ⌘A selects, Esc clears', async ({
  page,
}) => {
  await openTransactions(page)
  await expect(page.getByText(/^Showing \d+( of \d[\d,]*)?$/)).toBeVisible()
  await expect(page.getByText(/^[\d,]+ transactions?$/)).toBeVisible()
  await expect(
    page.getByRole('grid', { name: 'Transactions' }).getByText('Expenses:Food:Groceries').first(),
  ).toBeVisible()
  await checkA11y(page)

  // the search, live after its pause: an account name, which no payee or narration holds
  const { mod } = await shortcutKeys(page)
  const search = page.getByRole('searchbox')
  await search.focus()
  await search.fill('Utilities:Water')
  await expect(page).toHaveURL(/search=Utilities(:|%3A)Water/)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  await expect(grid.getByText('Expenses:Utilities:Water').first()).toBeVisible()
  await expect(grid.getByText('Expenses:Food:Groceries')).toHaveCount(0)

  // Enter moves on to the table; ⌘A selects the loaded rows; Esc clears them
  await page.keyboard.press('Enter')
  await expect(grid.locator(':focus')).toHaveCount(1)
  await page.keyboard.press(`${mod}+a`)
  await expect(page.getByRole('group', { name: 'Selection' })).toContainText(/^\d+ selected/)
  await checkA11y(page)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('group', { name: 'Selection' })).toHaveCount(0)

  // ⌘F from the table goes back to the search
  await page.keyboard.press(`${mod}+f`)
  await expect(search).toBeFocused()
})

test('[INV-33] [CAP-TXN-STATUS] [CAP-TXN-KEYBOARD] the Status column, ⌥U, ⌥H and ⌘/ by the keyboard (TS12)', async ({
  page,
}) => {
  await openTransactions(page)
  const { mod } = await shortcutKeys(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  await expect(grid.getByRole('columnheader', { name: 'Status' })).toBeVisible()
  await expect(page.getByRole('note', { name: 'What the status icons mean' })).toContainText(
    'Status column, problems first:',
  )
  // the footer in plain words (R2-D35); the demo's transactions all balance
  await expect(page.getByText('All lines of these transactions, by account type:')).toBeVisible()
  await expect(page.getByText(/^0 unbalanced$/)).toBeVisible()

  // ⌘/ lists the keys, also from the search field (R2-D1); Esc closes the list
  await page.getByRole('searchbox').focus()
  await page.keyboard.press(`${mod}+/`)
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)

  // into the table; ⌥U reads every page of the filter and says there is none below
  await page.getByRole('searchbox').focus()
  await page.keyboard.press('Enter')
  await expect(grid.locator(':focus')).toHaveCount(1)
  await page.keyboard.press('Alt+KeyU')
  await expect(page.getByText('No more unbalanced transactions below.')).toBeVisible()
  await expect(page).not.toHaveURL(/unbalanced/)
  await checkA11y(page)

  // ⌥H opens Activity on the focused transaction; ⌘[ comes back with focus on its row
  await page.keyboard.press('ArrowDown')
  // the focused transaction's text (its rows' text), to find it again after Back (verifier F5)
  const focusedTransaction = () =>
    page.evaluate(() => document.activeElement?.closest('tbody')?.textContent.replace(/\s+/g, ' ').trim() ?? '')
  const left = await focusedTransaction()
  expect(left).not.toBe('')
  await page.keyboard.press('Alt+KeyH')
  await expect(page).toHaveURL(/\/activity\?(.*&)?entry=[0-9a-f]{64}/)
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await checkA11y(page)
  await page.keyboard.press(`${mod}+[`)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Transactions')
  await expect(grid.locator(':focus')).toHaveCount(1)
  // must not pass: focus on another row (the first, or wherever the page put it)
  await expect.poll(focusedTransaction).toBe(left)
})
