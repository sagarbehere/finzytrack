// [CAP-WS-SWITCH] [INV-33] While a switch is under way or a quit runs, every page shortcut does nothing; `?` still
// opens the list (S0195; the switch mock-up's Keyboard board; verifier round 1, V5). The shell's actions are spies
// here, so a shortcut that ran is seen even where its effect cannot be (⌘R reloads the window).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { quitAnswers as Q, switchAnswers as S } from '../../fixtures/switch'
import { fakeServer, focused, key, mountShell, routes, settle, unmountAll } from './shell'

const spies = vi.hoisted(() => ({ goTo: vi.fn(), back: vi.fn(), forward: vi.fn(), refresh: vi.fn() }))

vi.mock('../../../../src/app/shell/useShellActions', () => ({ useShellActions: () => spies }))

beforeEach(() => {
  for (const spy of Object.values(spies)) spy.mockClear()
})

afterEach(() => {
  unmountAll()
})

/** Every chord of the shell: ⌘1-⌘8, ⌘, (Settings), ⌘K, ⌘[, ⌘], ⌘R, ⌘O. */
const CHORDS = ['1', '2', '3', '4', '5', '6', '7', '8', ',', 'k', '[', ']', 'r', 'o']

async function pressAll(): Promise<void> {
  for (const k of CHORDS) {
    key(k, { metaKey: true })
    await settle()
  }
}

function silent(): void {
  for (const spy of Object.values(spies)) expect(spy).not.toHaveBeenCalled()
  expect(document.querySelector('[role="dialog"]')).toBeNull() // ⌘O opened no menu
  expect(focused()?.tagName).not.toBe('INPUT') // ⌘K did not move focus to the search
}

describe('[CAP-WS-SWITCH] [INV-33] the page shortcuts while a switch or a quit runs', () => {
  it('the shell is active otherwise: the spies see the shortcuts (a control for the cases below)', async () => {
    await mountShell(fakeServer(routes({})))
    key('3', { metaKey: true })
    key('r', { metaKey: true })
    key('[', { metaKey: true })
    key(']', { metaKey: true })
    await settle()
    expect(spies.goTo).toHaveBeenCalledOnce()
    expect(spies.refresh).toHaveBeenCalledOnce()
    expect(spies.back).toHaveBeenCalledOnce()
    expect(spies.forward).toHaveBeenCalledOnce()
  })

  it.each([
    ['assessing', S.ASSESSING],
    ['closing', S.CLOSING],
    ['recovering', S.RECOVERING_QUEUED],
    ['opening', S.OPENING],
  ])('during a switch (%s), ⌘R, ⌘K, ⌘[, ⌘] and every other chord do nothing', async (_, answer) => {
    await mountShell(fakeServer(routes({ 'GET /api/switch': [answer] })))
    await pressAll()
    silent()
  })

  it.each([
    ['finishing', Q.FINISHING_SAVE],
    ['closing', Q.DONE],
  ])('during a quit (%s), every chord does nothing; ? still opens the list', async (_, answer) => {
    await mountShell(fakeServer(routes({ 'GET /api/app/quiesce': [answer] })))
    await pressAll()
    silent()
    key('?', { shiftKey: true })
    await settle()
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(
      'While Finzytrack switches workspaces or quits, page shortcuts do nothing.',
    )
  })

  it('before the switch and the quit are known, every chord does nothing', async () => {
    const server = fakeServer(routes({ 'GET /api/switch': [{ held: new Promise(() => undefined), release() {} }] }))
    await mountShell(server)
    await pressAll()
    silent()
  })
})
