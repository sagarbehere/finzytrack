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
// "Last save" line are checked over the real page against an invented sidecar (`pageSave.test.ts`). S1073: the Date
// cell's editor and R2-D11's line (the second test).
import type { Locator, Page } from '@playwright/test'

import { checkA11y, expect, test } from './harness/fixtures'
import { apiForward } from './harness/policy'
import { shortcutKeys } from './keys'

test.use({ ownRun: true })

/** The calls of the ops below sent and not yet answered, by page (S1074 fix round 4): `discardDraft` waits for the
 * stages (F3), and a posting edit is kept once the editor's commodity list was answered (closing the editor earlier
 * ends that read, which the harness counts as a failed request); S1078 fix round 2: `discardDraft` reloads only when
 * no settle the page sent is unanswered (a reload ends it, a failed request to the harness); S1078's landing: nor a
 * `transactions.of_targets` read (a POST, which the harness never excuses; seen once in WebKit). */
const TRACKED = [
  'transactions.drafts.stage',
  'commodities.list',
  'transactions.drafts.settle',
  'transactions.of_targets',
] as const
const callsOut = new WeakMap<Page, Map<string, Set<unknown>>>()
function trackCalls(page: Page): void {
  if (callsOut.has(page)) return
  const out = new Map<string, Set<unknown>>(TRACKED.map((op) => [op, new Set()]))
  callsOut.set(page, out)
  const opOf = (url: string) => TRACKED.find((op) => url.includes(`/ops/${op}`))
  page.on('request', (r) => {
    const op = opOf(r.url())
    if (op !== undefined) out.get(op)?.add(r)
  })
  const done = (r: { url(): string }) => {
    const op = opOf(r.url())
    if (op !== undefined) out.get(op)?.delete(r)
  }
  page.on('requestfinished', done)
  page.on('requestfailed', done)
}
/** Waits until no call of `op` the page sent is unanswered. */
async function answered(page: Page, op: (typeof TRACKED)[number]): Promise<void> {
  await expect.poll(() => callsOut.get(page)?.get(op)?.size ?? 0, { timeout: 30_000 }).toBe(0)
}

async function openTransactions(page: Page): Promise<void> {
  trackCalls(page)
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

// S1073 (A-transactions TS19b; BL-1155, BL-1164): the Date cell's editor by the keyboard alone (DateField in the cell:
// typed ISO text, or Alt+↓'s calendar, a pick, then Enter), and R2-D11's line in the bar from the first edit of a
// ledger row: the demo is not a test copy and `txn.batch` is not promoted, as `changes.save_guard` states.
test('[INV-33] [CAP-TXN-INLINE-EDIT] [CAP-TXN-SAVE] the Date cell typed and picked; R2-D11’s line from the first edit', async ({
  page,
  problems,
}) => {
  await openTransactions(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  const bar = page.getByRole('region', { name: /^Draft:/ })
  const line = 'Edits to existing transactions cannot be saved to this ledger yet. Adding one new transaction works.'
  await expect(page.getByText(line)).toHaveCount(0)
  await grid.locator('[tabindex="0"]').first().focus()
  await toColumn(page, grid, 'Date')

  // Enter opens the date editor with the cell's date selected; a typed date and Enter keep it: one step
  await page.keyboard.press('Enter')
  const box = grid.getByRole('textbox', { name: 'Date' })
  await expect(box).toBeFocused()
  await expect(grid.getByRole('button', { name: 'Choose a date for Date' })).toBeVisible()
  await page.keyboard.type('2026-12-24')
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('1 step')
  await expect(grid.getByText('2026-12-24').first()).toBeVisible()
  await expect(bar.getByText(line)).toBeVisible()
  await checkA11y(page)

  // back up to it: Alt+↓ opens the calendar on that date, → moves a day, Enter picks, focus back in the box, Enter keeps
  await page.keyboard.press('ArrowUp')
  await page.keyboard.press('Enter')
  await expect(box).toBeFocused()
  await page.keyboard.press('Alt+ArrowDown')
  const calendar = page.getByRole('dialog').filter({ hasText: 'December 2026' })
  await expect(calendar).toBeVisible()
  await checkA11y(page)
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('Enter')
  await expect(calendar).toHaveCount(0)
  await expect(box).toBeFocused()
  await expect(box).toHaveValue('2026-12-25')
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('2 steps')
  await expect(grid.getByText('2026-12-25').first()).toBeVisible()
  expect(problems).toEqual([])

  // leave the demo's draft as it was: Discard…, Tab, Enter
  await bar.getByRole('button', { name: /^Discard/ }).focus()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await expect(bar).toHaveCount(0)
})

// S1073 fix round 1 (verifier V1, V2): at the Date column's default width the editor shows the whole date with the
// calendar icon beside it (board 3), never over its last digits; and by the mouse, a pick in the calendar puts focus
// back in the box (DateField's contract), so Enter then keeps the date.
test('[CAP-TXN-INLINE-EDIT] the Date editor shows the whole date beside its icon; a pick by the mouse returns focus to the box', async ({
  page,
  problems,
}) => {
  await openTransactions(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  const bar = page.getByRole('region', { name: /^Draft:/ })
  await grid.locator('[tabindex="0"]').first().focus()
  await toColumn(page, grid, 'Date')
  await page.keyboard.press('Enter')
  const box = grid.getByRole('textbox', { name: 'Date' })
  const icon = grid.getByRole('button', { name: 'Choose a date for Date' })
  await expect(box).toBeFocused()
  // the whole date is drawn: the box's text fits it, and the icon starts after the box ends
  const fits = await box.evaluate((el) => {
    const input = el as HTMLInputElement
    return input.scrollWidth <= input.clientWidth
  })
  expect(fits).toBe(true)
  const [b, i] = [await box.boundingBox(), await icon.boundingBox()]
  expect(b !== null && i !== null && b.x + b.width <= i.x + 0.5).toBe(true)

  // a keyboard pick first (Alt+↓, →, Enter), kept with Enter; then the same cell again, by the mouse
  await page.keyboard.press('Alt+ArrowDown')
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('Enter')
  await expect(box).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('1 step')
  // the next row's Date cell (Enter moved down)
  await page.keyboard.press('Enter')
  await expect(box).toBeFocused()

  // the mouse: the icon opens the calendar, a day is picked, focus is back in the box (and stays), Enter keeps it
  const before = await box.inputValue()
  await icon.click()
  const calendar = page.getByRole('dialog').filter({ has: page.locator('[data-reka-calendar-cell-trigger]') })
  await expect(calendar).toBeVisible()
  const days = calendar.locator('[data-reka-calendar-cell-trigger]:not([data-outside-view])')
  const day = days.filter({ hasText: before.slice(8) === '10' ? /^11$/ : /^10$/ }).first()
  await day.click()
  await expect(calendar).toHaveCount(0)
  await expect(box).toBeFocused()
  // focus stays there once the popover has finished closing (never moved on to the calendar button)
  await page.waitForTimeout(400)
  await expect(box).toBeFocused()
  expect(await box.inputValue()).not.toBe(before)
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('2 steps')
  expect(problems).toEqual([])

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
    await answered(page, 'commodities.list')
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
  await answered(page, 'commodities.list')
}
/** The ops the page sends, in order, with each staged step's action kinds. */
function opsOf(page: Page): string[] {
  const seen: string[] = []
  page.on('request', (r) => {
    const op = r.url().split('/ops/')[1]?.split('?')[0]
    // fix round 5 (V5-2): `changes.*` too, so "nothing saved" (no `changes.apply`) is a real check
    if (op === undefined || !(op.startsWith('transactions.') || op.startsWith('changes.'))) return
    if (op !== 'transactions.drafts.stage') seen.push(op)
    else {
      const body = (r.postDataJSON() ?? {}) as { append?: { action: { kind: string } }[] }
      seen.push(`stage:${(body.append ?? []).map((a) => a.action.kind).join(',')}`)
    }
  })
  return seen
}
/** Discards the demo's draft for the next test: once a review's plan was let go and the steps unlocked (until then
 * Discard keeps the sent steps and says so), "Discard the draft?" and its Discard; a page read again settles a plan let
 * go. S1078 fix round 1 (F4; EP-33): each path is chosen by what the page shows, never by how long a wait took, and
 * nothing waits for the stages first (since BL-1199 the Discard itself waits for them). */
async function discardDraft(page: Page, bar: Locator): Promise<void> {
  const ask = page.getByRole('alertdialog', { name: 'Discard the draft?' })
  const kept = page.getByText(/kept until Finzytrack knows whether/)
  const running = bar.getByText('A save is running. Wait for it to finish.')
  for (let i = 0; i < 4; i += 1) {
    await expect(running).toHaveCount(0) // while a save calls, Discard… is disabled
    await bar.getByRole('button', { name: /^Discard/ }).focus() // by the keyboard: a toast may cover the bar
    await page.keyboard.press('Enter')
    await expect(ask.or(kept).first()).toBeVisible()
    if (await ask.isVisible()) break
    // the sent steps are kept: the page reads its kept draft back and settles it (TS18); the next press after the
    // settle's answer (awaited from before the reload)
    await answered(page, 'transactions.drafts.settle') // a settle already sent (the kept steps' own) answered first
    await answered(page, 'transactions.of_targets') // a read a reload would end (a failed request to the harness)
    const settled = page.waitForResponse((r) => r.url().includes('/ops/transactions.drafts.settle'))
    await page.reload()
    await settled
    await expect(page.getByRole('grid', { name: 'Transactions' })).toBeVisible()
  }
  await ask.getByRole('button', { name: /^Discard/ }).focus()
  await page.keyboard.press('Enter')
  await expect(bar).toHaveCount(0)
}
/** Presses Save (`press`) in a draft the server refuses, and waits for the refusal's words and for the settle that
 * unlocks the steps (until it is answered an Undo says "This row is being saved."), by its response, which is
 * awaited from before the press (fix round 1, Q1: a count of calls not yet answered reads zero before the call is
 * seen). */
async function refusedAndSettled(page: Page, bar: Locator, press: () => Promise<void>): Promise<void> {
  const settled = page.waitForResponse((r) => r.url().includes('/ops/transactions.drafts.settle'))
  await press()
  await expect(bar).toContainText('Not saved.', { timeout: 30_000 })
  await settled
}

test('[INV-22] [CAP-TXN-INLINE-EDIT] S1074: a price Beancount would not read is kept at once and refused at the save, naming the transaction and why (BL-1178, BL-1195)', async ({
  page,
  problems,
}) => {
  const ops = opsOf(page)
  await page.setViewportSize({ width: 1600, height: 1500 })
  await openTransactions(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  const bar = page.getByRole('region', { name: /^Draft:/ })
  const editor = page.getByRole('dialog', { name: /^Posting: / })
  // S1079 (BL-1195): the engine states why, and the bar says it as the server sends it
  const named = /Not saved\. (\d{4}-\d{2}-\d{2} [^:]+): A price cannot be negative\. Change it and save again\./
  const refused = async (): Promise<string> => {
    await bar.getByRole('button', { name: /^Save/ }).click()
    await expect(bar).toContainText(named, { timeout: 30_000 })
    return (/Not saved\. (\d{4}-\d{2}-\d{2} [^:]+):/.exec((await bar.textContent()) ?? '') ?? [])[1] ?? ''
  }
  // two lines of one transaction, each with a price Beancount would not read: kept at once (the server judges)
  await grid.locator('[tabindex="0"]').first().focus()
  await openPosting(page, grid, editor)
  await priceOf(page, editor, '-2')
  await page.keyboard.press('Enter') // kept; the active cell moves down a line
  await expect(editor).toHaveCount(0)
  await openPosting(page, grid, editor)
  await priceOf(page, editor, '-3')
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('2 steps')
  const first = await refused() // the transaction, never a line (the owner's "2", 2027-01-01)
  // fix round 5 (the owner's "2"): nothing moves on its own; the bar's "Show it" makes the refused row the active one
  await bar.getByRole('button', { name: 'Show it' }).focus()
  await page.keyboard.press('Enter')
  await expect
    .poll(() => page.evaluate(() => document.activeElement?.closest('tbody')?.textContent ?? ''))
    .toContain(first.slice(11)) // its payee (or narration), after the date
  await expect(bar).not.toContainText('line ')
  await expect(bar.getByRole('button', { name: 'Open in Activity' })).toHaveCount(0) // V3-4: nothing there
  await expect(bar).toContainText('2 steps') // the draft as it was
  expect(ops).not.toContain('changes.apply')
  // V3-2: after a reload (the draft read back: steps, no blocks) the same save names the same transaction
  await page.reload()
  await expect(grid).toBeVisible()
  await expect(bar).toContainText('2 steps')
  expect(await refused()).toBe(first)
  // RT3-1: the first line fixed, the second still refused: the transaction is still the one named (its final state)
  await grid.locator('[tabindex="0"]').first().focus() // the page read again: its first line, the first one edited
  await openPosting(page, grid, editor)
  await priceOf(page, editor, '2')
  await page.keyboard.press('Enter') // kept; the active cell moves to the second line
  await expect(bar).toContainText('3 steps')
  expect(await refused()).toBe(first)
  // both fixed: the save goes on (the review asks first: the transaction is unbalanced)
  await grid.locator('[tabindex="0"]').first().focus() // the active cell: the second line
  await openPosting(page, grid, editor)
  await priceOf(page, editor, '3')
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('4 steps')
  await bar.getByRole('button', { name: /^Save/ }).click()
  const review = page.getByRole('dialog', { name: 'Review before saving' })
  await expect(review).toBeVisible({ timeout: 30_000 })
  await page.keyboard.press('Escape')
  await expect(review).toHaveCount(0)
  // the refusals (the propose's 422, TRANSACTION_NOT_READ) are the only errors the flow meets
  expect(problems.filter((p) => !p.includes('/ops/transactions.propose_changes') && !p.includes('422'))).toEqual([])
  problems.length = 0
  await discardDraft(page, bar)
})

for (const sameRow of [false, true])
  test(`[INV-22] S1074 fix rounds 1-2: Save pressed with the posting editor open keeps its edit first (${sameRow ? 'the same row' : 'another row'})`, async ({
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
    if (sameRow) await page.keyboard.press('ArrowUp')
    await openPosting(page, grid, editor)
    await priceOf(page, editor, '3')
    await bar.getByRole('button', { name: /^Save/ }).click()
    await expect(editor).toHaveCount(0)
    await expect.poll(() => ops.includes('transactions.propose_changes'), { timeout: 15_000 }).toBe(true)
    const propose = ops.indexOf('transactions.propose_changes')
    expect(ops.slice(0, propose).filter((o) => o === 'stage:posting')).toHaveLength(2)
    await expect(page.getByText('This row is being saved.')).toHaveCount(0)
    // a price leaves the transaction unbalanced: the review asks first (ADR-0067); it is left, nothing saved
    const review = page.getByRole('dialog', { name: 'Review before saving' })
    await expect(review).toBeVisible({ timeout: 30_000 })
    await page.keyboard.press('Escape')
    await expect(review).toHaveCount(0)
    await expect(bar).toContainText('2 steps')
    await discardDraft(page, bar)
    await page.reload()
    await expect(grid).toBeVisible()
    await expect(bar).toHaveCount(0)
  })

for (const box of ['Units', 'Price Per unit'])
  test(`[INV-33] S1074 fix round 1: Esc in ${box} cancels the posting editor and keeps nothing`, async ({ page }) => {
    const ops = opsOf(page)
    await openTransactions(page)
    const grid = page.getByRole('grid', { name: 'Transactions' })
    const bar = page.getByRole('region', { name: /^Draft:/ })
    const editor = page.getByRole('dialog', { name: /^Posting: / })
    await grid.locator('[tabindex="0"]').first().focus()
    await openPosting(page, grid, editor)
    await priceOf(page, editor, '2')
    await page.keyboard.press('Enter')
    await expect(bar).toContainText('1 step')
    await page.keyboard.press('ArrowUp') // back to the line with the price (Enter moved down)
    await openPosting(page, grid, editor)
    const field = editor.getByRole('textbox', { name: box })
    await field.fill(box === 'Units' ? '-9' : '7')
    await field.focus()
    await page.keyboard.press('Escape')
    await expect(editor).toHaveCount(0)
    expect(ops.filter((o) => o.startsWith('stage:'))).toEqual(['stage:posting'])
    await expect(bar).toContainText('1 step')
    await discardDraft(page, bar)
  })

test("[INV-22] S1074 fix round 2 (RT2-1): a press on the main navigation keeps the posting editor's edit", async ({
  page,
}) => {
  const ops = opsOf(page)
  await openTransactions(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  const bar = page.getByRole('region', { name: /^Draft:/ })
  const editor = page.getByRole('dialog', { name: /^Posting: / })
  await grid.locator('[tabindex="0"]').first().focus()
  await openPosting(page, grid, editor)
  await priceOf(page, editor, '3')
  await page
    .getByRole('navigation', { name: 'Main' })
    .getByRole('link', { name: /Accounts/ })
    .click()
  await expect(page).toHaveURL(/accounts$/)
  await page
    .getByRole('navigation', { name: 'Main' })
    .getByRole('link', { name: /Transactions/ })
    .click()
  await expect(grid).toBeVisible()
  await expect(bar).toContainText('1 step')
  // the edit kept once: one stage, one step (a second keep of one edit would stage twice)
  expect(ops.filter((o) => o.startsWith('stage:'))).toEqual(['stage:posting'])
  await discardDraft(page, bar)
})

test('[INV-22] [INV-33] S1074 fix rounds 5 and 6: a refusal that arrives while the user types elsewhere moves nothing; "Show it" goes to the exact look-alike row, says why it cannot, and lands when pressed from an open cell', async ({
  page,
  problems,
}) => {
  const ops = opsOf(page)
  await page.setViewportSize({ width: 1600, height: 1500 })
  await openTransactions(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  const bar = page.getByRole('region', { name: /^Draft:/ })
  const editor = page.getByRole('dialog', { name: /^Posting: / })
  const search = page.getByRole('searchbox')
  // the demo's first two look-alikes on screen (one date, one payee, one narration: two Riverside Books household
  // items on one day); the second is the one refused
  const findPair = () =>
    page.evaluate(() => {
      const seen = new Map<string, number>()
      const bodies = [...document.querySelectorAll('[role="grid"] tbody')]
      for (const [i, b] of bodies.entries()) {
        const cells = [4, 5, 6].map((c) => b.querySelector(`tr > [aria-colindex="${String(c)}"]`)?.textContent ?? '')
        const k = cells.join('|')
        const first = seen.get(k)
        if (first !== undefined && cells.every((c) => c !== '')) return { first, second: i, key: k }
        seen.set(k, i)
      }
      return null
    })
  await expect.poll(findPair, { timeout: 15_000 }).not.toBeNull()
  const pair = await findPair()
  const { first: otherAt, second: refusedAt, key } = pair as { first: number; second: number; key: string }
  const [date = '', payee = ''] = key.split('|')
  const rowAt = (i: number) => grid.locator('tbody').nth(i)
  const looks = grid.locator('tbody').filter({ hasText: payee }).filter({ hasText: date })
  const activeIndex = () =>
    page.evaluate(() => {
      const b = document.activeElement?.closest('tbody')
      return b ? [...document.querySelectorAll('[role="grid"] tbody')].indexOf(b) : -1
    })
  await rowAt(refusedAt).locator('td').first().click()
  await openPosting(page, grid, editor)
  await priceOf(page, editor, '-2')
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('1 step')
  // the propose held until the user is typing in the search box (RT5-P1, V5-C)
  let release: (() => void) | null = null
  await page.route('**/ops/transactions.propose_changes', async (route) => {
    await new Promise<void>((resolve) => {
      release = resolve
    })
    await route.fallback()
  })
  await bar.getByRole('button', { name: /^Save/ }).click()
  await expect.poll(() => release !== null, { timeout: 15_000 }).toBe(true)
  await search.focus()
  await page.keyboard.type('Riv')
  ;(release as unknown as () => void)()
  await expect(bar).toContainText(`Not saved. ${date} ${payee}: `, { timeout: 30_000 })
  // must not pass: the refusal takes the focus, or the keys typed next go anywhere but the search box
  await expect(search).toBeFocused()
  await page.keyboard.type('er')
  await expect(search).toHaveValue('River')
  await expect(bar).toContainText('1 step')
  expect(ops.filter((o) => o.startsWith('stage:'))).toEqual(['stage:posting'])
  expect(ops).not.toContain('changes.apply')
  await page.unroute('**/ops/transactions.propose_changes')
  await search.fill('')
  await expect(looks).not.toHaveCount(0)
  // "Show it", by the keyboard, from the other look-alike: the refused row by its exact reference
  await rowAt(otherAt).locator('td').first().click()
  expect(await activeIndex()).not.toBe(refusedAt)
  await bar.getByRole('button', { name: 'Show it' }).focus()
  await page.keyboard.press('Enter')
  await expect.poll(activeIndex).toBe(refusedAt)
  // a row the filters hide: "Show it" says so, and nothing moves
  await search.fill('Utilities:Water')
  await expect(looks).toHaveCount(0)
  await bar.getByRole('button', { name: 'Show it' }).click()
  await expect(bar).toContainText('That transaction is not in the rows shown. Clear the search or filters to see it.')
  await search.fill('')
  await expect(looks).not.toHaveCount(0)
  // fix round 6 (RT6-1): the sentence goes once the grid holds the row again (no sentence of any cause)
  await expect(bar).not.toContainText('That transaction')
  // fix round 6 (V6-F2): sorted so the refused row is not loaded, with no search or filter to clear: the words say so
  await grid.getByRole('columnheader', { name: /^Date/ }).first().click()
  await expect(page).toHaveURL(/dir=asc/)
  await expect(looks).toHaveCount(0)
  await bar.getByRole('button', { name: 'Show it' }).click()
  await expect(bar).toContainText('That transaction is not loaded yet. Scroll the list to load more rows.')
  await expect(bar).not.toContainText('Clear the search')
  await page.goBack() // the sort's Back step (R2-D31)
  await expect(page).not.toHaveURL(/dir=asc/)
  await expect(looks).not.toHaveCount(0)
  await expect(bar).not.toContainText('That transaction')
  // fix round 6 (RT6-3, V6-F3): "Show it" pressed while a cell of another row is being edited: the press keeps that
  // edit first (the editor's own rule), which changes the draft and so takes the refusal's words away, and still
  // shows the refused row, the focus on it (never on nothing)
  await expect.poll(findPair).not.toBeNull()
  const again = (await findPair()) as { first: number; second: number }
  await rowAt(again.first).locator('td').first().click()
  await toColumn(page, grid, 'Payee')
  await page.keyboard.type('Zed')
  await expect(page.locator('[role="grid"] input:focus')).toHaveCount(1)
  await bar.getByRole('button', { name: 'Show it' }).click()
  await expect.poll(activeIndex).toBe(again.second)
  await expect(bar).toContainText('2 steps')
  // S1078 (BL-1201, the owner's "2"): another row's edit leaves the refused transaction's words (no press hold)
  await expect(bar).toContainText('Not saved.')
  expect(ops.filter((o) => o.startsWith('stage:'))).toEqual(['stage:posting', 'stage:set'])
  expect(problems.filter((p) => !p.includes('/ops/transactions.propose_changes') && !p.includes('422'))).toEqual([])
  problems.length = 0
  await discardDraft(page, bar)
})

/** Where the focus is: the grid's one Tab stop (its active cell), or a word on what holds it instead. */
const focusAt = (page: Page) =>
  page.evaluate(() => {
    const a = document.activeElement
    if (a === null || a === document.body) return 'nothing'
    if (a.closest('[role="grid"]') !== null && a.getAttribute('tabindex') === '0') return 'grid'
    return `${a.tagName} ${(a.getAttribute('aria-label') ?? a.textContent).trim().slice(0, 40)}`
  })

test('[INV-33] [CAP-TXN-SAVE] S1078 (BL-1202): every way the bar goes while it holds the focus leaves the focus on the grid’s active cell', async ({
  page,
  problems,
}) => {
  await page.setViewportSize({ width: 1600, height: 1500 })
  await openTransactions(page)
  const { mod } = await shortcutKeys(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  const bar = page.getByRole('region', { name: /^Draft:/ })
  const editor = page.getByRole('dialog', { name: /^Posting: / })
  const oneStep = async (): Promise<void> => {
    await grid.locator('[tabindex="0"]').first().focus()
    await toColumn(page, grid, 'Payee')
    await page.keyboard.type('E2E Focus')
    await page.keyboard.press('Enter')
    await expect(bar).toContainText('1 step')
  }
  // V7-E1: a refused one-step draft, the focus on "Show it", ⌘Z: the step goes, the bar goes, the focus to the grid
  await grid.locator('[tabindex="0"]').first().focus()
  await openPosting(page, grid, editor)
  await priceOf(page, editor, '-2')
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('1 step')
  await refusedAndSettled(page, bar, () => bar.getByRole('button', { name: /^Save/ }).click())
  await bar.getByRole('button', { name: 'Show it' }).focus()
  await page.keyboard.press(`${mod}+z`)
  await expect(bar).toHaveCount(0)
  await expect.poll(() => focusAt(page)).toBe('grid')
  // V7-E1b: the focus on Save, ⌘Z
  await oneStep()
  await bar.getByRole('button', { name: /^Save/ }).focus()
  await page.keyboard.press(`${mod}+z`)
  await expect(bar).toHaveCount(0)
  await expect.poll(() => focusAt(page)).toBe('grid')
  // the steps list's last Undo, by the keyboard
  await oneStep()
  await bar.getByRole('button', { name: '1 step' }).focus()
  await page.keyboard.press('Enter')
  const undo = page.getByRole('button', { name: /^Undo / })
  await expect(undo).toHaveCount(1)
  await undo.focus()
  await page.keyboard.press('Enter')
  await expect(bar).toHaveCount(0)
  await expect.poll(() => focusAt(page)).toBe('grid')
  // Discard…, by the keyboard: the question (Cancel focused, INV-16), then its Discard
  await oneStep()
  await bar.getByRole('button', { name: /^Discard/ }).focus()
  await page.keyboard.press('Enter')
  const ask = page.getByRole('alertdialog', { name: 'Discard the draft?' })
  await expect(ask.getByRole('button', { name: 'Cancel' })).toBeFocused()
  await ask.getByRole('button', { name: /^Discard/ }).focus()
  await page.keyboard.press('Enter')
  await expect(bar).toHaveCount(0)
  await expect.poll(() => focusAt(page)).toBe('grid')
  expect(problems.filter((p) => !p.includes('/ops/transactions.propose_changes') && !p.includes('422'))).toEqual([])
  problems.length = 0
})

test('[INV-33] [CAP-TXN-SAVE] S1078 (BL-1201, BL-1202): "Show it" gone from under the focus goes to Save; pressed from the refused row’s own open editor, it is gone before the click', async ({
  page,
  problems,
}) => {
  await page.setViewportSize({ width: 1600, height: 1500 })
  await openTransactions(page)
  const { mod } = await shortcutKeys(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  const bar = page.getByRole('region', { name: /^Draft:/ })
  const editor = page.getByRole('dialog', { name: /^Posting: / })
  await grid.locator('[tabindex="0"]').first().focus()
  await toColumn(page, grid, 'Payee')
  await page.keyboard.type('E2E Focus')
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('1 step')
  // "Show it" gone from under the focus while the bar stays (V7-E2): a first step, then a refused one; ⌘Z on "Show it"
  // undoes the refused transaction's step, so its words go: the focus to Save
  await grid.locator('[tabindex="0"]').first().focus()
  for (let i = 0; i < 4; i += 1) await page.keyboard.press('ArrowDown')
  await openPosting(page, grid, editor)
  await priceOf(page, editor, '-2')
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('2 steps')
  await bar.getByRole('button', { name: /^Save/ }).focus() // by the keyboard: an "Undone" toast may cover the bar
  await refusedAndSettled(page, bar, () => page.keyboard.press('Enter'))
  await bar.getByRole('button', { name: 'Show it' }).focus()
  await page.keyboard.press(`${mod}+z`)
  await expect(bar).toContainText('1 step')
  await expect(bar).not.toContainText('Not saved.')
  await expect(bar.getByRole('button', { name: /^Save/ })).toBeFocused()
  // "Show it" pressed with the posting editor open on the refused transaction itself: the press keeps that edit first
  // (the editor's press-outside rule); that transaction changed, so its words and "Show it" go before the click, which
  // lands on the page as a press on blank space does (stated limit, BL-1201's As built: Chromium focuses the page's
  // main region, WebKit nothing; a keyboard user leaves the editor first and never meets it)
  await page.keyboard.press(`${mod}+z`)
  await expect(bar).toHaveCount(0)
  await grid.locator('[tabindex="0"]').first().focus()
  await openPosting(page, grid, editor)
  await priceOf(page, editor, '-2')
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('1 step')
  await bar.getByRole('button', { name: /^Save/ }).focus() // by the keyboard: an "Undone" toast may cover the bar
  await refusedAndSettled(page, bar, () => page.keyboard.press('Enter'))
  await bar.getByRole('button', { name: 'Show it' }).focus()
  await page.keyboard.press('Enter') // the refused row active
  await openPosting(page, grid, editor)
  await priceOf(page, editor, '2')
  await bar.getByRole('button', { name: 'Show it' }).click()
  await expect(bar).toContainText('2 steps')
  await expect(bar).not.toContainText('Not saved.')
  await expect(bar.getByRole('button', { name: 'Show it' })).toHaveCount(0)
  await grid.locator('[tabindex="0"]').first().focus()
  await page.keyboard.press(`${mod}+z`)
  await page.keyboard.press(`${mod}+z`)
  await expect(bar).toHaveCount(0)
  expect(problems.filter((p) => !p.includes('/ops/transactions.propose_changes') && !p.includes('422'))).toEqual([])
  problems.length = 0
})

test('[INV-22] [CAP-TXN-SAVE] S1078 (BL-1199): a Discard pressed while the first stage is unanswered ends the draft on the server', async ({
  page,
}) => {
  await openTransactions(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  const bar = page.getByRole('region', { name: /^Draft:/ })
  // the first stage held until the Discard was pressed and answered yes
  let release: (() => void) | null = null
  let held = false
  await page.route('**/ops/transactions.drafts.stage', async (route) => {
    if (!held) {
      held = true // the first stage only
      await new Promise<void>((resolve) => {
        release = resolve
      })
    }
    await route.fallback()
  })
  await grid.locator('[tabindex="0"]').first().focus()
  await toColumn(page, grid, 'Payee')
  await page.keyboard.type('E2E Gone')
  await page.keyboard.press('Enter')
  await expect(bar).toContainText('1 step')
  await expect.poll(() => release !== null, { timeout: 15_000 }).toBe(true)
  await bar.getByRole('button', { name: /^Discard/ }).click()
  await page
    .getByRole('alertdialog', { name: 'Discard the draft?' })
    .getByRole('button', { name: /^Discard/ })
    .click()
  ;(release as unknown as () => void)()
  await expect(bar).toHaveCount(0)
  await answered(page, 'transactions.drafts.stage')
  await page.unroute('**/ops/transactions.drafts.stage')
  // must not pass: the server kept the draft, so the step comes back when the page reads it again (its answer read)
  const read = page.waitForResponse((r) => r.url().includes('/ops/transactions.drafts.get'))
  await page.reload()
  const answer = (await (await read).json()) as { data: { draft: unknown } }
  expect(answer.data.draft).toBeNull()
  await expect(grid).toBeVisible()
  await expect(bar).toHaveCount(0)
})

test('[INV-22] [CAP-TXN-SAVE] S1078 fix round 1 (RT1-1, the red team’s RT1-E1): two tabs; a step whose stage never reached the server, undone, never comes back after the other tab stages', async ({
  page,
  problems,
}) => {
  await page.setViewportSize({ width: 1600, height: 1500 })
  await openTransactions(page)
  const { mod } = await shortcutKeys(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  const bar = page.getByRole('region', { name: /^Draft:/ })
  const payee = async (p: Page, g: Locator, down: number, text: string) => {
    await g.locator('[tabindex="0"]').first().focus()
    for (let i = 0; i < down; i += 1) await p.keyboard.press('ArrowDown')
    await toColumn(p, g, 'Payee')
    await p.keyboard.type(text)
    await p.keyboard.press('Enter')
  }
  const ops1 = opsOf(page)
  // tab 1: step A, kept on the server
  await payee(page, grid, 0, 'RT A')
  await expect(bar).toContainText('1 step')
  await answered(page, 'transactions.drafts.stage')
  // tab 1: step B, its stage lost before the server sees it (a lost connection)
  await page.route('**/ops/transactions.drafts.stage', (route) => route.abort('connectionreset'))
  await payee(page, grid, 2, 'RT B')
  await expect(bar).toContainText('2 steps')
  await answered(page, 'transactions.drafts.stage')
  await page.unroute('**/ops/transactions.drafts.stage')
  // tab 2 on the same window draft: reads it back, adds its own step
  const page2 = await page.context().newPage()
  await page2.setViewportSize({ width: 1600, height: 1500 })
  await openTransactions(page2)
  const grid2 = page2.getByRole('grid', { name: 'Transactions' })
  const bar2 = page2.getByRole('region', { name: /^Draft:/ })
  await expect(bar2).toContainText('1 step')
  await payee(page2, grid2, 4, 'RT T2')
  await expect(bar2).toContainText('2 steps')
  await answered(page2, 'transactions.drafts.stage')
  // tab 1: the user undoes B (⌘Z, the last step); B's stage goes again, is refused stale (tab 2's step), and the draft
  // is read again: A and tab 2's step
  await page.bringToFront()
  await grid.locator('[tabindex="0"]').first().focus()
  await page.keyboard.press(`${mod}+z`)
  await expect(grid.getByText('RT T2')).toHaveCount(1) // the draft read again (tab 2's step drawn here)
  await expect(grid.getByText('RT B')).toHaveCount(0) // must not pass: B back in this window's draft
  await expect(bar).toContainText('2 steps')
  await answered(page, 'transactions.drafts.stage')
  // must not pass: the server's draft, read back by a reload of tab 2, holds B (three steps)
  const read = page2.waitForResponse((r) => r.url().includes('/ops/transactions.drafts.get'))
  await page2.reload()
  const answer = (await (await read).json()) as { data: { draft: { steps: { total: number } } | null } }
  expect(answer.data.draft?.steps.total).toBe(2) // A and tab 2's step
  expect(ops1.filter((o) => o.startsWith('stage:'))).toEqual(['stage:set', 'stage:set', 'stage:set']) // A, B, B again
  problems.length = 0 // the stage the test cut off (a failed request, on purpose)
  await page2.close()
  await discardDraft(page, bar)
})

test('[INV-22] [CAP-TXN-SAVE] S1078 fix rounds 2 and 3 (RT2-1, the red team’s RT2-E1; the owner’s "2: Stop + one-window rule"): two tabs; a step applied but its answer lost; the other tab discards the draft and starts its own; nothing of this tab’s goes into it: the dead stop, said, and Reload', async ({
  page,
  problems,
  run,
  baseURL,
}) => {
  await page.setViewportSize({ width: 1600, height: 1500 })
  await openTransactions(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  const bar = page.getByRole('region', { name: /^Draft:/ })
  const payee = async (p: Page, g: Locator, down: number, text: string) => {
    await g.locator('[tabindex="0"]').first().focus()
    for (let i = 0; i < down; i += 1) await p.keyboard.press('ArrowDown')
    await toColumn(p, g, 'Payee')
    await p.keyboard.type(text)
    await p.keyboard.press('Enter')
  }
  // tab 1: P, kept
  await payee(page, grid, 0, 'RT P')
  await expect(bar).toContainText('1 step')
  await answered(page, 'transactions.drafts.stage')
  // tab 1: A, applied by the server, its answer lost on the way back
  await page.route('**/ops/transactions.drafts.stage', async (route) => {
    const headers = Object.fromEntries(
      Object.entries(await route.request().allHeaders()).filter(([name]) => name !== 'host'),
    )
    const res = await route.fetch({ url: apiForward(route.request().url(), baseURL ?? '', run.backend) ?? '', headers })
    expect(res.status()).toBe(200) // applied
    await route.abort('connectionreset')
  })
  await payee(page, grid, 2, 'RT A')
  await expect(bar).toContainText('2 steps')
  await answered(page, 'transactions.drafts.stage')
  await page.unroute('**/ops/transactions.drafts.stage')
  // tab 2: reads the draft (P and A), discards it, starts its own
  const page2 = await page.context().newPage()
  await page2.setViewportSize({ width: 1600, height: 1500 })
  await openTransactions(page2)
  const grid2 = page2.getByRole('grid', { name: 'Transactions' })
  const bar2 = page2.getByRole('region', { name: /^Draft:/ })
  await expect(bar2).toContainText('2 steps')
  await discardDraft(page2, bar2)
  await payee(page2, grid2, 4, 'RT T2')
  await expect(bar2).toContainText('1 step')
  await answered(page2, 'transactions.drafts.stage')
  // tab 1: another edit; A goes again, the server says the draft ended: the dead stop (S1078 fix round 3, the owner's
  // "2"): A and B dropped and counted, every act refused, nothing read or staged until Reload
  await page.bringToFront()
  await payee(page, grid, 6, 'RT B')
  const words =
    'Your draft was ended in another window. 2 changes made here could not be confirmed: they may already be saved ' +
    'or discarded. Check Activity, then Reload.'
  await expect(bar).toContainText(words)
  await expect(grid.getByText('RT A')).toHaveCount(0)
  await expect(grid.getByText('RT B')).toHaveCount(0)
  await expect(grid.getByText('RT T2')).toHaveCount(0) // nothing read: the other window's draft only after Reload
  // Reload, by the keyboard (INV-33): the store afresh, as opening the page: the server's draft, tab 2's step
  await bar.getByRole('button', { name: 'Reload' }).focus()
  await page.keyboard.press('Enter')
  await expect(grid.getByText('RT T2')).toHaveCount(1)
  await expect(bar).toContainText('1 step')
  await expect(bar).not.toContainText('Reload')
  // must not pass: the server's draft, read back by a reload of tab 2, holds A or B
  const read = page2.waitForResponse((r) => r.url().includes('/ops/transactions.drafts.get'))
  await page2.reload()
  const answer = (await (await read).json()) as { data: { draft: { steps: { total: number } } | null } }
  expect(answer.data.draft?.steps.total).toBe(1) // tab 2's step only
  problems.length = 0 // the answer the test cut off (a failed request, on purpose)
  await page2.close()
  await discardDraft(page, bar)
})

test('[INV-22] [CAP-TXN-SAVE] S1078 fix round 3 (RT3-E2, RT3-4; the owner’s "2: Stop + one-window rule"): a first stage applied, its answer lost; the other tab discards the draft and starts its own; this tab’s next edit reaches the dead stop (another window holds the draft), never a queue kept for ever', async ({
  page,
  problems,
  run,
  baseURL,
}) => {
  await page.setViewportSize({ width: 1600, height: 1500 })
  await openTransactions(page)
  const grid = page.getByRole('grid', { name: 'Transactions' })
  const bar = page.getByRole('region', { name: /^Draft:/ })
  const payee = async (p: Page, g: Locator, down: number, text: string) => {
    await g.locator('[tabindex="0"]').first().focus()
    for (let i = 0; i < down; i += 1) await p.keyboard.press('ArrowDown')
    await toColumn(p, g, 'Payee')
    await p.keyboard.type(text)
    await p.keyboard.press('Enter')
  }
  // tab 1: A, the first stage, applied by the server, its answer lost on the way back
  await page.route('**/ops/transactions.drafts.stage', async (route) => {
    const headers = Object.fromEntries(
      Object.entries(await route.request().allHeaders()).filter(([name]) => name !== 'host'),
    )
    const res = await route.fetch({ url: apiForward(route.request().url(), baseURL ?? '', run.backend) ?? '', headers })
    expect(res.status()).toBe(200) // applied
    await route.abort('connectionreset')
  })
  await payee(page, grid, 0, 'RT A')
  await expect(bar).toContainText('1 step')
  await answered(page, 'transactions.drafts.stage')
  await page.unroute('**/ops/transactions.drafts.stage')
  // tab 2: reads A, discards the draft, starts its own
  const page2 = await page.context().newPage()
  await page2.setViewportSize({ width: 1600, height: 1500 })
  await openTransactions(page2)
  const grid2 = page2.getByRole('grid', { name: 'Transactions' })
  const bar2 = page2.getByRole('region', { name: /^Draft:/ })
  await expect(bar2).toContainText('1 step')
  await discardDraft(page2, bar2)
  await payee(page2, grid2, 4, 'RT T2')
  await expect(bar2).toContainText('1 step')
  await answered(page2, 'transactions.drafts.stage')
  // tab 1: B; A's create goes again, refused DRAFTS_FULL: the dead stop
  await page.bringToFront()
  await payee(page, grid, 2, 'RT B')
  const words =
    'Another window holds your draft. 2 changes made here could not be confirmed: they may already be saved or ' +
    'discarded. Check Activity, then Reload.'
  await expect(bar).toContainText(words)
  // must not pass: a later edit queued and never kept (sent nowhere)
  const stages: string[] = []
  page.on('request', (r) => {
    if (r.url().includes('/ops/transactions.drafts.stage')) stages.push(r.url())
  })
  await payee(page, grid, 6, 'RT C')
  await expect(grid.getByText('RT C')).toHaveCount(0)
  await expect(bar).toContainText(words)
  expect(stages).toEqual([])
  // Reload: the draft the server holds (tab 2's)
  await bar.getByRole('button', { name: 'Reload' }).focus()
  await page.keyboard.press('Enter')
  await expect(grid.getByText('RT T2')).toHaveCount(1)
  await expect(bar).toContainText('1 step')
  problems.length = 0 // the answer the test cut off (a failed request, on purpose)
  await page2.close()
  await discardDraft(page, bar)
})
