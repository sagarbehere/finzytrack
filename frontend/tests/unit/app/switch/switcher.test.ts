// [CAP-WS-SWITCH] [INV-33] The switcher list (⌘O) inside the shell (S0196; the switch mock-up's frame "1 · The
// switcher" and its Keyboard board; BL-0342, BL-0333), through the real API layer over a fake server that answers with
// the backend's own answers (workspaces-answers.json, switch-answers.json, boot-answers.json). Pinned: ⌘O reads the
// list each time it opens, focus starts on the open workspace's row, ↑ ↓ move, Enter sends one open with the row's key
// (none for the open workspace's row), Esc closes with focus back, a refused press shows its words in the list, the list
// closes when a switch starts and ⌘O is silent while one runs; "Open another workspace" on a boot screen opens it.
import { afterEach, describe, expect, it } from 'vitest'

import { bootAnswers } from '../../fixtures/boot'
import { switchAnswers as S } from '../../fixtures/switch'
import { workspacesAnswers as W } from '../../fixtures/workspaces'
import { button, fakeServer, focused, held, key, mountShell, routes, settle, unmountAll } from './shell'

afterEach(() => {
  unmountAll()
})

const list = () => document.querySelector<HTMLElement>('[role="dialog"][aria-label="Workspaces"]')
const row = (name: string) =>
  [...(list()?.querySelectorAll('button') ?? [])].find((b) => b.textContent.includes(name)) ?? null
const workspaceButton = () => document.querySelector<HTMLElement>('nav button[aria-haspopup]')

/** Reka's focus scope gives focus back on a timer after the list closes. */
async function closed(): Promise<void> {
  await settle()
  await new Promise((resolve) => setTimeout(resolve, 0))
}

async function openList(): Promise<void> {
  key('o', { metaKey: true })
  await settle()
}

const UNDER_WAY = {
  status: 409,
  error: {
    code: 'OPEN_UNDER_WAY',
    class: 'conflict',
    message: 'Another workspace is being opened.',
    data_safe: true,
    next_step: 'Wait until it has opened, then try again.',
    issues: [],
    retryable: true,
    retry_after_ms: null,
    details: null,
    correlation_id: 'c1',
    outcome: null, // S1052: the server's outcome for the code
  },
}

const INTERNAL = {
  ...UNDER_WAY.error,
  code: 'INTERNAL',
  class: 'internal',
  message: 'Finzytrack hit an unexpected problem.',
  data_safe: false,
  next_step: 'Try again. If it happens again, report a problem.',
  retryable: false,
  outcome: 'unknown', // S1052
}

describe('[CAP-WS-SWITCH] [INV-33] the switcher list', () => {
  it('⌘O reads the list and focuses the open row; ↓ and Enter open the next workspace once; the list closes as the switch starts', async () => {
    const server = fakeServer(
      routes({ 'POST /api/workspaces/bbbbbbbbbbbbbbbb/open': [S.ASSESSING], 'GET /api/switch': [S.IDLE, S.ASSESSING] }),
    )
    await mountShell(server)
    expect(server.gets('/api/workspaces')).toBe(0) // read only when the list opens
    await openList()
    expect(list()).not.toBeNull()
    expect(server.gets('/api/workspaces')).toBe(1)
    expect(focused()).toBe(row('Personal'))
    expect(list()?.textContent).toContain('Open now')
    expect(list()?.textContent).toContain('Available')
    expect(list()?.textContent).toContain('Unavailable')
    expect(list()?.textContent).toContain('Blocked')
    expect(list()?.textContent).toContain('/books/Archive')
    key('ArrowDown')
    expect(focused()).toBe(row('Business'))
    key('End')
    expect(focused()).toBe(row('Family 2025'))
    key('ArrowDown') // wraps
    expect(focused()).toBe(row('Personal'))
    key('ArrowDown')
    row('Business')?.click() // Enter on a button is its click
    await settle()
    expect(server.posts()).toEqual([
      { method: 'POST', path: '/api/workspaces/bbbbbbbbbbbbbbbb/open', body: { retry: false } },
    ])
    expect(list()).toBeNull()
    expect(document.querySelector('main')?.textContent).toContain('Checking Business…')
  })

  it("a failed read of the list shows the server's words and its next step, and no row (round 1, V2)", async () => {
    const server = fakeServer(routes({ 'GET /api/workspaces': [{ ...UNDER_WAY, status: 500, error: INTERNAL }] }))
    await mountShell(server)
    await openList()
    const alert = list()?.querySelector('[role="alert"]')
    expect(alert?.textContent).toContain('Finzytrack hit an unexpected problem.')
    expect(alert?.textContent).toContain('Try again. If it happens again, report a problem.')
    expect(list()?.querySelectorAll('li')).toHaveLength(0)
  })

  it("Enter on the open workspace's row closes the list and sends nothing", async () => {
    const server = fakeServer(routes({}))
    await mountShell(server)
    await openList()
    row('Personal')?.click()
    await settle()
    expect(server.posts()).toEqual([])
    expect(list()).toBeNull()
  })

  it('Esc closes the list and gives focus back to the workspace button; each opening reads the list again', async () => {
    const server = fakeServer(routes({}))
    await mountShell(server)
    await openList()
    key('Escape')
    await closed()
    expect(list()).toBeNull()
    expect(focused()).toBe(workspaceButton())
    await openList()
    expect(server.gets('/api/workspaces')).toBe(2)
  })

  it('a refused press shows its words in the list, which stays open; a second Enter while a press is in flight sends nothing', async () => {
    const answer = held()
    const server = fakeServer(routes({ 'POST /api/workspaces/bbbbbbbbbbbbbbbb/open': [answer] }))
    await mountShell(server)
    await openList()
    row('Business')?.click()
    row('Business')?.click()
    await settle()
    expect(server.posts()).toHaveLength(1)
    answer.release(UNDER_WAY)
    await settle()
    expect(list()).not.toBeNull()
    const alert = list()?.querySelector('[role="alert"]')
    expect(alert?.textContent).toContain('Another workspace is being opened.')
    expect(alert?.textContent).toContain('Wait until it has opened, then try again.')
    // The refusal is the list's own: the page shows no strip of it.
    expect(document.querySelector('main [role="alert"]')).toBeNull()
  })

  it("at boot, a press refused from the list shows in the list only, never as the boot card's strip", async () => {
    const server = fakeServer(
      routes({
        'GET /api/boot': [bootAnswers.LEDGER_UNAVAILABLE],
        'GET /api/workspaces': [W.NONE_OPEN],
        'POST /api/workspaces/bbbbbbbbbbbbbbbb/open': [UNDER_WAY],
      }),
    )
    await mountShell(server)
    button('Open another workspace')?.click()
    await settle()
    row('Business')?.click()
    await settle()
    expect(list()?.querySelector('[role="alert"]')?.textContent).toContain('Another workspace is being opened.')
    expect(document.querySelector('main')?.textContent).not.toContain('Another workspace is being opened.')
  })

  it('⌘O does nothing while a switch runs', async () => {
    const server = fakeServer(routes({ 'GET /api/switch': [S.ASSESSING] }))
    await mountShell(server)
    await openList()
    expect(list()).toBeNull()
    expect(server.gets('/api/workspaces')).toBe(0)
  })

  it("the app's problem shows its words in the list and no row", async () => {
    const server = fakeServer(routes({ 'GET /api/workspaces': [W.APP_PROBLEM] }))
    await mountShell(server)
    await openList()
    expect(list()?.textContent).toContain(W.APP_PROBLEM.problem?.message ?? 'missing')
    expect(list()?.querySelectorAll('button')).toHaveLength(0)
  })

  it('Open another workspace on a boot problem opens the list; Esc gives focus back to it', async () => {
    const server = fakeServer(
      routes({ 'GET /api/boot': [bootAnswers.LEDGER_UNAVAILABLE], 'GET /api/workspaces': [W.NONE_OPEN] }),
    )
    await mountShell(server)
    const another = button('Open another workspace')
    expect(another).not.toBeNull()
    another?.focus()
    another?.click()
    await settle()
    expect(list()).not.toBeNull()
    expect(focused()).toBe(row('Business')) // none is open: the first row
    key('Escape')
    await closed()
    expect(list()).toBeNull()
    expect(focused()).toBe(button('Open another workspace'))
  })
})
