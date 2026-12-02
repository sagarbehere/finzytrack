// [BL-0323] [L9-14] While the focus check waits (S0206; the check is the first half of ⌘R's re-read), a page with data
// on screen shows S0203's E3 "Updating…" and its bar, with E2's display delay, so a check that answers at once (about
// 9 ms at 5k entries, S0205) shows nothing. The shell provides the flag (`provideLedgerChecking`); with no provider
// (the dev gallery, a test) nothing is checking. The check never makes a page without data look like a first load.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, shallowRef, type Ref, type VNodeChild } from 'vue'

import { provideLedgerChecking } from '../../../src/components/app/ledgerChecking'
import { LOADING_DELAY_MS } from '../../../src/components/app/timing'
import { useQueryState, type QueryStateView } from '../../../src/components/app/useQueryState'

type Rows = readonly string[]

function fakeQuery(data: Rows | undefined) {
  return {
    data: shallowRef<Rows | undefined>(data),
    error: shallowRef<unknown>(null),
    isFetching: shallowRef(false),
    dataUpdatedAt: shallowRef(1),
    errorUpdatedAt: shallowRef(0),
    refetch: () => Promise.resolve(),
  }
}

const mounted: VueWrapper[] = []
beforeEach(() => {
  vi.useFakeTimers()
})
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  vi.useRealTimers()
})

// One component call site in this file (vue/one-component-per-file).
const component = (setup: () => () => VNodeChild) => defineComponent({ setup })

function page(data: Rows | undefined, checking: Ref<boolean> | null) {
  let state: QueryStateView<Rows> | undefined
  const Child = component(() => {
    state = useQueryState<Rows>(fakeQuery(data))
    return () => h('p')
  })
  const Parent = component(() => {
    if (checking !== null) provideLedgerChecking(checking)
    return () => h(Child)
  })
  mounted.push(mount(Parent))
  if (state === undefined) throw new Error('no state')
  return state
}

describe('[BL-0323] [L9-14] the focus check shows as E3 "Updating…"', () => {
  it('shows updating after the delay while the check waits, and stops when it ends', async () => {
    const checking = shallowRef(false)
    const state = page(['Assets:Bank'], checking)
    checking.value = true
    await nextTick()
    expect(state.updating.value).toBe(false) // under the delay: no flash
    await vi.advanceTimersByTimeAsync(LOADING_DELAY_MS)
    expect(state.updating.value).toBe(true)
    checking.value = false
    await vi.advanceTimersByTimeAsync(5_000)
    expect(state.updating.value).toBe(false)
  })

  it('a check shorter than the delay never shows', async () => {
    const checking = shallowRef(false)
    const state = page(['Assets:Bank'], checking)
    checking.value = true
    await vi.advanceTimersByTimeAsync(LOADING_DELAY_MS - 1)
    checking.value = false
    await vi.advanceTimersByTimeAsync(5_000)
    expect(state.updating.value).toBe(false)
  })

  it('a page with no data is not made to look loading by the check', async () => {
    const checking = shallowRef(true)
    const state = page(undefined, checking)
    await vi.advanceTimersByTimeAsync(5_000)
    expect(state.kind.value).toBe('idle')
    expect(state.updating.value).toBe(false)
  })

  it('with no provider nothing is checking', async () => {
    const state = page(['Assets:Bank'], null)
    await vi.advanceTimersByTimeAsync(5_000)
    expect(state.updating.value).toBe(false)
  })
})
