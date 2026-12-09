// [INV-33] [INV-22] [INV-16] [INV-18] [CAP-DATA-UNDO] Undo in the window in real Chromium and WebKit over the invented
// servers (S0280, S-U2 U2-10; boards 1, 5, 6), by the keyboard alone: on Activity, ⌥Z on a row undoes it at once with
// the toast and focus stays on the row, which then reads "Undone"; an undo that adds a warning opens the Undo preview
// with focus on its table, where Enter undoes nothing and ⌘↵ undoes, and focus goes back to the row; the ⋯ menu's
// "Undo this and every later change by …" asks first (Cancel focused) and then tells one summary; a change's page
// undoes with ⌥Z; the saved toast's Undo (⌥T, Tab, Enter) undoes a window save. axe in both themes on the preview.
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled, shortcutKeys } from '../keys'

const WS = '0123456789abcdef' // the gallery harness's invented workspace (HARNESS_WORKSPACE)

async function openActivity(page: Page, query = '', theme: 'light' | 'dark' = 'light'): Promise<void> {
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  await page.routeWebSocket(/^ws:\/\/localhost:5299\//, () => undefined)
  await page.goto(`/dev/gallery/activity/w/${WS}/activity?count=12&${query}theme=${theme}`)
  await expect(page.getByRole('heading', { level: 1, name: 'Activity' })).toBeVisible()
}

/** Queues the next `changes.propose_undo` answers of the invented Activity server. */
async function queuePropose(page: Page, answer: Record<string, unknown>): Promise<void> {
  await page.evaluate((a) => {
    ;(window as unknown as { __activityServer: { proposeUndo: (x: unknown) => void } }).__activityServer.proposeUndo(a)
  }, answer)
}
const appliesOf = (page: Page) =>
  page.evaluate(
    () =>
      (window as unknown as { __activityServer: { reads: { path: string }[] } }).__activityServer.reads.filter(
        (r) => r.path === 'changes.apply',
      ).length,
  )
const activeRow = (page: Page) =>
  page.evaluate(() => document.activeElement?.closest('tbody')?.id.replace(/^.*-b-/, '') ?? null)

/** Tab into the table, then ↓ until the row `id` is active. */
async function toRow(page: Page, id: string): Promise<void> {
  const grid = page.getByRole('grid', { name: 'Changes' })
  await expect(grid).toContainText('Claude Desktop')
  await grid.locator('[role="gridcell"][tabindex="0"]').focus()
  for (let i = 0; i < 30 && (await activeRow(page)) !== id; i += 1) await page.keyboard.press('ArrowDown')
  expect(await activeRow(page)).toBe(id)
}

test.describe('[INV-33] [CAP-DATA-UNDO] Undo on Activity by the keyboard alone', () => {
  test.use({ viewport: { width: 1400, height: 900 } })

  test('⌥Z undoes the row at once: the toast, focus stays, the row then reads Undone', async ({ page }) => {
    await openActivity(page)
    await toRow(page, 'c0')
    await page.keyboard.press('Alt+KeyZ')
    await expect(page.getByText('Undone.', { exact: true })).toBeVisible()
    await expect(page.getByText('3 transactions removed.')).toBeVisible()
    expect(await activeRow(page)).toBe('c0')
    await expect(page.locator('tbody[id$="-b-c0"]')).toContainText('Undone')
    expect(await appliesOf(page)).toBe(1)
  })

  for (const theme of ['light', 'dark'] as const)
    test(`an undo that adds a warning opens the preview (${theme}); Enter undoes nothing, ⌘↵ undoes, focus back on the row`, async ({
      page,
    }) => {
      await openActivity(page, '', theme)
      const { mod } = await shortcutKeys(page)
      await queuePropose(page, { plan: 'warn' })
      await toRow(page, 'c0')
      await page.keyboard.press('Alt+KeyZ')
      const dialog = page.getByRole('dialog', { name: 'Undo preview' })
      await expect(dialog).toContainText('This undo breaks a balance that matched your statement.')
      await expect(dialog).toContainText('Undo “Add 3 transactions dated 2026-11-28 to 2026-11-30.”')
      expect(
        await page.evaluate(
          () => document.activeElement?.closest('[aria-label="Transactions in this change"]') != null,
        ),
      ).toBe(true)
      await settled(page)
      await checkA11y(page)
      await page.keyboard.press('Enter')
      expect(await appliesOf(page)).toBe(0)
      await page.keyboard.press(`${mod}+Enter`)
      await expect(dialog).toHaveCount(0)
      await expect(page.getByText('3 transactions removed.')).toBeVisible()
      expect(await appliesOf(page)).toBe(1)
      expect(await activeRow(page)).toBe('c0')
    })

  test('the ⋯ menu: "Undo this and every later change by …" asks first, Cancel focused; then one summary', async ({
    page,
  }) => {
    await openActivity(page, 'agent=Claude+Desktop&')
    await toRow(page, 'c10')
    await page.keyboard.press('.')
    const item = page.getByRole('menuitem', { name: /Undo this and every later change by Claude Desktop/ })
    await expect(item).toBeVisible()
    await item.focus()
    await page.keyboard.press('Enter')
    const question = page.getByRole('alertdialog')
    await expect(question).toContainText('Undo 3 changes by Claude Desktop (agent)?')
    await expect(question.getByRole('button', { name: 'Cancel' })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(question.getByRole('button', { name: 'Undo 3 changes' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByText('Undone 3 changes by Claude Desktop (agent).')).toBeVisible()
    expect(await appliesOf(page)).toBe(3)
  })

  test('a change’s page: ⌥Z undoes it, focus stays on Undo', async ({ page }) => {
    await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
    await page.routeWebSocket(/^ws:\/\/localhost:5299\//, () => undefined)
    await page.goto(`/dev/gallery/activity/w/${WS}/activity/c0?count=12`)
    const undo = page.getByRole('button', { name: 'Undo', exact: true })
    await expect(undo).toBeVisible()
    await undo.focus()
    await page.keyboard.press('Alt+KeyZ')
    await expect(page.getByText('3 transactions removed.')).toBeVisible()
    await expect(undo).toBeFocused()
    await expect(page.getByText('Already undone.')).toBeVisible()
  })
})

test.describe('[INV-33] [CAP-DATA-UNDO] the saved toast’s Undo', () => {
  test.use({ viewport: { width: 1400, height: 900 } })

  test('⌘S saves; ⌥T reaches the toast, Tab to Undo, Enter undoes the save', async ({ page }) => {
    await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
    await page.routeWebSocket(/^ws:\/\/localhost:5299\//, () => undefined)
    await page.goto(`/dev/gallery/proposal/w/${WS}/transactions?case=plain`)
    await expect(page.getByRole('heading', { name: 'Transactions', level: 1 })).toBeVisible()
    const { mod } = await shortcutKeys(page)
    await page.getByRole('heading', { name: 'Transactions', level: 1 }).focus()
    await page.keyboard.press(`${mod}+KeyS`)
    await expect(page.getByText('Saved 1 transaction.')).toBeVisible()
    await page.keyboard.press('Alt+KeyT')
    const undo = page.getByRole('button', { name: 'Undo', exact: true })
    for (let i = 0; i < 4 && !(await undo.evaluate((e) => e === document.activeElement)); i += 1)
      await page.keyboard.press('Tab')
    await expect(undo).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByText('1 transaction removed.')).toBeVisible()
  })
})
