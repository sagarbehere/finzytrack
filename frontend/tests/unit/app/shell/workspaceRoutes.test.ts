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
import { button, fakeServer, focused, key, mainText, mountShell, routes, settle, unmountAll } from '../switch/shell'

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

async function shell(over: Parameters<typeof routes>[0] = {}) {
  const server = fakeServer(routes(over))
  const wrapper = await mountShell(server)
  const router = wrapper.vm.$router
  const path = () => router.currentRoute.value.fullPath
  return { server, wrapper, router, path }
}

describe('[ADR-0018] [CAP-UI-ROUTER] every page lives under its workspace', () => {
  it('a path without a workspace is rehomed to the open one, its query kept, with no Back entry left', async () => {
    const { router, path } = await shell()
    expect(path()).toBe(`/w/${A}/accounts`) // mountShell opened /accounts
    await router.push('/transactions?search=rent')
    await settle()
    expect(path()).toBe(`/w/${A}/transactions?search=rent`)
    expect(document.querySelector('main h1')?.textContent).toBe('Transactions')
    router.back()
    await settle()
    expect(path()).toBe(`/w/${A}/accounts`)
  })

  it('/ and the cut Query page (/analyze) go to Dashboards', async () => {
    const { router, path } = await shell()
    await router.push('/')
    await settle()
    expect(path()).toBe(`/w/${A}/dashboard`)
    await router.push('/analyze')
    await settle()
    expect(path()).toBe(`/w/${A}/dashboard`)
  })

  it('every sidebar link carries the open workspace; Query is not among them, and ⌘7 does nothing', async () => {
    const { path } = await shell()
    expect(navLinks().map((a) => a.textContent.trim().split(/\s/)[0])).not.toContain('Query')
    expect(navLinks()).toHaveLength(8)
    for (const a of navLinks()) expect(a.getAttribute('href')).toMatch(new RegExp(`^/w/${A}/`))
    key('7', { metaKey: true })
    await settle()
    expect(path()).toBe(`/w/${A}/accounts`)
    key('2', { metaKey: true })
    await settle()
    expect(path()).toBe(`/w/${A}/import`)
  })
})

describe("[ADR-0018] [INV-28] another workspace's address", () => {
  it("shows that the page belongs to another workspace, never the open one's page, and reads nothing of it", async () => {
    const { server, router, path } = await shell()
    await router.push(`/w/${B}/accounts`)
    await settle()
    expect(mainText()).toContain('This page belongs to another workspace.')
    expect(document.querySelector('main h1')?.textContent).not.toBe('Accounts')
    expect(server.sent.filter((s) => s.path.startsWith(`/api/w/${B}/`))).toEqual([])
    button('Go to Accounts in Personal')?.click()
    await settle()
    expect(path()).toBe(`/w/${A}/accounts`)
    expect(document.querySelector('main h1')?.textContent).toBe('Accounts')
  })
})

describe('[L9.M-3] [ADR-0035] [INV-16] T1: the same page in another workspace asks about unsaved edits', () => {
  it('asks "Discard unsaved changes?" with Cancel focused; Cancel keeps the page, Discard moves', async () => {
    const { router, path } = await shell()
    editor(ref(true))
    void router.push(`/w/${B}/accounts`)
    await settle()
    expect(question()?.textContent).toContain('Discard unsaved changes?')
    expect(focused()?.textContent.trim()).toBe('Cancel')
    await answer('Cancel')
    expect(path()).toBe(`/w/${A}/accounts`)
    void router.push(`/w/${B}/accounts`)
    await settle()
    await answer('Discard')
    expect(path()).toBe(`/w/${B}/accounts`)
  })

  it('a query change on the same page in the same workspace asks nothing', async () => {
    const { router, path } = await shell()
    editor(ref(true))
    void router.push(`/w/${A}/accounts?tab=x`)
    await settle()
    expect(question()).toBeNull()
    expect(path()).toBe(`/w/${A}/accounts?tab=x`)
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
    expect(path()).toBe(`/w/${B}/accounts`)
    expect(document.querySelector('main h1')?.textContent).toBe('Accounts')
    expect(focused()).toBe(document.querySelector('main h1'))
  })

  it('the URL is the same page in the opened workspace, without its query, and the page is a new instance', async () => {
    const { wrapper, router, path } = await shell({
      'POST /api/workspaces/bbbbbbbbbbbbbbbb/open': [S.OPENED],
      'GET /api/switch': [S.IDLE, S.OPENED],
    })
    await router.push(`/w/${A}/accounts?tab=x`)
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
    expect(path()).toBe(`/w/${B}/accounts`)
    expect(document.querySelector('main h1')?.textContent).toBe('Accounts')
    expect(wrapper.findComponent(EmptyPage).vm).not.toBe(before)
  })
})
