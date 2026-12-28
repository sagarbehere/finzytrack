// [L8-29] [INV-33] The shell's keys respect an open dialog (S0197; review:L8 L8-29: v0.3's document Esc listener
// closed the notification panel under an open modal). Reka keeps focus inside a modal dialog, but a click on the
// dialog's text moves focus to `body`; the shell's one window listener must still see the dialog: the page shortcuts
// and Esc do nothing while any dialog is open, and Esc is the dialog's alone. The shell adds one window key listener
// and no resize listener (the sidebar's width is a CSS variable, S0175).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { switchAnswers as S } from '../../fixtures/switch'
import { fakeServer, key, mountShell, routes, settle, unmountAll } from '../switch/shell'

const spies = vi.hoisted(() => ({ goTo: vi.fn(), back: vi.fn(), forward: vi.fn(), refresh: vi.fn() }))

vi.mock('../../../../src/app/shell/useShellActions', () => ({ useShellActions: () => spies }))

beforeEach(() => {
  for (const spy of Object.values(spies)) spy.mockClear()
})

afterEach(() => {
  unmountAll()
  vi.restoreAllMocks()
})

/** Open the `?` list, then move focus out of it to `body`, as a click on its text does. */
async function openListAndBlur(): Promise<void> {
  key('?')
  await settle()
  expect(document.querySelector('[role="dialog"]')?.textContent).toContain('Keyboard shortcuts')
  ;(document.activeElement as HTMLElement | null)?.blur()
  expect(document.activeElement).toBe(document.body)
}

describe('[L8-29] the shell keys while a dialog is open', () => {
  it('a page shortcut does nothing while a dialog is open, even with focus on the page body', async () => {
    await mountShell(fakeServer(routes({})))
    await openListAndBlur()
    for (const k of ['3', '[', ']', 'k', 'o']) key(k, { metaKey: true }) // ⌘R is claimed everywhere (S0203, Q1)
    await settle()
    for (const spy of Object.values(spies)) expect(spy).not.toHaveBeenCalled()
    expect(document.querySelectorAll('[role="dialog"]')).toHaveLength(1) // ⌘O opened no menu over it
  })

  it('[S0203 Q1] ⌘R reads the data again under an open dialog, which stays; the browser does not reload', async () => {
    await mountShell(fakeServer(routes({})))
    await openListAndBlur()
    const press = new KeyboardEvent('keydown', { key: 'r', metaKey: true, bubbles: true, cancelable: true })
    window.dispatchEvent(press)
    await settle()
    expect(spies.refresh).toHaveBeenCalledOnce()
    expect(press.defaultPrevented).toBe(true)
    expect(document.querySelectorAll('[role="dialog"]')).toHaveLength(1)
  })

  it("Esc is the dialog's alone: during a switch it closes the dialog and does not press Stay", async () => {
    const server = fakeServer(routes({ 'GET /api/switch': [S.ASSESSING] }))
    await mountShell(server)
    await openListAndBlur()
    key('Escape')
    await settle()
    expect(server.posts()).toEqual([])
    expect(document.querySelector('[role="dialog"]')).toBeNull()
  })

  it('with the dialog closed, the shortcuts run again (a control for the cases above) @regression-guard', async () => {
    await mountShell(fakeServer(routes({})))
    await openListAndBlur()
    key('Escape')
    await settle()
    key('3', { metaKey: true })
    await settle()
    expect(spies.goTo).toHaveBeenCalledOnce()
  })
})

describe('[L8-29] one listener', () => {
  it('the shell adds one window key listener and no resize listener @regression-guard', async () => {
    const add = vi.spyOn(window, 'addEventListener')
    await mountShell(fakeServer(routes({})))
    const types = add.mock.calls.map(([type]) => type)
    expect(types.filter((t) => t === 'keydown')).toHaveLength(1)
    expect(types.filter((t) => t === 'resize')).toHaveLength(0)
  })
})

// S1027 (the UX red team's UX-13; conventions §5): the `?` list says which keys act while typing in a field, as built.
// Must not pass: "except ⌘K and Esc" (⌘R acts from a field too, and a dialog's ⌘↵).
describe('the shortcut list’s typing rule (S1027, UX-13)', () => {
  it('names every key that acts from a field', async () => {
    await mountShell(fakeServer(routes({})))
    await openListAndBlur()
    const text = (document.querySelector('[role="dialog"]')?.textContent ?? '').replace(/\s+/g, ' ')
    expect(text).not.toContain('except ⌘K and Esc')
    expect(text).toContain(
      'While you type in a field, ⌘K, ⌘/, ⌘R and Esc still act, and ⌘↵ in a dialog; other shortcuts do nothing.',
    )
  })
})
