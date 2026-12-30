// [CAP-ACCT-TREE] [CAP-ACCT-FILTERS] [CAP-ACCT-DRILL] [INV-18] [INV-33] The Accounts page in real Chromium and WebKit
// (S0329; A-accounts.md Part A §1 "The Accounts page", "Keyboard maps", Flow 1; boards 1 and 11), on the gallery's
// accounts page (`/dev/gallery/accounts/w/<ws>/accounts`: the real page over the invented server, board 1's
// household; Transactions draws its heading). Keyboard only: Tab through the bar to the tree, → ← and type-ahead,
// Enter shows Transactions with the account and the period, Back returns focus to the row; `/` to the search, Enter
// back to the tree; Space on the toggle. The "incl." words open their list on a press, Esc closes it. axe in both
// themes (the harness also runs it at the end). Screenshots of board 1's states go to the run's output folder.
// S0337 (A-accounts UI1b): the reconciliation markers of board 1, their detail on a press and on keyboard focus (never
// on hover), the collapsed Bank's "Check fails · Checking", ⌥J, the ⋯ menu by Shift+F10, ⌥H, "+2 more" by a press
// and by ⌥E; screenshots of board 1's "Other states" for the board check.
// S2007 (A-accounts UI1c): the details panel by keyboard (⌥O, following the row, Tab in, Esc back, ⌥O closes), the ?
// list's ⌥O, axe with it open in both themes, and screenshots of board 2's states at 1440 px for the board check.
// Invented data only (INV-23).
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { shortcutKeys } from '../keys'
import { quietDevClient } from './devClient'

const WS = '0123456789abcdef'
const NOW = Date.parse('2026-12-11T10:00:00Z')
/** The verb the marker's words use, kept out of `fails:` literals (the switched-off-test check reads those as a vitest option). */
const FAILS = 'fails'

async function open(page: Page, query = '', theme: 'light' | 'dark' = 'light'): Promise<void> {
  await page.clock.setSystemTime(NOW)
  await quietDevClient(page)
  await page.goto(`/dev/gallery/accounts/w/${WS}/accounts?theme=${theme}${query}`)
  await expect(page.getByRole('treegrid', { name: 'Accounts' })).toBeVisible()
  await expect(row(page, 'Bank')).toContainText('16,852.40 EUR')
}
const names = (page: Page) => page.locator('tr.ft-line .ft-account > span:first-child').allTextContents()
const row = (page: Page, name: string) =>
  page
    .locator('tr.ft-line')
    .filter({ has: page.locator('.ft-account > span:first-child', { hasText: new RegExp(`^${name}$`) }) })
const url = (page: Page) => Object.fromEntries(new URL(page.url()).searchParams)

test.use({ viewport: { width: 1280, height: 1400 } })

test('board 1: the header line, the roots in the kinds’ order, and the cells’ words', async ({ page }, info) => {
  await open(page)
  await expect(
    page.getByText('Balances at the end of 2026-12-11 · Income and expenses from 2026-01-01 to 2026-12-11'),
  ).toBeVisible()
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
  await expect(row(page, 'Bank')).toContainText('incl. 5.00 EUR on Bank itself, 12.40 EUR in 1 closed account')
  await expect(row(page, 'Brokerage')).toContainText('+2 more')
  await expect(row(page, 'India')).toContainText('22,93,687.30 INR')
  await expect(page.getByText('Show closed accounts (1)')).toBeVisible()
  await page.screenshot({ path: info.outputPath('accounts-board1.png'), fullPage: true })
  await checkA11y(page)
})

test('[INV-33] keyboard only: the bar, the tree’s keys, Enter to Transactions, Back to the row', async ({ page }) => {
  await open(page)
  await page.getByRole('heading', { name: 'Accounts', level: 1 }).focus()
  // Tab through the bar: the period, the search field, the toggle, the help; then the tree's link-buttons and Columns
  const stops: string[] = []
  for (let i = 0; i < 16; i += 1) {
    await page.keyboard.press('Tab')
    const name = await page.evaluate(() => {
      const el = document.activeElement
      return el === null ? '' : (el.getAttribute('aria-label') ?? el.textContent).trim().slice(0, 40)
    })
    stops.push(name)
    if (await page.locator('tr.ft-line :focus, tr.ft-line:focus').count()) break
  }
  expect(stops.slice(0, 4)).toEqual(['All time', 'Year to date', 'This month', 'More periods'])
  expect(stops).toContain('Find an account by its name or account n') // the first 40 characters
  expect(stops).toContain('About these balances')
  expect(stops).toContain('Expand all')
  // in the tree: Assets is the first row; ↓ to Bank, → opens it, → goes to Checking
  await expect(page.locator(':focus')).toContainText('Assets')
  await page.keyboard.press('ArrowDown')
  await expect(page.locator(':focus')).toContainText('Bank')
  await page.keyboard.press('ArrowRight')
  await expect(row(page, 'Bank')).toHaveAttribute('aria-expanded', 'true')
  await page.keyboard.press('ArrowRight')
  await expect(page.locator(':focus')).toContainText('Checking')
  await expect(row(page, 'Checking')).toContainText('6,835.00 EUR · incl. −45.00 EUR pending')
  // Enter: Transactions with the account and its sub-accounts up to the as-of day
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Transactions', level: 1 })).toBeVisible()
  expect(url(page)).toEqual({ account: 'Assets:Bank:Checking', dateTo: '2026-12-11', from: 'Accounts' })
  await page.goBack()
  await expect(page.locator(':focus')).toContainText('Checking')
  // type-ahead: S goes to Savings
  await page.keyboard.press('s')
  await expect(page.locator(':focus')).toContainText('Savings')
  // ⌘F to the search (S1027: the retired `/`'s place), a bank id, Enter back to the tree
  await page.keyboard.press(`${(await shortcutKeys(page)).mod}+KeyF`)
  await page.keyboard.type('de99')
  await expect.poll(() => names(page)).toEqual(['Assets', 'Bank', 'Savings'])
  expect(url(page)['search']).toBe('de99')
  // Enter in the field: back to the tree, on the row that was active (still drawn: the search found it)
  await page.keyboard.press('Enter')
  await expect(page.locator(':focus')).toContainText('Savings')
})

test('[INV-33] keyboard only: ⌥I lists what a balance includes, Esc gives focus back to the row; the ? list names both', async ({
  page,
}, info) => {
  // S0329 fix round 1 (V2, V7, V8): the "incl." list by keyboard, focus back on the row, Enter's words as board 11
  await open(page)
  await page.getByRole('heading', { name: 'Accounts', level: 1 }).focus()
  await row(page, 'Assets').locator('[role="gridcell"]').first().click()
  await page.keyboard.press('ArrowDown')
  await expect(page.locator(':focus')).toContainText('Bank')
  await page.keyboard.press('Alt+KeyI')
  const list = page.getByText('Counted in Bank but not on its rows')
  await expect(list).toBeVisible()
  await expect(page.getByText('Assets:Bank:OldSavings')).toBeVisible()
  await page.screenshot({ path: info.outputPath('accounts-incl-by-key.png') })
  await page.keyboard.press('Escape')
  await expect(list).toHaveCount(0)
  // focus is the row's (its Tab stop), so the tree's keys go on: ↓ goes to the next row
  await expect(page.locator(':focus')).toHaveAttribute('role', 'gridcell')
  await expect(page.locator(':focus')).toContainText('Bank')
  await page.keyboard.press('ArrowDown')
  await expect(page.locator(':focus')).toContainText('Brokerage')
  // the ? list: Enter shows Transactions (board 11) and ⌥I is listed
  await page.keyboard.press('?')
  const keys = page.getByRole('dialog')
  await expect(keys).toContainText('Show Transactions')
  await expect(keys).toContainText('Show what the balance includes')
  expect(await keys.innerText()).not.toMatch(/Open the row\s*Enter/)
})

test('board 1’s collapsed Assets says Bank’s own postings and the closed money (MR4-25)', async ({ page }, info) => {
  await open(page)
  await row(page, 'Assets').locator('.ft-tree-toggle').click()
  await expect(row(page, 'Assets')).toContainText('incl. 5.00 EUR on Bank itself, 12.40 EUR in 1 closed account')
  await page.screenshot({ path: info.outputPath('accounts-assets-collapsed.png') })
})

test('the toggle by Space shows the closed account with its date; the note leaves its parent', async ({ page }) => {
  await open(page)
  await page.getByRole('checkbox', { name: 'Show closed accounts (1)' }).focus()
  await page.keyboard.press('Space')
  await expect.poll(() => url(page)['closed']).toBe('shown')
  await row(page, 'Bank').locator('.ft-tree-toggle').click()
  await expect(row(page, 'OldSavings')).toContainText('Closed 2025-06-30')
  await expect(row(page, 'Bank')).not.toContainText('closed account')
  await checkA11y(page)
})

test('the "incl." words open their list on a press; Esc closes it; Show closed accounts from it', async ({
  page,
}, info) => {
  await open(page)
  await row(page, 'Bank').locator('.ft-incl').click()
  const list = page.getByText('Counted in Bank but not on its rows')
  await expect(list).toBeVisible()
  await expect(page.getByText('Assets:Bank:OldSavings')).toBeVisible()
  await expect(page.getByText('closed 2025-06-30')).toBeVisible()
  await page.screenshot({ path: info.outputPath('accounts-incl-list.png') })
  await checkA11y(page)
  await page.keyboard.press('Escape')
  await expect(list).toHaveCount(0)
  await row(page, 'Bank').locator('.ft-incl').click()
  await page.getByRole('button', { name: 'Show closed accounts' }).click()
  await expect.poll(() => url(page)['closed']).toBe('shown')
})

test('the help opens on a press, not on hover; the search’s closed-only state (board 11)', async ({ page }, info) => {
  await open(page)
  const help = page.getByRole('button', { name: 'About these balances' })
  await help.click()
  await expect(page.getByText('The totals do not add to zero', { exact: false })).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByRole('searchbox', { name: 'Find an account by its name or account number' }).fill('oldsav')
  await expect(page.getByText('No open account matches.')).toBeVisible()
  await expect(page.getByText('1 closed account does.')).toBeVisible()
  await page.screenshot({ path: info.outputPath('accounts-closed-only-match.png') })
  await page.getByRole('button', { name: 'Show it' }).click()
  await expect.poll(() => names(page)).toEqual(['Assets', 'Bank', 'OldSavings'])
})

test('axe in the dark theme', async ({ page }, info) => {
  await open(page, '', 'dark')
  await page.screenshot({ path: info.outputPath('accounts-board1-dark.png'), fullPage: true })
  await checkA11y(page)
})

// --- S0337: the reconciliation marker (A-accounts UI1b; board 1) ------------------------------------------------------

const marker = (page: Page, name: string) => row(page, name).locator('.ft-marker')
const detail = (page: Page) => page.locator('.ft-marker-detail')

test('board 1’s markers ✕, ✓ and ○ on their rows; the collapsed Bank says Check fails · Checking', async ({
  page,
}, info) => {
  await open(page)
  await expect(marker(page, 'Bank')).toHaveText('Check fails · Checking')
  await expect(marker(page, 'Brokerage')).toHaveAttribute('aria-label', 'Not reconciled yet')
  await expect(marker(page, 'Card')).toHaveAttribute('aria-label', 'Reconciled')
  await expect(marker(page, 'Cash')).toHaveCount(0)
  await page.screenshot({ path: info.outputPath('accounts-markers-bank-collapsed.png'), fullPage: true })
  await row(page, 'Bank').locator('.ft-tree-toggle').click()
  await row(page, 'India').locator('.ft-tree-toggle').click()
  await expect(marker(page, 'Checking')).toHaveText('Check fails')
  await expect(marker(page, 'Bank')).toHaveCount(0)
  await expect(marker(page, 'FD')).toHaveAttribute('aria-label', 'Not reconciled yet')
  await page.screenshot({ path: info.outputPath('accounts-markers-board1.png'), fullPage: true })
  await checkA11y(page)
})

test('a press on a marker opens its detail; a hover opens nothing (MR2-4)', async ({ page }, info) => {
  await open(page)
  await row(page, 'Bank').locator('.ft-tree-toggle').click()
  await marker(page, 'Checking').hover()
  await page.waitForTimeout(300)
  await expect(detail(page)).toHaveCount(0)
  await marker(page, 'Checking').click()
  await expect(detail(page)).toContainText(
    `The check at the end of 2026-11-30 ${FAILS}: to agree, your ledger needs +157.00 EUR. Last agreed at the end of 2026-10-31.`,
  )
  await expect(page.getByRole('heading', { name: 'Accounts', level: 1 })).toBeVisible() // the row did not open
  await page.screenshot({ path: info.outputPath('accounts-marker-detail-fails.png') })
  await page.keyboard.press('Escape')
  await expect(detail(page)).toHaveCount(0)
  await expect(page.locator(':focus')).toHaveAttribute('role', 'gridcell') // the row, not the marker (no Tab stop)
  await expect(page.locator(':focus')).toContainText('Checking')
  await marker(page, 'Brokerage').click()
  await expect(detail(page)).toContainText('VTI: no check')
  await page.screenshot({ path: info.outputPath('accounts-marker-detail-brokerage.png') })
  await checkA11y(page)
})

test('[INV-33] keyboard only: focus shows a marker’s detail, ⌥J goes to Checking, Shift+F10 and ⌥H, ⌥E and Esc', async ({
  page,
}, info) => {
  await open(page)
  await row(page, 'Liabilities').locator('[role="gridcell"]').first().click()
  await expect(detail(page)).toHaveCount(0) // a pointer press shows nothing
  await page.keyboard.press('ArrowDown')
  await expect(page.locator(':focus')).toContainText('Card')
  await expect(detail(page)).toContainText('Reconciled through 2026-11-30 · 4 not yet checked since')
  await page.screenshot({ path: info.outputPath('accounts-marker-detail-by-focus.png') })
  await page.keyboard.press('ArrowDown')
  await expect(detail(page)).toHaveCount(0) // Equity has no marker
  // ⌥J: Bank opens, Checking takes focus with its detail
  await page.keyboard.press('Alt+KeyJ')
  await expect(page.locator(':focus')).toContainText('Checking')
  await expect(row(page, 'Bank')).toHaveAttribute('aria-expanded', 'true')
  await expect(detail(page)).toContainText('The check at the end of 2026-11-30 fails')
  await page.keyboard.press('Alt+KeyJ')
  await expect(page.getByText('No other account needs you.')).toBeVisible()
  // ⌥E on Brokerage: every commodity; Esc gives focus back to the row
  await page.keyboard.press('ArrowUp')
  await page.keyboard.press('ArrowUp')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  await expect(page.locator(':focus')).toContainText('Brokerage')
  await page.keyboard.press('Alt+KeyE')
  const list = page.locator('.ft-more-list')
  await expect(list).toContainText('ZEN-MULTIASSET-G')
  await expect(list).toContainText('12.345')
  await page.screenshot({ path: info.outputPath('accounts-breakdown.png') })
  await page.keyboard.press('Escape')
  await expect(list).toHaveCount(0)
  await expect(page.locator(':focus')).toContainText('Brokerage')
  // Shift+F10: the row's menu
  await page.keyboard.press('Shift+F10')
  const menu = page.getByRole('menu')
  await expect(menu.getByRole('menuitem')).toHaveText([/Show Transactions/, /Details/, /Show Activity/])
  await page.screenshot({ path: info.outputPath('accounts-row-menu.png') })
  await page.keyboard.press('Escape')
  await expect(page.locator(':focus')).toContainText('Brokerage')
  // the ? list names ⌥J, ⌥H and ⌥E under "Accounts", ⌥J in board 11's words (fix round 1: V7, BL-0633)
  await page.keyboard.press('?')
  const keys = page.getByRole('dialog').getByRole('region', { name: 'Accounts' })
  await expect(keys).toContainText('Next account that needs you: a failing check')
  await expect(keys).toContainText('Show Activity')
  await expect(keys).toContainText('Show every commodity of the balance')
  await expect(page.getByRole('dialog').getByRole('region', { name: 'This table' })).toHaveCount(0)
  await page.keyboard.press('Escape')
  // ⌥H: Activity for the account and its sub-accounts
  await page.keyboard.press('Alt+KeyH')
  await expect.poll(() => new URL(page.url()).pathname).toMatch(/\/activity$/)
  expect(url(page)).toEqual({ account: 'Assets:Brokerage' })
  // fix round 1, V8: the menu's item chosen by keyboard (Shift+F10, ↓, Enter) does the same
  await page.goBack()
  await expect(page.locator(':focus')).toContainText('Brokerage')
  await page.keyboard.press('Shift+F10')
  await expect(menu).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown') // past Details (S2007)
  await expect(menu.getByRole('menuitem', { name: /Show Activity/ })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect.poll(() => new URL(page.url()).pathname).toMatch(/\/activity$/)
  expect(url(page)).toEqual({ account: 'Assets:Brokerage' })
})

// S0337 fix round 1, V8: a right-click opens the row's menu (by a pointer, the menu takes focus and no item is
// chosen yet); a press on Show Transactions opens them
test('a right-click on a row opens its ⋯ menu; a press on Show Transactions opens them', async ({ page }) => {
  await open(page)
  await row(page, 'Bank').locator('.ft-tree-toggle').click()
  await row(page, 'Checking').locator('[role="gridcell"]').nth(1).click({ button: 'right' })
  const menu = page.getByRole('menu')
  await expect(menu.getByRole('menuitem')).toHaveText([/Show Transactions/, /Details/, /Show Activity/])
  await menu.getByRole('menuitem', { name: /Show Transactions/ }).click()
  await expect.poll(() => new URL(page.url()).pathname).toMatch(/\/transactions$/)
  expect(url(page)['account']).toBe('Assets:Bank:Checking')
})

// S0337 fix round 1, V4 (board 1: the ⋯ beside the balance, nothing hidden): on the selected row the ⋯ never
// covers the Balance cell's words
test('the ⋯ on the selected row covers none of the balance’s words (board 1)', async ({ page }, info) => {
  await open(page)
  await row(page, 'Bank').locator('.ft-tree-toggle').click()
  for (const name of ['Checking', 'Bank', 'Brokerage']) {
    await row(page, name).locator('[role="gridcell"]').nth(1).click()
    await page.mouse.move(5, 5)
    const button = row(page, name).locator('.ft-row-actions button')
    await expect(button).toBeVisible()
    const b = await button.boundingBox()
    // the union of the Balance cell's text boxes (its words, not its padding)
    const words = await row(page, name)
      .locator('[role="gridcell"]')
      .nth(1)
      .evaluate((cell) => {
        const r = document.createRange()
        r.selectNodeContents(cell)
        const box = r.getBoundingClientRect()
        return { left: box.left, right: box.right, top: box.top, bottom: box.bottom }
      })
    if (b === null) throw new Error('no ⋯ box')
    const overlaps = b.x < words.right && b.x + b.width > words.left && b.y < words.bottom && b.y + b.height > words.top
    expect(overlaps, `${name}: ⋯ at ${String(b.x)}, words end at ${String(words.right)}`).toBe(false)
  }
  await page.screenshot({ path: info.outputPath('accounts-row-actions-beside-balance.png'), fullPage: true })
})

test('[CAP-ACCT-BREAKDOWN] "+2 more" opens every commodity on a press (board 1, "+2 more on Brokerage, opened")', async ({
  page,
}, info) => {
  await open(page)
  await row(page, 'Brokerage').locator('.ft-more').click()
  const list = page.locator('.ft-more-list')
  await expect(list).toContainText('Assets:Brokerage')
  await expect(list.locator('tbody tr')).toHaveCount(4)
  await expect(page.getByRole('textbox', { name: 'Find a commodity' })).toBeFocused()
  await page.screenshot({ path: info.outputPath('accounts-breakdown-press.png') })
  // parity 6.2-6.5: a press on Balance sorts by it, again the other way; a search with no match says so
  await list.getByRole('button', { name: 'Balance' }).click()
  await expect(list.locator('tbody td:first-child')).toHaveText(['VTI', 'ZEN-MULTIASSET-G', 'VOO', 'USD'])
  await expect(list.locator('th[aria-sort="ascending"]')).toContainText('Balance')
  await list.getByRole('button', { name: /Balance/ }).click()
  await expect(list.locator('tbody td:first-child')).toHaveText(['USD', 'VOO', 'ZEN-MULTIASSET-G', 'VTI'])
  await page.getByRole('textbox', { name: 'Find a commodity' }).fill('zzz')
  await expect(list).toContainText('No commodity matches.')
  await checkA11y(page)
})

// --- S2007: the details panel (board 2) --------------------------------------------------------------------------------
const panel = (page: Page) => page.locator('section[aria-labelledby]')

test.describe('the details panel at 1440 px (board 2)', () => {
  test.use({ viewport: { width: 1440, height: 1400 } })

  test('[INV-33] keyboard only: ⌥O opens it on the row, it follows ↓, Tab enters it, Esc back to the row, ⌥O closes it', async ({
    page,
  }, info) => {
    await open(page)
    await row(page, 'Assets').locator('[role="gridcell"]').first().click()
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowRight')
    await page.keyboard.press('ArrowRight')
    await expect(page.locator(':focus')).toContainText('Checking')
    await page.keyboard.press('Alt+KeyO')
    await expect(panel(page).getByRole('heading', { level: 2 })).toHaveText('Assets:Bank:Checking')
    await expect(panel(page)).toContainText('298 transactions, 2019-01-02 to 2026-11-29')
    await expect(panel(page)).toContainText('Show all 14')
    await expect(panel(page)).toContainText('The ledger’s default (STRICT)')
    await expect(page.locator(':focus')).toContainText('Checking') // focus stays on the row
    await page.screenshot({ path: info.outputPath('accounts-details-checking.png'), fullPage: true })
    // it follows the row
    await page.keyboard.press('ArrowDown')
    await expect(page.locator(':focus')).toContainText('Savings')
    await expect(panel(page).getByRole('heading', { level: 2 })).toHaveText('Assets:Bank:Savings')
    // Tab enters it: its first stop is the × (the disabled actions are no stops)
    await page.keyboard.press('Tab')
    await expect(page.locator(':focus')).toHaveAttribute('aria-label', 'Close the details panel')
    const stops: string[] = []
    for (let i = 0; i < 6; i += 1) {
      await page.keyboard.press('Tab')
      stops.push(((await page.locator(':focus').textContent()) ?? '').trim())
      if (stops.at(-1) === 'Show Activity') break
    }
    expect(stops.at(-2)).toBe('Show Transactions')
    // Esc: focus back to the row; the panel stays
    await page.keyboard.press('Escape')
    await expect(page.locator(':focus')).toContainText('Savings')
    await expect(panel(page)).toBeVisible()
    // ⌥O closes it; focus on the row
    await page.keyboard.press('Alt+KeyO')
    await expect(panel(page)).toHaveCount(0)
    await expect(page.locator(':focus')).toContainText('Savings')
    // the ? list names ⌥O in board 11's words
    await page.keyboard.press('?')
    await expect(page.getByRole('dialog').getByRole('region', { name: 'Accounts' })).toContainText('Details panel')
    await page.keyboard.press('Escape')
  })

  test('board 2’s states: the fixed deposit, the parent’s Includes lines, an unknown value; axe in both themes', async ({
    page,
  }, info) => {
    await open(page)
    await row(page, 'India').locator('.ft-tree-toggle').click()
    await row(page, 'FD').locator('[role="gridcell"]').first().click()
    await page.keyboard.press('Alt+KeyO')
    await expect(panel(page)).toContainText('CD or fixed deposit')
    await expect(panel(page)).toContainText('Never reconciled')
    await checkA11y(page)
    await page.screenshot({ path: info.outputPath('accounts-details-fd.png'), fullPage: true })
    await page.keyboard.press('ArrowDown')
    await expect(panel(page)).toContainText('fd (not one of Finzytrack’s values)')
    await expect(panel(page)).toContainText('2027-03-31 (not used for this account)')
    await page.screenshot({ path: info.outputPath('accounts-details-unknown-value.png'), fullPage: true })
    await row(page, 'Bank').locator('[role="gridcell"]').first().click()
    await expect(panel(page)).toContainText('Includes 5.00 EUR posted to Assets:Bank itself.')
    await expect(panel(page)).toContainText('Includes 12.40 EUR in 1 closed account: Assets:Bank:OldSavings.')
    await page.screenshot({ path: info.outputPath('accounts-details-parent.png'), fullPage: true })
    await panel(page).getByRole('button', { name: 'Show closed accounts' }).click()
    await expect(page.getByRole('checkbox', { name: /Show closed accounts/ })).toBeChecked()
    await expect(panel(page)).not.toContainText('closed account:')
  })

  test('the panel in the dark theme (axe)', async ({ page }, info) => {
    await open(page, '', 'dark')
    await row(page, 'Bank').locator('.ft-tree-toggle').click()
    await row(page, 'Checking').locator('[role="gridcell"]').first().click()
    await page.keyboard.press('Alt+KeyO')
    await expect(panel(page)).toContainText('Your check says')
    await checkA11y(page)
    await page.screenshot({ path: info.outputPath('accounts-details-checking-dark.png'), fullPage: true })
  })
})
