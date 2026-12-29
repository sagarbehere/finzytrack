// [CAP-NOTIFY-SERVER] [CAP-DATA-ENGINE-JOBS] [INV-33] The open's drive notices in the shell (S0212, BL-0166; engine-jobs
// §11): the shell's own wiring, from the answer that opened a workspace to the band. The answers are the contract's
// (tests/unit/fixtures/boot.ts and switch.ts) with a drive notice added, served at the routes; keyboard only. The boot's
// workspace shows its notice; a switch's screen takes it away; a switch that opens another workspace shows only that
// one's; a switch that ends with the old workspace still open ("stayed") shows the old one's again (S0212 verifier F1).
import type { Page } from '@playwright/test'

import type { BootData, DriveNotice, SwitchData, WorkspacesData } from '../src/api/schemas'
import { readyAfterUndoAnswer, readyAnswer } from '../tests/unit/fixtures/boot'
import { switchAnswers as S } from '../tests/unit/fixtures/switch'
import { workspacesAnswers as W } from '../tests/unit/fixtures/workspaces'
import { expect, test } from './harness/fixtures'
import { shortcutKeys } from './keys'
import { noLoadErrors } from './loadErrors'

const META = { request_id: 'r', workspace_id: null, ledger_version: null, config_version: null }

test.beforeEach(async ({ page }) => {
  await noLoadErrors(page)
})

type Answer = BootData | SwitchData | WorkspacesData

/** Serve `answers` for `method` at `path` (a glob), one per request, repeating the last. */
async function serve(page: Page, method: string, path: string, answers: Answer[]): Promise<void> {
  let n = 0
  await page.route(path, async (route) => {
    if (route.request().method() !== method) {
      await route.fallback()
      return
    }
    const answer = answers[Math.min(n, answers.length - 1)]
    n += 1
    await route.fulfill({ json: { data: answer, meta: META } })
  })
}

// The server's words (`save_text`); the frontend shows the first sentence in bold, then the rest
const USB: DriveNotice = {
  key: 'save.best_effort_drive',
  text:
    "This drive (for example a USB stick or network share) can't replace files in one safe step. Finzytrack still " +
    'keeps a backup of every save.',
}
const SHARE: DriveNotice = {
  key: 'save.best_effort_share',
  text: 'Your ledger is on a network drive. Finzytrack keeps the previous version in its backup on this computer.',
}
const USB_TITLE = "This drive (for example a USB stick or network share) can't replace files in one safe step."
const SHARE_TITLE = 'Your ledger is on a network drive.'

/** The boot's Personal (aaaa…) opened on a USB stick. */
function bootOnUsb(): BootData {
  if (readyAnswer.workspace === null) throw new Error('no workspace in the ready fixture')
  return { ...readyAnswer, workspace: { ...readyAnswer.workspace, drive_notices: [USB] } }
}

/** The switch to Business (bbbb…) opened it on a network share. */
function openedOnShare(): SwitchData {
  const end = S.OPENED.end
  if (end?.workspace == null) throw new Error('no opened workspace in the fixture')
  return { ...S.OPENED, end: { ...end, workspace: { ...end.workspace, drive_notices: [SHARE] } } }
}

/** Every workspace's load errors: one error (registered after `noLoadErrors`, so it answers first). */
async function oneLoadError(page: Page): Promise<void> {
  await page.route('**/api/w/*/ops/ledger.errors*', async (route) => {
    const ws = /\/api\/w\/([^/]+)\//.exec(new URL(route.request().url()).pathname)?.[1] ?? null
    const error = {
      id: 1,
      source_file: '/books/main.beancount',
      line_number: 3,
      message: 'Bad.',
      error_type: 'ValidationError',
    }
    await route.fulfill({ json: { data: { total: 1, errors: [error] }, meta: { ...META, workspace_id: ws } } })
  })
}

/** The band's lines, in order (the main region's status, a switch's screen, is not one of them). */
const bandLines = (page: Page) => page.locator('[role="status"]:not(main [role="status"])')

const notice = (page: Page, title: string) => page.getByRole('status').filter({ hasText: title })
const active = (page: Page) => expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link')).toHaveCount(9)

async function switchToBusiness(page: Page): Promise<void> {
  const { mod } = await shortcutKeys(page)
  await page.keyboard.press(`${mod}+o`)
  await expect(page.getByRole('dialog', { name: 'Workspaces' })).toBeVisible()
  await expect(page.locator(':focus')).toContainText('Open now') // the rows are read; focus on the open one
  await page.keyboard.press('ArrowDown')
  await expect(page.locator(':focus')).toContainText('Business')
  await page.keyboard.press('Enter')
}

test.describe('[CAP-NOTIFY-SERVER] [INV-33] the drive notices follow the workspace the shell shows', () => {
  test("the boot's notice; a switch's screen takes it away; Stay brings it back", async ({ page }) => {
    await serve(page, 'GET', '**/api/boot', [bootOnUsb()])
    await serve(page, 'GET', '**/api/workspaces', [W.FOUR])
    await serve(page, 'GET', '**/api/switch', [S.IDLE, S.ASSESSING])
    await serve(page, 'POST', '**/api/workspaces/*/open', [S.ASSESSING])
    await serve(page, 'POST', '**/api/switch/stay', [S.STAYED])
    await page.goto('/assistant')
    await active(page)
    await expect(notice(page, USB_TITLE)).toHaveCount(1)
    await switchToBusiness(page)
    await expect(page.getByRole('main').getByRole('heading', { level: 1 })).toHaveText('Checking Business…')
    await expect(notice(page, USB_TITLE)).toHaveCount(0)
    await page.keyboard.press('Escape') // Stay (D1)
    await active(page)
    await expect(notice(page, USB_TITLE)).toHaveCount(1) // the stayed answer tells none; the shell kept Personal's
  })

  test("a switch that opens Business shows only Business's notice", async ({ page }) => {
    await serve(page, 'GET', '**/api/boot', [bootOnUsb()])
    await serve(page, 'GET', '**/api/workspaces', [W.FOUR])
    await serve(page, 'GET', '**/api/switch', [S.IDLE, openedOnShare()])
    await serve(page, 'POST', '**/api/workspaces/*/open', [S.OPENING])
    await page.goto('/assistant')
    await active(page)
    await expect(notice(page, USB_TITLE)).toHaveCount(1)
    await switchToBusiness(page)
    await expect(notice(page, SHARE_TITLE)).toHaveCount(1)
    await expect(notice(page, USB_TITLE)).toHaveCount(0)
  })

  // S0212 fix round 2 (owner, 2026-12-03: "Data notices first (Recommended)"): the load errors arrive after the drive
  // notice (their read follows the open) and still come first
  test('the load errors, read after the open, show above the drive notice', async ({ page }) => {
    await serve(page, 'GET', '**/api/boot', [bootOnUsb()])
    await serve(page, 'GET', '**/api/switch', [S.IDLE])
    await page.route('**/api/w/*/ops/ledger.errors*', async (route) => {
      const ws = /\/api\/w\/([^/]+)\//.exec(new URL(route.request().url()).pathname)?.[1] ?? null
      const error = {
        id: 1,
        source_file: '/books/Personal/main.beancount',
        line_number: 3,
        message: 'Bad.',
        error_type: 'ValidationError',
      }
      await route.fulfill({ json: { data: { total: 1, errors: [error] }, meta: { ...META, workspace_id: ws } } })
    })
    await page.goto('/assistant')
    await active(page)
    const band = page.getByRole('status').filter({ hasText: /Your ledger has 1 error\.|can't replace files/ })
    await expect(band).toHaveCount(2)
    await expect(band.nth(0)).toContainText('Your ledger has 1 error.')
    await expect(band.nth(1)).toContainText(USB_TITLE)
  })

  // S0212 fix round 2: every data notice ranks above the drive notice, though the drive notice arrived with the answer
  test("the boot's undone save and the load errors rank above the drive notice", async ({ page }) => {
    if (readyAfterUndoAnswer.workspace === null) throw new Error('no workspace in the fixture')
    const answer: BootData = {
      ...readyAfterUndoAnswer,
      workspace: { ...readyAfterUndoAnswer.workspace, drive_notices: [USB] },
    }
    await serve(page, 'GET', '**/api/boot', [answer])
    await serve(page, 'GET', '**/api/switch', [S.IDLE])
    await oneLoadError(page)
    await page.goto('/assistant')
    await active(page)
    const lines = bandLines(page)
    await expect(lines).toHaveCount(3)
    await expect(lines.nth(0)).toContainText('Finzytrack undid an interrupted save in Personal.')
    await expect(lines.nth(1)).toContainText('Your ledger has 1 error.')
    await expect(lines.nth(2)).toContainText(USB_TITLE)
  })

  test("a switch's undone save, its action's outcome and the load errors rank above the drive notice", async ({
    page,
  }) => {
    const end = S.OPENED_KEPT.end
    if (end?.workspace == null || end.acted === null) throw new Error('no opened workspace in the fixture')
    const kept: SwitchData = {
      ...S.OPENED_KEPT,
      end: { ...end, workspace: { ...end.workspace, drive_notices: [SHARE] } },
    }
    await serve(page, 'GET', '**/api/boot', [readyAnswer])
    await serve(page, 'GET', '**/api/workspaces', [W.FOUR])
    await serve(page, 'GET', '**/api/switch', [S.IDLE, kept])
    await serve(page, 'POST', '**/api/workspaces/*/open', [S.OPENING])
    await oneLoadError(page)
    await page.goto('/assistant')
    await active(page)
    await switchToBusiness(page)
    await expect(notice(page, 'Your ledger has 1 error.')).toHaveCount(1)
    const lines = bandLines(page)
    await expect(lines).toHaveCount(3)
    await expect(lines.nth(0)).toContainText('Finzytrack undid an interrupted save in Business.')
    await expect(lines.nth(1)).toContainText(end.acted.text)
    await expect(lines.nth(2)).toContainText('Your ledger has 1 error.')
    await expect(page.getByRole('button', { name: '1 more notice' })).toBeVisible() // the share's, folded
  })
})
