// [L9-15] [CAP-ACT-PAGE] How the DataTable keeps the view's place (S1032, BL-1076; it replaces S0226's virtualizer anchor,
// S1023's end rule and S1030's `placeKeeper`). The virtualizer never moves the view (`STILL`, `neverAdjust`), over the
// pinned library and a stub scroll region: rows put in front, a page put in front and a block measured above the view
// leave its offset where it is; the library's own rules are the control (they move it). The table's rule (`rowAtTop`,
// `placeTarget`, `commandUnderWay`) is pure: it scrolls by however far the row at the top moved in the content, and never when the region
// was scrolled since the note, when the row is not drawn, or at the list's very top (S1027). An upgrade that changes the
// library's semantics fails here. Must not pass: the virtualizer moves the view; the rule undoes a scroll, keeps the very
// top, or misses a moved row.
import { Virtualizer, type VirtualizerOptions } from '@tanstack/vue-virtual'
import { describe, expect, it } from 'vitest'

import {
  arrivedInFront,
  atVeryTop,
  commandUnderWay,
  neverAdjust,
  placeTarget,
  rowAtTop,
  STILL,
  type Place,
} from '../../../../src/components/app/table/anchor'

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

describe('the virtualizer never moves the view (STILL, neverAdjust)', () => {
  /** The rig with the table's options: no anchor, and no size change moves the view. */
  const still = (k: string[], estimate: number, start: number) => {
    const r = rig(k, estimate, STILL, start)
    r.v.shouldAdjustScrollPositionOnItemSizeChange = neverAdjust
    return r
  }

  it('rows put in front leave the offset where it is (the table keeps the place)', () => {
    const r = still(keys(20, 10), 50, 250)
    r.setKeys(keys(22, 8))
    expect(r.top()).toBe(250)
  })

  it('a page leaving at the top leaves the offset where it is', () => {
    const r = still(keys(60), 50, 1000)
    r.setKeys(keys(40, 20))
    expect(r.top()).toBe(1000)
  })

  it('a block measured above the view, and one in it, move nothing', () => {
    const r = still(keys(40), 50, 600)
    r.v.resizeItem(2, 120)
    r.v.resizeItem(13, 120)
    expect(r.top()).toBe(600)
  })

  it('a list whose blocks measure taller than estimated stays at its top (S1023)', () => {
    const r = still(keys(10), 20, 0)
    for (let i = 0; i < 10; i++) r.v.resizeItem(i, 90)
    expect(r.top()).toBe(0)
  })

  it("control: the library's own rules move the view (an anchor; a block measured above the view)", () => {
    const anchored = rig(keys(20, 10), 50, { anchorTo: 'end' }, 250)
    anchored.setKeys(keys(22, 8))
    expect(anchored.top()).toBe(350)
    const measured = rig(keys(40), 50, {}, 600)
    measured.v.resizeItem(2, 120)
    expect(measured.top()).toBe(670)
  })
})

describe("commandUnderWay: the virtualizer's scroll command owns the view (S1032)", () => {
  it('is under way from a scrollToIndex until the command is dropped, and never without one', () => {
    const r = rig(keys(60), 50, STILL, 0)
    expect(commandUnderWay(r.v)).toBe(false)
    r.v.scrollToIndex(40)
    expect(commandUnderWay(r.v)).toBe(true)
    r.v.cancelScroll()
    expect(commandUnderWay(r.v)).toBe(false)
    // a script's scroll is no command
    r.scrollTo(300)
    expect(commandUnderWay(r.v)).toBe(false)
  })
})

describe('atVeryTop and arrivedInFront (S1027, BL-1067)', () => {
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

describe('the place the table keeps (rowAtTop, placeTarget; S1032, BL-1076)', () => {
  const rows = [
    { id: 'a', top: 40, bottom: 140 },
    { id: 'b', top: 140, bottom: 270 },
    { id: 'c', top: 270, bottom: 400 },
  ]
  const at = (id: string, top: number, scrollTop: number, pageAbove = false): Place => ({
    id,
    top,
    scrollTop,
    pageAbove,
  })

  it('the row at the top is the drawn row holding the view top edge; none when no drawn row holds it', () => {
    expect(rowAtTop(rows, 150)?.id).toBe('b')
    expect(rowAtTop(rows, 140)?.id).toBe('b') // a row ending at the edge is above it
    expect(rowAtTop(rows, 139.8)?.id).toBe('a')
    expect(rowAtTop(rows, 500)).toBeNull() // the rows there are not drawn yet
    expect(rowAtTop(rows.slice(1, 2), 100)).toBeNull() // a row below the edge does not hold it
  })

  const v = (scrollTop: number, pageAbove = false, max = 100_000) => ({ scrollTop, max, pageAbove })

  it('scrolls by however far the row moved in the content: rows in front, a page leaving above, a late size', () => {
    expect(placeTarget(at('b', 140, 900), { id: 'b', top: 310, bottom: 440 }, v(900))).toBe(1070)
    expect(placeTarget(at('b', 4540, 5000, true), { id: 'b', top: 140, bottom: 270 }, v(5000))).toBe(600)
    expect(placeTarget(at('b', 140, 900), { id: 'b', top: 147.5, bottom: 277.5 }, v(900))).toBe(907.5)
  })

  it('never undoes a scroll: the region scrolled since the note is a new place', () => {
    expect(placeTarget(at('b', 140, 900), { id: 'b', top: 310, bottom: 440 }, v(1200))).toBeNull()
    expect(placeTarget(at('b', 140, 900), { id: 'b', top: 310, bottom: 440 }, v(899))).toBeNull()
  })

  it('a clamp is no scroll: content that shrank under the place pulled the region in, and the row is put back', () => {
    // a page left above (the row 4400 px higher) and the browser clamped 9000 to what was left (6000)
    expect(placeTarget(at('b', 9100, 9000, true), { id: 'b', top: 4700, bottom: 4830 }, v(6000, true, 6000))).toBe(4600)
    // control: not at the greatest offset, so the region was scrolled
    expect(placeTarget(at('b', 9100, 9000, true), { id: 'b', top: 4700, bottom: 4830 }, v(5900, true, 6000))).toBeNull()
  })

  it('moves nothing when the row is not drawn, or moved less than half a pixel (a rounded write)', () => {
    expect(placeTarget(at('b', 140, 900), undefined, v(900))).toBeNull()
    expect(placeTarget(at('b', 140, 900), { id: 'b', top: 140.4, bottom: 270.4 }, v(900.3))).toBeNull()
  })

  it('at the very top rows that arrive in front show; a page coming back there is kept (S0226, S1027)', () => {
    expect(placeTarget(at('a', 40, 0), { id: 'a', top: 210, bottom: 310 }, v(0))).toBeNull()
    // a page was left above at the note, or is now: kept
    expect(placeTarget(at('a', 40, 0, true), { id: 'a', top: 4440, bottom: 4540 }, v(0))).toBe(4400)
    expect(placeTarget(at('a', 40, 0), { id: 'a', top: 4440, bottom: 4540 }, v(0, true))).toBe(4400)
  })
})
