// [CAP-WS-SWITCH] [INV-33] [INV-18] The switcher list (S0196; the switch mock-up's frame "1 · The switcher", owner
// 2026-11-30: "The rest looks good"; BL-0342, BL-0333). The list's states a shared run cannot reach are the contract's
// answers served at `/api/workspaces` (tests/unit/fixtures/workspaces.ts, the backend's own answers); the presses are
// recorded, so a flow sees each one sent once. Keyboard only (no mouse event): ⌘O, focus on the open workspace's row,
// ↑ ↓, Enter, Esc with focus back; "Open another workspace" from a boot screen; axe in light and dark. The real switch
// from the list is `switcher-real.spec.ts` (a run with two registered workspaces).
import type { Page } from '@playwright/test'

import type { BootData, SwitchData, WorkspacesData } from '../src/api/schemas'
import { bootAnswers, readyAnswer } from '../tests/unit/fixtures/boot'
import { switchAnswers as S } from '../tests/unit/fixtures/switch'
import { workspacesAnswers as W } from '../tests/unit/fixtures/workspaces'
import { checkA11y, expect, test } from './harness/fixtures'
import { settled, shortcutKeys } from './keys'
import { noLoadErrors } from './loadErrors'

const META = { request_id: 'r', workspace_id: null, ledger_version: null, config_version: null }

// S0207: the fixture workspaces' load errors (the run's sidecar does not know them)
test.beforeEach(async ({ page }) => {
  await noLoadErrors(page)
})

type Answer = BootData | SwitchData | WorkspacesData

interface Press {
  path: string
  body: unknown
}

/** Serve `answers` for `method` at `path` (a glob), one per request, repeating the last; record the presses. */
async function serve(page: Page, method: string, path: string, answers: Answer[], presses: Press[]): Promise<void> {
  let n = 0
  await page.route(path, async (route) => {
    const request = route.request()
    if (request.method() !== method) {
      await route.fallback()
      return
    }
    if (method === 'POST') presses.push({ path: new URL(request.url()).pathname, body: request.postDataJSON() })
    const answer = answers[Math.min(n, answers.length - 1)]
    n += 1
    await route.fulfill({ json: { data: answer, meta: META } })
  })
}

const focused = (page: Page) => page.locator(':focus')
/** The shell is active (the boot and the switch answered): ⌘O works from here. */
const active = (page: Page) => expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link')).toHaveCount(9)
const switcher = (page: Page) => page.getByRole('dialog', { name: 'Workspaces' })

async function bothThemes(page: Page): Promise<void> {
  await page.emulateMedia({ colorScheme: 'light' })
  await settled(page)
  await checkA11y(page)
  await page.emulateMedia({ colorScheme: 'dark' })
  await expect(page.locator('html')).toHaveClass(/(^|\s)dark(\s|$)/)
  await settled(page)
  await checkA11y(page)
  await page.emulateMedia({ colorScheme: 'light' })
  await expect(page.locator('html')).not.toHaveClass(/(^|\s)dark(\s|$)/)
  await settled(page)
}

test.describe('[CAP-WS-SWITCH] [INV-33] the switcher list, keyboard only', () => {
  test('⌘O lists every workspace with its status; ↓ and Enter start one switch; the list closes for its card', async ({
    page,
  }) => {
    const presses: Press[] = []
    await serve(page, 'GET', '**/api/boot', [readyAnswer], presses) // Personal is open, as the list says
    await serve(page, 'GET', '**/api/workspaces', [W.FOUR], presses)
    await serve(page, 'GET', '**/api/switch', [S.IDLE, S.ASSESSING], presses)
    await serve(page, 'POST', '**/api/workspaces/*/open', [S.ASSESSING], presses)
    await page.goto('/assistant')
    await active(page)
    const { mod, hint } = await shortcutKeys(page)
    await expect(page.getByRole('button', { name: `Workspace: Personal (${hint('O')})` })).toBeVisible()
    await page.keyboard.press(`${mod}+o`)
    const list = switcher(page)
    await expect(list).toBeVisible()
    await expect(focused(page)).toContainText('Personal')
    await expect(focused(page)).toContainText('Open now')
    for (const words of ['Pinned', 'Recent', 'Available', 'Unavailable', 'Blocked', '/books/Archive', 'Family 2025'])
      await expect(list).toContainText(words)
    await bothThemes(page)
    await page.keyboard.press('ArrowDown')
    await expect(focused(page)).toContainText('Business')
    await page.keyboard.press('Enter')
    await expect(list).toHaveCount(0)
    const status = page.getByRole('main').getByRole('status')
    await expect(status.getByRole('heading', { level: 1 })).toHaveText('Checking Business…')
    expect(presses).toEqual([{ path: '/api/workspaces/bbbbbbbbbbbbbbbb/open', body: { retry: false } }])
  })

  test("Enter on the open workspace's row and Esc each close the list, focus back on the workspace button", async ({
    page,
  }) => {
    const presses: Press[] = []
    // The boot and the list agree (round 1, V4): the workspace button names the list's Open now row.
    await serve(page, 'GET', '**/api/boot', [readyAnswer], presses)
    await serve(page, 'GET', '**/api/workspaces', [W.FOUR], presses)
    await page.goto('/assistant')
    await active(page)
    const { mod, hint } = await shortcutKeys(page)
    const button = page.getByRole('button', { name: `Workspace: Personal (${hint('O')})` })
    await page.keyboard.press(`${mod}+o`)
    await expect(focused(page)).toContainText('Open now') // the rows are read; focus on the open one
    await page.keyboard.press('Enter')
    await expect(switcher(page)).toHaveCount(0)
    await expect(button).toBeFocused()
    await page.keyboard.press('Enter') // the focused workspace button opens it again
    await expect(switcher(page)).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(switcher(page)).toHaveCount(0)
    await expect(button).toBeFocused()
    expect(presses).toEqual([])
  })

  test("the app's problem shows its words in the list and no row", async ({ page }) => {
    const presses: Press[] = []
    await serve(page, 'GET', '**/api/workspaces', [W.APP_PROBLEM], presses)
    await page.goto('/assistant')
    await active(page)
    const { mod } = await shortcutKeys(page)
    await page.keyboard.press(`${mod}+o`)
    const list = switcher(page)
    await expect(list.getByRole('alert')).toContainText(W.APP_PROBLEM.problem?.message ?? 'missing')
    await expect(list.getByRole('button')).toHaveCount(0)
    await bothThemes(page)
  })

  test('a boot problem offers Open another workspace, which opens the list; Esc gives focus back to it', async ({
    page,
  }) => {
    const presses: Press[] = []
    await serve(page, 'GET', '**/api/boot', [bootAnswers.LEDGER_UNAVAILABLE], presses)
    await serve(page, 'GET', '**/api/workspaces', [W.NONE_OPEN], presses)
    await page.goto('/assistant')
    const alert = page.getByRole('main').getByRole('alert')
    await expect(alert.getByRole('heading', { level: 1 })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(focused(page)).toHaveText('Retry')
    await page.keyboard.press('Tab')
    await expect(focused(page)).toHaveText('Open another workspace')
    await page.keyboard.press('Enter')
    const list = switcher(page)
    await expect(list).toBeVisible()
    await expect(focused(page)).toContainText('Business') // none is open: the first row
    await bothThemes(page)
    await page.keyboard.press('Escape')
    await expect(list).toHaveCount(0)
    await expect(focused(page)).toHaveText('Open another workspace')
    expect(presses).toEqual([])
  })
})
