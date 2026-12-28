// [BL-0323] [CAP-DATA-EXTERNAL-EDIT] [INV-33] The shell asks the focus check (S0206; the owner's "F2: on focus and ⌘R
// (Recommended)", 2026-12-01): when the window gains focus (or the page becomes visible) and on ⌘R and the top bar's
// Refresh, before the re-read, with a workspace open; never while a switch or a quit holds the page, and never with
// no workspace open. The re-read of ⌘R (E10a) follows the check's end. A failed check shows as S0207's P5a says.
import { afterEach, describe, expect, it } from 'vitest'

import { switchAnswers as S } from '../../fixtures/switch'
import { fakeServer, held, key, mountShell, routes, settle, unmountAll } from '../switch/shell'

const A = 'aaaaaaaaaaaaaaaa'
const VERSION = `GET /api/w/${A}/ops/workspace.version`
const ver = (n: number) => ({ ledger_version: `${String(n)}/sha256:${'a'.repeat(64)}` })

afterEach(() => {
  unmountAll()
})

async function shell(over: Parameters<typeof routes>[0] = {}) {
  const server = fakeServer(routes({ [VERSION]: [ver(1)], ...over }))
  await mountShell(server)
  return server
}
const checks = (server: ReturnType<typeof fakeServer>) => server.gets(`/api/w/${A}/ops/workspace.version`)

describe('[BL-0323] the shell runs the focus check', () => {
  it('on window focus and when the page becomes visible; joined while it runs', async () => {
    const answer = held()
    const server = await shell({ [VERSION]: [answer, ver(1)] })
    expect(checks(server)).toBe(0) // nothing at the start: the open has just read the ledger
    window.dispatchEvent(new FocusEvent('focus'))
    document.dispatchEvent(new Event('visibilitychange')) // jsdom: visible
    window.dispatchEvent(new FocusEvent('focus'))
    await settle()
    expect(checks(server)).toBe(1)
    answer.release(ver(1))
    await settle()
    window.dispatchEvent(new FocusEvent('focus'))
    await settle()
    expect(checks(server)).toBe(2)
  })

  it('⌘R and Refresh ask first, and read the data on screen again after the answer', async () => {
    const answer = held()
    const server = await shell({ [VERSION]: [answer, ver(1)] })
    const boots = server.gets('/api/boot')
    key('r', { metaKey: true })
    await settle()
    expect(checks(server)).toBe(1)
    expect(server.gets('/api/boot')).toBe(boots) // the re-read waits for the check
    answer.release(ver(1))
    await settle()
    expect(server.gets('/api/boot')).toBe(boots + 1)
    document.querySelector<HTMLElement>('button[aria-label^="Refresh page"]')?.click()
    await settle()
    expect(checks(server)).toBe(2)
    expect(server.gets('/api/boot')).toBe(boots + 2)
  })

  // must-not-pass: a check while a switch holds the page, or of the workspace switched away
  it('asks nothing while a switch holds the page, then asks the workspace the switch opened', async () => {
    const B = 'bbbbbbbbbbbbbbbb'
    const server = await shell({
      'GET /api/switch': [S.OPENING, S.OPENED],
      [`GET /api/w/${B}/ops/workspace.version`]: [ver(1)],
    })
    window.dispatchEvent(new FocusEvent('focus'))
    key('r', { metaKey: true })
    await settle()
    expect(checks(server)).toBe(0)
    await new Promise((r) => setTimeout(r, 700)) // the switch's next poll (SWITCH_POLL_MS) ends it with B open
    await settle()
    window.dispatchEvent(new FocusEvent('focus'))
    await settle()
    expect(checks(server)).toBe(0)
    expect(server.gets(`/api/w/${B}/ops/workspace.version`)).toBe(1)
  })

  // S0207 (the owner's pick P5a): a band notice in the server's words, never the error dialog on focus
  it("a check that fails on focus shows a band notice in the server's words, and no dialog", async () => {
    const server = await shell({
      [VERSION]: [
        {
          status: 409,
          error: {
            code: 'MIRROR_NOT_UPDATED',
            class: 'conflict',
            message: 'Finzytrack could not show the latest version of your ledger.',
            data_safe: true,
            next_step: 'Fix the ledger until bean-check passes, then refresh.',
            issues: [],
            retryable: false,
            retry_after_ms: null,
            details: null,
            correlation_id: 'c',
            outcome: null, // S1052: the server's outcome for the code
          },
        },
      ],
    })
    window.dispatchEvent(new FocusEvent('focus'))
    await settle()
    expect(checks(server)).toBe(1)
    const notice = document.querySelector('[role="status"]')?.textContent ?? ''
    expect(notice).toContain('Finzytrack could not show the latest version of your ledger.')
    expect(notice).toContain('Fix the ledger until bean-check passes, then refresh.')
    expect(document.querySelector('[role="alertdialog"], [role="dialog"]')).toBeNull()
  })

  // S0206 verifier F3: a hidden page asks nothing (a tab sent to the background fires visibilitychange too)
  it('asks nothing while the page is hidden, and asks once it is visible again', async () => {
    const server = await shell()
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' })
    try {
      document.dispatchEvent(new Event('visibilitychange'))
      window.dispatchEvent(new FocusEvent('focus'))
      await settle()
      expect(checks(server)).toBe(0)
    } finally {
      // back to the document's own (jsdom: visible)
      Reflect.deleteProperty(document, 'visibilityState')
    }
    expect(document.visibilityState).toBe('visible')
    document.dispatchEvent(new Event('visibilitychange'))
    await settle()
    expect(checks(server)).toBe(1)
  })

  // S0206 verifier F3: the listeners go with the shell
  it('a shell that is gone asks nothing on focus', async () => {
    const server = await shell()
    window.dispatchEvent(new FocusEvent('focus'))
    await settle()
    expect(checks(server)).toBe(1) // the control
    unmountAll()
    window.dispatchEvent(new FocusEvent('focus'))
    document.dispatchEvent(new Event('visibilitychange'))
    await settle()
    expect(checks(server)).toBe(1)
  })
})
