// [INV-33] [CAP-TXN-DEEPLINK] Return focus (S0224; A-transactions.md Part B, B.1.7, B.1.11, B.1.12; shared-layer §6
// "Drill-down"): a drill link records the clicked figure's element id in the current history entry, beside
// vue-router's own keys; Back to that entry focuses the figure once the source page has its data, else the page's
// heading. Nothing on Forward, on a reload, on a push, after the user moved focus, or twice for one arrival. Run with
// vue-router's real web history in happy-dom (the B.1.15 risk: vue-router's `push` must keep our key in the entry it
// leaves).
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, ref, type App, type VNodeChild } from 'vue'
import { createMemoryHistory, createRouter, createWebHistory, RouterView, type Router } from 'vue-router'

import { createReturnFocus, installReturnFocus } from '../../../src/app/returnFocus'
import {
  RETURN_FOCUS_KEY,
  returnFocusOf,
  useRecordReturnFocus,
  useReturnFocus,
  withoutReturnFocus,
  withReturnFocus,
} from '../../../src/components/app/returnFocus'

describe('the history entry’s state (pure)', () => {
  it('adds our one key and keeps every other key as it was', () => {
    const before = {
      back: '/x',
      current: '/a',
      forward: null,
      position: 3,
      replaced: false,
      scroll: { left: 0, top: 9 },
    }
    const after = withReturnFocus(before, 'drill-net-worth-1')
    expect(after).toEqual({ ...before, [RETURN_FOCUS_KEY]: 'drill-net-worth-1' })
    expect(before).not.toHaveProperty(RETURN_FOCUS_KEY)
    expect(RETURN_FOCUS_KEY).toBe('ftReturnFocus')
  })
  it('a state that is not an object becomes our key alone', () => {
    expect(withReturnFocus(null, 'a')).toEqual({ ftReturnFocus: 'a' })
    expect(withReturnFocus('text', 'a')).toEqual({ ftReturnFocus: 'a' })
  })
  it('clears only our key (to null, which overrides vue-router’s cached copy); a state without an id is left as it is', () => {
    const state = { back: '/x', position: 2, [RETURN_FOCUS_KEY]: 'a' }
    expect(withoutReturnFocus(state)).toEqual({ back: '/x', position: 2, [RETURN_FOCUS_KEY]: null })
    expect(returnFocusOf(withoutReturnFocus(state))).toBeNull()
    const plain = { back: '/x' }
    expect(withoutReturnFocus(plain)).toBe(plain)
    expect(withoutReturnFocus(null)).toBeNull()
  })
  it('reads only a non-empty string id', () => {
    expect(returnFocusOf({ ftReturnFocus: 'a' })).toBe('a')
    for (const s of [null, undefined, 'a', {}, { ftReturnFocus: 3 }, { ftReturnFocus: '' }, { ftReturnFocus: {} }])
      expect(returnFocusOf(s), JSON.stringify(s)).toBeNull()
  })
})

// --- Mounted, with the real web history -----------------------------------------------------------------------------
const ready = ref(true)
const shown = ref(true)
let record: (id: string) => void = () => undefined

// One component call site in this file (vue/one-component-per-file).
const component = (setup: () => () => VNodeChild) => defineComponent({ setup })

const Source = component(() => {
  useReturnFocus({ ready: () => ready.value, heading: () => document.getElementById('heading') })
  record = useRecordReturnFocus()
  return () =>
    h('div', [
      h('h1', { id: 'heading', tabindex: '-1' }, 'Source'),
      ready.value ? h('a', { id: 'fig-1', href: '/b', tabindex: '0' }, '1,200.00') : null,
      h('button', { id: 'other' }, 'Other'),
    ])
})
const Target = component(() => () => h('h1', 'Target'))
const Host = component(() => () => (shown.value ? h(RouterView) : null))

let wrapper: VueWrapper | null = null
let blockLeave = false
/** Every router made; each test's are destroyed after it, so no old router hears a later test's popstate. */
const routers: Router[] = []

async function start(at: string): Promise<Router> {
  const router = createRouter({
    history: createWebHistory(),
    routes: [
      { path: '/start', component: Target },
      { path: '/a', component: Source },
      { path: '/b', component: Target },
      // a second page drawn by the same component (the app's pages share one): it has a `fig-1` too
      { path: '/c', component: Source },
    ],
  })
  routers.push(router)
  router.beforeEach((to) => !(blockLeave && to.path === '/a'))
  await router.push(at)
  wrapper = mount(Host, {
    attachTo: document.body,
    global: {
      plugins: [
        router,
        {
          install: (app: App) => {
            installReturnFocus(app, router)
          },
        },
      ],
    },
  })
  await settle()
  return router
}
const settle = async () => {
  for (let i = 0; i < 4; i++) await nextTick()
}
/** Waits for the router to finish the navigation a Back or Forward started (the popstate is a task away). */
function arrived(router: Router): Promise<void> {
  return new Promise((resolve) => {
    const stop = router.afterEach(() => {
      stop()
      resolve()
    })
    setTimeout(resolve, 1000)
  })
}
async function back(router: Router): Promise<void> {
  const done = arrived(router)
  router.back()
  await done
  await settle()
}
async function forward(router: Router): Promise<void> {
  const done = arrived(router)
  router.forward()
  await done
  await settle()
}
/** The drill link's job (S0226's `useDrillLink`): record, then navigate. */
async function drill(router: Router, id: string): Promise<void> {
  document.getElementById(id)?.focus()
  record(id)
  await router.push('/b')
  await settle()
}
const focusedId = () => (document.activeElement as HTMLElement | null)?.id ?? ''

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  for (const r of routers.splice(0)) r.options.history.destroy()
  ready.value = true
  shown.value = true
  blockLeave = false
  document.body.innerHTML = ''
})

describe('Back returns focus to the figure', () => {
  it('Back focuses the clicked figure; the entry keeps vue-router’s keys beside ours', async () => {
    const router = await start('/start')
    await router.push('/a')
    await settle()
    await drill(router, 'fig-1')
    expect(router.currentRoute.value.path).toBe('/b')
    expect(focusedId()).not.toBe('fig-1')
    await back(router)
    expect(router.currentRoute.value.path).toBe('/a')
    expect(focusedId()).toBe('fig-1')
    // the key was used, so it is cleared in the entry (verifier F5); vue-router's keys stay
    const state = window.history.state as Record<string, unknown>
    expect(state[RETURN_FOCUS_KEY]).toBeNull()
    for (const k of ['back', 'current', 'forward', 'position', 'replaced', 'scroll']) expect(state).toHaveProperty(k)
    expect(state['current']).toBe('/a')
    expect(state['forward']).toBe('/b')
  })
  it('the key is kept until a Back uses it: vue-router’s push keeps it in the entry it leaves', async () => {
    const router = await start('/start')
    await router.push('/a')
    await drill(router, 'fig-1')
    await router.push('/c') // a second step away
    await settle()
    const done = arrived(router)
    router.go(-2)
    await done
    await settle()
    expect(router.currentRoute.value.path).toBe('/a')
    expect(focusedId()).toBe('fig-1')
  })
  it('a slow source: focus moves once its data has arrived', async () => {
    const router = await start('/start')
    await router.push('/a')
    await drill(router, 'fig-1')
    ready.value = false
    await back(router)
    expect(focusedId()).not.toBe('fig-1')
    ready.value = true
    await settle()
    expect(focusedId()).toBe('fig-1')
  })
  it('the figure gone: the page’s heading', async () => {
    const router = await start('/start')
    await router.push('/a')
    await settle()
    record('fig-gone')
    await router.push('/b')
    await back(router)
    expect(focusedId()).toBe('heading')
  })
})

describe('must not pass: no focus taken', () => {
  it('on Forward to an entry that has a recorded id', async () => {
    const router = await start('/start')
    await router.push('/a')
    await drill(router, 'fig-1')
    const done = arrived(router)
    router.go(-2) // past /a to /start: /a's key is unused
    await done
    await settle()
    expect(router.currentRoute.value.path).toBe('/start')
    await forward(router) // /a, by Forward
    expect(router.currentRoute.value.path).toBe('/a')
    expect(focusedId()).not.toBe('fig-1')
  })
  // "Forward, then Back" after the Back that used the key runs in the e2e only: happy-dom's `replaceState` drops the
  // entries after the current one (a browser keeps them), so Forward has nowhere to go here.
  it('again after the Back that used it: another page, then Back (verifier F5, V3)', async () => {
    const router = await start('/start')
    await router.push('/a')
    await drill(router, 'fig-1')
    await back(router)
    expect(focusedId()).toBe('fig-1')
    await router.push('/b') // a page change that is no drill
    await settle()
    ;(document.activeElement as HTMLElement | null)?.blur()
    await back(router)
    expect(router.currentRoute.value.path).toBe('/a')
    expect(focusedId()).not.toBe('fig-1')
  })
  it('on a push to the source (a new entry has no recorded id)', async () => {
    const router = await start('/start')
    await router.push('/a')
    await drill(router, 'fig-1')
    await router.push('/a')
    await settle()
    expect(focusedId()).not.toBe('fig-1')
  })
  it('on a reload: the entry has a recorded id, but the app starts on it with no Back', async () => {
    const first = await start('/start')
    await first.push('/a')
    await settle()
    record('fig-1')
    expect((window.history.state as Record<string, unknown>)[RETURN_FOCUS_KEY]).toBe('fig-1')
    wrapper?.unmount()
    wrapper = null
    document.body.innerHTML = ''
    await start('/a') // a new app on the same entry, as a reload gives
    expect(focusedId()).not.toBe('fig-1')
  })
  it('when the user moved focus before the source had its data', async () => {
    const router = await start('/start')
    await router.push('/a')
    await drill(router, 'fig-1')
    ready.value = false
    await back(router)
    document.getElementById('other')?.focus()
    ready.value = true
    await settle()
    expect(focusedId()).toBe('other')
  })
  it('twice for one arrival (the page drawn again without a navigation)', async () => {
    const router = await start('/start')
    await router.push('/a')
    await drill(router, 'fig-1')
    await back(router)
    expect(focusedId()).toBe('fig-1')
    ;(document.activeElement as HTMLElement | null)?.blur()
    shown.value = false
    await settle()
    shown.value = true
    await settle()
    expect(focusedId()).not.toBe('fig-1')
  })
  it('on a Back the router’s guard cancelled (the unsaved question answered Stay), on a page that has the element', async () => {
    const router = await start('/start')
    await router.push('/a')
    await settle()
    record('fig-1')
    await router.push('/c') // the page left also uses return focus and has a `fig-1`
    await settle()
    ;(document.activeElement as HTMLElement | null)?.blur()
    blockLeave = true
    await back(router)
    await new Promise((r) => setTimeout(r, 50))
    await settle()
    expect(router.currentRoute.value.path).toBe('/c')
    expect(focusedId()).not.toBe('fig-1')
  })
})

describe('the arrivals (the port, with the router’s callbacks driven by hand)', () => {
  // In happy-dom a cancelled Back's restoring `history.go` lands before the router's afterEach, so the entry read
  // there is already the page that stayed; a browser's `go` is asynchronous. The port's own rule is pinned here.
  async function cancelled() {
    const real = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:p', component: Target }] })
    real.beforeEach(() => false)
    return await real.push('/x')
  }
  function fakeRouter() {
    const hooks: {
      listen?: (a: unknown, b: unknown, info: { direction: string }) => void
      after?: (...a: unknown[]) => void
    } = {}
    const router = {
      options: { history: { listen: (cb: never) => ((hooks.listen = cb), () => undefined) } },
      afterEach: (cb: never) => ((hooks.after = cb), () => undefined),
    } as unknown as Router
    return { router, hooks }
  }
  it('a Back the guard cancelled is no arrival; the next finished navigation is', async () => {
    const failure = await cancelled()
    const { router, hooks } = fakeRouter()
    const port = createReturnFocus(router, { state: { ftReturnFocus: 'fig-1' }, replaceState: () => undefined })
    hooks.listen?.('/a', '/b', { direction: 'back' })
    hooks.after?.({}, {}, failure)
    expect(port.arrival.value).toBeNull()
    hooks.listen?.('/a', '/b', { direction: 'back' })
    hooks.after?.({}, {}, undefined)
    expect(port.arrival.value).toEqual({ seq: 1, back: true, id: 'fig-1' })
    hooks.after?.({}, {}, undefined) // a push: no popstate before it
    expect(port.arrival.value).toEqual({ seq: 2, back: false, id: 'fig-1' })
  })
})
