// [CAP-WS-SWITCH] [INV-33] A real switch started from the switcher list (S0196, BL-0342): a run whose registry holds
// two workspaces (the launcher's `--second-workspace`: `<root>/second`, a copy of the demo booted once before the
// run's sidecar started), through the real sidecar, keyboard only: ⌘O lists both, the open one first focused, ↓ moves
// to the other, Enter switches; the shell then has the other workspace open, and the list says so.
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from './harness/fixtures'
import { shortcutKeys } from './keys'

test.use({ secondWorkspace: true })

const focused = (page: Page) => page.locator(':focus')
const switcher = (page: Page) => page.getByRole('dialog', { name: 'Workspaces' })
const nav = (page: Page) => page.getByRole('navigation', { name: 'Main' })

test('[CAP-WS-SWITCH] [INV-33] ⌘O, ↓, Enter: the second workspace opens through the real sidecar', async ({ page }) => {
  await page.goto('/accounts')
  await expect(nav(page).getByRole('link')).toHaveCount(9)
  const { mod, hint } = await shortcutKeys(page)
  await page.keyboard.press(`${mod}+o`)
  const list = switcher(page)
  await expect(list.getByRole('button')).toHaveCount(2)
  await expect(focused(page)).toContainText('workspace')
  await expect(focused(page)).toContainText('Open now')
  await expect(list.getByRole('button', { name: /second.*Available/ })).toBeVisible()
  await checkA11y(page)
  await page.keyboard.press('ArrowDown')
  await expect(focused(page)).toContainText('second')
  await page.keyboard.press('Enter')
  await expect(list).toHaveCount(0)
  // The switch's card while it runs, then the second workspace open (the real switch takes a few seconds).
  await expect(page.getByRole('button', { name: `Workspace: second (${hint('O')})` })).toBeVisible({ timeout: 30_000 })
  await expect(nav(page).getByRole('link')).toHaveCount(9)
  await expect(focused(page)).toHaveText('Accounts') // the page's heading (S0195, V6)
  await page.keyboard.press(`${mod}+o`)
  await expect(focused(page)).toContainText('second')
  await expect(focused(page)).toContainText('Open now')
  await expect(list.getByRole('button', { name: /workspace.*Available/ })).toBeVisible()
  await checkA11y(page)
  await page.keyboard.press('Escape')
})
