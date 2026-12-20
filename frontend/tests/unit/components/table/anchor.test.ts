// [L9-15] [CAP-ACT-PAGE] The DataTable's anchoring options (S1023, the UX red team's UX-1; S0226) under the pinned
// virtualizer, over a stub scroll region: a list estimated shorter than its region opens at its top and stays there as
// its blocks measure taller; a block wholly above the view still keeps the view in place; a page put in front keeps
// the top block where it was. The library's own defaults (`anchorTo: 'end'` alone) are the control: they move the view,
// which is the defect the options remove. An upgrade that changes these semantics fails here.
import { Virtualizer, type VirtualizerOptions } from '@tanstack/vue-virtual'
import { describe, expect, it } from 'vitest'

import { ANCHOR, anchorFor, arrivedInFront, atVeryTop, placeKeeper } from '../../../../src/components/app/table/anchor'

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
    /** A script scrolls the region to `to` (reported at rest: the stub element has no scroll range of its own, so a
     * report while scrolling would read as past its end, where the library holds its writes back). */
    scrollTo: (to: number) => {
      offset = to
      report?.(to, false)
    },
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

// S1027 (BL-1067; owner, 2026-12-19, in session: "C"): a list at its very top (offset 0, no page left above) shows the
// rows that arrive in front; scrolled down, it keeps its place and counts them for "N new … ↑". Must not pass: the
// view moved off the top when rows came in front at offset 0; the anchor dropped while scrolled or while a page has
// left above (pages coming back at the top keep the view, S0226); a page coming back counted as new rows.
describe('anchorFor and arrivedInFront (S1027, BL-1067)', () => {
  it('at the very top the virtualizer anchors to its start: rows put in front show, the view stays at 0', () => {
    expect(anchorFor(true)).toEqual({ anchorTo: 'start', scrollEndThreshold: -1 })
    const r = rig(keys(20, 10), 50, anchorFor(true), 0)
    r.setKeys(keys(22, 8))
    expect(r.top()).toBe(0)
    // and it still opens at its top while its blocks measure taller (S1023)
    for (let i = 0; i < 22; i++) r.v.resizeItem(i, 90)
    expect(r.top()).toBe(0)
  })

  it('control: the end anchor at offset 0 moves the view down by the rows put in front (the defect)', () => {
    const r = rig(keys(20, 10), 50, ANCHOR, 0)
    r.setKeys(keys(22, 8))
    expect(r.top()).toBe(100)
  })

  it('scrolled down the anchor stays: the top block keeps its place', () => {
    expect(anchorFor(false)).toEqual(ANCHOR)
    const r = rig(keys(20, 10), 50, anchorFor(false), 250)
    r.setKeys(keys(22, 8))
    expect(r.top()).toBe(350)
  })

  it('the view is at its very top only at offset 0 with no page left above it', () => {
    expect(atVeryTop(0, false)).toBe(true)
    expect(atVeryTop(0.4, false)).toBe(true) // a fraction of a pixel (a zoomed window) is the top
    expect(atVeryTop(1, false)).toBe(false)
    expect(atVeryTop(0, true)).toBe(false)
  })

  it('counts the blocks put in front of the old first block, and nothing else', () => {
    expect(arrivedInFront(keys(20, 10), keys(22, 8))).toBe(2)
    expect(arrivedInFront(keys(20, 10), keys(20, 10))).toBe(0)
    // the old first block left (a new read, another filter): nothing is counted as new
    expect(arrivedInFront(keys(20, 10), keys(5, 40))).toBe(0)
    expect(arrivedInFront([], keys(5))).toBe(0)
    // a new order moves known blocks up: none is new
    expect(arrivedInFront(['b1', 'b2', 'b3'], ['b2', 'b3', 'b1'])).toBe(0)
    expect(arrivedInFront(['b1', 'b2'], ['n1', 'b2', 'b1'])).toBe(1)
  })
})

// S1030 (BL-1075): a block that changes size moves the view only if it was above the view where the view was when the
// browser reported the change; the virtualizer measures a frame later, and a scroll in between must not count. On CI's
// Linux WebKit the rows grew (the web font arrived) with the view at 0, a script scrolled to 900 before the virtualizer
// measured them, and the library's rule, judged at 900, moved the view by their growth (900 → 1107). Must not pass: a
// change reported with the view at the top moves the view once it has passed the block; a change reported with the
// block above the view does not keep the view in place; the place is used twice.
describe('placeKeeper (S1030, BL-1075)', () => {
  /** A rig whose virtualizer asks the keeper, with blocks `b0`…`b39` drawn as elements the virtualizer knows. */
  function kept(start = 0) {
    const r = rig(keys(40), 50, ANCHOR, start)
    const keeper = placeKeeper()
    r.v.shouldAdjustScrollPositionOnItemSizeChange = keeper.shouldAdjust
    const elements = r.keys.map(() => document.createElement('tbody'))
    r.keys.forEach((k, i) => r.v.elementsCache.set(k, elements[i] ?? document.createElement('tbody')))
    /** The browser reports blocks `from`..`to` with the view where it is now. */
    const report = (from: number, to: number) => {
      for (let i = from; i <= to; i++) keeper.seen(elements[i] ?? {}, r.top())
    }
    return { r, report }
  }

  it('first measurements reported at the top and measured after the view moved past them move nothing', () => {
    const { r, report } = kept(0)
    report(0, 11)
    r.scrollTo(400)
    for (let i = 0; i < 12; i++) r.v.resizeItem(i, 90)
    expect(r.top()).toBe(400)
  })

  it('a re-measurement reported at the top and measured after the view moved past the block moves nothing', () => {
    const { r, report } = kept(0)
    for (let i = 0; i < 12; i++) r.v.resizeItem(i, 90) // measured as drawn, at the top: nothing moves
    expect(r.top()).toBe(0)
    report(0, 11) // they grow again (a web font arrives) while the view is at the top
    r.scrollTo(1200)
    for (let i = 0; i < 12; i++) r.v.resizeItem(i, 110)
    expect(r.top()).toBe(1200)
  })

  it('control: the library alone, judging where the view is when it measures, moves the view (the defect)', () => {
    const r = rig(keys(40), 50, ANCHOR, 0)
    for (let i = 0; i < 12; i++) r.v.resizeItem(i, 90)
    r.scrollTo(1200)
    for (let i = 0; i < 12; i++) r.v.resizeItem(i, 110)
    expect(r.top()).toBeGreaterThan(1200)
  })

  it('a change reported with the block above the view keeps the view in place', () => {
    const { r, report } = kept(1000)
    report(2, 2)
    r.v.resizeItem(2, 80) // first measurement, block 2 at 100: above
    expect(r.top()).toBe(1030)
    report(2, 2)
    r.v.resizeItem(2, 100) // re-measurement, wholly above
    expect(r.top()).toBe(1050)
  })

  it('a block measured with nothing reported (measured as it is drawn) is judged where the view is now', () => {
    const { r } = kept(1000)
    r.v.resizeItem(2, 80)
    expect(r.top()).toBe(1030)
    // a measured block in the view that grows moves nothing
    r.v.resizeItem(21, 120)
    expect(r.top()).toBe(1030)
  })

  it('a re-measured block that spans the view top grows below it and moves nothing', () => {
    const { r, report } = kept(1010)
    r.v.resizeItem(20, 60) // first measured as drawn: it starts above the view's top (1,000), so the view follows
    expect(r.top()).toBe(1020)
    report(20, 20)
    r.v.resizeItem(20, 200) // grows; it spans the view's top (1,000 to 1,060): what is above it did not move
    expect(r.top()).toBe(1020)
  })

  it("a re-measured block wholly above the view moves nothing while the view is moving up (the library's rule)", () => {
    const keeper = placeKeeper()
    const sizes = (direction: 'forward' | 'backward' | null) => ({
      itemSizeCache: new Map([['b2', 50]]),
      elementsCache: new Map<unknown, object>(),
      scrollOffset: 1000,
      scrollDirection: direction,
    })
    const block = { key: 'b2', start: 100, end: 150 }
    expect(keeper.shouldAdjust(block, 30, sizes('backward'))).toBe(false)
    expect(keeper.shouldAdjust(block, 30, sizes('forward'))).toBe(true)
    expect(keeper.shouldAdjust(block, 30, sizes(null))).toBe(true)
  })

  it('a reported place is used once: the next change of that block is judged where the view is then', () => {
    const { r, report } = kept(0)
    report(3, 3)
    r.v.resizeItem(3, 80) // reported at the top: nothing moves
    expect(r.top()).toBe(0)
    r.scrollTo(1000)
    r.v.resizeItem(3, 100) // no new report: judged at 1,000, wholly above
    expect(r.top()).toBe(1020)
  })
})
