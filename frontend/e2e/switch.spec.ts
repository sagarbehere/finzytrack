// [CAP-WS-SWITCH] [INV-33] [INV-18] The switch, blocked and quit screens (S0195; the owner's picks on the switch
// mock-up, 2026-11-30: "A1, B2, C2. The rest looks good." and "D1"). The states a shared run cannot reach are the
// contract's answers served at the routes (tests/unit/fixtures/switch.ts and boot.ts, the backend's own answers);
// the presses are recorded, so a flow sees each one sent once. Every flow is keyboard only (no mouse event): focus on
// arrival, Tab order, Enter, Esc per D1, `?`, the page shortcuts silent while a switch or a quit runs; axe in light and
// dark. The last flow is the real sidecar's: a Reopen of the harness's demo workspace (a switch to its own key).
import type { Page } from '@playwright/test'

import type { BootData, QuitData, SwitchData } from '../src/api/schemas'
import { bootAnswers } from '../tests/unit/fixtures/boot'
import { quitAnswers as Q, switchAnswers as S } from '../tests/unit/fixtures/switch'
import { checkA11y, expect, test } from './harness/fixtures'
import { settled, shortcutKeys } from './keys'
import { noLoadErrors } from './loadErrors'

const META = { request_id: 'r', workspace_id: null, ledger_version: null, config_version: null }

// S0207: the fixture workspaces' load errors (the run's sidecar does not know them)
test.beforeEach(async ({ page }) => {
  await noLoadErrors(page)
})

type Answer = BootData | SwitchData | QuitData | { status: number; error: object }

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
    if (answer !== undefined && 'error' in answer && 'status' in answer) {
      await route.fulfill({ status: answer.status, json: { error: answer.error, meta: META } })
    } else {
      await route.fulfill({ json: { data: answer, meta: META } })
    }
  })
}

const nav = (page: Page) => page.getByRole('navigation', { name: 'Main' })
const focused = (page: Page) => page.locator(':focus')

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
  await settled(page) // the harness's own axe at the end measures settled colours
}

const CHANGED = {
  status: 409,
  error: {
    code: 'CONFIRMATION_CHANGED',
    class: 'conflict',
    message: 'What you confirmed has changed since you looked at it, so Finzytrack did not do it.',
    data_safe: true,
    next_step: 'Look at the screen again, then choose again.',
    issues: [],
    retryable: false,
    retry_after_ms: null,
    details: null,
    correlation_id: 'c1',
    outcome: null, // S1052: the server's outcome for the code
  },
}

test.describe('[CAP-WS-SWITCH] [INV-33] the switch screens, keyboard only', () => {
  test('assessing: Stay is focused, the page shortcuts and ⌘O are silent, ? works, Esc stays (D1)', async ({
    page,
  }) => {
    const presses: Press[] = []
    await serve(page, 'GET', '**/api/switch', [S.ASSESSING, S.ASSESSING], presses)
    await serve(page, 'POST', '**/api/switch/stay', [S.STAYED], presses)
    await page.goto('/assistant')
    const status = page.getByRole('main').getByRole('status')
    await expect(status.getByRole('heading', { level: 1 })).toHaveText('Checking Business…')
    await expect(page).toHaveTitle('Checking Business…')
    await expect(focused(page)).toHaveText('Stay in Personal')
    await bothThemes(page)
    const { mod } = await shortcutKeys(page)
    await page.keyboard.press(`${mod}+3`)
    await page.keyboard.press(`${mod}+o`)
    await expect(page).toHaveURL(/\/assistant$/)
    await expect(nav(page).getByRole('link')).toHaveCount(0)
    await page.keyboard.press('?')
    const list = page.getByRole('dialog', { name: 'Keyboard shortcuts' })
    await expect(list).toContainText('While Finzytrack switches workspaces or quits, page shortcuts do nothing.')
    await page.keyboard.press('Escape')
    await expect(list).toHaveCount(0)
    await expect(focused(page)).toHaveText('Stay in Personal')
    await page.keyboard.press('Escape')
    await expect(nav(page).getByRole('link')).toHaveCount(9)
    await expect(focused(page)).toHaveAttribute('aria-label', /^Workspace: Personal/)
    expect(presses).toEqual([{ path: '/api/switch/stay', body: null }])
  })

  test("the switch's own job: Cancel focused, Esc does nothing (D1), Enter cancels; then Retry and Back", async ({
    page,
  }) => {
    const presses: Press[] = []
    await serve(page, 'GET', '**/api/switch', [S.RECOVERING_QUEUED, S.RECOVERING_QUEUED], presses)
    await serve(page, 'POST', '**/api/switch/cancel', [S.CANCELLED], presses)
    await serve(page, 'POST', '**/api/workspaces/aaaaaaaaaaaaaaaa/open', [S.ASSESSING], presses)
    await page.goto('/assistant')
    await expect(page.getByRole('main').getByRole('status')).toContainText('Waiting for: Saving…')
    await expect(focused(page)).toHaveText('Cancel')
    await bothThemes(page)
    await page.keyboard.press('Escape')
    await page.waitForTimeout(300)
    expect(presses).toEqual([])
    await page.keyboard.press('Enter')
    const alert = page.getByRole('main').getByRole('alert')
    await expect(alert.getByRole('heading', { level: 1 })).toHaveText('Switch cancelled.')
    await expect(focused(page)).toHaveText('Retry')
    await bothThemes(page)
    await page.keyboard.press('Tab')
    await expect(focused(page)).toHaveText('Back to Personal')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('main').getByRole('status')).toContainText('Checking Business…')
    expect(presses).toEqual([
      { path: '/api/switch/cancel', body: null },
      { path: '/api/workspaces/aaaaaaaaaaaaaaaa/open', body: { retry: false } },
    ])
  })

  test('needs the user with the current workspace open: the heading is focused, Tab reaches Retry then Stay, Esc stays', async ({
    page,
  }) => {
    const presses: Press[] = []
    await serve(page, 'GET', '**/api/switch', [S.NEEDS_USER], presses)
    await page.goto('/assistant')
    const alert = page.getByRole('main').getByRole('alert')
    const words = S.NEEDS_USER.end?.workspace?.problem
    await expect(alert.getByRole('heading', { level: 1 })).toHaveText(words?.message ?? 'missing')
    await expect(alert).toContainText(words?.cause ?? 'missing')
    await expect(focused(page)).toHaveRole('heading')
    await bothThemes(page)
    await page.keyboard.press('Tab')
    await expect(focused(page)).toHaveText('Retry')
    await page.keyboard.press('Tab')
    await expect(focused(page)).toHaveText('Stay in Personal')
    await page.keyboard.press('Escape')
    await expect(nav(page).getByRole('link')).toHaveCount(9)
    await expect(focused(page)).toHaveAttribute('aria-label', /^Workspace: Personal/)
    expect(presses).toEqual([])
  })

  test("not opened, broken: the server's words; a broken switch offers nothing and its card has focus", async ({
    page,
  }) => {
    const presses: Press[] = []
    await serve(page, 'GET', '**/api/switch', [S.BROKEN], presses)
    await page.goto('/assistant')
    const alert = page.getByRole('main').getByRole('alert')
    await expect(alert.getByRole('heading', { level: 1 })).toHaveText('Something went wrong inside Finzytrack.')
    await expect(alert).toContainText('The switch did not finish. Quit Finzytrack and open it again.')
    await expect(alert.getByRole('button')).toHaveCount(0)
    await expect(focused(page)).toHaveRole('alert')
    await expect(
      page.getByRole('status').filter({ hasText: 'Finzytrack undid an interrupted save in Business.' }),
    ).toHaveCount(1)
    await bothThemes(page)
  })

  test("opened: the shell opens the target and the outcome of the blocked screen's action is in the band", async ({
    page,
  }) => {
    const presses: Press[] = []
    await serve(page, 'GET', '**/api/switch', [S.OPENED_KEPT], presses)
    await page.goto('/assistant')
    await expect(nav(page).getByRole('link')).toHaveCount(9)
    await expect(nav(page)).toContainText('Business')
    await expect(page.getByRole('status').filter({ hasText: S.OPENED_KEPT.end?.acted?.text ?? 'missing' })).toHaveCount(
      1,
    )
    await bothThemes(page)
  })
})

test.describe('[CAP-WS-SWITCH] [INV-33] the blocked screen (B2), keyboard only', () => {
  test("the files, the numbered choices, Keep's confirmation; a changed confirmation is shown and never re-sent", async ({
    page,
    problems,
  }) => {
    const presses: Press[] = []
    await serve(page, 'GET', '**/api/switch', [S.BLOCKED], presses)
    await serve(page, 'POST', '**/api/workspaces/bbbbbbbbbbbbbbbb/open', [CHANGED], presses)
    await page.goto('/assistant')
    const alert = page.getByRole('main').getByRole('alert').first()
    await expect(focused(page)).toHaveRole('heading')
    await expect(page.getByRole('list', { name: 'Files' })).toContainText('2026.bean.kept-s1-j7')
    const choices = page.getByRole('list', { name: 'What to do' }).getByRole('button')
    await expect(choices).toHaveText(['1Retry', '2Keep the files as they are now', '3Back to Personal'])
    await bothThemes(page)
    await page.keyboard.press('Tab')
    await expect(focused(page)).toHaveText('1Retry')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowDown')
    await expect(focused(page)).toHaveText('3Back to Personal')
    await page.keyboard.press('2')
    await expect(focused(page)).toHaveText('2Keep the files as they are now')
    expect(presses).toEqual([]) // a number moves to a choice; it never presses by itself
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('alertdialog', { name: 'Keep the files as they are now?' })
    await expect(dialog).toContainText('Finzytrack will stop trying to undo the unfinished save in Business')
    await expect(focused(page)).toHaveText('Cancel')
    await bothThemes(page)
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    await expect(focused(page)).toHaveText('2Keep the files as they are now')
    await page.keyboard.press('Enter')
    await expect(focused(page)).toHaveText('Cancel')
    await page.keyboard.press('Tab')
    await expect(focused(page)).toHaveText('Keep the files as they are now')
    await page.keyboard.press('Enter')
    await expect(focused(page)).toContainText(CHANGED.error.message)
    await expect(focused(page)).toContainText(CHANGED.error.next_step)
    await page.waitForTimeout(500)
    expect(presses).toEqual([
      { path: '/api/workspaces/bbbbbbbbbbbbbbbb/open', body: { retry: false, confirm: '<confirm id>' } },
    ])
    await expect(alert).toBeVisible()
    // The deliberate 409 is the harness's recorded problem (its HTTP error and the console's failed load); no other.
    expect(problems.filter((p) => !p.includes('409') && !p.includes('/open'))).toEqual([])
    problems.length = 0
    await bothThemes(page)
  })

  test("a refused action's outcome is a focused strip in the server's words", async ({ page }) => {
    const presses: Press[] = []
    await serve(page, 'GET', '**/api/switch', [S.BLOCKED_REFUSED], presses)
    await page.goto('/assistant')
    const acted = S.BLOCKED_REFUSED.end?.acted
    await expect(focused(page)).toContainText(acted?.text ?? 'missing')
    await expect(focused(page)).toContainText(acted?.cause ?? 'missing')
    await bothThemes(page)
  })

  test("at boot: Retry and Keep name the boot's workspace by its key; Enter on Retry starts the switch", async ({
    page,
  }) => {
    const presses: Press[] = []
    await serve(page, 'GET', '**/api/boot', [bootAnswers.RECOVERY_BLOCKED], presses)
    await serve(page, 'GET', '**/api/switch', [S.IDLE, S.ASSESSING], presses)
    await serve(page, 'POST', '**/api/workspaces/aaaaaaaaaaaaaaaa/open', [S.ASSESSING], presses)
    await page.goto('/assistant')
    const choices = page.getByRole('list', { name: 'What to do' }).getByRole('button')
    // S0196 (BL-0333): Open another workspace is the last choice at boot
    await expect(choices).toHaveText(['1Retry', '2Keep the files as they are now', '3Open another workspace'])
    await bothThemes(page)
    await choices.first().focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('main').getByRole('status')).toContainText('Checking Business…')
    expect(presses).toEqual([{ path: '/api/workspaces/aaaaaaaaaaaaaaaa/open', body: { retry: true } }])
  })
})

test.describe('[CAP-WS-SWITCH] [INV-33] the quit screen (C2), keyboard only', () => {
  test('nothing to press at first; Quit anyway… after the delay; Keep waiting focused; a changed confirmation is shown again', async ({
    page,
  }) => {
    const presses: Press[] = []
    await serve(page, 'GET', '**/api/app/quiesce', [Q.FINISHING_SAVE], presses)
    await serve(page, 'POST', '**/api/app/quiesce/anyway', [Q.ANYWAY_CHANGED, Q.DONE], presses)
    await page.goto('/assistant')
    const status = page.getByRole('main').getByRole('status')
    await expect(status.getByRole('heading', { level: 1 })).toHaveText('Finishing your last change…')
    await expect(status.getByRole('button')).toHaveCount(0)
    await expect(focused(page)).toHaveRole('status')
    await bothThemes(page)
    const anyway = status.getByRole('button', { name: 'Quit anyway…' })
    await expect(anyway).toBeVisible({ timeout: 10_000 })
    await expect(focused(page)).toHaveRole('status') // it appeared without taking focus
    await page.keyboard.press('Tab')
    await expect(focused(page)).toHaveText('Quit anyway…')
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('alertdialog', { name: 'Quit now?' })
    await expect(dialog).toContainText('2 more changes waiting to be saved will not be saved.')
    await expect(dialog.getByRole('alert')).toHaveCount(0) // a first confirmation has no lead
    await expect(focused(page)).toHaveText('Keep waiting')
    await bothThemes(page)
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    await expect(focused(page)).toHaveText('Quit anyway…')
    await page.keyboard.press('Enter')
    await page.keyboard.press('Tab')
    await expect(focused(page)).toHaveText('Quit anyway')
    await page.keyboard.press('Enter')
    await expect(dialog).toContainText('1 more change waiting to be saved will not be saved.')
    await expect(dialog.getByRole('alert')).toHaveText(Q.ANYWAY_CHANGED.lead ?? 'missing') // the server's lead
    await expect(focused(page)).toHaveText('Keep waiting')
    await bothThemes(page)
    await page.waitForTimeout(500)
    expect(presses).toHaveLength(1) // shown again, never sent by itself
    await page.keyboard.press('Tab')
    await page.keyboard.press('Enter')
    await expect(status.getByRole('heading', { level: 1 })).toHaveText('Finzytrack is closing.')
    expect(presses).toEqual([
      { path: '/api/app/quiesce/anyway', body: { saving: true, waiting: 2, recovering: false, making: 0 } },
      { path: '/api/app/quiesce/anyway', body: { saving: true, waiting: 1, recovering: false, making: 0 } },
    ])
    await bothThemes(page)
  })
})

test.describe('[CAP-WS-SWITCH] a real switch through the sidecar', () => {
  test('a Reopen of the demo workspace (a switch to its own key): the page shows nothing live until the switch is known, then its progress, then the opened workspace', async ({
    page,
    request,
    run,
  }) => {
    await page.goto('/assistant')
    await expect(nav(page).getByRole('link')).toHaveCount(9)
    const boot = (await (await request.get(`${run.backend}/api/boot`)).json()) as { data: BootData }
    const key = boot.data.workspace?.key
    expect(key, 'the boot names the open workspace by its registry key (S0195)').toMatch(/^[0-9a-f]{16}$/)
    // Every answer of the switch the page reads, in order.
    const seen: SwitchData[] = []
    page.on('response', (response) => {
      if (response.request().method() !== 'GET' || !response.url().endsWith('/api/switch')) return
      void response.json().then((body: { data: SwitchData }) => seen.push(body.data))
    })
    // The page's first read of the switch is held until the switch has started, so the page reads it under way.
    let release: () => void = () => undefined
    const started = new Promise<void>((resolve) => {
      release = resolve
    })
    let first = true
    await page.route('**/api/switch', async (route) => {
      if (first && route.request().method() === 'GET') {
        first = false
        await started
      }
      await route.fallback()
    })
    await page.reload()
    // Until the switch answers, the shell is not active: no page and no shortcut on the old workspace (round 1, V2).
    const main = page.getByRole('main')
    await expect(main.getByRole('heading', { level: 1 })).toHaveText('Starting Finzytrack…')
    await expect(nav(page).getByRole('link')).toHaveCount(0)
    const open = await request.post(`${run.backend}/api/workspaces/${key ?? ''}/open`, { data: {} })
    expect(open.status()).toBe(200)
    release()
    // The switch's progress card (A1), then the opened workspace.
    await expect(
      main.getByRole('status').getByRole('heading', { level: 1 }).filter({ hasNotText: 'Starting Finzytrack…' }),
    ).toBeVisible()
    await expect(nav(page).getByRole('link')).toHaveCount(0)
    await expect.poll(() => seen.at(-1)?.end?.outcome, { timeout: 30_000 }).toBe('OPENED')
    expect(seen[0]?.phase, 'the first answer the page read was under way').toMatch(
      /^(ASSESSING|CLOSING|RECOVERING|OPENING)$/,
    )
    expect(seen.at(-1)?.target?.key).toBe(key)
    await expect(nav(page).getByRole('link')).toHaveCount(9)
    await expect(focused(page)).toHaveText('AI Assistant') // the page's heading (the Keyboard board; V6)
    await expect(page.getByRole('button', { name: /^Workspace: workspace/ })).toBeVisible()
    await checkA11y(page)
  })
})
