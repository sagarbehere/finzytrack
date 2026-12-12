// [L9.M-1] [L9.M-3] [CAP-UI-UNSAVED-GUARD] [INV-33] [INV-16] The unsaved-change guard by keyboard alone, in real
// Chromium and WebKit (S0202), through the dev gallery's "Unsaved changes" section (the gallery is a dev-server page,
// left out of the build; playwright.config.ts runs these projects against `vite` on its own port). No mouse event is
// sent. Pinned: an arrow key on the tabs asks "Discard unsaved changes?" with Cancel focused; Enter there keeps the
// tab, the edit and focus on the open tab; Discard opens the other tab with focus on it; a leave button asks the same
// question and Esc stays; the lost-edits notice is in the band. axe runs in both themes with the question open.
import type { Locator, Page } from '@playwright/test'

import { checkA11y, expect, test } from '../harness/fixtures'
import { settled } from '../keys'
import { quietDevClient } from './devClient'

async function openGallery(page: Page, theme: 'light' | 'dark' = 'light'): Promise<Locator> {
  // The dev server's client opens a WebSocket for hot reload; answered here by a socket that reaches nothing (the
  // harness refuses every real WebSocket, INV-24), and the page is never reloaded.
  await quietDevClient(page)
  await page.goto(`/dev/gallery?theme=${theme}`)
  const section = page.locator('section[aria-labelledby="g-guards"]')
  await section.scrollIntoViewIfNeeded()
  return section
}

const question = (page: Page) => page.getByRole('alertdialog', { name: 'Discard unsaved changes?' })

/** Type an unsaved edit into the guarded note, by keyboard. */
async function edit(page: Page, section: Locator): Promise<Locator> {
  const note = section.getByRole('textbox', { name: 'Rule for Grocery Mart' })
  await note.focus()
  await page.keyboard.press('End')
  await page.keyboard.type(':Food')
  await expect(note).toHaveValue('Expenses:Groceries:Food')
  return note
}

test.describe('[L9.M-1] [INV-33] a tab switch with unsaved edits, by keyboard', () => {
  test('→ asks with Cancel focused; Enter keeps the tab and the edit; Discard opens the other tab', async ({
    page,
  }) => {
    const section = await openGallery(page)
    const note = await edit(page, section)
    const rules = section.getByRole('tab', { name: 'Import rules' })
    const general = section.getByRole('tab', { name: 'General' })
    await page.keyboard.press('Shift+Tab') // from the field to the panel (a Tab stop of the WAI-ARIA tabs)
    await page.keyboard.press('Shift+Tab') // to the tab list, on the open tab
    await expect(rules).toBeFocused()
    await page.keyboard.press('ArrowRight')
    await expect(question(page)).toBeVisible()
    await expect(question(page).getByRole('button', { name: 'Cancel' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(question(page)).toBeHidden()
    await expect(rules).toHaveAttribute('aria-selected', 'true')
    await expect(rules).toBeFocused()
    await expect(note).toHaveValue('Expenses:Groceries:Food')

    await page.keyboard.press('ArrowRight')
    await expect(question(page).getByRole('button', { name: 'Cancel' })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(question(page).getByRole('button', { name: 'Discard' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(general).toHaveAttribute('aria-selected', 'true')
    await expect(general).toBeFocused()
    await expect(section.getByRole('tabpanel')).toContainText('No general settings')
  })
})

test.describe('[L9.M-3] [INV-33] leaving with unsaved edits, by keyboard', () => {
  test('a leave asks; Esc stays with the edit; with no edits it leaves at once', async ({ page }) => {
    const section = await openGallery(page)
    const status = section.getByRole('status').filter({ hasNotText: 'were lost' })
    const leave = section.getByRole('button', { name: 'Open Budgets' })
    await leave.focus()
    await page.keyboard.press('Enter')
    await expect(status).toHaveText('Left for Budgets.')
    await expect(question(page)).toBeHidden()

    const note = await edit(page, section)
    await leave.focus()
    await page.keyboard.press('Enter')
    await expect(question(page).getByRole('button', { name: 'Cancel' })).toBeFocused()
    await page.keyboard.press('Escape')
    await expect(question(page)).toBeHidden()
    await expect(status).toHaveText('Stayed: the edits are kept.')
    await expect(leave).toBeFocused()
    await expect(note).toHaveValue('Expenses:Groceries:Food')
  })

  test('the lost-edits notice names the workspace', async ({ page }) => {
    const section = await openGallery(page)
    await expect(section.getByRole('status').filter({ hasText: 'were lost' })).toHaveText(
      /Unsaved changes in Home Books were lost\.\s+The window was closed or reloaded before they were saved\./,
    )
  })
})

test.describe('[INV-18] the question passes axe', () => {
  for (const theme of ['light', 'dark'] as const) {
    test(`with the question open, ${theme}`, async ({ page }) => {
      const section = await openGallery(page, theme)
      await edit(page, section)
      await page.keyboard.press('Shift+Tab')
      await page.keyboard.press('Shift+Tab')
      await page.keyboard.press('ArrowRight')
      await expect(question(page)).toBeVisible()
      await settled(page)
      await checkA11y(page)
    })
  }
})
