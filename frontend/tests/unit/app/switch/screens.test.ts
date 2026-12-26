// [CAP-WS-SWITCH] [INV-33] The switch, blocked and quit screens inside the shell (S0195; the owner's picks A1, B2, C2,
// D1 on the switch mock-up, 2026-11-30), through the real API layer over a fake server that answers with the backend's
// own answers (switch-answers.json, quit-answers.json, boot-answers.json). Pinned: what each screen offers, where focus
// goes, Esc per D1, the page shortcuts silent while a switch runs, and every press sent once: a changed confirmation is
// shown again, never re-sent (S0189, S0191).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { bootAnswers } from '../../fixtures/boot'
import { quitAnswers as Q, switchAnswers as S } from '../../fixtures/switch'
import type { QuitData, SwitchData } from '../../../../src/api/schemas'
import {
  button,
  CHANGED,
  fakeServer,
  focused,
  held,
  key,
  mainText,
  mountShell,
  routes,
  settle,
  unmountAll,
} from './shell'

/** The lead of a Quit anyway asked again: the server's (CONFIRMATION_CHANGED's message, in the backend's answer). */
const LEAD = Q.ANYWAY_CHANGED.lead ?? 'missing'

beforeEach(() => {
  vi.useRealTimers()
})

afterEach(() => {
  unmountAll()
  vi.useRealTimers()
})

describe('[CAP-WS-SWITCH] [INV-33] the switch screens in the shell', () => {
  it('assessing: the card replaces the page, Stay is focused, Esc sends Stay once, and Stayed brings the shell back', async () => {
    const server = fakeServer(routes({ 'GET /api/switch': [S.ASSESSING], 'POST /api/switch/stay': [S.STAYED] }))
    await mountShell(server)
    const status = document.querySelector('main [role="status"]')
    expect(status?.querySelector('h1')?.textContent).toBe('Checking Business…')
    expect(document.title).toBe('Checking Business…')
    expect(document.querySelectorAll('nav[aria-label="Main"] a')).toHaveLength(0) // the menu is inactive
    expect(focused()?.textContent.trim()).toBe('Stay in Personal')
    key('Escape')
    key('Escape') // a second Esc while the first press is in flight sends nothing more
    await settle()
    expect(server.posts()).toEqual([{ method: 'POST', path: '/api/switch/stay', body: undefined }])
    expect(document.querySelectorAll('nav[aria-label="Main"] a')).toHaveLength(9)
    expect(focused()?.getAttribute('aria-label')).toBe('Workspace: Personal (⌘O)')
  })

  it('while a switch runs the page shortcuts and ⌘O do nothing; ? still opens the list', async () => {
    const server = fakeServer(routes({ 'GET /api/switch': [S.CLOSING] }))
    const w = await mountShell(server)
    key('3', { metaKey: true })
    key('o', { metaKey: true })
    await settle()
    expect(w.vm.$router.currentRoute.value.path).toBe('/assistant')
    expect(document.querySelector('[role="dialog"]')).toBeNull()
    key('?', { shiftKey: true })
    await settle()
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain(
      'While Finzytrack switches workspaces or quits, page shortcuts do nothing.',
    )
  })

  it('recovering with Cancel offered: Cancel is focused, Esc does nothing (D1), Enter on Cancel sends it', async () => {
    const server = fakeServer(
      routes({ 'GET /api/switch': [S.RECOVERING_QUEUED], 'POST /api/switch/cancel': [S.CANCELLED] }),
    )
    await mountShell(server)
    expect(mainText()).toContain('Waiting for: Saving…')
    expect(focused()?.textContent.trim()).toBe('Cancel')
    key('Escape')
    await settle()
    expect(server.posts()).toEqual([])
    button('Cancel')?.click()
    await settle()
    expect(server.posts().map((p) => p.path)).toEqual(['/api/switch/cancel'])
    expect(document.querySelector('main [role="alert"] h1')?.textContent).toBe('Switch cancelled.')
    expect(focused()?.textContent.trim()).toBe('Retry')
  })

  it('a running job with nothing to press: focus rests on the status, Esc does nothing', async () => {
    const server = fakeServer(routes({ 'GET /api/switch': [S.RECOVERING_RUNNING] }))
    await mountShell(server)
    expect(focused()?.getAttribute('role')).toBe('status')
    key('Escape')
    await settle()
    expect(server.posts()).toEqual([])
  })

  it('cancelled: Retry names the target with retry, Back the previous workspace', async () => {
    const server = fakeServer(
      routes({ 'GET /api/switch': [S.CANCELLED], 'POST /api/workspaces/bbbbbbbbbbbbbbbb/open': [S.ASSESSING] }),
    )
    await mountShell(server)
    button('Retry')?.click()
    await settle()
    expect(server.posts()[0]).toEqual({
      method: 'POST',
      path: '/api/workspaces/bbbbbbbbbbbbbbbb/open',
      body: { retry: true },
    })
    const back = fakeServer(
      routes({ 'GET /api/switch': [S.CANCELLED], 'POST /api/workspaces/aaaaaaaaaaaaaaaa/open': [S.ASSESSING] }),
    )
    unmountAll()
    await mountShell(back)
    button('Back to Personal')?.click()
    await settle()
    expect(back.posts()[0]).toEqual({
      method: 'POST',
      path: '/api/workspaces/aaaaaaaaaaaaaaaa/open',
      body: { retry: false },
    })
  })

  it('needs the user with the current workspace open: the heading is focused; Esc is Stay and sends nothing', async () => {
    const server = fakeServer(routes({ 'GET /api/switch': [S.NEEDS_USER] }))
    await mountShell(server)
    expect(focused()?.tagName).toBe('H1')
    expect(document.querySelector('nav[aria-label="Main"]')?.textContent).toContain('Personal')
    key('Escape')
    await settle()
    expect(server.posts()).toEqual([])
    expect(document.querySelectorAll('nav[aria-label="Main"] a')).toHaveLength(9)
    expect(focused()?.getAttribute('aria-label')).toBe('Workspace: Personal (⌘O)')
  })

  it("broken: the server's words, no action, focus on the card", async () => {
    const server = fakeServer(routes({ 'GET /api/switch': [S.BROKEN] }))
    await mountShell(server)
    const alert = document.querySelector('main [role="alert"]')
    expect(alert?.querySelector('h1')?.textContent).toBe('Something went wrong inside Finzytrack.')
    expect(alert?.textContent).toContain('The switch did not finish. Quit Finzytrack and open it again.')
    expect(alert?.querySelectorAll('button')).toHaveLength(0)
    expect(focused()).toBe(alert)
  })

  it("opened: the shell opens the target; the undone notice and an action's outcome go to the band, each once", async () => {
    const server = fakeServer(routes({ 'GET /api/switch': [S.OPENED_KEPT] }))
    await mountShell(server)
    expect(document.querySelectorAll('nav[aria-label="Main"] a')).toHaveLength(9)
    expect(document.querySelector('nav[aria-label="Main"]')?.textContent).toContain('Business')
    const acted = S.OPENED_KEPT.end?.acted?.text ?? 'missing'
    expect(document.body.textContent).toContain(acted)
    const opened = fakeServer(routes({ 'GET /api/switch': [S.OPENED] }))
    unmountAll()
    await mountShell(opened)
    expect(document.body.textContent).toContain('Finzytrack undid an interrupted save in Business.')
  })
})

describe('[CAP-WS-SWITCH] [INV-33] the blocked screen (B2)', () => {
  it('lists the files, then the numbered choices; a number moves focus, Enter presses; Keep asks first', async () => {
    const server = fakeServer(
      routes({ 'GET /api/switch': [S.BLOCKED], 'POST /api/workspaces/bbbbbbbbbbbbbbbb/open': [S.ASSESSING] }),
    )
    await mountShell(server)
    expect(focused()?.tagName).toBe('H1')
    const files = document.querySelector('ul[aria-label="Files"]')
    expect(files?.textContent).toContain('2026.bean.kept-s1-j7')
    const choices = [...document.querySelectorAll('ol[aria-label="What to do"] button')]
    expect(choices.map((b) => [...b.querySelectorAll('span')].map((x) => x.textContent.trim()).join(' '))).toEqual([
      '1 Retry',
      '2 Keep the files as they are now',
      '3 Back to Personal',
    ])
    expect(choices.map((b) => b.getAttribute('tabindex'))).toEqual(['0', '-1', '-1'])
    ;(choices[0] as HTMLElement).focus()
    key('2')
    await settle()
    expect(focused()).toBe(choices[1])
    expect(server.posts()).toEqual([]) // a number never presses by itself
    key('ArrowDown')
    expect(focused()).toBe(choices[2])
    key('ArrowUp')
    ;(choices[1] as HTMLElement).click()
    await settle()
    const dialog = document.querySelector('[role="alertdialog"]')
    expect(dialog?.textContent).toContain('Keep the files as they are now?')
    expect(dialog?.textContent).toContain('Finzytrack will stop trying to undo the unfinished save in Business')
    expect(focused()?.textContent.trim()).toBe('Cancel') // never the action
    key('Escape')
    await settle()
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
    expect(server.posts()).toEqual([])
    ;(choices[1] as HTMLElement).click()
    await settle()
    const keep = [...(document.querySelector('[role="alertdialog"]')?.querySelectorAll('button') ?? [])].find(
      (b) => b.textContent.trim() === 'Keep the files as they are now',
    )
    keep?.click()
    keep?.click()
    await settle()
    expect(server.posts()).toEqual([
      {
        method: 'POST',
        path: '/api/workspaces/bbbbbbbbbbbbbbbb/open',
        body: { retry: false, confirm: '<confirm id>' },
      },
    ])
  })

  it("a refused action shows its outcome as a focused strip in the server's words", async () => {
    const server = fakeServer(routes({ 'GET /api/switch': [S.BLOCKED_REFUSED] }))
    await mountShell(server)
    const acted = S.BLOCKED_REFUSED.end?.acted
    expect(focused()?.textContent).toContain(acted?.text ?? 'missing')
    expect(focused()?.textContent).toContain(acted?.cause ?? 'missing')
  })

  it('"the confirmation changed": the refusal shows, the screen is read again, the old id is never re-sent', async () => {
    const server = fakeServer(
      routes({ 'GET /api/switch': [S.BLOCKED], 'POST /api/workspaces/bbbbbbbbbbbbbbbb/open': [CHANGED] }),
    )
    await mountShell(server)
    const before = server.gets('/api/switch')
    ;(document.querySelectorAll('ol[aria-label="What to do"] button')[1] as HTMLElement).click()
    await settle()
    ;[...(document.querySelector('[role="alertdialog"]')?.querySelectorAll('button') ?? [])]
      .find((b) => b.textContent.trim() === 'Keep the files as they are now')
      ?.click()
    await settle()
    await settle()
    expect(server.posts()).toHaveLength(1)
    expect(focused()?.textContent).toContain(CHANGED.error.message)
    expect(focused()?.textContent).toContain(CHANGED.error.next_step)
    expect(server.gets('/api/switch')).toBeGreaterThan(before)
    expect(server.posts()).toHaveLength(1)
  })

  it("at boot: Retry and Keep name the boot's workspace by its key; no Back or Stay", async () => {
    const server = fakeServer(
      routes({
        'GET /api/boot': [bootAnswers.RECOVERY_BLOCKED],
        'POST /api/workspaces/aaaaaaaaaaaaaaaa/open': [S.ASSESSING],
      }),
    )
    await mountShell(server)
    const choices = [...document.querySelectorAll('ol[aria-label="What to do"] button')]
    expect(choices.map((b) => [...b.querySelectorAll('span')].map((x) => x.textContent.trim()).join(' '))).toEqual([
      '1 Retry',
      '2 Keep the files as they are now',
      '3 Open another workspace', // S0196 (BL-0333)
    ])
    ;(choices[0] as HTMLElement).click()
    await settle()
    expect(server.posts()).toEqual([
      { method: 'POST', path: '/api/workspaces/aaaaaaaaaaaaaaaa/open', body: { retry: true } },
    ])
    expect(document.querySelector('main [role="status"] h1')?.textContent).toBe('Checking Business…')
  })

  it('at boot, a retryable problem offers Retry as a button', async () => {
    const server = fakeServer(routes({ 'GET /api/boot': [bootAnswers.LEDGER_UNAVAILABLE] }))
    await mountShell(server)
    expect(button('Retry')).not.toBeNull()
    expect(document.querySelector('ol[aria-label="What to do"]')).toBeNull()
  })
})

describe('[CAP-WS-SWITCH] [INV-33] the quit screen (C2)', () => {
  it('nothing to press at first; Quit anyway… after the display delay, never focused by itself', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const server = fakeServer(routes({ 'GET /api/app/quiesce': [Q.FINISHING_SAVE] }))
    await mountShell(server)
    const status = document.querySelector('main [role="status"]')
    expect(status?.querySelector('h1')?.textContent).toBe('Finishing your last change…')
    expect(status?.querySelectorAll('button')).toHaveLength(0)
    expect(focused()).toBe(status)
    vi.advanceTimersByTime(1999)
    await settle()
    expect(button('Quit anyway…')).toBeNull()
    vi.advanceTimersByTime(1)
    await settle()
    expect(button('Quit anyway…')).not.toBeNull()
    expect(focused()).toBe(status)
  })

  it("the press confirms the answer the dialog shows, not a later poll's", async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const server = fakeServer(
      routes({
        'GET /api/app/quiesce': [Q.FINISHING_SAVE, Q.FINISHING_SAVE_CHANGED],
        'POST /api/app/quiesce/anyway': [Q.FINISHING_SAVE_CHANGED],
      }),
    )
    await mountShell(server)
    vi.advanceTimersByTime(2000)
    await settle()
    button('Quit anyway…')?.click()
    await settle()
    await new Promise((resolve) => {
      // setTimeout is faked here; the quit's own poll (500 ms) answers with other facts meanwhile
      const id = setInterval(() => {
        clearInterval(id)
        resolve(undefined)
      }, 700)
    })
    await settle()
    expect(server.gets('/api/app/quiesce')).toBeGreaterThan(1)
    expect(document.querySelector('[role="alertdialog"]')?.textContent).toContain('2 more changes')
    button('Quit anyway')?.click()
    await settle()
    expect(server.posts()[0]?.body).toEqual({ saving: true, waiting: 2, recovering: false, making: 0 })
  })

  it('the confirmation: Keep waiting focused, Esc keeps waiting; a changed confirmation is shown, never re-sent', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const server = fakeServer(
      routes({
        'GET /api/app/quiesce': [Q.FINISHING_SAVE],
        'POST /api/app/quiesce/anyway': [Q.ANYWAY_CHANGED, Q.DONE],
      }),
    )
    await mountShell(server)
    vi.advanceTimersByTime(2000)
    await settle()
    button('Quit anyway…')?.click()
    await settle()
    let dialog = document.querySelector('[role="alertdialog"]')
    expect(dialog?.querySelector('h2')?.textContent).toBe('Quit now?')
    expect(dialog?.textContent).toContain('2 more changes waiting to be saved will not be saved.')
    expect(dialog?.textContent).not.toContain(LEAD) // a first confirmation has no lead
    expect(focused()?.textContent.trim()).toBe('Keep waiting')
    key('Escape')
    await settle()
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
    expect(server.posts()).toEqual([])
    button('Quit anyway…')?.click()
    await settle()
    button('Quit anyway')?.click()
    button('Quit anyway')?.click() // a second press while the first is in flight sends nothing
    await settle()
    expect(server.posts()).toEqual([
      {
        method: 'POST',
        path: '/api/app/quiesce/anyway',
        body: { saving: true, waiting: 2, recovering: false, making: 0 },
      },
    ])
    dialog = document.querySelector('[role="alertdialog"]')
    expect(dialog?.textContent).toContain('1 more change waiting to be saved will not be saved.')
    // the server's lead above the new confirmation (owner, 2026-11-30: "I agree with your recommendations")
    expect(dialog?.querySelector('[role="alert"]')?.textContent).toContain(LEAD)
    expect(focused()?.textContent.trim()).toBe('Keep waiting')
    await settle()
    expect(server.posts()).toHaveLength(1) // shown again, never sent by itself
    button('Quit anyway')?.click()
    await settle()
    expect(server.posts()[1]?.body).toEqual({ saving: true, waiting: 1, recovering: false, making: 0 })
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
    expect(document.querySelector('main [role="status"] h1')?.textContent).toBe('Finzytrack is closing.')
  })
})

/** Real time passes (the switch's and the quit's polls are 500 ms intervals). */
const pass = (ms: number) =>
  new Promise((resolve) => {
    const id = setInterval(() => {
      clearInterval(id)
      resolve(undefined)
    }, ms)
  })

const links = () => document.querySelectorAll('nav[aria-label="Main"] a').length

describe('[CAP-WS-SWITCH] a read in flight never overwrites the answer of a press (verifier round 1, V1)', () => {
  it('Stay: a poll sent before the press answers ASSESSING after STAYED; the card does not come back', async () => {
    const poll = held()
    const server = fakeServer(
      routes({ 'GET /api/switch': [S.ASSESSING, poll, S.STAYED], 'POST /api/switch/stay': [S.STAYED] }),
    )
    await mountShell(server)
    expect(focused()?.textContent.trim()).toBe('Stay in Personal')
    await pass(650) // the 500 ms poll is in flight, held
    expect(server.gets('/api/switch')).toBe(2)
    key('Escape')
    await settle()
    expect(links()).toBe(9)
    poll.release(S.ASSESSING) // true when it was read, before the Stay
    await settle()
    expect(document.querySelector('main [role="status"]')).toBeNull()
    expect(links()).toBe(9)
    expect(focused()?.getAttribute('aria-label')).toBe('Workspace: Personal (⌘O)')
  })

  it('Cancel: a stale poll neither brings the progress back nor shows a dismissed notice again', async () => {
    const notices = S.OPENING.notices
    const running: SwitchData = { ...S.RECOVERING_QUEUED, notices }
    const cancelled: SwitchData = { ...S.CANCELLED, notices }
    const poll = held()
    const server = fakeServer(
      routes({ 'GET /api/switch': [running, poll, cancelled], 'POST /api/switch/cancel': [cancelled] }),
    )
    await mountShell(server)
    const band = () => document.body.textContent.includes('Finzytrack undid an interrupted save in Business.')
    expect(band()).toBe(true)
    ;(document.querySelector('button[aria-label="Dismiss"]') as HTMLElement).click()
    await settle()
    expect(band()).toBe(false)
    await pass(650)
    button('Cancel')?.click()
    await settle()
    expect(document.querySelector('main [role="alert"] h1')?.textContent).toBe('Switch cancelled.')
    poll.release(running)
    await settle()
    await pass(650) // had the stale answer won, the poll would run again and answer CANCELLED once more
    await settle()
    expect(document.querySelector('main [role="alert"] h1')?.textContent).toBe('Switch cancelled.')
    expect(focused()?.textContent.trim()).toBe('Retry')
    expect(band()).toBe(false)
  })

  it("Quit anyway: a poll in flight answers FINISHING after the press's DONE; the closing card stays", async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const poll = held()
    const server = fakeServer(
      routes({
        'GET /api/app/quiesce': [Q.FINISHING_SAVE, poll, Q.DONE],
        'POST /api/app/quiesce/anyway': [Q.DONE],
      }),
    )
    await mountShell(server)
    vi.advanceTimersByTime(2000)
    await settle()
    button('Quit anyway…')?.click()
    await settle()
    await pass(650)
    expect(server.gets('/api/app/quiesce')).toBe(2)
    button('Quit anyway')?.click()
    await settle()
    expect(document.querySelector('main [role="status"] h1')?.textContent).toBe('Finzytrack is closing.')
    poll.release(Q.FINISHING_SAVE)
    await settle()
    expect(document.querySelector('main [role="status"] h1')?.textContent).toBe('Finzytrack is closing.')
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
  })
})

describe('[CAP-WS-SWITCH] until the switch and the quit are known, the shell is not active (V2)', () => {
  it('a page loaded during a switch shows a neutral card, not the old workspace, until the switch answers', async () => {
    const first = held()
    const server = fakeServer(routes({ 'GET /api/switch': [first, S.ASSESSING] }))
    await mountShell(server)
    expect(links()).toBe(0)
    expect(document.querySelector('main h1')?.textContent).toBe('Starting Finzytrack…')
    expect(document.querySelector('nav[aria-label="Main"]')?.textContent).not.toContain('Personal')
    first.release(S.ASSESSING)
    await settle()
    expect(links()).toBe(0)
    expect(document.querySelector('main [role="status"] h1')?.textContent).toBe('Checking Business…')
  })

  it('and until the quit answers', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const first = held()
    const server = fakeServer(routes({ 'GET /api/app/quiesce': [first, Q.FINISHING_SAVE] }))
    await mountShell(server)
    expect(links()).toBe(0)
    expect(document.querySelector('main h1')?.textContent).toBe('Starting Finzytrack…')
    first.release(Q.FINISHING_SAVE)
    await settle()
    expect(document.querySelector('main [role="status"] h1')?.textContent).toBe('Finishing your last change…')
  })

  it('a failed read of the switch says so, and Try again reads it again', async () => {
    const server = fakeServer(routes({ 'GET /api/switch': [new TypeError('Failed to fetch'), S.IDLE] }))
    await mountShell(server)
    expect(links()).toBe(0)
    const again = button('Try again')
    expect(again).not.toBeNull()
    again?.click()
    await settle()
    expect(links()).toBe(9)
  })

  it('after both first reads failed, one Try again reads the switch and the quit again (verifier round 2, R2-2)', async () => {
    const server = fakeServer(
      routes({
        'GET /api/switch': [new TypeError('Failed to fetch'), S.IDLE],
        'GET /api/app/quiesce': [new TypeError('Failed to fetch'), Q.IDLE],
      }),
    )
    await mountShell(server)
    await pass(100)
    await settle()
    expect(links()).toBe(0)
    button('Try again')?.click()
    await settle()
    expect(links()).toBe(9)
  })
})

describe('[CAP-WS-SWITCH] [INV-33] focus (V3, V6) and presses that name nothing', () => {
  it('a FINISHING answer to Quit anyway with the same words still moves focus back to Keep waiting', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    // `making` differs (a create or copy started): the confirmation words no sentence for it (BL-0345), same text
    const changed: QuitData = { ...Q.FINISHING_SAVE, making: 1 }
    const server = fakeServer(
      routes({ 'GET /api/app/quiesce': [Q.FINISHING_SAVE], 'POST /api/app/quiesce/anyway': [changed, Q.DONE] }),
    )
    await mountShell(server)
    vi.advanceTimersByTime(2000)
    await settle()
    button('Quit anyway…')?.click()
    await settle()
    const action = button('Quit anyway')
    action?.focus()
    action?.click()
    await settle()
    expect(server.posts()).toHaveLength(1)
    expect(document.querySelector('[role="alertdialog"]')).not.toBeNull()
    expect(focused()?.textContent.trim()).toBe('Keep waiting')
  })

  it("Esc in Keep's confirmation on a needs-the-user blocked screen only closes the dialog; it is not also Stay", async () => {
    const server = fakeServer(routes({ 'GET /api/switch': [S.BLOCKED_AT_NEEDS_USER] }))
    await mountShell(server)
    const keepChoice = [...document.querySelectorAll('ol[aria-label="What to do"] button')].find((b) =>
      b.textContent.includes('Keep'),
    ) as HTMLElement
    keepChoice.click()
    await settle()
    expect(document.querySelector('[role="alertdialog"]')).not.toBeNull()
    key('Escape')
    await settle()
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
    expect(document.querySelector('ol[aria-label="What to do"]')).not.toBeNull()
    expect(server.posts()).toEqual([])
  })

  it("the boot's blocked screen puts focus on its heading on arrival", async () => {
    const server = fakeServer(routes({ 'GET /api/boot': [bootAnswers.RECOVERY_BLOCKED] }))
    await mountShell(server)
    expect(document.querySelector('ol[aria-label="What to do"]')).not.toBeNull()
    expect(focused()?.tagName).toBe('H1')
  })

  it("after Opened focus goes to the page's heading, which is no Tab stop", async () => {
    const server = fakeServer(routes({ 'GET /api/switch': [S.OPENING, S.OPENED] }))
    await mountShell(server)
    await pass(650)
    await settle()
    expect(links()).toBe(9)
    const heading = document.querySelector('main h1')
    expect(heading?.textContent).toBe('AI Assistant')
    expect(focused()).toBe(heading)
    expect(heading?.getAttribute('tabindex')).toBe('-1')
  })
})
