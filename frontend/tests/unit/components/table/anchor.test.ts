// [L9-15] [CAP-ACT-PAGE] The DataTable's anchoring options (S1023, the UX red team's UX-1; S0226) under the pinned
// virtualizer, over a stub scroll region: a list estimated shorter than its region opens at its top and stays there as
// its blocks measure taller; a block wholly above the view still keeps the view in place; a page put in front keeps
// the top block where it was. The library's own defaults (`anchorTo: 'end'` alone) are the control: they move the view,
// which is the defect the options remove. An upgrade that changes these semantics fails here.
import { Virtualizer, type VirtualizerOptions } from '@tanstack/vue-virtual'
import { describe, expect, it } from 'vitest'

import { ANCHOR } from '../../../../src/components/app/table/anchor'

const HEIGHT = 600

interface Rig {
  v: Virtualizer<HTMLElement, HTMLElement>
  /** Where the region is scrolled (what the stub element holds). */
  top: () => number
  keys: string[]
}

/** A virtualizer over `keys` (each estimated `estimate` px) in a region `HEIGHT` px tall, scrolled to `start`. */
function rig(
  keys: string[],
  estimate: number,
  anchor: Partial<VirtualizerOptions<HTMLElement, HTMLElement>>,
  start = 0,
) {
  let offset = start
  let report: ((offset: number, isScrolling: boolean) => void) | null = null
  const el = document.createElement('div')
  const state: Rig = { v: null as unknown as Rig['v'], top: () => offset, keys }
  const options = (): VirtualizerOptions<HTMLElement, HTMLElement> => ({
    count: state.keys.length,
    getScrollElement: () => el,
    estimateSize: () => estimate,
    getItemKey: (i) => state.keys[i] ?? i,
    initialOffset: start,
    observeElementRect: (_, cb) => {
      cb({ width: 800, height: HEIGHT })
      return () => undefined
    },
    observeElementOffset: (_, cb) => {
      report = cb
      cb(offset, false)
      return () => undefined
    },
    // the element takes every write at once, clamped as a browser clamps it, and reports it
    scrollToFn: (to, { adjustments }, instance) => {
      const max = Math.max(0, instance.getTotalSize() - HEIGHT)
      offset = Math.min(max, Math.max(0, to + (adjustments ?? 0)))
      report?.(offset, false)
    },
    ...anchor,
  })
  state.v = new Virtualizer(options())
  state.v._didMount()
  state.v._willUpdate()
  return {
    ...state,
    setKeys: (next: string[]) => {
      state.keys = next
      state.v.setOptions(options())
      state.v._willUpdate()
    },
  }
}

const keys = (n: number, from = 0) => Array.from({ length: n }, (_, i) => `b${String(from + i)}`)

describe('ANCHOR', () => {
  it('is the end anchor with no following of the end', () => {
    expect(ANCHOR).toEqual({ anchorTo: 'end', scrollEndThreshold: -1 })
  })

  it('a list estimated shorter than its region stays at its top while its blocks measure taller', () => {
    // 12 blocks estimated 40 px (480, shorter than the region), measured 90 px (1,080, taller)
    const r = rig(keys(12), 40, ANCHOR)
    for (let i = 0; i < 12; i++) r.v.resizeItem(i, 90)
    expect(r.top()).toBe(0)
    expect(r.v.getTotalSize()).toBe(1080)
  })

  it('control: the library with `anchorTo: "end"` alone follows the end down (the defect)', () => {
    const r = rig(keys(12), 40, { anchorTo: 'end' })
    for (let i = 0; i < 12; i++) r.v.resizeItem(i, 90)
    expect(r.top()).toBeGreaterThan(0)
  })

  it('a block wholly above the view still keeps the view in place', () => {
    // 40 blocks of 50 px, the view at 1,000 (block 20 at its top); block 2 measures 30 px taller
    const r = rig(keys(40), 50, ANCHOR, 1000)
    r.v.resizeItem(2, 80)
    expect(r.top()).toBe(1030)
    // one in the view grows below its top: nothing moves
    r.v.resizeItem(21, 120)
    expect(r.top()).toBe(1030)
  })

  it('at the bottom of a long list, a block in the view that grows moves nothing', () => {
    const r = rig(keys(40), 50, ANCHOR, 1400)
    expect(r.top()).toBe(1400)
    r.v.resizeItem(39, 100)
    expect(r.top()).toBe(1400)
  })

  it('a page put in front keeps the top block where it was (S0226)', () => {
    const r = rig(keys(20, 10), 50, ANCHOR, 250)
    // block b15 at the view's top; ten blocks come in front of it
    r.setKeys(keys(30, 0))
    expect(r.top()).toBe(750)
  })
})
