// [INV-33] [INV-22] [INV-18] [EP-31] [CAP-TXN-SAVE] [CAP-AI-PROPOSALS] The window save and its review in real Chromium and
// WebKit over the invented proposal server (S0264, S-U2 U2-8; `/dev/gallery/proposal/w/<ws>/transactions`; board 4), by
// the keyboard alone: ⌘S saves at once when nothing needs a look; a save that breaks a reconciled balance opens the
// review with focus on the transaction table, where Enter and ⌘S save nothing and ⌘↵ saves, and focus goes back to the
// opener; Review… then Esc; stale, then Preview again, then ⌘↵; Cannot tell with Open in Activity, never "Not saved";
// axe in both themes; at 400 px nothing goes past the window's edge. Fix round 1: after Cannot tell, the next ⌘S checks
// the same plan first and never writes it twice (owner, 2026-12-08); a refusal that may pass leaves focus off Save. Fix
// round 2 (owner, 2026-12-08): while the first save still runs, "Checking the last save…" stays and the same plan is
// re-sent until Saved; Review… is disabled while a plan is held; axe on the check and on the review that warns. Fix
// round 3 (owner, 2026-12-08: "Keep waiting"): a lost answer or a refusal that may pass, while the first save still runs,
// keeps the wait; only the server's answer ends it. Fix round 4 (the same rule on a first check, applied by the
// orchestrator): a first check whose answer is lost asks again; while it waits on a refusal that may pass, the dialog
// says the refusal's words, not "Your last save is still running.".
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled, shortcutKeys, tabTo } from '../keys'
import { quietDevClient } from './devClient'

const WS = '0123456789abcdef' // the gallery harness's invented workspace (HARNESS_WORKSPACE)

async function openForm(page: Page, query = 'case=plain', theme: 'light' | 'dark' = 'light'): Promise<void> {
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  await quietDevClient(page)
  await page.goto(`/dev/gallery/proposal/w/${WS}/transactions?${query}&theme=${theme}`)
  await expect(page.getByRole('heading', { name: 'Transactions', level: 1 })).toBeVisible()
}

/** Queues the next answers of the invented server (`window.__proposalServer`). */
async function queueApply(page: Page, answer: Record<string, unknown>): Promise<void> {
  await page.evaluate((a) => {
    ;(window as unknown as { __proposalServer: { apply: (x: unknown) => void } }).__proposalServer.apply(a)
  }, answer)
}
/** Answers the next applies get before their plan is looked at (`window.__proposalServer.fault`). */
async function queueFault(page: Page, answer: Record<string, unknown>): Promise<void> {
  await page.evaluate((a) => {
    ;(window as unknown as { __proposalServer: { fault: (x: unknown) => void } }).__proposalServer.fault(a)
  }, answer)
}
const applies = (page: Page) =>
  page.evaluate(
    () =>
      (window as unknown as { __proposalServer: { requests: { path: string }[] } }).__proposalServer.requests.filter(
        (r) => r.path === 'changes.apply',
      ).length,
  )
/** The invented server's change of plan `planId` now reads `status` (`window.__proposalServer.settle`). */
async function settleChange(page: Page, planId: string, status: string): Promise<void> {
  await page.evaluate(
    ([id, st]) => {
      ;(window as unknown as { __proposalServer: { settle: (p: string, s: string) => void } }).__proposalServer.settle(
        id as string,
        st as string,
      )
    },
    [planId, status],
  )
}
const writesOf = (page: Page) =>
  page.evaluate(() => (window as unknown as { __proposalServer: { writes: number } }).__proposalServer.writes)
const inTable = (page: Page) =>
  page.evaluate(() => document.activeElement?.closest('[aria-label="Transactions in this change"]') != null)
const focusedName = (page: Page) =>
  page.evaluate(() => {
    const el = document.activeElement
    return el === null ? '' : (el.getAttribute('aria-label') ?? el.textContent.replace(/\s+/g, ' ').trim())
  })

test.describe('[INV-33] [CAP-TXN-SAVE] the window save by the keyboard alone', () => {
  test.use({ viewport: { width: 1400, height: 900 } })

  test('⌘S saves at once when nothing needs a look: the toast, no dialog', async ({ page }) => {
    await openForm(page)
    const { mod } = await shortcutKeys(page)
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await page.keyboard.press(`${mod}+KeyS`)
    await expect(page.getByText('Saved 1 transaction.')).toBeVisible()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    expect(await applies(page)).toBe(1)
  })

  test('a broken balance: focus on the table, Enter and ⌘S save nothing, ⌘↵ saves, focus back on Save', async ({
    page,
  }) => {
    await openForm(page, 'case=breaks')
    const { mod } = await shortcutKeys(page)
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await tabTo(page, `Save ${mod === 'Meta' ? '⌘S' : 'Ctrl+S'}`)
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
    await expect(dialog).toBeVisible()
    await expect(dialog).toContainText('This save breaks a balance that matched your statement.')
    await expect.poll(() => inTable(page)).toBe(true)
    await page.keyboard.press('Enter')
    await page.keyboard.press(`${mod}+KeyS`)
    await expect(dialog).toBeVisible()
    expect(await applies(page)).toBe(0)
    // Tab reaches Cancel, then the primary button with its key
    await tabTo(page, 'Cancel')
    await page.keyboard.press('Tab')
    expect(await focusedName(page)).toBe(`Save 1 transaction, 1 warning ${mod === 'Meta' ? '⌘↵' : 'Ctrl+Enter'}`)
    await page.keyboard.press(`${mod}+Enter`)
    await expect(dialog).toHaveCount(0)
    await expect(page.getByText('Saved 1 transaction.')).toBeVisible()
    await expect.poll(() => focusedName(page)).toBe(`Save ${mod === 'Meta' ? '⌘S' : 'Ctrl+S'}`)
    expect(await applies(page)).toBe(1)
  })

  test('Review… opens on request; Esc closes it, saves nothing and gives focus back', async ({ page }) => {
    await openForm(page)
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await tabTo(page, 'Review…')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('dialog', { name: 'Review before saving' })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect.poll(() => focusedName(page)).toBe('Review…')
    expect(await applies(page)).toBe(0)
  })

  test('stale: "Nothing was saved.", Preview again (focused), then ⌘↵ saves the new plan', async ({ page }) => {
    await openForm(page, 'case=breaks')
    const { mod } = await shortcutKeys(page)
    await queueApply(page, { error: 'PREVIEW_STALE' })
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await page.keyboard.press(`${mod}+KeyS`)
    const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
    await expect.poll(() => inTable(page)).toBe(true)
    await page.keyboard.press(`${mod}+Enter`)
    await expect(dialog).toContainText('The ledger changed since this preview. Nothing was saved.')
    await expect.poll(() => focusedName(page)).toBe('Preview again')
    await page.keyboard.press('Enter')
    // the new plan is drawn when Save is offered again (while it is proposed, "Previewing again…" and Save disabled)
    await expect(dialog.getByRole('button', { name: /^Save 1 transaction, 1 warning/ })).toBeEnabled()
    await expect(dialog).not.toContainText('Nothing was saved.')
    await expect.poll(() => inTable(page)).toBe(true)
    await page.keyboard.press(`${mod}+Enter`)
    await expect(dialog).toHaveCount(0)
    await expect(page.getByText('Saved 1 transaction.')).toBeVisible()
    expect(await applies(page)).toBe(2)
  })

  test('Cannot tell: never "Not saved"; Open in Activity (focused) opens the list', async ({ page }) => {
    await openForm(page)
    const { mod } = await shortcutKeys(page)
    await queueApply(page, { error: 'CHANGE_OUTCOME_UNKNOWN' })
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await page.keyboard.press(`${mod}+KeyS`)
    const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
    await expect(dialog).toContainText('Finzytrack cannot tell whether this change was saved.')
    // S1027 (UX-4): titled by the outcome, never "before saving" after the save
    await expect(page.getByRole('dialog', { name: 'Cannot tell whether it was saved' })).toBeVisible()
    await expect(dialog).not.toContainText('Not saved')
    await expect(dialog.getByRole('button', { name: /^Save/ })).toHaveCount(0)
    await expect.poll(() => focusedName(page)).toBe('Open in Activity')
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(new RegExp(`/w/${WS}/activity$`))
    await expect(page.getByRole('dialog')).toHaveCount(0)
  })
})

test.describe('[INV-33] [INV-22] [CAP-TXN-SAVE] fix round 1: the hold, and focus after a refusal', () => {
  test.use({ viewport: { width: 1400, height: 900 } })

  test('the answer is lost after the save; Close, ⌘S: the same plan is checked, Saved, one write', async ({ page }) => {
    await openForm(page)
    const { mod } = await shortcutKeys(page)
    await queueApply(page, { network: true, saved: true })
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await page.keyboard.press(`${mod}+KeyS`)
    const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
    await expect(dialog).toContainText('Finzytrack cannot tell whether this change was saved.')
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    await page.keyboard.press(`${mod}+KeyS`)
    await expect(page.getByText('This was your last save. Save again for any newer edits.')).toBeVisible()
    await expect(dialog).toHaveCount(0)
    expect(await applies(page)).toBe(2)
    expect(await writesOf(page)).toBe(1)
  })

  test('still Cannot tell: the review warns "Check Activity before saving again."; Enter saves nothing, ⌘↵ does', async ({
    page,
  }) => {
    await openForm(page)
    const { mod } = await shortcutKeys(page)
    await queueApply(page, { error: 'CHANGE_OUTCOME_UNKNOWN' })
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await page.keyboard.press(`${mod}+KeyS`)
    const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
    await expect(dialog).toContainText('Your next save checks it first.')
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    await page.keyboard.press(`${mod}+KeyS`)
    await expect(dialog).toContainText('Check Activity before saving again.')
    await expect(dialog.getByRole('button', { name: /^Save 1 transaction (⌘↵|Ctrl\+Enter)/ })).toBeEnabled()
    await expect.poll(() => inTable(page)).toBe(true)
    await page.keyboard.press('Enter')
    expect(await applies(page)).toBe(2)
    expect(await writesOf(page)).toBe(0)
    await checkA11y(page)
    await page.keyboard.press(`${mod}+Enter`)
    await expect(dialog).toHaveCount(0)
    await expect(page.getByText('Saved 1 transaction.')).toBeVisible()
    expect(await writesOf(page)).toBe(1)
  })

  test('a refusal that may pass: focus is not on Save, a plain Enter saves nothing, ⌘↵ saves', async ({ page }) => {
    await openForm(page, 'case=breaks')
    const { mod } = await shortcutKeys(page)
    await queueApply(page, { error: 'ENGINE_QUEUE_FULL' })
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await page.keyboard.press(`${mod}+KeyS`)
    const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
    await expect.poll(() => inTable(page)).toBe(true)
    await page.keyboard.press(`${mod}+Enter`)
    await expect(dialog).toContainText('Not saved.')
    await expect.poll(() => inTable(page)).toBe(true)
    await page.keyboard.press('Enter')
    expect(await applies(page)).toBe(1)
    await page.keyboard.press(`${mod}+Enter`)
    await expect(dialog).toHaveCount(0)
    expect(await applies(page)).toBe(2)
  })
})

test.describe('[INV-33] [INV-22] [CAP-TXN-SAVE] fix round 2: the first save still runs', () => {
  test.use({ viewport: { width: 1400, height: 900 } })

  test('"Checking the last save…" stays while it runs, Review… is disabled, then Saved with one write', async ({
    page,
  }) => {
    await openForm(page)
    const { mod } = await shortcutKeys(page)
    await queueApply(page, { error: 'CHANGE_OUTCOME_UNKNOWN' })
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await page.keyboard.press(`${mod}+KeyS`)
    const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
    await expect(dialog).toContainText('Finzytrack cannot tell whether this change was saved.')
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    // only Save is offered while the outcome is unknown
    await expect(page.getByRole('button', { name: 'Review…' })).toBeDisabled()
    await settleChange(page, 'plan-plain-1', 'pending')
    await page.keyboard.press(`${mod}+KeyS`)
    await expect(dialog).toContainText('Checking the last save…')
    await expect(dialog).toContainText('Your last save is still running.')
    await expect(dialog.getByRole('button', { name: /^Save/ })).toHaveCount(0)
    // the same plan is re-sent about every second; ⌘↵ and Enter start nothing
    await expect.poll(() => applies(page), { timeout: 10_000 }).toBeGreaterThanOrEqual(4)
    await page.keyboard.press(`${mod}+Enter`)
    await page.keyboard.press('Enter')
    await expect(dialog).toContainText('Your last save is still running.')
    await settleChange(page, 'plan-plain-1', 'applied')
    await expect(page.getByText('This was your last save. Save again for any newer edits.')).toBeVisible()
    await expect(dialog).toHaveCount(0)
    expect(await writesOf(page)).toBe(1)
    await expect(page.getByRole('button', { name: 'Review…' })).toBeEnabled()
  })

  test('Close (Esc) while it runs keeps the hold: the next ⌘S checks the same plan', async ({ page }) => {
    await openForm(page)
    const { mod } = await shortcutKeys(page)
    await queueApply(page, { error: 'CHANGE_OUTCOME_UNKNOWN' })
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await page.keyboard.press(`${mod}+KeyS`)
    const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
    await expect(dialog).toContainText('Finzytrack cannot tell whether this change was saved.')
    await page.keyboard.press('Escape')
    await settleChange(page, 'plan-plain-1', 'pending')
    await page.keyboard.press(`${mod}+KeyS`)
    await expect(dialog).toContainText('Your last save is still running.')
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Review…' })).toBeDisabled()
    await settleChange(page, 'plan-plain-1', 'applied')
    await page.keyboard.press(`${mod}+KeyS`)
    await expect(page.getByText('This was your last save. Save again for any newer edits.')).toBeVisible()
    expect(await writesOf(page)).toBe(1)
  })
})

test.describe('[INV-22] [CAP-TXN-SAVE] fix round 3: only the server’s answer ends the wait', () => {
  test.use({ viewport: { width: 1400, height: 900 } })

  test('a lost answer and a busy refusal while it runs: "Checking the last save…" stays, then Saved, one write', async ({
    page,
  }) => {
    await openForm(page)
    const { mod } = await shortcutKeys(page)
    await queueApply(page, { error: 'CHANGE_OUTCOME_UNKNOWN' })
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await page.keyboard.press(`${mod}+KeyS`)
    const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
    await expect(dialog).toContainText('Finzytrack cannot tell whether this change was saved.')
    await page.keyboard.press('Escape')
    await settleChange(page, 'plan-plain-1', 'pending')
    await page.keyboard.press(`${mod}+KeyS`)
    await expect(dialog).toContainText('Your last save is still running.')
    const before = await applies(page)
    await queueFault(page, { network: true })
    await queueFault(page, { error: 'ENGINE_QUEUE_FULL' })
    // both answers come and go; the wait goes on with the same plan
    await expect.poll(() => applies(page), { timeout: 10_000 }).toBeGreaterThanOrEqual(before + 3)
    await expect(dialog).toContainText('Your last save is still running.')
    await expect(dialog).not.toContainText('Check Activity before saving again.')
    await settleChange(page, 'plan-plain-1', 'applied')
    await expect(page.getByText('This was your last save. Save again for any newer edits.')).toBeVisible()
    await expect(dialog).toHaveCount(0)
    expect(await writesOf(page)).toBe(1)
    const proposes = await page.evaluate(
      () =>
        (window as unknown as { __proposalServer: { requests: { path: string }[] } }).__proposalServer.requests.filter(
          (r) => r.path === 'transactions.add',
        ).length,
    )
    expect(proposes).toBe(1)
  })
})

test.describe('[INV-22] [CAP-TXN-SAVE] fix round 4: a first check asks again; the check says why it waits', () => {
  test.use({ viewport: { width: 1400, height: 900 } })

  test('a saved change whose answer was lost, then a lost and a refused first check: it asks again, Saved, one write', async ({
    page,
  }) => {
    await openForm(page)
    const { mod } = await shortcutKeys(page)
    await queueApply(page, { network: true, saved: true })
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await page.keyboard.press(`${mod}+KeyS`)
    const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
    await expect(dialog).toContainText('Finzytrack cannot tell whether this change was saved.')
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    await queueFault(page, { network: true })
    await queueFault(page, { error: 'MIRROR_UNAVAILABLE' })
    await queueFault(page, { error: 'MIRROR_UNAVAILABLE' })
    await page.keyboard.press(`${mod}+KeyS`)
    await expect(dialog).toContainText('Checking the last save…')
    await expect(dialog).toContainText('Still checking your last save.')
    await expect(dialog).toContainText("Finzytrack could not read this workspace's data just now.", { timeout: 10_000 })
    // round 5 (V5-F1): the check's own line in place of the refusal's next step
    await expect(dialog).toContainText('Finzytrack keeps checking.')
    await expect(dialog).not.toContainText('Try again. If it keeps happening')
    await expect(dialog).not.toContainText('Your last save is still running.')
    await expect(dialog).not.toContainText('Check Activity before saving again.')
    // ⌘↵ and Enter start nothing while it waits
    await page.keyboard.press(`${mod}+Enter`)
    await page.keyboard.press('Enter')
    await expect(page.getByText('This was your last save. Save again for any newer edits.')).toBeVisible({
      timeout: 10_000,
    })
    await expect(dialog).toHaveCount(0)
    expect(await writesOf(page)).toBe(1)
    expect(await applies(page)).toBe(5)
  })
})

test.describe('[INV-18] [CAP-TXN-SAVE] the review in both themes (board 4)', () => {
  test.use({ viewport: { width: 1400, height: 900 } })
  for (const theme of ['light', 'dark'] as const)
    test(`axe, ${theme}: the review of a save that breaks a balance, then its refusal`, async ({ page }) => {
      await openForm(page, 'case=breaks', theme)
      const { mod } = await shortcutKeys(page)
      await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
      await page.keyboard.press(`${mod}+KeyS`)
      const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
      await expect(dialog).toContainText('Liabilities:Card')
      await checkA11y(page)
      await queueApply(page, { error: 'TRAIL_UNAVAILABLE' })
      await page.keyboard.press(`${mod}+Enter`)
      await expect(dialog).toContainText('Not saved.')
      await expect(dialog).toContainText('Your ledger files are safe.')
      await checkA11y(page)
    })

  // fix round 2 (the verifier's round-2 note): axe on the check and on the review that warns
  for (const theme of ['light', 'dark'] as const)
    test(`axe, ${theme}: "Checking the last save…" while it runs, then the review that warns`, async ({ page }) => {
      await openForm(page, 'case=plain', theme)
      const { mod } = await shortcutKeys(page)
      await queueApply(page, { error: 'CHANGE_OUTCOME_UNKNOWN' })
      await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
      await page.keyboard.press(`${mod}+KeyS`)
      const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
      await expect(dialog).toContainText('Finzytrack cannot tell whether this change was saved.')
      await page.keyboard.press('Escape')
      await settleChange(page, 'plan-plain-1', 'pending')
      await page.keyboard.press(`${mod}+KeyS`)
      await expect(dialog).toContainText('Your last save is still running.')
      await checkA11y(page)
      await settleChange(page, 'plan-plain-1', 'unknown')
      await expect(dialog).toContainText('Check Activity before saving again.')
      await expect(dialog).toContainText('Finzytrack cannot tell whether your last save went through.')
      // the review of the new plan, not its preview (S0271: these lines show while Save is still disabled)
      await expect(dialog.getByRole('button', { name: /^Save/ })).toBeEnabled()
      await checkA11y(page)
    })
})

test.describe('[EP-31] [CAP-TXN-SAVE] the review at 400 px', () => {
  test.use({ viewport: { width: 400, height: 800 } })
  test('nothing goes past the window’s edge; the buttons stay in view', async ({ page }) => {
    await openForm(page, 'case=breaks')
    const { mod } = await shortcutKeys(page)
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await page.keyboard.press(`${mod}+KeyS`)
    const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
    await expect(dialog).toContainText('Liabilities:Card')
    await settled(page)
    const fits = await page.evaluate(() => {
      const width = document.documentElement.clientWidth
      const dlg = document.querySelector('[role="dialog"]')
      const past = [...(dlg?.querySelectorAll('*') ?? [])].filter((e) => {
        if (e.closest('[role="region"][aria-label="Transactions in this change"]') !== null) return false
        return e.getBoundingClientRect().right > width + 0.5
      })
      return { page: document.documentElement.scrollWidth <= width, past: past.map((e) => e.tagName).slice(0, 3) }
    })
    expect(fits).toEqual({ page: true, past: [] })
    await expect(dialog.getByRole('button', { name: /^Save 1 transaction, 1 warning/ })).toBeInViewport()
    await checkA11y(page)
  })
})

// S1027 (the UX red team's UX-7, UX-17): at a normal window width the review shows the posting amounts without
// scrolling sideways, and the table of one currency names it in its header (conventions §3, MR2-3). Must not pass: the
// Amount column cut off at the dialog's right edge (the base: 770 px wide, Amount behind the table's own scroll), or a
// Currency column on a one-currency table.
test.describe('[CAP-TXN-SAVE] the review at 1400 px shows the amounts (S1027)', () => {
  test.use({ viewport: { width: 1400, height: 900 } })
  test('the Amount column is inside the table’s visible box; its header names the currency', async ({ page }) => {
    await openForm(page, 'case=breaks')
    const { mod } = await shortcutKeys(page)
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await page.keyboard.press(`${mod}+KeyS`)
    const dialog = page.getByRole('dialog') // S1027 (UX-4): its title follows the outcome
    await expect(dialog).toContainText('Liabilities:Card')
    await settled(page)
    const region = dialog.getByRole('region', { name: 'Transactions in this change' })
    const amount = region.getByRole('columnheader', { name: 'Amount (EUR)' })
    await expect(amount).toBeVisible()
    await expect(region.getByRole('columnheader', { name: 'Currency' })).toHaveCount(0)
    const inside = await amount.evaluate((cell) => {
      const box = cell.closest('[role="region"]')?.getBoundingClientRect()
      const r = cell.getBoundingClientRect()
      return box !== undefined && r.left >= box.left && r.right <= box.right + 0.5
    })
    expect(inside).toBe(true)
    // the amount itself, not only its header
    await expect(region.getByRole('gridcell', { name: '70.00' }).first()).toBeInViewport({ ratio: 1 })
  })
})
