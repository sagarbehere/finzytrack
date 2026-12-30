// [INV-33] [INV-16] [INV-22] [CAP-TXN-SAVE] The Transactions page's kept draft in the built app against the real
// sidecar and the demo ledger, by the keyboard alone (S1066, A-transactions TS18; J-D2, Δ1, R2-D37, S.3; boards 4, 5,
// 9). A draft is staged as the window stages it (`transactions.drafts.stage`, the run's token: the window's caller),
// since editing on this page comes with TS19. The page reads it back on open and settles it with the server: the
// bottom bar ("Draft: 1 step · 1 transaction changed · nothing is saved yet", Save 1 transaction ⌘S) and the sidebar's
// dot ("Transactions, unsaved draft") show; leaving and coming back keeps it (leaving never asks); ⌘S saves it:
// the demo is not a test copy and `txn.batch` is not promoted (Δ6), so the save says "Not saved." with the registry's
// reason and the draft stays, unlocked (the settle proves its plan never saved); Discard… asks with focus on Cancel,
// Esc keeps the draft, then Tab and Enter discard it: the bar and the dot go. This spec writes the demo's kept draft,
// so it runs in a worker of its own (`ownRun`).
import type { APIRequestContext, Page } from '@playwright/test'

import { checkA11y, expect, test } from './harness/fixtures'
import type { Run } from './harness/policy'
import { shortcutKeys } from './keys'

test.use({ ownRun: true })

interface Envelope<T> {
  data: T
}
interface Block {
  id: string
  content_hash: string
  key_digest: string | null
  narration: string
}

async function openTransactions(page: Page): Promise<string> {
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Dashboards')
  const { mod } = await shortcutKeys(page)
  await page.keyboard.press(`${mod}+3`)
  await expect(page).toHaveURL(/\/w\/[0-9a-f]{16}\/transactions$/)
  await expect(page.getByRole('grid', { name: 'Transactions' })).toBeVisible()
  return /\/w\/([0-9a-f]{16})\//.exec(page.url())?.[1] ?? ''
}

/** One step staged as the window stages it: the newest transaction's narration set. */
async function stageOne(request: APIRequestContext, run: Run, ws: string): Promise<void> {
  const listed = await request.get(`${run.backend}/api/w/${ws}/ops/transactions.list?limit=1`)
  expect(listed.status(), await listed.text()).toBe(200)
  const [block] = ((await listed.json()) as Envelope<{ items: Block[] }>).data.items
  if (block?.key_digest == null) throw new Error('the demo has no editable transaction')
  const staged = await request.post(`${run.backend}/api/w/${ws}/ops/transactions.drafts.stage`, {
    data: {
      request_id: crypto.randomUUID(),
      append: [
        {
          label: 'Narration · 1 txn',
          reached_off_screen: false,
          scope: {
            kind: 'targets',
            targets: [{ id: block.id, content_hash: block.content_hash, key_digest: block.key_digest }],
          },
          action: { kind: 'set', field: 'narration', value: `${block.narration} (checked)` },
        },
      ],
    },
  })
  expect(staged.status(), await staged.text()).toBe(200)
}

test('[INV-33] [CAP-TXN-SAVE] a kept draft read back: the bar, the dot, kept on leaving, Not saved, Discard…', async ({
  page,
  request,
  run,
  problems,
}) => {
  const ws = await openTransactions(page)
  const { mod } = await shortcutKeys(page)
  const bar = page.getByRole('region', { name: /^Draft:/ })
  await expect(bar).toHaveCount(0)
  await stageOne(request, run, ws)

  // read back on open (another page, then ⌘3 again): the bar and the dot
  await page.keyboard.press(`${mod}+1`)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Dashboards')
  await page.reload()
  await expect(page.getByRole('link', { name: /Transactions, unsaved draft/ })).toBeVisible()
  await page.keyboard.press(`${mod}+3`)
  await expect(bar).toContainText('1 step')
  await expect(bar).toContainText('1 transaction changed · nothing is saved yet')
  await expect(bar.getByRole('button', { name: /^Save 1 transaction/ })).toBeVisible()
  await checkA11y(page)

  // leaving never asks, and the draft is kept
  await page.keyboard.press(`${mod}+1`)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Dashboards')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.keyboard.press(`${mod}+3`)
  await expect(bar).toContainText('1 step')

  // ⌘S from the search field: on this ledger the save is refused (not promoted), the draft stays and unlocks
  await page.getByRole('searchbox').focus()
  await page.keyboard.press(`${mod}+s`)
  await expect(page.getByText(/Not saved/).first()).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText(/test copy/).first()).toBeVisible()
  const dialog = page.getByRole('dialog')
  if ((await dialog.count()) > 0) {
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
  }
  await expect(bar).toContainText('1 step')
  // unlocked (the settle proved the plan never saved): no check under way, and the step's Undo is offered again
  await expect(bar).not.toContainText('Checking the last save')
  await bar.getByRole('button', { name: /^1 step$/ }).focus()
  await page.keyboard.press('Enter')
  const undo = page.getByRole('button', { name: /^Undo Narration/ })
  await expect(undo).toBeVisible()
  await expect(undo).not.toHaveAttribute('aria-disabled', 'true')
  await page.keyboard.press('Escape')
  // the refusal is the only error the flow meets (the apply's 403, UNPROMOTED_MUTATOR_ON_REAL_LEDGER)
  expect(problems.filter((p) => !p.includes('/ops/changes.apply') && !p.includes('403'))).toEqual([])
  problems.length = 0

  // Discard… asks, focus on Cancel; Esc keeps the draft; then Tab and Enter discard it
  await bar.getByRole('button', { name: /^Discard/ }).focus()
  await page.keyboard.press('Enter')
  const question = page.getByRole('alertdialog').or(page.getByRole('dialog'))
  await expect(question).toContainText('Discard the draft?')
  await expect(question).toContainText('1 step and 1 changed transaction will be lost.')
  await expect(question.getByRole('button', { name: 'Cancel' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(bar).toContainText('1 step')
  await bar.getByRole('button', { name: /^Discard/ }).focus()
  await page.keyboard.press('Enter')
  await expect(question.getByRole('button', { name: 'Cancel' })).toBeFocused()
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await expect(bar).toHaveCount(0)
  await expect(page.getByRole('link', { name: /unsaved draft/ })).toHaveCount(0)
  await checkA11y(page)
})
