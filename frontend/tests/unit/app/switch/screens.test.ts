// [CAP-WS-SWITCH] [INV-33] The switch, blocked and quit screens inside the shell (S0195; the owner's picks A1, B2, C2,
// D1 on the switch mock-up, 2026-11-30), through the real API layer over a fake server that answers with the backend's
// own answers (switch-answers.json, quit-answers.json, boot-answers.json). Pinned: what each screen offers, where focus
// goes, Esc per D1, the page shortcuts silent while a switch runs, and every press sent once: a changed confirmation is
// shown again, never re-sent (S0189, S0191).
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

import App from '../../../../src/App.vue'
import type { BootData, QuitData, SwitchData } from '../../../../src/api/schemas'
import { installShellApp } from '../../../../src/app/install'
import { bootAnswers, readyAnswer } from '../../fixtures/boot'
import { quitAnswers as Q, switchAnswers as S } from '../../fixtures/switch'

type Body = BootData | SwitchData | QuitData | { status: number; error: object }

interface Sent {
  method: string
  path: string
  body: unknown
}

/** A fake sidecar: each route answers from its list (the last repeats); every request is recorded. */
function fakeServer(routes: Record<string, Body[]>) {
  const sent: Sent[] = []
  const counts = new Map<string, number>()
  const fetch: typeof globalThis.fetch = async (input) => {
    const request = input instanceof Request ? input : new Request(String(input))
    const path = new URL(request.url).pathname
    const route = `${request.method} ${path}`
    const text = request.method === 'POST' ? await request.text() : ''
    sent.push({ method: request.method, path, body: text === '' ? undefined : (JSON.parse(text) as unknown) })
    const answers = routes[route]
    if (answers === undefined) return Promise.reject(new Error(`unexpected ${route}`))
    const n = counts.get(route) ?? 0
    counts.set(route, n + 1)
    const answer = answers[Math.min(n, answers.length - 1)]
    const meta = { request_id: 'r', workspace_id: null, ledger_version: null, config_version: null }
    if (answer !== undefined && 'error' in answer && 'status' in answer)
      return new Response(JSON.stringify({ error: answer.error }), { status: answer.status })
    return new Response(JSON.stringify({ data: answer, meta }), { status: 200 })
  }
  const posts = () => sent.filter((s) => s.method === 'POST')
  const gets = (path: string) => sent.filter((s) => s.method === 'GET' && s.path === path).length
  return { fetch, sent, posts, gets }
}

function routes(over: Record<string, Body[]>): Record<string, Body[]> {
  return { 'GET /api/boot': [readyAnswer], 'GET /api/switch': [S.IDLE], 'GET /api/app/quiesce': [Q.IDLE], ...over }
}

const mounted: { unmount(): void }[] = []

function unmountAll(): void {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
}

async function mountShell(server: ReturnType<typeof fakeServer>) {
  const wrapper = mount(App, {
    attachTo: document.body,
    global: {
      plugins: [
        {
          install: (app) => {
            installShellApp(app, {
              api: { baseUrl: 'http://127.0.0.1:1', token: null, fetch: server.fetch },
              history: createMemoryHistory(),
              apple: true,
            })
          },
        },
      ],
    },
  })
  mounted.push(wrapper)
  await wrapper.vm.$router.push('/accounts')
  await settle()
  return wrapper
}

async function settle(): Promise<void> {
  for (let i = 0; i < 5; i += 1) await flushPromises()
}

function key(k: string, extra: KeyboardEventInit = {}): void {
  ;(document.activeElement ?? document.body).dispatchEvent(
    new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...extra }),
  )
}

const focused = () => document.activeElement
const mainText = () => document.querySelector('main')?.textContent ?? ''
const button = (name: string) =>
  [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === name) ?? null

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
  },
}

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
    expect(w.vm.$router.currentRoute.value.path).toBe('/accounts')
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
    const dialog = document.querySelector('[role="dialog"]')
    expect(dialog?.textContent).toContain('Keep the files as they are now?')
    expect(dialog?.textContent).toContain('Finzytrack will stop trying to undo the unfinished save in Business')
    expect(focused()?.textContent.trim()).toBe('Cancel') // never the action
    key('Escape')
    await settle()
    expect(document.querySelector('[role="dialog"]')).toBeNull()
    expect(server.posts()).toEqual([])
    ;(choices[1] as HTMLElement).click()
    await settle()
    const keep = [...(document.querySelector('[role="dialog"]')?.querySelectorAll('button') ?? [])].find(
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
    ;[...(document.querySelector('[role="dialog"]')?.querySelectorAll('button') ?? [])]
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
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain('2 more changes')
    button('Quit anyway')?.click()
    await settle()
    expect(server.posts()[0]?.body).toEqual({ saving: true, waiting: 2, recovering: false, making: 0 })
  })

  it('the confirmation: Keep waiting focused, Esc keeps waiting; a changed confirmation is shown, never re-sent', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const server = fakeServer(
      routes({
        'GET /api/app/quiesce': [Q.FINISHING_SAVE],
        'POST /api/app/quiesce/anyway': [Q.FINISHING_SAVE_CHANGED, Q.DONE],
      }),
    )
    await mountShell(server)
    vi.advanceTimersByTime(2000)
    await settle()
    button('Quit anyway…')?.click()
    await settle()
    let dialog = document.querySelector('[role="dialog"]')
    expect(dialog?.querySelector('h2')?.textContent).toBe('Quit now?')
    expect(dialog?.textContent).toContain('2 more changes waiting to be saved will not be saved.')
    expect(focused()?.textContent.trim()).toBe('Keep waiting')
    key('Escape')
    await settle()
    expect(document.querySelector('[role="dialog"]')).toBeNull()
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
    dialog = document.querySelector('[role="dialog"]')
    expect(dialog?.textContent).toContain('1 more change waiting to be saved will not be saved.')
    expect(focused()?.textContent.trim()).toBe('Keep waiting')
    await settle()
    expect(server.posts()).toHaveLength(1) // shown again, never sent by itself
    button('Quit anyway')?.click()
    await settle()
    expect(server.posts()[1]?.body).toEqual({ saving: true, waiting: 1, recovering: false, making: 0 })
    expect(document.querySelector('[role="dialog"]')).toBeNull()
    expect(document.querySelector('main [role="status"] h1')?.textContent).toBe('Finzytrack is closing.')
  })
})
