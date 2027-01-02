// [CAP-UI-ROUTER] [CAP-UI-NAV] [ADR-0018] [BL-0102] [INV-33] The workspace routes in the built app, keyboard only
// (S0220; design/specs/verticals/A-transactions.md Part B, B.1.3): a v0.3 path is rehomed under the open workspace
// with its query; Query has left the sidebar and ⌘7 opens Activity (S0252); a page address naming another workspace never
// shows the open workspace's page, sends no request for that workspace, and Tab and Enter reach the open workspace's
// page. Whether a move to another workspace's address asks about unsaved edits is tested in the real shell harness
// (tests/unit/app/shell/workspaceRoutes.test.ts): no page of the built app holds edits yet.
import type { Page } from '@playwright/test'

import { checkA11y, expect, test } from './harness/fixtures'
import { activityRead, shortcutKeys } from './keys'

const nav = (page: Page) => page.getByRole('navigation', { name: 'Main' })
const KEY = /\/w\/([0-9a-f]{16})\//

async function openKey(page: Page): Promise<string> {
  await expect(page).toHaveURL(KEY)
  return KEY.exec(page.url())?.[1] ?? ''
}

test.describe('[ADR-0018] [CAP-UI-ROUTER] the workspace routes, keyboard only', () => {
  test('a v0.3 path is rehomed under the open workspace, its query kept', async ({ page }) => {
    await page.goto('/transactions?search=rent')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Transactions')
    const key = await openKey(page)
    expect(new URL(page.url()).pathname).toBe(`/w/${key}/transactions`)
    expect(new URL(page.url()).search).toBe('?search=rent')
  })

  test('/analyze opens Dashboards; Query is not in the sidebar and ⌘7 opens Activity (S0252)', async ({ page }) => {
    await page.goto('/analyze')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Dashboards')
    await expect(page).toHaveURL(/\/w\/[0-9a-f]{16}\/dashboards$/)
    await expect(nav(page).getByRole('link')).toHaveCount(9)
    await expect(nav(page).getByRole('link', { name: /Query/ })).toHaveCount(0)
    const { mod } = await shortcutKeys(page)
    const read = activityRead(page)
    await page.keyboard.press(`${mod}+7`)
    await expect(page).toHaveURL(/\/w\/[0-9a-f]{16}\/activity$/)
    await read
    await page.keyboard.press(`${mod}+4`)
    await expect(page).toHaveURL(/\/w\/[0-9a-f]{16}\/accounts$/)
  })

  test("an unregistered workspace's address shows the card, reads nothing of it; Tab and Enter go to the open one's page, focus on its heading", async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: 'light' })
    // S0329: the Accounts page reads the ledger; its reads end before the next address is loaded (a new document
    // cancels a read still running, which WebKit reports before the address changes)
    const finished = (op: string) => page.waitForEvent('requestfinished', (r) => r.url().includes(`/ops/${op}`))
    const read = Promise.all([finished('accounts.list'), finished('accounts.balances')])
    await page.goto('/accounts')
    const key = await openKey(page)
    await read
    const other = key === 'ffffffffffffffff' ? 'eeeeeeeeeeeeeeee' : 'ffffffffffffffff'
    const asked: string[] = []
    page.on('request', (r) => {
      if (new URL(r.url()).pathname.startsWith(`/api/w/${other}/`)) asked.push(r.url())
    })
    await page.goto(`/w/${other}/accounts`)
    const heading = page.getByRole('heading', { level: 1 })
    await expect(heading).toHaveText('This link names a workspace that is not on this computer.')
    await expect(heading).toBeFocused() // the card's heading, focus being nowhere else (O7)
    await checkA11y(page)
    // S0220 verifier V6: reached by Tab, as a keyboard user does
    const go = page.getByRole('button', { name: /^Go to Accounts in / })
    for (let i = 0; i < 20 && !(await go.evaluate((el) => el === document.activeElement)); i += 1)
      await page.keyboard.press('Tab')
    await expect(go).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(heading).toHaveText('Accounts')
    await expect(heading).toBeFocused() // S0220 verifier V4: never the body
    expect(new URL(page.url()).pathname).toBe(`/w/${key}/accounts`)
    expect(asked).toEqual([])
  })
})
