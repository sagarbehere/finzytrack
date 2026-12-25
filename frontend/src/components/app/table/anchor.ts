// How the DataTable's virtualizer keeps the view in place (S0226; S1023, the UX red team's UX-1). Pure (INV-12).
// - `anchorTo: 'end'`: when the first or last block changes (pages leaving or coming back at either end), the block at
//   the top of the view keeps its place, found again by its id (A-transactions.md B.1.15 "Pages leaving at the top").
// - `scrollEndThreshold: -1`: with `anchorTo: 'end'` the virtualizer also follows the end while the view is within this
//   distance of it, moving the view down by each measured block's growth. A list whose estimate is shorter than its
//   region is at its end at the top, so it opened hundreds of pixels down with its newest rows out of view. No table
//   follows its end (no follow on append), and a distance is never below 0, so the view is never at the end by that
//   test: a block that grows in or below the view moves nothing; one wholly above it still keeps the view in place.
// - `placeKeeper` (S1030): a block that changes size is judged against where the view was when the browser reported it.
//   Stated limit (owner, 2026-12-20: "Preload the font (Rec.)"): a size report that the browser itself delivers late,
//   after a scroll, is still judged where the view is then, so the view can move by the growth of rows that grew
//   before the scroll; the web font's file is asked for at the app's start (app/fontPreload.ts); rows can still be first
//   measured in the system font when the file is slow. One mechanism that keeps the place by what the page shows is BL-1076.
// The pinned library's behaviour under these options is held by `tests/unit/components/table/anchor.test.ts`.

/** The virtualizer's anchoring options, spread into its options. */
export const ANCHOR = { anchorTo: 'end', scrollEndThreshold: -1 } as const

// S1027 (BL-1067; owner, 2026-12-19, in session: "C"): a list at its very top shows the rows that arrive in front. At
// offset 0 with no page left above the view (`atVeryTop`), the virtualizer anchors to its start (`anchorFor(true)`):
// rows put in front are drawn above the old first row and the view stays at 0, so the newest is the first row seen.
// Anywhere else it keeps `ANCHOR`: the top block keeps its place (a list scrolled down, or one whose first page left
// at the top and comes back, S0226), and the table counts what came in front (`arrivedInFront`) for its "N new … ↑"
// line. Both options read the view's place at the moment the blocks change, before the virtualizer lays them out.

/** The view is at the list's very top: at offset 0 (within a pixel's fraction, a zoomed window) with no page of the
 * list left above the loaded blocks. */
export const atVeryTop = (scrollTop: number, pageAbove: boolean): boolean => scrollTop < 1 && !pageAbove

/** The anchoring options for a view at its very top or not. */
export const anchorFor = (top: boolean) => (top ? ({ anchorTo: 'start', scrollEndThreshold: -1 } as const) : ANCHOR)

/** How many blocks came in front of the old first block: the blocks of `next` (the new ids, in order) before the first
 * of `previous` that `previous` did not hold (a block moved up by a new order is not new); 0 when the old first block
 * is not among them (a new read, another filter: nothing is "new" then) or there was none. */
export function arrivedInFront(previous: readonly string[], next: readonly string[]): number {
  const first = previous[0]
  if (first === undefined) return 0
  const at = next.indexOf(first)
  if (at <= 0) return 0
  const held = new Set(previous)
  return next.slice(0, at).filter((id) => !held.has(id)).length
}

// S1030 (BL-1075): when a drawn block changes size above the view's top, the content under it moves, and the virtualizer
// moves the view by the change to keep what it shows. Whether the block was above the view must be judged where the view
// was when the browser laid the change out (and reported it), not where it is when the virtualizer gets round to it:
// the virtualizer measures a frame later (`useAnimationFrameWithResizeObserver`), and a scroll in between (a script, a
// fling) put the view past blocks whose change it never saw. On CI's Linux WebKit the web font arrived just before a
// script scrolled the Activity list to 900: every row grew where the view was at 0 (nothing moved), the virtualizer
// measured them with the view at 900, and moved the view by their growth (900 → 1107, then 1277 with two new rows in
// front). The rule itself is the library's: a first measurement moves the view when the block starts above the view's
// top, a re-measurement when it lies wholly above it (and the view is not moving up).

/** What the keeper needs of the virtualizer (structural, so the rule needs no instance). */
export interface MeasuredSizes {
  readonly itemSizeCache: ReadonlyMap<unknown, number>
  readonly elementsCache: ReadonlyMap<unknown, object>
  readonly scrollOffset: number | null
  readonly scrollDirection: 'forward' | 'backward' | null
}

/** A block as the virtualizer passes it to `shouldAdjust`. */
export interface MeasuredBlock {
  readonly key: unknown
  readonly start: number
  readonly end: number
}

/** Where the view was when the browser last reported each drawn element's size (`seen`, from a ResizeObserver of the
 * page's own, called as the browser reports), and the virtualizer's `shouldAdjustScrollPositionOnItemSizeChange`, which
 * judges a measured block against that place, or against the view now when the browser has reported nothing yet (a
 * block measured as it is drawn). A record is used once. */
export function placeKeeper() {
  const seenAt = new WeakMap<object, number>()
  return {
    /** The browser reports `element`'s size while the view's top is at `offset`. */
    seen(element: object, offset: number): void {
      seenAt.set(element, offset)
    },
    /** Whether a block whose size changed by `delta` moves the view to keep what it shows. */
    shouldAdjust: (block: MeasuredBlock, _delta: number, sizes: MeasuredSizes): boolean => {
      const element = sizes.elementsCache.get(block.key)
      const at = element === undefined ? undefined : seenAt.get(element)
      if (element !== undefined) seenAt.delete(element)
      const offset = at ?? sizes.scrollOffset ?? 0
      return sizes.itemSizeCache.has(block.key)
        ? block.end <= offset && sizes.scrollDirection !== 'backward'
        : block.start < offset
    },
  }
}
