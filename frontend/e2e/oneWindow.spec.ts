// [CAP-TXN-SAVE] S1078 fix round 3 (the red team's RT3-E1, RT3-1; a stated limit until BL-1204, EP-34): one window
// edits a workspace's draft. Until the server lets only one window edit, a first stage the server applied whose answer
// was lost is sent again with no draft id; if another window ended that draft meanwhile, the server makes a new draft
// holding the step, so a discarded step comes back (visible in the bar; an edit of it is caught by TARGET_CHANGED at
// the save). BL-1204 closes it; this flow then passes.
import type { Locator, Page } from '@playwright/test'

import { fixme } from './fixme'
import { expect, test } from './harness/fixtures'
import { apiForward } from './harness/policy'
import { shortcutKeys } from './keys'

test.use({ ownRun: true })

async function openTransactions(page: Page): Promise<void> {
  await page.emulateMedia({ colorScheme: 'light' })
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Dashboards')
  const { mod } = await shortcutKeys(page)
  await page.keyboard.press(`${mod}+3`)
  await expect(page.getByRole('grid', { name: 'Transactions' })).toBeVisible()
}

async function payee(p: Page, g: Locator, down: number, text: string): Promise<void> {
  await g.locator('[tabindex="0"]').first().focus()
  for (let i = 0; i < down; i += 1) await p.keyboard.press('ArrowDown')
  const index = await g
    .getByRole('columnheader', { name: /^Payee/ })
    .first()
    .getAttribute('aria-colindex')
  for (let i = 0; i < 20; i += 1) {
    const at = await p.evaluate(() => document.activeElement?.getAttribute('aria-colindex') ?? null)
    if (at === index) break
    await p.keyboard.press(Number(at ?? '0') < Number(index) ? 'ArrowRight' : 'ArrowLeft')
  }
  await p.keyboard.type(text)
  await p.keyboard.press('Enter')
}

test.fixme(
  'RT3-E1: a first stage applied, its answer lost; another window discards the draft; the next edit here never brings the step back',
  fixme({ id: 'BL-1204', due: 'L-A', reason: 'one window edits the workspace (EP-34) closes RT3-1' }),
  async ({ page, run, baseURL }) => {
    await page.setViewportSize({ width: 1600, height: 1500 })
    await openTransactions(page)
    const grid = page.getByRole('grid', { name: 'Transactions' })
    const bar = page.getByRole('region', { name: /^Draft:/ })
    await page.route('**/ops/transactions.drafts.stage', async (route) => {
      const headers = Object.fromEntries(
        Object.entries(await route.request().allHeaders()).filter(([name]) => name !== 'host'),
      )
      await route.fetch({ url: apiForward(route.request().url(), baseURL ?? '', run.backend) ?? '', headers })
      await route.abort('connectionreset')
    })
    await payee(page, grid, 0, 'RT A')
    await expect(bar).toContainText('1 step')
    await page.unroute('**/ops/transactions.drafts.stage')
    const page2 = await page.context().newPage()
    await openTransactions(page2)
    const bar2 = page2.getByRole('region', { name: /^Draft:/ })
    await expect(bar2).toContainText('1 step')
    await bar2.getByRole('button', { name: /^Discard/ }).focus()
    await page2.keyboard.press('Enter')
    const ask = page2.getByRole('alertdialog', { name: 'Discard the draft?' })
    await ask.getByRole('button', { name: /^Discard/ }).focus()
    await page2.keyboard.press('Enter')
    await expect(bar2).toHaveCount(0)
    await page.bringToFront()
    await payee(page, grid, 2, 'RT B')
    const read = page2.waitForResponse((r) => r.url().includes('/ops/transactions.drafts.get'))
    await page2.reload()
    const answer = (await (await read).json()) as { data: { draft: unknown } }
    expect(JSON.stringify(answer.data.draft)).not.toContain('RT A')
  },
)
