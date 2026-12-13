// [CAP-ACCT-TREE] [INV-18] [INV-33] The DataTable's tree rows in real Chromium and WebKit (S0312; A-accounts.md B.7
// "Shared", B.10 UI0a; board 1), on the gallery's tree page (`/dev/gallery/tree`, invented accounts): a treegrid of the
// shown rows (the roots expanded one level), a chevron press opens and closes a row, Expand all and Collapse all, the
// expansion kept across a reload (the workspace's store), a 5,000-account branch drawn near the view only, no row pinned
// while scrolling, and axe on the treegrid in both themes (the harness also runs it at the end).
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { quietDevClient } from './devClient'

async function openTree(page: Page, query = ''): Promise<void> {
  // the table's tests let the clock run (Vue's listener timestamps under a frozen clock; see table.spec.ts)
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  await quietDevClient(page)
  await page.goto(`/dev/gallery/tree${query}`)
  await expect(page.getByRole('treegrid', { name: 'Accounts' })).toBeVisible()
}

/** The shown rows' names, in order. */
const names = (page: Page) => page.locator('tr.ft-line .ft-account').allTextContents()
const row = (page: Page, name: string) =>
  page.locator('tr.ft-line').filter({ has: page.getByText(name, { exact: true }) })

// tall enough for board 1's whole tree (the table draws only the rows near the view)
test.use({ viewport: { width: 1280, height: 1600 } })

test('the roots open one level; a chevron press opens and closes a row; the row carries its state', async ({
  page,
}) => {
  await openTree(page)
  expect(await names(page)).toEqual([
    'Assets',
    'Bank',
    'Brokerage',
    'Cash',
    'India',
    'Liabilities',
    'Card',
    'Equity',
    'Adjustments',
    'Opening-Balances',
    'Income',
    'Interest',
    'Salary',
    'Expenses',
    'Bank-Fees',
    'Food',
    'Health',
    'Housing',
    'Shopping',
  ])
  const bank = row(page, 'Bank').first()
  await expect(bank).toHaveAttribute('aria-level', '2')
  await expect(bank).toHaveAttribute('aria-expanded', 'false')
  await bank.locator('.ft-tree-toggle').click()
  await expect(bank).toHaveAttribute('aria-expanded', 'true')
  await expect(row(page, 'Checking')).toHaveAttribute('aria-level', '3')
  await expect(row(page, 'Checking')).not.toHaveAttribute('aria-expanded', /./)
  // the chevron's row is the focused one
  await expect(page.locator(':focus')).toHaveText(/Bank/)
  await bank.locator('.ft-tree-toggle').click()
  await expect(row(page, 'Checking')).toHaveCount(0)
  await checkA11y(page)
})

test('the expansion is kept across a reload (per table and workspace); Expand all and Collapse all', async ({
  page,
}) => {
  await openTree(page)
  await row(page, 'Bank').first().locator('.ft-tree-toggle').click()
  await row(page, 'Equity').locator('.ft-tree-toggle').click()
  await expect(row(page, 'Adjustments')).toHaveCount(0)
  await page.reload()
  await expect(page.getByRole('treegrid', { name: 'Accounts' })).toBeVisible()
  await expect(row(page, 'Checking')).toHaveCount(1)
  await expect(row(page, 'Adjustments')).toHaveCount(0)
  await page.getByRole('button', { name: 'Collapse all' }).click()
  expect(await names(page)).toEqual(['Assets', 'Liabilities', 'Equity', 'Income', 'Expenses'])
  await page.getByRole('button', { name: 'Expand all' }).click()
  await expect(row(page, 'Groceries')).toHaveCount(1)
  await expect(row(page, 'FD')).toHaveCount(2)
})

test('a 5,000-account branch: only the rows near the view are drawn; no row is pinned while scrolling', async ({
  page,
}) => {
  await openTree(page, '?rows=5000')
  const region = page.getByRole('region', { name: 'Accounts' })
  await region.evaluate((el) => {
    el.scrollBy(0, 10_000)
  })
  await row(page, 'Spread').locator('.ft-tree-toggle').click()
  await expect(row(page, 'Item-00001')).toHaveCount(1)
  const drawn = await page.locator('tr.ft-line').count()
  expect(drawn).toBeLessThan(100)
  await region.evaluate((el) => {
    el.scrollBy(0, 400_000)
  })
  await expect(row(page, 'Item-05000')).toHaveCount(1)
  // the first root scrolled away with the rest (MR2-9: no pinned root row)
  await expect(row(page, 'Assets')).toHaveCount(0)
  expect(await page.locator('tr.ft-line').count()).toBeLessThan(100)
})

test('axe on the treegrid, dark theme', async ({ page }) => {
  await openTree(page, '?theme=dark')
  await row(page, 'Bank').first().locator('.ft-tree-toggle').click()
  await checkA11y(page)
})

// S0313 (A-accounts.md "Keyboard maps", B.10 UI0b): the tree by keyboard only
test('[INV-33] keyboard only: Tab in, → ← open, close and move, `*`, ⇧← and type-ahead', async ({ page }) => {
  await openTree(page)
  const focused = () => page.locator(':focus').locator('xpath=ancestor-or-self::tr[1]').locator('.ft-account')
  // the toolbar's two buttons, then the table's one Tab stop (its first row)
  await page.getByRole('button', { name: 'Collapse all' }).focus()
  await page.keyboard.press('Tab')
  await page.keyboard.press('Tab')
  await expect(focused()).toHaveText('Assets')
  await page.keyboard.press('ArrowDown')
  await expect(focused()).toHaveText('Bank')
  await page.keyboard.press('ArrowRight')
  await expect(row(page, 'Bank').first()).toHaveAttribute('aria-expanded', 'true')
  await page.keyboard.press('ArrowRight')
  await expect(focused()).toHaveText('Checking')
  await page.keyboard.press('ArrowLeft')
  await expect(focused()).toHaveText('Bank')
  await page.keyboard.press('ArrowLeft')
  await expect(row(page, 'Checking')).toHaveCount(0)
  // type-ahead: the next row starting with c, then the next
  await page.keyboard.press('c')
  await expect(focused()).toHaveText('Cash')
  await page.keyboard.press('c')
  await expect(focused()).toHaveText('Card')
  // `*` on Cash's sibling row opens Bank and India (Cash's siblings with children)
  await page.keyboard.press('ArrowUp')
  await page.keyboard.press('ArrowUp')
  await expect(focused()).toHaveText('India')
  await page.keyboard.press('*')
  await expect(row(page, 'Bank').first()).toHaveAttribute('aria-expanded', 'true')
  await expect(row(page, 'India')).toHaveAttribute('aria-expanded', 'true')
  await page.keyboard.press('Shift+ArrowLeft')
  expect(await names(page)).toEqual(['Assets', 'Liabilities', 'Equity', 'Income', 'Expenses'])
  await expect(focused()).toHaveText('Assets')
  await checkA11y(page)
})
