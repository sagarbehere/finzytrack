// [INV-33] [INV-22] [CAP-TXN-INLINE-EDIT] [CAP-TXN-DELETE] [CAP-TXN-MODIFIED] [CAP-TXN-SAVE] Editing on the Transactions
// page in the built app against the real sidecar and the demo ledger, by the keyboard alone (S1067, A-transactions
// TS19a; boards 3, 4, 9; BL-1165's page-level checks in Chromium and WebKit): a payee typed in its cell and kept with
// Enter is one step (the bottom bar); Show changes draws the old payee struck through over the new with R2-D34's words;
// ⌘⌫ marks the focused transaction deleted ("will be deleted when you save"), ⌥K keeps it, ⌘Z takes back the Keep and
// then the Delete; ⌘S from an open cell keeps its edit first and saves; while the save runs the sent row's cells take
// no edit ("This row is being saved."); the demo is not a test copy and `txn.batch` is not promoted (Δ6), so the save
// says "Not saved." and the row edits again. The propose is held back a moment by the test (`page.route`) so the
// locked row can be tried; nothing else is stood in for. This spec writes the demo's kept draft (`ownRun`).
// Stated limit: a save that lands cannot happen on the demo, so the focus and selection after a landed save and the
// "Last save" line are checked over the real page against an invented sidecar (`pageSave.test.ts`).
import type { Locator, Page } from '@playwright/test'

import { checkA11y, expect, test } from './harness/fixtures'
import { shortcutKeys } from './keys'

test.use({ ownRun: true })

async function openTransactions(page: Page): Promise<void> {
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Dashboards')
  const { mod } = await shortcutKeys(page)
  await page.keyboard.press(`${mod}+3`)
  await expect(page).toHaveURL(/\/w\/[0-9a-f]{16}\/transactions$/)
  await expect(page.getByRole('grid', { name: 'Transactions' })).toBeVisible()
}

/** Moves the grid's focus, by the arrow keys alone, to the column headed `header` on the focused row. */
async function toColumn(page: Page, grid: Locator, header: string): Promise<void> {
  const index = await grid
    .getByRole('columnheader', { name: new RegExp(`^${header}`) })
    .first()
    .getAttribute('aria-colindex')
  for (let i = 0; i < 20; i += 1) {
    const at = await page.evaluate(() => document.activeElement?.getAttribute('aria-colindex') ?? null)
    if (at === index) return
    await page.keyboard.press(Number(at ?? '0') < Number(index) ? 'ArrowRight' : 'ArrowLeft')
  }
  throw new Error(`could not reach the ${header} column`)
}

test('[INV-33] [CAP-TXN-INLINE-EDIT] a payee edited by keyboard, Show changes, Delete, Keep, ⌘Z, ⌘S from a cell and the locked row', async ({
  page,
  problems,
}) => {
  await openTransactions(page)
  const { mod } = await shortcutKeys(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  const bar = page.getByRole('region', { name: /^Draft:/ })
  // into the table: its one Tab stop (the grid keeps one, B.1.5)
  await grid.locator('[tabindex="0"]').first().focus()
  await expect(grid.locator(':focus')).toHaveCount(1)
  await toColumn(page, grid, 'Payee')
  const before = ((await page.evaluate(() => document.activeElement?.textContent)) ?? '').trim()

  // a typed character starts the edit, Enter keeps it: one step
  await page.keyboard.type('E2E Deli')
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('1 step')
  await expect(bar).toContainText('1 transaction changed · nothing is saved yet')
  await expect(grid.getByText('E2E Deli').first()).toBeVisible()
  await checkA11y(page)

  // Show changes: the old payee struck through over the new, and said both ways (R2-D34)
  const toggle = bar.getByRole('button', { name: 'Show changes' })
  await toggle.focus()
  await page.keyboard.press('Enter')
  await expect(toggle).toHaveAttribute('aria-pressed', 'true')
  await expect(grid.getByText(`Payee: E2E Deli, was ${before}`)).toHaveCount(1)
  await checkA11y(page)
  await page.keyboard.press('Enter')
  await expect(toggle).toHaveAttribute('aria-pressed', 'false')

  // the second row: ⌘⌫ marks it deleted, ⌥K keeps it, ⌘Z takes the Keep back, ⌘Z the Delete
  await grid.locator('[tabindex="0"]').first().focus()
  await toColumn(page, grid, 'Payee')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press(`${mod}+Backspace`)
  await expect(grid.getByText('will be deleted when you save')).toHaveCount(1)
  await expect(bar).toContainText('2 steps')
  await page.keyboard.press('Alt+KeyK')
  await expect(grid.getByText('will be deleted when you save')).toHaveCount(0)
  await page.keyboard.press(`${mod}+z`)
  await expect(grid.getByText('will be deleted when you save')).toHaveCount(1)
  await page.keyboard.press(`${mod}+z`)
  await expect(grid.getByText('will be deleted when you save')).toHaveCount(0)
  await expect(bar).toContainText('1 step')

  // back to the first row's payee: an edit left open, then ⌘S from it (R2-T8: the edit is kept first)
  await page.keyboard.press('ArrowUp')
  // the propose is held back a moment, so the row being saved can be tried
  let releaseProposal: (() => void) | null = null
  await page.route('**/ops/transactions.propose_changes', async (route) => {
    await new Promise<void>((resolve) => {
      releaseProposal = resolve
    })
    await route.fallback()
  })
  await page.keyboard.press('Enter')
  await page.keyboard.press('End')
  await page.keyboard.type(' Two')
  await page.keyboard.press(`${mod}+s`)
  await expect(bar).toContainText('2 steps')
  await expect.poll(() => releaseProposal !== null).toBe(true)
  // the sent row takes no edit while the save runs (BL-1165)
  await page.keyboard.type('x')
  await expect(page.getByText('This row is being saved.').first()).toBeVisible()
  await expect(grid.locator('input')).toHaveCount(0)
  ;(releaseProposal as (() => void) | null)?.()
  await expect(page.getByText(/Not saved/).first()).toBeVisible({ timeout: 30_000 })
  await page.unroute('**/ops/transactions.propose_changes')
  const dialog = page.getByRole('dialog')
  if ((await dialog.count()) > 0) {
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
  }
  await expect(bar).not.toContainText('Checking the last save')
  await expect(bar).toContainText('2 steps')
  // unlocked again: the row edits
  await grid.locator('[tabindex="0"]').focus()
  await toColumn(page, grid, 'Payee')
  await page.keyboard.press('F2')
  await expect(grid.locator('input')).toHaveCount(1)
  await page.keyboard.press('Escape')
  // the refusal is the only error the flow meets (the apply's 403, UNPROMOTED_MUTATOR_ON_REAL_LEDGER)
  expect(problems.filter((p) => !p.includes('/ops/changes.apply') && !p.includes('403'))).toEqual([])
  problems.length = 0

  // leave the demo's draft as it was: Discard…, Tab, Enter
  await bar.getByRole('button', { name: /^Discard/ }).focus()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await expect(bar).toHaveCount(0)
  await checkA11y(page)
})
