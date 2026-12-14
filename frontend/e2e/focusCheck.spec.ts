// [BL-0323] [CAP-DATA-EXTERNAL-EDIT] [INV-33] The focus check against the run's real sidecar and engine (S0206; the
// owner's "F2: on focus and ⌘R (Recommended)", 2026-12-01; S0205 built the route): when the window gains focus and
// on ⌘R, the shell asks `GET /api/w/{ws}/ops/workspace.version`; an edit made outside the app (here: a comment appended to the
// demo's ledger, as an editor would) is seen by the next check as a newer `ledger_version`, and the page stays as it
// was (no reload, no dialog). Driven by the keyboard (⌘R); the focus is the window's own event.
import { appendFileSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

import type { Page, Response } from '@playwright/test'

import { expect, test } from './harness/fixtures'
import { shortcutKeys } from './keys'

const generation = (version: string) => Number(version.slice(0, version.indexOf('/')))

/** The next answer of the focus check, after `act`. */
async function nextCheck(page: Page, act: () => Promise<void>): Promise<string> {
  const answer: Promise<Response> = page.waitForResponse((r) =>
    /\/api\/w\/[0-9a-f]{16}\/ops\/workspace\.version$/.test(r.url()),
  )
  await act()
  const r = await answer
  expect(r.status()).toBe(200)
  const body = (await r.json()) as { data: { ledger_version: string } }
  return body.data.ledger_version
}

test.describe('[BL-0323] [CAP-DATA-EXTERNAL-EDIT] [INV-33] the focus check', () => {
  test('window focus and ⌘R ask; an outside edit is seen as a newer version, and the page stays', async ({
    page,
    demo,
  }) => {
    // A page with no reads of its own: since S0329 Accounts reads its tree and balances, and again after an outside
    // edit; in CI's WebKit the check after the edit got no answer in 30 s (the CI run on 8e64da76; S0329's 3e328f6a moved the
    // same shape elsewhere). What this flow checks is the shell's, not a page's.
    await page.goto('/assistant')
    await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: /Accounts/ })).toBeVisible()
    const { mod } = await shortcutKeys(page)
    await page.evaluate(() => Reflect.set(window, '__ftS0206', 'kept'))

    const first = await nextCheck(page, async () => {
      await page.evaluate(() => window.dispatchEvent(new FocusEvent('focus')))
    })
    const same = await nextCheck(page, async () => {
      await page.keyboard.press(`${mod}+r`)
    })
    expect(same).toBe(first) // nothing changed on disk

    // The worker's demo is shared by its tests: its bytes are put back after (S0206 verifier Q2), so no later test
    // depends on this one's order.
    const ledger = join(demo.path, 'main.beancount')
    const original = readFileSync(ledger)
    try {
      appendFileSync(ledger, '\n; S0206: an edit made outside Finzytrack\n')
      const after = await nextCheck(page, async () => {
        await page.evaluate(() => window.dispatchEvent(new FocusEvent('focus')))
      })
      expect(generation(after)).toBeGreaterThan(generation(first))
    } finally {
      writeFileSync(ledger, original)
    }

    expect(await page.evaluate(() => Reflect.get(window, '__ftS0206') as unknown)).toBe('kept')
    await expect(page.getByRole('alertdialog')).toHaveCount(0)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('AI Assistant')
  })
})
