// [INV-33] [CAP-TXN-GRID] [CAP-TXN-QUERY] [CAP-TXN-SELECT] The Transactions page in the built app against the real
// sidecar and the demo ledger, by the keyboard alone (S1045, A-transactions TS11; Part A "Screens and flows",
// "Keyboard map"; boards 1 and 9): ⌘3 opens it on Last 90 days with the demo's rows and the footer's exact totals
// (the real `transactions.list` and `transactions.totals`, so the contract between them is exercised end to end); the
// search finds an account name the payee and narration do not hold (R2-D9) and Enter moves on to the table; ⌘A
// selects the loaded rows and the selection line says so; Esc clears; ⌘F returns to the search. axe on the page.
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
  await expect(page.getByText(/^Totals for all [\d,]+ matching transactions, exact:/)).toBeVisible()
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
