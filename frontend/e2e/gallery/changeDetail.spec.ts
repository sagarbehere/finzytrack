// [INV-33] [INV-18] [EP-31] [CAP-AI-PROPOSALS] [CAP-ACT-REVIEWED] A change's page in real Chromium and WebKit over the
// invented Activity server (S0263, S-U2 U2-6; `/dev/gallery/activity/w/<ws>/activity/<id>`; boards 2, 3): by the
// keyboard alone from the list (Tab to the table, Enter opens the change; Tab walks Back, the header's buttons, the
// strip's account, the pills' button, the tabs; → opens the File diff, whose panel is the next stop; ⌥R marks the change;
// ⌘[ returns to the list with focus on its row); axe in both themes; at 400 px nothing goes past the window's edge (the
// transaction table scrolls inside its own box).
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled, shortcutKeys, tabTo } from '../keys'
import { quietDevClient } from './devClient'

const WS = '0123456789abcdef' // the gallery harness's invented workspace (HARNESS_WORKSPACE)

async function openPath(
  page: Page,
  path: string,
  query = 'count=12',
  theme: 'light' | 'dark' = 'light',
): Promise<void> {
  // the table's tests let the clock run (Vue's listener timestamps under a frozen clock; see table.spec.ts)
  await page.clock.setSystemTime(Date.parse('2026-12-04T10:00:00Z'))
  await quietDevClient(page)
  await page.goto(`/dev/gallery/activity/w/${WS}/${path}?${query}&theme=${theme}`)
}

const activeRow = (page: Page) =>
  page.evaluate(() => document.activeElement?.closest('tbody')?.id.replace(/^.*-b-/, '') ?? '')
const focusedName = (page: Page) =>
  page.evaluate(() => {
    const el = document.activeElement
    return el === null ? '' : (el.getAttribute('aria-label') ?? el.textContent.trim())
  })

test.describe('[INV-33] [CAP-ACT-REVIEWED] a change’s page by the keyboard alone', () => {
  test.use({ viewport: { width: 1400, height: 900 } })

  test('Enter from the list, Tab through the page, → to the diff, ⌥R, then ⌘[ back to the row', async ({ page }) => {
    await openPath(page, 'activity')
    await expect(page.getByRole('grid', { name: 'Changes' })).toContainText('Claude Desktop')
    await page.getByRole('heading', { name: 'Activity' }).focus()
    for (let i = 0; i < 20; i++) {
      await page.keyboard.press('Tab')
      if (await page.evaluate(() => document.activeElement?.closest('[role="grid"] tbody') != null)) break
    }
    await expect.poll(() => activeRow(page)).toBe('c0')
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(new RegExp(`/w/${WS}/activity/c0$`))
    const title = page.getByRole('heading', { level: 1 })
    await expect(title).toHaveText('Add 3 transactions dated 2026-11-28 to 2026-11-30.')

    // Tab order: Back, the header's buttons, the strip's account, the pills' button, the tabs
    await title.focus()
    const seen: string[] = []
    for (let i = 0; i < 12; i++) {
      await page.keyboard.press('Tab')
      const name = await focusedName(page)
      seen.push(name)
      if (name === 'Transactions (3)') break
    }
    expect(seen.slice(0, 4)).toEqual([
      'Looks right',
      'Next not reviewed',
      'Show transactions (2026-11-28 to 2026-11-30)',
      'Copy link',
    ])
    expect(seen).toContain('Liabilities:Card')
    expect(seen).toContain('1 more')
    expect(seen.at(-1)).toBe('Transactions (3)')
    await page.keyboard.press('ArrowRight')
    await expect(page.getByRole('tab', { name: 'File diff (1 file)' })).toHaveAttribute('aria-selected', 'true')
    // the open tab's panel, then the diff's own region
    await tabTo(page, 'Changes to main.beancount', 3)
    await expect(page.getByRole('region', { name: 'Changes to main.beancount' })).toBeFocused()

    // ⌥R from the page: the mark is sent, the pill and the button go
    await page.keyboard.press('Alt+KeyR')
    await expect(page.getByRole('button', { name: 'Looks right' })).toHaveCount(0)
    await expect(page.getByText('Not reviewed', { exact: true })).toHaveCount(0)

    // ⌘[ (the shell's Back): the list, focus on the row the page was opened from
    const { mod } = await shortcutKeys(page)
    await page.keyboard.press(`${mod}+BracketLeft`)
    await expect(page).toHaveURL(new RegExp(`/w/${WS}/activity\\?`))
    await expect.poll(() => activeRow(page)).toBe('c0')
  })

  test('⌥J opens the next change not reviewed, and focus goes to its title', async ({ page }) => {
    await openPath(page, 'activity/c0')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(
      'Add 3 transactions dated 2026-11-28 to 2026-11-30.',
    )
    await expect(page.getByRole('button', { name: 'Looks right' })).toBeVisible()
    await page.getByRole('heading', { level: 1 }).focus()
    await tabTo(page, 'Next not reviewed')
    await page.keyboard.press('Alt+KeyJ')
    await expect(page).toHaveURL(new RegExp(`/w/${WS}/activity/c4$`))
    await expect(page.getByRole('heading', { level: 1 })).toBeFocused()
  })

  // S0294 (BL-0507; conventions §5, JA-3): ⌥N is "New …" on every page, and this page has nothing new to make
  test('⌥N opens nothing; the button and the `?` list name ⌥J', async ({ page }) => {
    await openPath(page, 'activity/c0')
    const apple = (await shortcutKeys(page)).mod === 'Meta'
    const button = page.getByRole('button', { name: 'Next not reviewed' })
    await expect(button).toContainText(apple ? '⌥J' : 'Alt+J')
    await expect(button).toHaveAttribute('aria-keyshortcuts', 'Alt+J')
    await page.getByRole('heading', { level: 1 }).focus()
    await page.keyboard.press('Alt+KeyN')
    await page.waitForTimeout(200)
    await expect(page).toHaveURL(new RegExp(`/w/${WS}/activity/c0(\\?|$)`))
    await page.keyboard.press('Shift+?')
    const dialog = page.getByRole('dialog', { name: 'Keyboard shortcuts' })
    await expect(dialog).toBeVisible()
    const group = dialog.getByRole('region', { name: 'This page' })
    await expect(group.locator('dl > div').filter({ hasText: 'Open the next change not reviewed' })).toContainText(
      apple ? '⌥J' : 'Alt+J',
    )
    await expect(group).not.toContainText(apple ? '⌥N' : 'Alt+N')
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
  })
})

test.describe('[INV-18] [CAP-AI-PROPOSALS] a change’s page in both themes (board 2)', () => {
  test.use({ viewport: { width: 1400, height: 900 } })
  for (const theme of ['light', 'dark'] as const)
    test(`axe, ${theme}: the agent’s change, the change that cannot be told, not found`, async ({ page }) => {
      for (const id of ['c0', 'c2', 'c999']) {
        await openPath(page, `activity/${id}`, 'count=12', theme)
        await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
        await expect(
          page.getByText(id === 'c999' ? 'This workspace has no record of that change.' : 'Status'),
        ).toBeVisible()
        await settled(page)
        await checkA11y(page)
      }
    })
})

test.describe('[EP-31] [CAP-AI-PROPOSALS] at 400 px (board 3)', () => {
  test.use({ viewport: { width: 400, height: 800 } })
  test('nothing goes past the window’s edge; the transactions scroll inside their own box', async ({ page }) => {
    await openPath(page, 'activity/c0')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(
      'Add 3 transactions dated 2026-11-28 to 2026-11-30.',
    )
    await expect(page.getByRole('grid', { name: 'Transactions in this change' })).toContainText('Market Hall')
    await settled(page)
    const fits = await page.evaluate(() => {
      const width = document.documentElement.clientWidth
      const past = [...document.querySelectorAll('main *')].filter((e) => {
        if (e.closest('[role="region"][aria-label="Transactions in this change"]') !== null) return false
        return e.getBoundingClientRect().right > width + 0.5
      })
      return { page: document.documentElement.scrollWidth <= width, past: past.map((e) => e.tagName).slice(0, 3) }
    })
    expect(fits).toEqual({ page: true, past: [] })
    await checkA11y(page)
    // fix round 1 (verifier T1): the File diff tab at 400 px wraps its lines; nothing goes past the edge
    await page.getByRole('tab', { name: 'File diff (1 file)' }).click()
    await expect(page.getByRole('region', { name: 'Changes to main.beancount' })).toBeVisible()
    await settled(page)
    const diffFits = await page.evaluate(() => {
      const width = document.documentElement.clientWidth
      const past = [...document.querySelectorAll('main *')].filter((e) => e.getBoundingClientRect().right > width + 0.5)
      return { page: document.documentElement.scrollWidth <= width, past: past.map((e) => e.tagName).slice(0, 3) }
    })
    expect(diffFits).toEqual({ page: true, past: [] })
    await checkA11y(page)
  })
})
