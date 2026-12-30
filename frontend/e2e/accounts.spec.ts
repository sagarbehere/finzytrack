// [INV-33] [CAP-ACCT-TREE] [CAP-ACCT-DRILL] The Accounts page in the built app against the real sidecar and the demo
// ledger, by the keyboard alone (S0329; A-accounts.md Part A §1 "The Accounts page", Flow 1): ⌘4 opens it on Year to
// date; the roots are drawn in the kinds' order with their figures (the real `accounts.list` parents and segments and
// `accounts.balances` figures, so the contract between them is exercised end to end); Tab reaches the tree; ↓ and →
// open Assets' Bank; Enter on Checking shows Transactions with the account and its sub-accounts up to the as-of day;
// Back returns focus to the row. axe on the page. The filled states, the search, the toggle and the "incl." list are
// the gallery flow's (`e2e/gallery/accountsPage.spec.ts`: the demo ledger has no closed account).
// S2007 (A-accounts UI1c): ⌥O on Checking opens the details panel from the real `accounts.get`, `metadata.vocabulary`
// and `transactions.list` (the contracts end to end: every answer decoded, no failed request); Esc gives focus back
// to the row, ⌥O closes it.
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from './harness/fixtures'
import { shortcutKeys, tabInto, tabTo } from './keys'

async function openAccounts(page: Page): Promise<void> {
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Dashboards')
  const { mod } = await shortcutKeys(page)
  await page.keyboard.press(`${mod}+4`)
  await expect(page).toHaveURL(/\/w\/[0-9a-f]{16}\/accounts$/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Accounts')
  await expect(page.getByRole('treegrid', { name: 'Accounts' })).toBeVisible()
  // S2008 (BL-2009): the treegrid is drawn while the accounts are still read, with no row and so no Tab stop in it;
  // Tab then passes it into the sidebar. Its one Tab stop, in a drawn row, is what a keyboard user tabs to.
  await expect(page.locator('tr.ft-line [tabindex="0"]')).toHaveCount(1)
}
const names = (page: Page) => page.locator('tr.ft-line .ft-account > span:first-child').allTextContents()
const row = (page: Page, name: string) =>
  page.locator('tr.ft-line').filter({
    has: page.locator('.ft-account > span:first-child', { hasText: new RegExp(`^${name}$`) }),
  })

test('[INV-33] ⌘4 draws the demo’s tree with its figures; Enter on Checking shows its transactions', async ({
  page,
}) => {
  await openAccounts(page)
  await expect(
    page.getByText(/^Balances at the end of \d{4}-\d{2}-\d{2} · Income and expenses from \d{4}-01-01 to/),
  ).toBeVisible()
  await expect(row(page, 'Bank')).toContainText(/\d USD/)
  const roots = (await names(page)).filter((n) => ['Assets', 'Liabilities', 'Equity', 'Income', 'Expenses'].includes(n))
  expect(roots[0]).toBe('Assets')
  const KINDS = ['Assets', 'Liabilities', 'Equity', 'Income', 'Expenses']
  expect(roots).toEqual([...roots].sort((a, b) => KINDS.indexOf(a) - KINDS.indexOf(b)))
  await checkA11y(page)

  // keyboard: into the tree (its one Tab stop), ↓ to Bank, → opens it, → to its first child
  await page.getByRole('heading', { level: 1 }).focus()
  await tabTo(page, 'Collapse all')
  await tabInto(page, page.locator('tr.ft-line'), 6)
  await expect(page.locator(':focus')).toContainText('Assets')
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('ArrowRight')
  await expect(page.locator(':focus')).toContainText('Bank')
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('ArrowRight')
  await expect(page.locator(':focus')).toContainText('Checking')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/transactions\?/)
  const query = Object.fromEntries(new URL(page.url()).searchParams)
  expect(query['account']).toBe('Assets:Bank:Checking')
  expect(query['dateTo']).toMatch(/^\d{4}-\d{2}-\d{2}$/)
  expect(query['dateFrom']).toBeUndefined()
  await page.goBack()
  await expect(page.locator(':focus')).toContainText('Checking')
})

test('[INV-33] [CAP-ACCT-DRAWER] ⌥O on Checking opens its details panel from the real reads; Esc back to the row', async ({
  page,
}) => {
  await openAccounts(page)
  await page.getByRole('heading', { level: 1 }).focus()
  await tabTo(page, 'Collapse all')
  await tabInto(page, page.locator('tr.ft-line'), 6)
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('ArrowRight')
  await expect(page.locator(':focus')).toContainText('Checking')
  await page.keyboard.press('Alt+KeyO')
  const panel = page.locator('section[aria-labelledby]')
  await expect(panel.getByRole('heading', { level: 2 })).toHaveText('Assets:Bank:Checking')
  await expect(panel).toContainText(/Assets · open since \d{4}-\d{2}-\d{2}/)
  await expect(panel).toContainText(/\d+ transactions?, /)
  await expect(panel).toContainText('Allowed currencies')
  await expect(panel).toContainText('Booking method')
  await expect(panel.getByRole('button', { name: 'Show Transactions' })).toBeVisible()
  await checkA11y(page)
  await panel.getByRole('button', { name: 'Show Activity' }).focus()
  await page.keyboard.press('Escape')
  await expect(page.locator(':focus')).toContainText('Checking')
  await page.keyboard.press('Alt+KeyO')
  await expect(panel).toHaveCount(0)
})
