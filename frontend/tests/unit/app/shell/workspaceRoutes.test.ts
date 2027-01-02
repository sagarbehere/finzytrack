// [CAP-UI-ROUTER] [CAP-UI-NAV] [ADR-0018] [BL-0102] [L9.M-3] [INV-33] The workspace routes in the real shell and router
// over a fake sidecar (S0220; design/specs/verticals/A-transactions.md Part B, B.1.3; the technical review's T1 and
// O7): every page lives at /w/<key>/<page>; a path without a workspace is rehomed to the open one; a path naming
// another workspace never shows the open workspace's page and sends no request for that workspace; the unsaved-edits
// question is asked when only the workspace in the URL changes; after a switch the URL follows the opened workspace and
// the page is a new instance; Query has left the sidebar (visual-language §5).
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref, type Ref } from 'vue'

import EmptyPage from '../../../../src/app/pages/EmptyPage.vue'
import { useUnsavedGuard } from '../../../../src/components/app/useUnsavedGuard'
import { switchAnswers as S } from '../../fixtures/switch'
import { workspacesAnswers as W } from '../../fixtures/workspaces'
import {
  button,
  fakeServer,
  focused,
  held,
  key,
  mainText,
  mountShell,
  routes,
  settle,
  unmountAll,
} from '../switch/shell'

const A = 'aaaaaaaaaaaaaaaa' // the boot fixture's open workspace, Personal
const B = 'bbbbbbbbbbbbbbbb' // Business

const editors: VueWrapper[] = []
afterEach(() => {
  for (const w of editors.splice(0)) w.unmount()
  unmountAll()
  window.localStorage.clear()
  vi.restoreAllMocks()
})

/** The unsaved state of the editor mounted next. */
const next: { dirty: Ref<boolean> } = { dirty: ref(false) }
const Editor = defineComponent({
  setup() {
    useUnsavedGuard(next.dirty)
    return () => h('p', 'An editor')
  },
})
function editor(dirty: Ref<boolean>): void {
  next.dirty = dirty
  editors.push(mount(Editor))
}

const question = () => document.querySelector<HTMLElement>('[role="alertdialog"]')
async function answer(label: string): Promise<void> {
  const b = [...(question()?.querySelectorAll('button') ?? [])].find((x) => x.textContent.trim() === label)
  if (!b) throw new Error(`no button ${label}`)
  b.click()
  await settle()
}
const navLinks = () => [...document.querySelectorAll<HTMLAnchorElement>('nav[aria-label="Main"] a')]

/** The reads of the pages these tests open only to check where they land (Dashboards, Transactions, Import); never looked at. */
const PAGE_READS = [
  'accounts.list',
  'transactions.list',
  'transactions.totals',
  'changes.save_guard',
  'dashboards.list',
].map((op) => `GET /api/w/${A}/ops/${op}`)

async function shell(over: Parameters<typeof routes>[0] = {}) {
  const server = fakeServer(routes(over), PAGE_READS)
  const wrapper = await mountShell(server)
  const router = wrapper.vm.$router
  const path = () => router.currentRoute.value.fullPath
  return { server, wrapper, router, path }
}

describe('[ADR-0018] [CAP-UI-ROUTER] every page lives under its workspace', () => {
  it('a path without a workspace is rehomed to the open one, its query kept, with no Back entry left', async () => {
    const { router, path } = await shell()
    expect(path()).toBe(`/w/${A}/assistant`) // mountShell opened /assistant
    await router.push('/transactions?search=rent')
    await settle()
    expect(path()).toBe(`/w/${A}/transactions?search=rent`)
    expect(document.querySelector('main h1')?.textContent).toBe('Transactions')
    router.back()
    await settle()
    expect(path()).toBe(`/w/${A}/assistant`)
  })

  it('/ and the cut Query page (/analyze) go to Dashboards', async () => {
    const { router, path } = await shell()
    await router.push('/')
    await settle()
    expect(path()).toBe(`/w/${A}/dashboards`)
    await router.push('/analyze')
    await settle()
    expect(path()).toBe(`/w/${A}/dashboards`)
  })

  it('every sidebar link carries the open workspace; Query is not among them, and ⌘7 opens Activity (S0252)', async () => {
    const { path } = await shell()
    expect(navLinks().map((a) => a.textContent.trim().split(/\s/)[0])).not.toContain('Query')
    expect(navLinks().some((a) => a.textContent.trim().startsWith('Activity'))).toBe(true)
    expect(navLinks()).toHaveLength(9)
    for (const a of navLinks()) expect(a.getAttribute('href')).toMatch(new RegExp(`^/w/${A}/`))
    key('7', { metaKey: true })
    await settle()
    expect(path()).toBe(`/w/${A}/activity`)
    key('2', { metaKey: true })
    await settle()
    expect(path()).toBe(`/w/${A}/import`)
  })
})

describe("[ADR-0018] [INV-28] another workspace's address: the workspace card (S0221)", () => {
  it("names the workspace, never shows the open one's page, and reads nothing of it; Go to focuses the page's heading (V4)", async () => {
    const { server, router, path } = await shell()
    await router.push(`/w/${B}/assistant`)
    await settle()
    expect(document.querySelector('main h1')?.textContent.trim()).toBe(
      'This page belongs to the workspace “Business”, which is not open.',
    )
    expect(document.title).toBe('AI Assistant - Finzytrack') // unchanged (Part B, B.1.3)
    expect(server.sent.filter((s) => s.path.startsWith(`/api/w/${B}/`))).toEqual([])
    expect(button('Open Business')).not.toBeNull()
    button('Go to AI Assistant in Personal')?.click()
    await settle()
    expect(path()).toBe(`/w/${A}/assistant`)
    const heading = document.querySelector('main h1')
    expect(heading?.textContent).toBe('AI Assistant')
    expect(focused()).toBe(heading)
  })

  it('an unregistered key says it is not on this computer, and offers no Open', async () => {
    const { router } = await shell()
    await router.push('/w/ffffffffffffffff/assistant')
    await settle()
    expect(document.querySelector('main h1')?.textContent.trim()).toBe(
      'This link names a workspace that is not on this computer.',
    )
    expect([...document.querySelectorAll('main button')].map((b) => b.textContent.trim())).toEqual([
      'Go to AI Assistant in Personal',
    ])
  })

  it('Open Business asks about unsaved edits first (Cancel sends nothing), then sends one press; the page opens after the switch', async () => {
    const { server, router, path } = await shell({
      'POST /api/workspaces/bbbbbbbbbbbbbbbb/open': [S.ASSESSING],
      'GET /api/switch': [S.IDLE, S.ASSESSING, S.OPENED],
    })
    editor(ref(true))
    void router.push(`/w/${B}/assistant`)
    await settle()
    // the move to the card itself asked first (T1): Discard to reach it
    await answer('Discard')
    editor(ref(true)) // more unsaved edits elsewhere on the page
    button('Open Business')?.click()
    await settle()
    expect(question()?.textContent).toContain('Discard unsaved changes?')
    expect(focused()?.textContent.trim()).toBe('Cancel')
    await answer('Cancel')
    expect(server.posts()).toEqual([])
    button('Open Business')?.click()
    await settle()
    await answer('Discard')
    expect(server.posts().map((p) => p.path)).toEqual(['/api/workspaces/bbbbbbbbbbbbbbbb/open'])
    for (let i = 0; i < 3 && document.querySelector('main h1')?.textContent !== 'AI Assistant'; i += 1) {
      await new Promise((resolve) => setTimeout(resolve, 600)) // the switch's 500 ms poll
      await settle()
    }
    expect(path()).toBe(`/w/${B}/assistant`)
    expect(document.querySelector('main h1')?.textContent).toBe('AI Assistant')
  })
  const cardHeading = () => document.querySelector('main h1')?.textContent.trim()
  const BUSINESS = 'This page belongs to the workspace “Business”, which is not open.'

  // S0221 verifier F1: the list is read again while the card shows (the window shown again, the switcher opened: the
  // same query, staleTime 0); the card keeps its last answer, so Open and the focus on it stay
  it('a re-read of the list (the window shown again) keeps the card, Open and the focus on Open', async () => {
    const again = held()
    const { router } = await shell({ 'GET /api/workspaces': [W.FOUR, again] })
    await router.push(`/w/${B}/assistant`)
    await settle()
    const open = button('Open Business')
    open?.focus()
    expect(focused()).toBe(open)
    window.dispatchEvent(new Event('visibilitychange'))
    await settle()
    expect(cardHeading()).toBe(BUSINESS)
    expect(focused()).toBe(open) // the same button, never the body
    again.release(W.FOUR)
    await settle()
    expect(cardHeading()).toBe(BUSINESS)
    expect(focused()).toBe(open)
  })

  it('opening the switcher over the card (the same list read again) keeps the card naming Business', async () => {
    const again = held()
    const { router } = await shell({ 'GET /api/workspaces': [W.FOUR, again] })
    await router.push(`/w/${B}/assistant`)
    await settle()
    key('o', { metaKey: true })
    await settle()
    expect(cardHeading()).toBe(BUSINESS)
    again.release(W.FOUR)
    await settle()
    expect(cardHeading()).toBe(BUSINESS)
  })

  // S0221 verifier F2 (the technical review's O7): the card takes focus only from the body or the main region
  it('leaves focus where it is when the card shows while focus is elsewhere (a sidebar link)', async () => {
    const { router } = await shell()
    const link = navLinks().find((a) => a.textContent.includes('Transactions'))
    link?.focus()
    expect(focused()).toBe(link)
    await router.push(`/w/${B}/assistant`)
    await settle()
    expect(cardHeading()).toBe(BUSINESS)
    expect(focused()).toBe(link)
  })

  // S0221 verifier F3: a refused Open shows on the card in the switch's words; the card stays; one press is sent
  it('a refused Open shows its strip on the card, and the card stays; a double press sends one request', async () => {
    const answer = held()
    const { server, router } = await shell({ [`POST /api/workspaces/${B}/open`]: [answer] })
    await router.push(`/w/${B}/assistant`)
    await settle()
    button('Open Business')?.click()
    button('Open Business')?.click()
    await settle()
    expect(server.posts()).toHaveLength(1)
    answer.release(OPEN_UNDER_WAY)
    await settle()
    const alert = document.querySelector('main [role="alert"]')
    expect(alert?.textContent).toContain('Another workspace is being opened.')
    expect(alert?.textContent).toContain('Wait until it has opened, then try again.')
    expect(cardHeading()).toBe(BUSINESS)
  })
})

const OPEN_UNDER_WAY = {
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

describe('[L9.M-3] [ADR-0035] [INV-16] T1: the same page in another workspace asks about unsaved edits', () => {
  it('asks "Discard unsaved changes?" with Cancel focused; Cancel keeps the page, Discard moves', async () => {
    const { router, path } = await shell()
    editor(ref(true))
    void router.push(`/w/${B}/assistant`)
    await settle()
    expect(question()?.textContent).toContain('Discard unsaved changes?')
    expect(focused()?.textContent.trim()).toBe('Cancel')
    await answer('Cancel')
    expect(path()).toBe(`/w/${A}/assistant`)
    void router.push(`/w/${B}/assistant`)
    await settle()
    await answer('Discard')
    expect(path()).toBe(`/w/${B}/assistant`)
  })

  it('a query change on the same page in the same workspace asks nothing', async () => {
    const { router, path } = await shell()
    editor(ref(true))
    void router.push(`/w/${A}/assistant?tab=x`)
    await settle()
    expect(question()).toBeNull()
    expect(path()).toBe(`/w/${A}/assistant?tab=x`)
  })
})

describe('[CAP-WS-SWITCH] [ADR-0018] after a switch', () => {
  it('also after a switch whose screen took the page first (no workspace shown in between)', async () => {
    const { path } = await shell({
      'POST /api/workspaces/bbbbbbbbbbbbbbbb/open': [S.ASSESSING],
      'GET /api/switch': [S.IDLE, S.ASSESSING, S.OPENED],
    })
    key('o', { metaKey: true })
    await settle()
    const row = [...document.querySelectorAll('[role="dialog"][aria-label="Workspaces"] button')].find((b) =>
      b.textContent.includes('Business'),
    ) as HTMLElement | undefined
    row?.click()
    await settle()
    expect(mainText()).toContain('Checking Business…') // the switch's screen took the page
    for (let i = 0; i < 3 && !path().startsWith(`/w/${B}/`); i += 1) {
      await new Promise((resolve) => setTimeout(resolve, 600)) // the switch's 500 ms poll
      await settle()
    }
    expect(path()).toBe(`/w/${B}/assistant`)
    expect(document.querySelector('main h1')?.textContent).toBe('AI Assistant')
    expect(focused()).toBe(document.querySelector('main h1'))
  })

  it('the URL is the same page in the opened workspace, without its query, and the page is a new instance', async () => {
    const { wrapper, router, path } = await shell({
      'POST /api/workspaces/bbbbbbbbbbbbbbbb/open': [S.OPENED],
      'GET /api/switch': [S.IDLE, S.OPENED],
    })
    await router.push(`/w/${A}/assistant?tab=x`)
    await settle()
    const before = wrapper.findComponent(EmptyPage).vm
    key('o', { metaKey: true })
    await settle()
    const row = [...document.querySelectorAll('[role="dialog"][aria-label="Workspaces"] button')].find((b) =>
      b.textContent.includes('Business'),
    ) as HTMLElement | undefined
    row?.click()
    await settle()
    await settle()
    expect(path()).toBe(`/w/${B}/assistant`)
    expect(document.querySelector('main h1')?.textContent).toBe('AI Assistant')
    expect(wrapper.findComponent(EmptyPage).vm).not.toBe(before)
  })

  it("never shows the workspace card while the URL is replaced at a switch's end (S0220 verifier V2)", async () => {
    const { router } = await shell({
      'POST /api/workspaces/bbbbbbbbbbbbbbbb/open': [S.OPENED],
      'GET /api/switch': [S.IDLE, S.OPENED],
    })
    let seen = false
    const watch = new MutationObserver(() => {
      if (document.body.textContent.includes('This page belongs to')) seen = true
    })
    watch.observe(document.body, { childList: true, subtree: true, characterData: true })
    key('o', { metaKey: true })
    await settle()
    const row = [...document.querySelectorAll('[role="dialog"][aria-label="Workspaces"] button')].find((b) =>
      b.textContent.includes('Business'),
    ) as HTMLElement | undefined
    row?.click()
    await settle()
    await settle()
    watch.disconnect()
    expect(router.currentRoute.value.fullPath).toBe(`/w/${B}/assistant`)
    expect(seen).toBe(false)
  })
})
