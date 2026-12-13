// [CAP-DATA-BOOT] The boot states inside the shell (S0175; board `BootInShell.dc.html`, owner 2026-11-29: "I want Boot
// states B"). The run's sidecar gives the real READY boot of the harness's demo workspace; the states it cannot reach
// in a shared run (recovering, every problem, no workspace) are its contract's answers served at `/api/boot`
// (tests/unit/fixtures/boot.ts, typed by the generated contract). In every problem state the menu is inactive, the page
// shortcuts do nothing, the screen shows the server's words, and the page passes axe in light and dark.
import type { Page } from '@playwright/test'

import type { BootData } from '../src/api/schemas'
import {
  bootAnswers,
  openingAnswer,
  readyAfterUndoAnswer,
  readyAnswer,
  recoveringAnswer,
} from '../tests/unit/fixtures/boot'
import { checkA11y, expect, test } from './harness/fixtures'
import { settled, shortcutKeys } from './keys'
import { noLoadErrors } from './loadErrors'

const META = { request_id: 'r', workspace_id: null, ledger_version: null, config_version: null }

// S0207: the fixture workspaces' load errors (the run's sidecar does not know them)
test.beforeEach(async ({ page }) => {
  await noLoadErrors(page)
})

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

/** Whether `locator`'s text is drawn in the theme token `token` (computed colours compared in the page). */
async function drawnIn(page: Page, selector: string, token: string): Promise<boolean> {
  return page.evaluate(
    ([sel, tok]) => {
      const el = document.querySelector(sel)
      if (!el) throw new Error(`no ${sel}`)
      const probe = document.createElement('span')
      probe.style.color = `var(--${tok})`
      document.body.append(probe)
      const want = getComputedStyle(probe).color
      probe.remove()
      return getComputedStyle(el).color === want
    },
    [selector, token] as const,
  )
}

/** Whether every element `selector` matches (at least one) is drawn in `token` (S0196, BL-0334: every inactive item). */
async function allDrawnIn(page: Page, selector: string, token: string): Promise<boolean> {
  return page.evaluate(
    ([sel, tok]) => {
      const els = [...document.querySelectorAll(sel)]
      if (els.length === 0) throw new Error(`no ${sel}`)
      const probe = document.createElement('span')
      probe.style.color = `var(--${tok})`
      document.body.append(probe)
      const want = getComputedStyle(probe).color
      probe.remove()
      return els.every((el) => getComputedStyle(el).color === want)
    },
    [selector, token] as const,
  )
}

test.describe('[CAP-DATA-BOOT] boot states inside the shell', () => {
  test('the harness workspace boots READY through the real sidecar and the shell is active', async ({ page }) => {
    await page.goto('/assistant')
    await expect(nav(page).getByRole('link')).toHaveCount(9)
    const { hint } = await shortcutKeys(page)
    await expect(page.getByRole('button', { name: `Workspace: workspace (${hint('O')})` })).toBeVisible()
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('AI Assistant')
    // The current page is drawn in the active item's colours (S0175 verifier F1).
    expect(await drawnIn(page, 'nav a[aria-current="page"]', 'sidebar-accent-foreground')).toBe(true)
    expect(await drawnIn(page, 'nav a:not([aria-current])', 'sidebar-foreground')).toBe(true)
  })

  test("a server that does not answer shows the API layer's message, and Try again asks again", async ({
    page,
    problems,
  }) => {
    let n = 0
    await page.route('**/api/boot', async (route) => {
      n += 1
      if (n === 1) await route.fulfill({ status: 503, body: 'down' })
      else await route.fulfill({ json: { data: readyAnswer, meta: META } })
    })
    await page.goto('/assistant')
    const alert = page.getByRole('main').getByRole('alert')
    await expect(alert.getByRole('heading', { level: 1 })).toBeVisible()
    await expect(page).toHaveTitle(await alert.getByRole('heading', { level: 1 }).innerText())
    await checkA11y(page)
    await alert.getByRole('button', { name: 'Try again' }).press('Enter')
    await expect(nav(page).getByRole('link')).toHaveCount(9)
    // The deliberate 503 is the harness's recorded problem (its HTTP error and the console's failed load); no other.
    expect(problems.filter((p) => !p.includes('/api/boot') && !p.includes('503'))).toEqual([])
    problems.length = 0
  })

  test('while the boot recovers, the shell shows the status and polls until the boot has ended', async ({ page }) => {
    const served = await serveBoot(page, [recoveringAnswer, recoveringAnswer, readyAnswer])
    await page.goto('/assistant')
    const status = page.getByRole('main').getByRole('status')
    await expect(status.getByRole('heading', { level: 1 })).toHaveText('Checking for unfinished saves…')
    await expect(nav(page).getByRole('link')).toHaveCount(0)
    await checkA11y(page)
    await expect(nav(page).getByRole('link')).toHaveCount(9)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('AI Assistant')
    const after = served.count()
    expect(after).toBe(3)
    await page.waitForTimeout(1500) // no polling once the boot has ended
    expect(served.count()).toBe(after)
  })

  test('while the workspace opens the shell says so and polls; then the undone notice shows in the band (S0184)', async ({
    page,
  }) => {
    const served = await serveBoot(page, [openingAnswer, openingAnswer, readyAfterUndoAnswer])
    await page.goto('/assistant')
    const status = page.getByRole('main').getByRole('status')
    await expect(status.getByRole('heading', { level: 1 })).toHaveText('Opening Personal…')
    await expect(nav(page).getByRole('link')).toHaveCount(0)
    await checkA11y(page)
    await expect(nav(page).getByRole('link')).toHaveCount(9)
    expect(served.count()).toBe(3)
    const notice = page.getByRole('status').filter({ hasText: 'Finzytrack undid an interrupted save in Personal.' })
    await expect(notice).toHaveCount(1)
    await checkA11y(page)
    // INV-33: Dismiss is reached and pressed with the keyboard
    const dismiss = notice.getByRole('button', { name: 'Dismiss' })
    await dismiss.focus()
    await page.keyboard.press('Enter')
    await expect(notice).toHaveCount(0)
  })

  // Every state the shell shows instead of a page: each answer that ends the boot without opening the shell, and the
  // two that poll (S0184 V4, INV-33: the open in progress runs the same keyboard flow), with their status heading.
  const states: [string, BootData, string | null][] = [
    ...Object.entries(bootAnswers).map(([state, answer]): [string, BootData, null] => [state, answer, null]),
    ['RECOVERING', recoveringAnswer, 'Checking for unfinished saves…'],
    ['OPENING', openingAnswer, 'Opening Personal…'],
  ]
  for (const [state, answer, status] of states) {
    test(`${state}: the server's words in the shell, the menu inactive, axe clean in light and dark`, async ({
      page,
    }) => {
      await serveBoot(page, [answer])
      await page.emulateMedia({ colorScheme: 'light' })
      await page.goto('/assistant')
      const { mod, hint } = await shortcutKeys(page)
      const problem = answer.app.problem ?? answer.engine ?? answer.workspace?.problem ?? null
      if (status !== null) {
        await expect(page.getByRole('main').getByRole('status').getByRole('heading', { level: 1 })).toHaveText(status)
      } else if (problem) {
        const alert = page.getByRole('main').getByRole('alert')
        await expect(alert.getByRole('heading', { level: 1 })).toHaveText(problem.message)
        if (problem.cause) await expect(alert).toContainText(problem.cause)
        await expect(alert).toContainText(problem.next_step)
      } else {
        await expect(page.getByRole('heading', { level: 1 })).toHaveText('Welcome to Finzytrack')
      }
      await expect(nav(page).getByRole('link')).toHaveCount(0)
      // Every inactive item, Settings included, is drawn in muted-foreground (visual-language §5; S0175 verifier F1,
      // F2; S0196, BL-0334: light here, dark below), and the window title names the screen (F7).
      await expect(nav(page).locator('[aria-disabled="true"]')).toHaveCount(9)
      expect(await allDrawnIn(page, 'nav [aria-disabled="true"]', 'muted-foreground')).toBe(true)
      await expect(page).toHaveTitle(await page.getByRole('heading', { level: 1 }).innerText())
      await expect(page.getByRole('combobox', { name: `Search (${hint('K')})` })).toBeDisabled()
      await page.keyboard.press(`${mod}+1`)
      await expect(page).toHaveURL(/\/assistant$/)
      // The shortcut list still opens: help works in every state.
      await page.keyboard.press('?')
      await expect(page.getByRole('dialog', { name: 'Keyboard shortcuts' })).toBeVisible()
      await page.keyboard.press('Escape')
      await checkA11y(page)
      await page.emulateMedia({ colorScheme: 'dark' })
      await expect(page.locator('html')).toHaveClass(/(^|\s)dark(\s|$)/)
      await settled(page)
      expect(await allDrawnIn(page, 'nav [aria-disabled="true"]', 'muted-foreground')).toBe(true)
      await checkA11y(page)
    })
  }
})
