// [L9.M-3] [L8-14] [CAP-UI-UNSAVED-GUARD] [CAP-WS-SWITCH] [INV-33] Leaving a page with unsaved edits, in the real shell
// and router over a fake sidecar (S0202; the owner's answer of 2026-12-01, "Two buttons everywhere (Recommended)"):
// a page change (a sidebar link, a page shortcut, Back) and a row of the ⌘O switcher list ask
// "Discard unsaved changes?" first, Cancel focused. Cancel keeps the page and its edits and sends nothing; Discard
// leaves. With no unsaved edits nothing is asked. A leave question still open when a switch's screen takes the page
// is ended, and nothing follows from it. The page holding edits is stood in for by a component that registers a guard
// (no M2 page has a form yet).
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import type { QueryClient } from '@tanstack/vue-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref, type Ref } from 'vue'

import PageSearch from '../../../../src/app/shell/PageSearch.vue'
import { useUnsavedGuard } from '../../../../src/components/app/useUnsavedGuard'
import { switchAnswers as S } from '../../fixtures/switch'
import { CHANGED, fakeServer, key, mountShell, routes, settle, unmountAll } from '../switch/shell'

/** The boot fixture's open workspace (S0220: every page lives under it, ADR-0018). */
const A = 'aaaaaaaaaaaaaaaa'

const editors: VueWrapper[] = []
afterEach(() => {
  for (const w of editors.splice(0)) w.unmount()
  unmountAll()
  window.localStorage.clear()
  vi.restoreAllMocks()
})

/** The unsaved state of the editor mounted next (one component in this file). */
let current: Ref<boolean> = ref(false)
const Editor = defineComponent({
  setup() {
    useUnsavedGuard(current)
    return () => h('p', 'An editor')
  },
})

/** An editor somewhere on the page whose edits are unsaved while `dirty`. */
function editor(dirty: Ref<boolean>): void {
  current = dirty
  editors.push(mount(Editor))
}

const question = () => document.querySelector<HTMLElement>('[role="alertdialog"]')
async function answer(label: string): Promise<void> {
  const b = [...(question()?.querySelectorAll('button') ?? [])].find((x) => x.textContent.trim() === label)
  if (!b) throw new Error(`no button ${label}`)
  b.click()
  await settle()
}
const link = (name: string) =>
  [...document.querySelectorAll<HTMLAnchorElement>('nav[aria-label="Main"] a')].find((a) =>
    a.textContent.includes(name),
  ) ?? null

async function shell(over: Parameters<typeof routes>[0] = {}) {
  const server = fakeServer(routes(over))
  const wrapper = await mountShell(server)
  const path = () => wrapper.vm.$router.currentRoute.value.fullPath
  return { server, wrapper, path }
}

describe('[L9.M-3] [CAP-UI-UNSAVED-GUARD] [INV-33] leaving the page', () => {
  it('a sidebar link asks with Cancel focused; Cancel stays on the page, Discard opens the other page', async () => {
    const { path } = await shell()
    editor(ref(true))
    link('Budgets')?.click()
    await settle()
    expect(question()?.textContent).toContain('Discard unsaved changes?')
    expect(document.activeElement?.textContent.trim()).toBe('Cancel')
    await answer('Cancel')
    expect(path()).toBe(`/w/${A}/assistant`)
    link('Budgets')?.click()
    await settle()
    await answer('Discard')
    expect(path()).toBe(`/w/${A}/budgets`)
  })

  it('a page shortcut (⌘3) asks the same question', async () => {
    const { path } = await shell()
    editor(ref(true))
    key('3', { metaKey: true })
    await settle()
    expect(question()).not.toBeNull()
    await answer('Cancel')
    expect(path()).toBe(`/w/${A}/assistant`)
  })

  it('Back asks; Cancel keeps the page', async () => {
    const { wrapper, path } = await shell()
    await wrapper.vm.$router.push('/budgets')
    await settle()
    editor(ref(true))
    wrapper.vm.$router.back()
    await settle()
    expect(question()).not.toBeNull()
    await answer('Cancel')
    expect(path()).toBe(`/w/${A}/budgets`)
  })

  it('the page search asks; Cancel keeps the page and does not move focus to it', async () => {
    const { wrapper, path } = await shell()
    editor(ref(true))
    const search = document.querySelector<HTMLInputElement>('input[aria-label^="Search"]')
    search?.focus()
    wrapper.findComponent(PageSearch).vm.$emit('go', 'budgets') // Enter on a result
    await settle()
    expect(question()).not.toBeNull()
    await answer('Cancel')
    await new Promise((resolve) => window.setTimeout(resolve, 0))
    await settle()
    expect(path()).toBe(`/w/${A}/assistant`)
    expect(document.activeElement).not.toBe(document.querySelector('main'))
    wrapper.findComponent(PageSearch).vm.$emit('go', 'budgets')
    await settle()
    await answer('Discard')
    expect(path()).toBe(`/w/${A}/budgets`)
  })

  // S0202 verifier round 1, V3: a second navigation while the question is open (a mouse back button) used to cancel
  // the first one, so Discard left the page where it was. It now waits for the same answer: Discard follows the
  // latest navigation, as the router does, and Cancel keeps the page.
  it('a Back while the question is open waits for the same answer: Discard follows it (R-race)', async () => {
    const { wrapper, path } = await shell()
    await wrapper.vm.$router.push('/budgets')
    await settle()
    editor(ref(true))
    link('Investments')?.click()
    await settle()
    wrapper.vm.$router.back()
    await settle()
    expect(document.querySelectorAll('[role="alertdialog"]')).toHaveLength(1)
    await answer('Discard')
    expect(question()).toBeNull()
    expect(path()).toBe(`/w/${A}/assistant`) // the latest navigation: Back from Budgets
  })

  it('a Back while the question is open: Cancel keeps the page', async () => {
    const { wrapper, path } = await shell()
    await wrapper.vm.$router.push('/budgets')
    await settle()
    editor(ref(true))
    link('Investments')?.click()
    await settle()
    wrapper.vm.$router.back()
    await settle()
    await answer('Cancel')
    expect(path()).toBe(`/w/${A}/budgets`)
  })

  it('with no unsaved edits it asks nothing; a query change on the same page asks nothing either', async () => {
    const { wrapper, path } = await shell()
    const dirty = ref(false)
    editor(dirty)
    link('Budgets')?.click()
    await settle()
    expect(question()).toBeNull()
    expect(path()).toBe(`/w/${A}/budgets`)
    dirty.value = true
    await wrapper.vm.$router.push(`/w/${A}/budgets?tab=general`) // S0220: the same page's address carries its workspace
    await settle()
    expect(question()).toBeNull()
    expect(path()).toBe(`/w/${A}/budgets?tab=general`)
  })
})

describe('[L9-14] [INV-33] ⌘R and Refresh read the data on screen again (E10a, S0203)', () => {
  // The owner's pick E10a (2026-12-01): ⌘R reads the page's data again instead of reloading the window, so the
  // window, its messages and unsaved edits stay and nothing is asked (S0202's question on ⌘R went with the reload,
  // its D11). Golden change: S0202 pinned "ask with unsaved edits; Discard reloads" and "reload at once".
  it('ask nothing with unsaved edits, never reload, and read every query on screen again', async () => {
    const reload = vi.spyOn(window.location, 'reload').mockImplementation(() => undefined)
    const { server } = await shell()
    editor(ref(true))
    const boots = server.gets('/api/boot')
    const switches = server.gets('/api/switch')
    key('r', { metaKey: true })
    await settle()
    expect(question()).toBeNull()
    expect(reload).not.toHaveBeenCalled()
    expect(server.gets('/api/boot')).toBe(boots + 1)
    expect(server.gets('/api/switch')).toBe(switches + 1)
    expect(window.localStorage.getItem('ft/v1/app/unsaved')).toBe('{"workspace":"Personal"}')
    const refresh = document.querySelector<HTMLElement>('button[aria-label^="Refresh page"]')
    refresh?.click()
    await settle()
    expect(question()).toBeNull()
    expect(reload).not.toHaveBeenCalled()
    expect(server.gets('/api/boot')).toBe(boots + 2)
  })
})

describe('[L8-14] [CAP-WS-SWITCH] [INV-33] a switch from the list asks before it closes the page', () => {
  const list = () => document.querySelector<HTMLElement>('[role="dialog"][aria-label="Workspaces"]')
  const row = (name: string) =>
    [...(list()?.querySelectorAll('button') ?? [])].find((b) => b.textContent.includes(name)) ?? null
  const OPEN = 'POST /api/workspaces/bbbbbbbbbbbbbbbb/open'

  async function pressBusiness(): Promise<void> {
    key('o', { metaKey: true })
    await settle()
    row('Business')?.focus()
    row('Business')?.click()
    await settle()
  }

  it('Cancel sends nothing, keeps the list and the page, and gives focus back to the row; Discard sends one press', async () => {
    const { server } = await shell({ [OPEN]: [S.ASSESSING] })
    editor(ref(true))
    await pressBusiness()
    expect(question()?.textContent).toContain('Discard unsaved changes?')
    await answer('Cancel')
    await new Promise((resolve) => window.setTimeout(resolve, 0)) // the question gives focus back on a timer
    await settle()
    expect(server.posts()).toEqual([])
    expect(list()).not.toBeNull()
    expect(document.activeElement).toBe(row('Business'))
    row('Business')?.click()
    await settle()
    await answer('Discard')
    expect(server.posts().map((p) => p.path)).toEqual(['/api/workspaces/bbbbbbbbbbbbbbbb/open'])
  })

  it('with no unsaved edits the press is sent at once', async () => {
    const { server } = await shell({ [OPEN]: [S.ASSESSING] })
    await pressBusiness()
    expect(question()).toBeNull()
    expect(server.posts()).toHaveLength(1)
  })

  it("a switch's screen taking the page while the question is open ends it, and nothing is sent", async () => {
    const { server, wrapper } = await shell({ [OPEN]: [S.ASSESSING], 'GET /api/switch': [S.IDLE, S.ASSESSING] })
    editor(ref(true))
    await pressBusiness()
    expect(question()).not.toBeNull()
    const client = wrapper.vm.$.appContext.provides['VUE_QUERY_CLIENT'] as QueryClient
    await client.invalidateQueries() // the server reports a switch under way (started elsewhere)
    await settle()
    await flushPromises()
    expect(question()).toBeNull()
    expect(server.posts()).toEqual([])
  })
})

// S0202 verifier round 1, V4: edits the user did not discard, dropped when a switch's screen takes the page, leave the
// lost-edits flag for the next start; the user's Discard before a switch press removes it, and a refused press puts it
// back (the page and its edits stay).
describe('[BL-0097] [CAP-WS-SWITCH] the lost-edits flag and a switch', () => {
  const FLAG = 'ft/v1/app/unsaved'
  const list = () => document.querySelector<HTMLElement>('[role="dialog"][aria-label="Workspaces"]')
  const row = (name: string) =>
    [...(list()?.querySelectorAll('button') ?? [])].find((b) => b.textContent.includes(name)) ?? null
  const OPEN = 'POST /api/workspaces/bbbbbbbbbbbbbbbb/open'

  it("a switch's screen taking a page with unsaved edits keeps the flag (R-flag)", async () => {
    const { wrapper } = await shell({ 'GET /api/switch': [S.IDLE, S.ASSESSING] })
    current = ref(true)
    // S0220: a page renders under the open workspace's address (ADR-0018)
    wrapper.vm.$router.addRoute({ path: '/w/:ws/edit', name: 'edit', component: Editor })
    await wrapper.vm.$router.push(`/w/${A}/edit`)
    await settle()
    expect(document.querySelector('main')?.textContent).toContain('An editor')
    expect(window.localStorage.getItem(FLAG)).toBe('{"workspace":"Personal"}')
    const client = wrapper.vm.$.appContext.provides['VUE_QUERY_CLIENT'] as QueryClient
    await client.invalidateQueries() // a switch under way, started elsewhere
    await settle()
    expect(document.querySelector('main')?.textContent).not.toContain('An editor') // the page is gone
    expect(window.localStorage.getItem(FLAG)).toBe('{"workspace":"Personal"}')
  })

  it('Discard before a switch press removes the flag; a refused press puts it back with the edits', async () => {
    const { server } = await shell({ [OPEN]: [CHANGED, S.ASSESSING] })
    editor(ref(true))
    key('o', { metaKey: true })
    await settle()
    row('Business')?.click()
    await settle()
    await answer('Discard')
    expect(server.posts()).toHaveLength(1) // refused: the page and its edits stay
    expect(window.localStorage.getItem(FLAG)).toBe('{"workspace":"Personal"}')
    const unload = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(unload)
    expect(unload.defaultPrevented).toBe(true)
    row('Business')?.click()
    await settle()
    await answer('Discard')
    expect(server.posts()).toHaveLength(2)
    expect(window.localStorage.getItem(FLAG)).toBeNull() // accepted: the user's Discard, no notice next time
  })
})
