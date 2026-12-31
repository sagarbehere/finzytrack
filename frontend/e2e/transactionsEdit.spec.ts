// [INV-33] [INV-22] [CAP-TXN-INLINE-EDIT] [CAP-TXN-DELETE] [CAP-TXN-MODIFIED] [CAP-TXN-SAVE] Editing on the Transactions
// page in the built app against the real sidecar and the demo ledger, by the keyboard alone (S1067, A-transactions
// TS19a; boards 3, 4, 9; BL-1165's page-level checks in Chromium and WebKit): a payee typed in its cell and kept with
// Enter is one step (the bottom bar); Show changes draws the old payee struck through over the new with R2-D34's words;
// ⌘⌫ marks the focused transaction deleted ("will be deleted when you save"), ⌥K keeps it, ⌘Z takes back the Keep and
// then the Delete; ⌘S from an open cell keeps its edit first and saves; while the save runs the sent row's cells take
// no edit ("This row is being saved."); the demo is not a test copy and `txn.batch` is not promoted (Δ6), so the save
// says "Not saved." and the row edits again; ⌥A opens "Add posting" with the transaction's currency, and Shift+F10's
// "Remove posting" removes a line (fix round 1, V2, V3). The propose is held back a moment by the test (`page.route`) so the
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
  // the settle has freed the sent steps (fix round 1, V4: wait for that state, not for time): the bar's step list
  // offers every step's Undo again, none "This row is being saved."
  await bar.getByRole('button', { name: '2 steps' }).focus()
  await page.keyboard.press('Enter')
  const steps = page.getByRole('dialog', { name: 'Steps' })
  await expect(steps.getByRole('button', { name: /^Undo / })).toHaveCount(2)
  await expect(steps.locator('[aria-disabled="true"]')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(steps).toHaveCount(0)
  // unlocked again: the row edits
  await grid.locator('[tabindex="0"]').focus()
  await toColumn(page, grid, 'Payee')
  await page.keyboard.press('F2')
  await expect(grid.locator('input')).toHaveCount(1)
  await page.keyboard.press('Escape')
  // the refusal is the only error the flow meets (the apply's 403, UNPROMOTED_MUTATOR_ON_REAL_LEDGER)
  expect(problems.filter((p) => !p.includes('/ops/changes.apply') && !p.includes('403'))).toEqual([])
  problems.length = 0

  // ⌥A on the focused row: "Add posting", the transaction's currency already chosen (S.5; fix round 1, V2), Esc
  await expect(grid.locator('input')).toHaveCount(0)
  // its Currency field reads the ledger's commodities: Esc waits for that answer (closing sooner cancels the read)
  const commodities = page.waitForResponse((r) => r.url().includes('/ops/commodities.list'))
  await page.keyboard.press('Alt+KeyA')
  const add = page.getByRole('dialog', { name: 'Add posting' })
  await expect(add).toBeVisible()
  await expect(add.getByRole('button', { name: /^Currency: [A-Z]/ })).toBeVisible()
  await commodities
  await page.keyboard.press('Escape')
  await expect(add).toHaveCount(0)
  // Shift+F10 on the row's second line, then "Remove posting": one more step (V3)
  await toColumn(page, grid, 'Account')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Shift+F10')
  const remove = page.getByRole('menuitem', { name: /^Remove posting/ })
  await expect(remove).toBeVisible()
  await remove.focus()
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('3 steps')

  // leave the demo's draft as it was: Discard…, Tab, Enter
  await bar.getByRole('button', { name: /^Discard/ }).focus()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await expect(bar).toHaveCount(0)
  await checkA11y(page)
})

test('[INV-22] [CAP-TXN-INLINE-EDIT] S1074: the posting editor asks the server at Done and Enter, which alone refuses (BL-1178)', async ({
  page,
}) => {
  await openTransactions(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  const bar = page.getByRole('region', { name: /^Draft:/ })
  await grid.locator('[tabindex="0"]').first().focus()
  await toColumn(page, grid, 'Amount')
  const editor = page.getByRole('dialog', { name: /^Posting: / })
  // the first line whose amount is written once opens the editor (a line booked as lots says so instead)
  for (let i = 0; i < 12; i += 1) {
    await page.keyboard.press('Enter')
    if ((await editor.count()) > 0 && (await editor.getByRole('radio', { name: 'Per unit @' }).count()) > 0) break
    await page.keyboard.press('Escape')
    await page.keyboard.press('ArrowDown')
  }
  await expect(editor).toBeVisible()
  // a negative price: Beancount would not read it as asked, which the server (the engine's read-back) says
  await editor.getByRole('radio', { name: 'Per unit @' }).focus()
  await page.keyboard.press('Space')
  await expect(editor.getByRole('radio', { name: 'Per unit @' })).toBeChecked()
  await page.keyboard.press('Tab')
  await page.keyboard.type('-2')
  await page.keyboard.press('Tab')
  await page.keyboard.type('USD')
  await expect(page.getByRole('option', { name: /USD/ }).first()).toBeVisible() // the list read, USD highlighted
  await page.keyboard.press('Enter')
  await expect(editor.getByRole('button', { name: 'Price currency: USD' })).toBeFocused()
  await editor.getByRole('button', { name: /^Done/ }).click()
  await expect(editor.getByRole('alert')).toHaveText(/^Beancount would not read this as the change asked for/)
  await expect(editor).toBeVisible()
  await expect(bar).toHaveCount(0) // nothing kept
  // the same price made positive: the server plans it, and the edit is one step
  const price = editor.getByRole('textbox', { name: 'Price Per unit' })
  await price.focus()
  await price.fill('2')
  await page.keyboard.press('Enter')
  await expect(editor).toHaveCount(0)
  await expect(bar).toContainText('1 step')

  // leave the demo's draft as it was: Discard…, Tab, Enter
  await bar.getByRole('button', { name: /^Discard/ }).focus()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await expect(bar).toHaveCount(0)
})

// --- S1074 fix round 1 (RT1-1, V1; RT1-2) -----------------------------------------------------------------------------

/** Moves the harness's frozen clock on (S1074 fix round 1, RT1-2). Vue runs a second listener of one key press only when
 * it was attached before the press (`_vts`, the first listener's `Date.now()`), so under a clock frozen since the
 * editor opened the editor's form never sees a key pressed in a field that has a listener of its own (a MoneyInput):
 * a test artefact, which a moving clock (the app's own) never shows. */
async function clockOn(page: Page): Promise<void> {
  // eslint-disable-next-line no-restricted-syntax -- INV-07 is the app's "today": this reads the harness's frozen clock to move it on
  const now = await page.evaluate(() => Date.now())
  await page.clock.setFixedTime(new Date(now + 1000))
}

/** Opens the posting editor on the focused row's first line whose amount is written once (from the Amount column). */
async function openPosting(page: Page, grid: Locator, editor: Locator): Promise<void> {
  await toColumn(page, grid, 'Amount')
  for (let i = 0; i < 12; i += 1) {
    await page.keyboard.press('Enter')
    await clockOn(page)
    if ((await editor.count()) > 0 && (await editor.getByRole('radio', { name: 'Per unit @' }).count()) > 0) return
    await page.keyboard.press('Escape')
    await page.keyboard.press('ArrowDown')
  }
  throw new Error('no posting editor')
}
/** A per-unit price of `value` USD on the open editor's posting, by the keyboard. */
async function priceOf(page: Page, editor: Locator, value: string): Promise<void> {
  const radio = editor.getByRole('radio', { name: 'Per unit @' })
  if (await radio.isChecked()) {
    await editor.getByRole('textbox', { name: 'Price Per unit' }).fill(value)
    return
  }
  await radio.focus()
  await page.keyboard.press('Space')
  await page.keyboard.press('Tab')
  await page.keyboard.type(value)
  await page.keyboard.press('Tab')
  await page.keyboard.type('USD')
  await expect(page.getByRole('option', { name: /USD/ }).first()).toBeVisible()
  await page.keyboard.press('Enter') // picks the currency
  await expect(editor.getByRole('button', { name: 'Price currency: USD' })).toBeFocused()
  await editor.getByRole('textbox', { name: 'Price Per unit' }).focus() // so Enter keeps
}
/** The ops the page sends, in order, with each staged step's action kinds. */
function opsOf(page: Page): string[] {
  const seen: string[] = []
  page.on('request', (r) => {
    const op = r.url().split('/ops/')[1]?.split('?')[0]
    if (op === undefined || !op.startsWith('transactions.')) return
    if (op !== 'transactions.drafts.stage') seen.push(op)
    else {
      const body = (r.postDataJSON() ?? {}) as { append?: { action: { kind: string } }[] }
      seen.push(`stage:${(body.append ?? []).map((a) => a.action.kind).join(',')}`)
    }
  })
  return seen
}
/** Discards the demo's draft for the next test: once a review's plan was let go and the steps unlocked (until then
 * Discard keeps the sent steps), "Discard the draft?" and its Discard. */
async function discardDraft(page: Page, bar: Locator): Promise<void> {
  const ask = page.getByRole('alertdialog', { name: 'Discard the draft?' })
  await expect(async () => {
    await bar.getByRole('button', { name: /^Discard/ }).click()
    await expect(ask).toBeVisible({ timeout: 1000 })
  }).toPass({ timeout: 30_000 })
  await ask.getByRole('button', { name: /^Discard/ }).click()
  await expect(bar).toHaveCount(0)
}

for (const sameRow of [false, true])
  test(`[INV-22] S1074 fix round 1: Save pressed while the server checks keeps the edit first (${sameRow ? 'the same row' : 'another row'})`, async ({
    page,
  }) => {
    const ops = opsOf(page)
    await page.setViewportSize({ width: 1600, height: 1500 }) // the bar's Save clear of the editor's panel
    await openTransactions(page)
    const grid = page.getByRole('grid', { name: 'Transactions' })
    const bar = page.getByRole('region', { name: /^Draft:/ })
    const editor = page.getByRole('dialog', { name: /^Posting: / })
    await grid.locator('[tabindex="0"]').first().focus()
    await openPosting(page, grid, editor)
    await priceOf(page, editor, '2')
    await page.keyboard.press('Enter') // a first step: the bar and its Save
    await expect(editor).toHaveCount(0)
    await expect(bar).toContainText('1 step')
    // the check held back a moment, so the press on Save comes while it runs
    await page.route('**/ops/transactions.check_steps', async (route) => {
      await new Promise((r) => setTimeout(r, 1500))
      await route.fallback()
    })
    if (!sameRow) await page.keyboard.press('ArrowDown')
    await openPosting(page, grid, editor)
    await priceOf(page, editor, '3')
    await bar.getByRole('button', { name: /^Save/ }).click()
    await expect(editor).toHaveCount(0)
    await expect.poll(() => ops.includes('transactions.propose_changes'), { timeout: 15_000 }).toBe(true)
    // the edit is a step before the propose, never lost to "This row is being saved."
    const propose = ops.indexOf('transactions.propose_changes')
    expect(ops.slice(0, propose).filter((o) => o === 'stage:posting')).toHaveLength(2)
    await expect(page.getByText('This row is being saved.')).toHaveCount(0)
    // a price leaves the transaction unbalanced: the review asks first (ADR-0067); it is left, nothing saved
    const review = page.getByRole('dialog', { name: 'Review before saving' })
    await expect(review).toBeVisible({ timeout: 30_000 })
    await page.keyboard.press('Escape')
    await expect(review).toHaveCount(0)
    await expect(bar).toContainText('2 steps')
    // the review's plan is let go first (the steps unlock), then the draft is discarded, for the next test
    await expect(bar.getByRole('button', { name: /^Save/ })).toBeEnabled({ timeout: 30_000 })
    await expect(page.getByText('This row is being saved.')).toHaveCount(0)
    await discardDraft(page, bar)
    await page.reload()
    await expect(grid).toBeVisible()
    await expect(bar).toHaveCount(0)
  })

for (const box of ['Units', 'Price Per unit'])
  test(`[INV-33] S1074 fix round 1: Esc in ${box} cancels the posting editor, during a check too, and the answer keeps nothing`, async ({
    page,
  }) => {
    const ops = opsOf(page)
    await page.setViewportSize({ width: 1600, height: 1500 }) // the bar's Save clear of the editor's panel
    await openTransactions(page)
    const grid = page.getByRole('grid', { name: 'Transactions' })
    const bar = page.getByRole('region', { name: /^Draft:/ })
    const editor = page.getByRole('dialog', { name: /^Posting: / })
    await grid.locator('[tabindex="0"]').first().focus()
    await openPosting(page, grid, editor)
    await priceOf(page, editor, '2')
    await page.keyboard.press('Enter')
    await expect(bar).toContainText('1 step')
    // Esc with focus in the box, no check: the editor closes, nothing kept
    await page.keyboard.press('ArrowUp') // back to the line with the price (Enter moved down)
    await openPosting(page, grid, editor)
    const field = editor.getByRole('textbox', { name: box })
    await field.fill(box === 'Units' ? '-9' : '7')
    await field.focus()
    await page.keyboard.press('Escape')
    await expect(editor).toHaveCount(0)
    // Esc while the check runs: the editor closes, and the answer, when it comes, keeps nothing
    await page.route('**/ops/transactions.check_steps', async (route) => {
      await new Promise((r) => setTimeout(r, 1500))
      await route.fallback()
    })
    await openPosting(page, grid, editor)
    await editor.getByRole('textbox', { name: box }).fill(box === 'Units' ? '-9' : '7')
    await editor.getByRole('textbox', { name: box }).focus()
    await page.keyboard.press('Enter')
    await expect(editor.getByText('Checking…')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(editor).toHaveCount(0)
    await expect.poll(() => ops.filter((o) => o === 'transactions.check_steps').length).toBe(2)
    await page.waitForTimeout(500) // the answer has come
    expect(ops.filter((o) => o.startsWith('stage:'))).toEqual(['stage:posting'])
    await expect(bar).toContainText('1 step')
    await discardDraft(page, bar)
  })
