// [CAP-NOTIFY-SERVER] [INV-28] [INV-09] [INV-33] The load-errors notice in the shell (S0207, BL-0331; the owner's
// picks P1a and P2a, scope S1 "Count with load errors (Recommended)", 2026-12-02): while a workspace is open the shell
// reads `GET /api/w/{ws}/ops/ledger.errors?limit=100` (a ledger query, read again when the ledger version moves); a total
// above 0 is the band notice "Your ledger has N errors." with Show details, which opens a dialog of the first 100
// errors (file:line and the message, as text) with Copy and Close; no Learn more. Dismissed, it stays dismissed until
// the count changes; a count of 0 and a switch withdraw it; a failed read shows nothing.
import type { QueryClient } from '@tanstack/vue-query'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { switchAnswers as S } from '../../fixtures/switch'
import { button, fakeServer, held, mountShell, routes, settle, unmountAll } from '../switch/shell'

const A = 'aaaaaaaaaaaaaaaa'
const B = 'bbbbbbbbbbbbbbbb'
const ERRORS_A = `GET /api/w/${A}/ops/ledger.errors`
const VERSION_A = `GET /api/w/${A}/ops/workspace.version`
const ver = (n: number) => ({ ledger_version: `${String(n)}/sha256:${'a'.repeat(64)}` })

afterEach(() => {
  unmountAll()
  dismissAllToasts()
  Reflect.deleteProperty(navigator, 'clipboard')
})

/** The system clipboard: `refuse` makes it refuse the write, as WebKit does outside a press. */
function clipboard(refuse = false) {
  const writeText = vi.fn((text: string) => (refuse ? Promise.reject(new Error(`refused ${text}`)) : Promise.resolve()))
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })
  return writeText
}

const item = (i: number) => ({
  id: i,
  source_file: '/books/Personal/main.beancount',
  line_number: 10 + i,
  message: `Transaction does not balance (${String(i)})`,
  error_type: 'ValidationError',
})
// The fake sidecar puts a body's `ledger_version` in the answer's meta: these answers are of the ledger at version 1,
// so a focus check that finds version 2 reads them again.
const errors = (total: number, version = 1, shown = Math.min(total, 100)) => ({
  total,
  errors: Array.from({ length: shown }, (_, i) => item(i + 1)),
  ledger_version: ver(version).ledger_version,
})

const band = () => [...document.querySelectorAll('[role="status"]')].map((e) => e.textContent.trim())
const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]')

let shellWrapper: Awaited<ReturnType<typeof mountShell>> | null = null

async function shell(over: Parameters<typeof routes>[0] = {}) {
  const server = fakeServer(routes(over))
  shellWrapper = await mountShell(server)
  return server
}

/** Reads the switch again (its next answer), as its poll would. */
async function switched(): Promise<void> {
  const client = shellWrapper?.vm.$.appContext.provides['VUE_QUERY_CLIENT'] as QueryClient | undefined
  await client?.invalidateQueries({ queryKey: ['app'] })
  await settle()
}

describe('[CAP-NOTIFY-SERVER] the load-errors notice', () => {
  it('reads the open workspace\'s errors, at most 100, and shows "Your ledger has N errors."', async () => {
    const server = await shell({ [ERRORS_A]: [errors(12)] })
    // S0207 verifier F3 (INV-10): the read asks for 100 errors, no more
    const reads = server.urls.map((u) => new URL(u)).filter((u) => u.pathname === `/api/w/${A}/ops/ledger.errors`)
    expect(reads.map((u) => u.search)).toEqual(['?limit=100'])
    expect(band()).toEqual([expect.stringContaining('Your ledger has 12 errors.')])
    expect(band()[0]).toContain('Finzytrack shows what it could read.')
    expect(document.body.textContent).not.toContain('Learn more') // P2a
  })

  it('says "1 error" for one', async () => {
    await shell({ [ERRORS_A]: [errors(1)] })
    expect(band()).toEqual([expect.stringContaining('Your ledger has 1 error.')])
  })

  it('shows nothing when the ledger has no errors @regression-guard', async () => {
    await shell()
    expect(band()).toEqual([])
  })

  it('a failed read shows nothing: no notice, no toast @regression-guard', async () => {
    await shell({ [ERRORS_A]: [new TypeError('Failed to fetch')] })
    expect(band()).toEqual([])
    expect(toastEntries.value).toEqual([])
  })

  it('a dismissed notice stays dismissed until the count changes', async () => {
    const answer = held()
    await shell({ [ERRORS_A]: [errors(2), answer], [VERSION_A]: [ver(2)] })
    expect(band()).toHaveLength(1)
    document.querySelector<HTMLButtonElement>('[role="status"] button[aria-label="Dismiss"]')?.click()
    await settle()
    expect(band()).toEqual([])
    window.dispatchEvent(new FocusEvent('focus')) // the check finds a newer ledger: the errors are read again
    await settle()
    answer.release(errors(2, 2))
    await settle()
    expect(band()).toEqual([])
  })

  it('a newer ledger reads the errors again; a new count shows again, a count of 0 withdraws it', async () => {
    const server = await shell({ [ERRORS_A]: [errors(2), errors(3, 2), errors(0, 3)], [VERSION_A]: [ver(2), ver(3)] })
    const reads = () => server.gets(`/api/w/${A}/ops/ledger.errors`)
    expect(reads()).toBe(1)
    document.querySelector<HTMLButtonElement>('[role="status"] button[aria-label="Dismiss"]')?.click()
    window.dispatchEvent(new FocusEvent('focus'))
    await settle()
    expect(reads()).toBe(2)
    expect(band()).toEqual([expect.stringContaining('Your ledger has 3 errors.')])
    window.dispatchEvent(new FocusEvent('focus'))
    await settle()
    expect(reads()).toBe(3)
    expect(band()).toEqual([])
  })

  // must-not-pass: A's notice kept after a switch to B (INV-28)
  it("a switch withdraws the notice and shows the new workspace's", async () => {
    await shell({
      [ERRORS_A]: [errors(5)],
      [`GET /api/w/${B}/ops/ledger.errors`]: [errors(7)],
      'GET /api/switch': [S.IDLE, S.OPENED],
    })
    expect(band()).toEqual([expect.stringContaining('Your ledger has 5 errors.')])
    await switched() // the switch's next read: Business (B) is open
    expect(document.querySelector('nav[aria-label="Main"]')?.textContent).toContain('Business')
    // the switch's own notice may stand beside it (S0184's undone save)
    expect(band().filter((t) => t.includes('Your ledger has'))).toEqual([
      expect.stringContaining('Your ledger has 7 errors.'),
    ])
  })
})

describe('[CAP-NOTIFY-SERVER] [INV-33] Show details (P1a)', () => {
  it('opens a dialog of the errors as file:line and message, focus on Close; Esc gives focus back', async () => {
    await shell({ [ERRORS_A]: [errors(3)] })
    const show = button('Show details')
    show?.focus()
    show?.click()
    await settle()
    const d = dialog()
    expect(d?.textContent).toContain('Ledger errors in Personal')
    expect(d?.textContent).toContain('Beancount reported 3 errors when it loaded your ledger. Showing all 3.')
    expect(d?.textContent).toContain('/books/Personal/main.beancount:11')
    expect(d?.textContent).toContain('Transaction does not balance (3)')
    expect(document.activeElement?.textContent.trim()).toBe('Close')
    document.activeElement?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await settle()
    expect(dialog()).toBeNull()
    expect(document.activeElement).toBe(show)
  })

  it('says "Showing the first 100 of N." when there are more', async () => {
    await shell({ [ERRORS_A]: [errors(250)] })
    button('Show details')?.click()
    await settle()
    expect(dialog()?.textContent).toContain('Showing the first 100 of 250.')
    expect(dialog()?.querySelectorAll('li')).toHaveLength(100)
  })

  // INV-09: a message is ledger text
  it('shows a message as text, never as markup', async () => {
    const evil = { ...item(1), message: '<img src=x onerror=alert(1)>', source_file: '<b>f</b>' }
    await shell({ [ERRORS_A]: [{ total: 1, errors: [evil] }] })
    button('Show details')?.click()
    await settle()
    expect(dialog()?.querySelector('img, b')).toBeNull()
    expect(dialog()?.textContent).toContain('<img src=x onerror=alert(1)>')
  })

  it('an error with no file shows its message only', async () => {
    await shell({ [ERRORS_A]: [{ total: 1, errors: [{ ...item(1), source_file: null, line_number: null }] }] })
    button('Show details')?.click()
    await settle()
    expect(dialog()?.querySelector('li')?.textContent.trim()).toBe('Transaction does not balance (1)')
  })

  it('Copy puts the same lines on the clipboard and says so', async () => {
    const copy = clipboard()
    await shell({ [ERRORS_A]: [errors(2)] })
    button('Show details')?.click()
    await settle()
    button('Copy')?.click()
    await settle()
    expect(copy).toHaveBeenCalledWith(
      '/books/Personal/main.beancount:11  Transaction does not balance (1)\n' +
        '/books/Personal/main.beancount:12  Transaction does not balance (2)',
    )
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Errors copied'])
  })

  // must-not-pass: "copied" claimed after the system refused
  it('a refused copy says so, and claims nothing', async () => {
    clipboard(true)
    await shell({ [ERRORS_A]: [errors(2)] })
    button('Show details')?.click()
    await settle()
    button('Copy')?.click()
    await settle()
    expect(toastEntries.value.map((t) => [t.title, t.body])).toEqual([
      ['Finzytrack could not copy the errors.', 'Select the list and copy it with ⌘C.'],
    ])
  })

  it('closes when the notice is withdrawn (the errors are gone)', async () => {
    await shell({ [ERRORS_A]: [errors(2), errors(0, 2)], [VERSION_A]: [ver(2)] })
    button('Show details')?.click()
    await settle()
    expect(dialog()).not.toBeNull()
    window.dispatchEvent(new FocusEvent('focus'))
    await settle()
    expect(dialog()).toBeNull()
  })
})
