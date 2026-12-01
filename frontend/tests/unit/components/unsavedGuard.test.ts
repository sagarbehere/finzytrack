// [CAP-UI-UNSAVED-GUARD] [L9.M-3] [INV-16] The one unsaved-change guard (ADR-0035; S0202): `useUnsavedGuard(dirty)`
// registers the caller's `dirty` while its component lives. Its own `confirmLeave()` asks "Discard unsaved changes?"
// (Cancel focused) only while dirty; `confirmLeaveAll()` asks once for every registered guard (the router, ⌘R, the
// switch, the shell's quit); `beforeunload` is prevented only while one is dirty, by one window listener. A missing
// host, a question already open or an aborted question answer "stay" (false), so nothing leaves and the edits stay.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, effectScope, h, ref, type Ref, type VNodeChild } from 'vue'

import ConfirmHost from '../../../src/components/app/ConfirmHost.vue'
import { useConfirm } from '../../../src/components/app/useConfirm'
import {
  abortLeaveQuestions,
  confirmLeaveAll,
  discardEdits,
  hasUnsavedChanges,
  useUnsavedGuard,
  type UnsavedGuard,
} from '../../../src/components/app/useUnsavedGuard'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

// One component call site in this file (vue/one-component-per-file).
const attach = (setup: () => () => VNodeChild): VueWrapper => {
  const wrapper = mount(defineComponent({ setup }), { attachTo: document.body })
  mounted.push(wrapper)
  return wrapper
}

/** A component holding one guard over `dirty`, beside the one host (or without it). */
async function guarded(dirty: Ref<boolean>, host = true): Promise<{ guard: UnsavedGuard; wrapper: VueWrapper }> {
  let guard: UnsavedGuard | undefined
  const wrapper = attach(() => {
    guard = useUnsavedGuard(dirty)
    return () => (host ? h(ConfirmHost) : h('p', 'form'))
  })
  await flushPromises()
  if (!guard) throw new Error('no guard')
  return { guard, wrapper }
}

const question = () => document.querySelector<HTMLElement>('[role="alertdialog"]')
const questions = () => document.querySelectorAll('[role="alertdialog"]').length
const answer = (label: string) => {
  const b = [...(question()?.querySelectorAll('button') ?? [])].find((x) => x.textContent.trim() === label)
  if (!b) throw new Error(`no button ${label}`)
  b.click()
}
/** What a reload or a window close would do: true when the page asks to stay. */
const unloadAsks = (): boolean => {
  const event = new Event('beforeunload', { cancelable: true })
  window.dispatchEvent(event)
  return event.defaultPrevented
}

describe('[CAP-UI-UNSAVED-GUARD] [L9.M-3] one guard', () => {
  it('clean: confirmLeave answers true and asks nothing', async () => {
    const { guard } = await guarded(ref(false))
    expect(await guard.confirmLeave()).toBe(true)
    expect(question()).toBeNull()
  })

  it('dirty: asks the discard question with Cancel focused; Cancel is false, Discard true', async () => {
    const { guard } = await guarded(ref(true))
    const first = guard.confirmLeave()
    await flushPromises()
    expect(question()?.textContent).toContain('Discard unsaved changes?')
    expect(document.activeElement?.textContent.trim()).toBe('Cancel')
    answer('Cancel')
    expect(await first).toBe(false)
    const second = guard.confirmLeave()
    await flushPromises()
    answer('Discard')
    expect(await second).toBe(true)
  })

  it('a guard asks only about its own edits', async () => {
    const { guard } = await guarded(ref(false))
    await guarded(ref(true), false)
    expect(await guard.confirmLeave()).toBe(true)
    expect(question()).toBeNull()
  })

  it('confirmLeaveAll asks once however many guards are dirty, and not at all when none is', async () => {
    const a = ref(false)
    const b = ref(false)
    await guarded(a)
    await guarded(b, false)
    expect(await confirmLeaveAll()).toBe(true)
    expect(question()).toBeNull()
    a.value = true
    b.value = true
    const asked = confirmLeaveAll()
    await flushPromises()
    expect(questions()).toBe(1)
    answer('Discard')
    expect(await asked).toBe(true)
  })

  it('hasUnsavedChanges follows the registered guards and forgets an unmounted one', async () => {
    const dirty = ref(false)
    const { wrapper } = await guarded(dirty)
    expect(hasUnsavedChanges.value).toBe(false)
    dirty.value = true
    expect(hasUnsavedChanges.value).toBe(true)
    wrapper.unmount()
    mounted.splice(mounted.indexOf(wrapper), 1)
    expect(hasUnsavedChanges.value).toBe(false) // a stale dirty guard never blocks a leave
    expect(await confirmLeaveAll()).toBe(true)
  })
})

describe('[CAP-UI-UNSAVED-GUARD] reload and window close (beforeunload)', () => {
  it('is prevented only while a guard is dirty, and not after its component unmounts', async () => {
    const dirty = ref(false)
    const { wrapper } = await guarded(dirty)
    expect(unloadAsks()).toBe(false)
    dirty.value = true
    expect(unloadAsks()).toBe(true)
    wrapper.unmount()
    mounted.splice(mounted.indexOf(wrapper), 1)
    expect(unloadAsks()).toBe(false)
  })

  it('one window listener however many guards, and none once the last one has gone', async () => {
    const add = vi.spyOn(window, 'addEventListener')
    const remove = vi.spyOn(window, 'removeEventListener')
    const one = await guarded(ref(true))
    const two = await guarded(ref(true), false)
    const three = await guarded(ref(false), false)
    const adds = () => add.mock.calls.filter(([type]) => type === 'beforeunload').length
    const removes = () => remove.mock.calls.filter(([type]) => type === 'beforeunload').length
    expect(adds()).toBe(1)
    for (const w of [one.wrapper, two.wrapper, three.wrapper]) w.unmount()
    mounted.splice(0)
    expect(removes()).toBe(1)
  })

  it('after the user discarded for a reload, it asks nothing until the edits change again', async () => {
    const dirty = ref(true)
    await guarded(dirty)
    const undo = discardEdits()
    expect(unloadAsks()).toBe(false)
    undo() // the leave did not happen after all (a refused switch press): the edits count again
    expect(unloadAsks()).toBe(true)
    discardEdits()
    expect(unloadAsks()).toBe(false)
    expect(hasUnsavedChanges.value).toBe(false)
    dirty.value = false
    dirty.value = true // typed again: new unsaved edits
    expect(unloadAsks()).toBe(true)
    expect(hasUnsavedChanges.value).toBe(true)
  })
})

describe('[CAP-UI-UNSAVED-GUARD] when it cannot ask, it stays', () => {
  it('no host mounted: false, and nothing is shown', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const { guard } = await guarded(ref(true), false)
    expect(await guard.confirmLeave()).toBe(false)
    expect(await confirmLeaveAll()).toBe(false)
    expect(error).toHaveBeenCalled()
  })

  it('a question while another is open: false at once, and only the first is shown', async () => {
    const { guard } = await guarded(ref(true))
    let other: ReturnType<typeof useConfirm> | undefined
    attach(() => {
      other = useConfirm()
      return () => null
    })
    const first = other?.({ title: 'Delete 3 transactions?', action: 'Delete', destructive: true })
    await flushPromises()
    expect(await guard.confirmLeave()).toBe(false)
    expect(await confirmLeaveAll()).toBe(false)
    expect(questions()).toBe(1)
    expect(question()?.textContent).toContain('Delete 3 transactions?')
    answer('Cancel')
    expect(await first).toBe(false)
  })

  it('an already aborted signal: false at once, nothing shown', async () => {
    await guarded(ref(true))
    const controller = new AbortController()
    controller.abort()
    expect(await confirmLeaveAll({ signal: controller.signal })).toBe(false)
    expect(question()).toBeNull()
  })

  // S0202 verifier round 1, V3: a second leave while the leave question is open (a mouse back button) waits for the
  // same answer instead of being refused, so the leave the user's Discard answers is the latest one.
  it('a second confirmLeaveAll while one is open shares its answer, and only one question shows', async () => {
    await guarded(ref(true))
    const first = confirmLeaveAll()
    await flushPromises()
    const second = confirmLeaveAll()
    await flushPromises()
    expect(questions()).toBe(1)
    answer('Discard')
    expect(await first).toBe(true)
    expect(await second).toBe(true)
  })

  it('abortLeaveQuestions ends an open confirmLeaveAll question: false, and the question is gone', async () => {
    await guarded(ref(true))
    const asked = confirmLeaveAll()
    await flushPromises()
    expect(question()).not.toBeNull()
    abortLeaveQuestions()
    expect(await asked).toBe(false)
    await flushPromises()
    expect(question()).toBeNull()
  })

  it("a guard's own question ends with its component: false", async () => {
    const { guard, wrapper } = await guarded(ref(true), false)
    attach(() => () => h(ConfirmHost))
    await flushPromises()
    const asked = guard.confirmLeave()
    await flushPromises()
    expect(question()).not.toBeNull()
    wrapper.unmount()
    mounted.splice(mounted.indexOf(wrapper), 1)
    expect(await asked).toBe(false)
  })

  it('a guard set up outside a component is refused (it could never be removed)', () => {
    expect(() => useUnsavedGuard(ref(true))).toThrow(/component/)
    const scope = effectScope()
    expect(() => scope.run(() => useUnsavedGuard(ref(true)))).not.toThrow()
    scope.stop()
    expect(hasUnsavedChanges.value).toBe(false)
  })
})
