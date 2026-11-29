// [CAP-DATA-BOOT] The boot states inside the shell (S0175; board `BootInShell.dc.html`, owner 2026-11-29: "I want Boot
// states B"). The run's sidecar gives the real READY boot of the harness's demo workspace; the states it cannot reach
// in a shared run (recovering, every problem, no workspace) are its contract's answers served at `/api/boot`
// (tests/unit/fixtures/boot.ts, typed by the generated contract). In every problem state the menu is inactive, the page
// shortcuts do nothing, the screen shows the server's words, and the page passes axe in light and dark.
import type { Page } from '@playwright/test'

import type { BootData } from '../src/api/schemas'
import { bootAnswers, readyAnswer, recoveringAnswer } from '../tests/unit/fixtures/boot'
import { checkA11y, expect, test } from './harness/fixtures'
import { settled, shortcutKeys } from './keys'

const META = { request_id: 'r', workspace_id: null, ledger_version: null, config_version: null }

/** Serve `answers` at /api/boot, one per request, repeating the last. */
async function serveBoot(page: Page, answers: BootData[]): Promise<{ count: () => number }> {
  let n = 0
  await page.route('**/api/boot', async (route) => {
    const data = answers[Math.min(n, answers.length - 1)]
    n += 1
    await route.fulfill({ json: { data, meta: META } })
  })
  return { count: () => n }
}

const nav = (page: Page) => page.getByRole('navigation', { name: 'Main' })

test.describe('[CAP-DATA-BOOT] boot states inside the shell', () => {
  test('the harness workspace boots READY through the real sidecar and the shell is active', async ({ page }) => {
    await page.goto('/accounts')
    await expect(nav(page).getByRole('link')).toHaveCount(9)
    const { hint } = await shortcutKeys(page)
    await expect(page.getByRole('button', { name: `Workspace: workspace (${hint('O')})` })).toBeVisible()
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Accounts')
  })

  test('while the boot recovers, the shell shows the status and polls until the boot has ended', async ({ page }) => {
    const served = await serveBoot(page, [recoveringAnswer, recoveringAnswer, readyAnswer])
    await page.goto('/accounts')
    const status = page.getByRole('main').getByRole('status')
    await expect(status.getByRole('heading', { level: 1 })).toHaveText('Checking for unfinished saves…')
    await expect(nav(page).getByRole('link')).toHaveCount(0)
    await checkA11y(page)
    await expect(nav(page).getByRole('link')).toHaveCount(9)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Accounts')
    const after = served.count()
    expect(after).toBe(3)
    await page.waitForTimeout(1500) // no polling once the boot has ended
    expect(served.count()).toBe(after)
  })

  for (const [state, answer] of Object.entries(bootAnswers)) {
    test(`${state}: the server's words in the shell, the menu inactive, axe clean in light and dark`, async ({
      page,
    }) => {
      await serveBoot(page, [answer])
      await page.emulateMedia({ colorScheme: 'light' })
      await page.goto('/accounts')
      const { mod, hint } = await shortcutKeys(page)
      const problem = answer.engine ?? answer.workspace?.problem ?? null
      if (problem) {
        const alert = page.getByRole('main').getByRole('alert')
        await expect(alert.getByRole('heading', { level: 1 })).toHaveText(problem.message)
        if (problem.cause) await expect(alert).toContainText(problem.cause)
        await expect(alert).toContainText(problem.next_step)
      } else {
        await expect(page.getByRole('heading', { level: 1 })).toHaveText('Welcome to Finzytrack')
      }
      await expect(nav(page).getByRole('link')).toHaveCount(0)
      await expect(page.getByRole('combobox', { name: `Search (${hint('K')})` })).toBeDisabled()
      await page.keyboard.press(`${mod}+1`)
      await expect(page).toHaveURL(/\/accounts$/)
      // The shortcut list still opens: help works in every state.
      await page.keyboard.press('?')
      await expect(page.getByRole('dialog', { name: 'Keyboard shortcuts' })).toBeVisible()
      await page.keyboard.press('Escape')
      await checkA11y(page)
      await page.emulateMedia({ colorScheme: 'dark' })
      await expect(page.locator('html')).toHaveClass(/(^|\s)dark(\s|$)/)
      await settled(page)
      await checkA11y(page)
    })
  }
})
