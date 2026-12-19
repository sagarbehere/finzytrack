// How the DataTable's virtualizer keeps the view in place (S0226; S1023, the UX red team's UX-1). Pure (INV-12).
// - `anchorTo: 'end'`: when the first or last block changes (pages leaving or coming back at either end), the block at
//   the top of the view keeps its place, found again by its id (A-transactions.md B.1.15 "Pages leaving at the top").
// - `scrollEndThreshold: -1`: with `anchorTo: 'end'` the virtualizer also follows the end while the view is within this
//   distance of it, moving the view down by each measured block's growth. A list whose estimate is shorter than its
//   region is at its end at the top, so it opened hundreds of pixels down with its newest rows out of view. No table
//   follows its end (no follow on append), and a distance is never below 0, so the view is never at the end by that
//   test: a block that grows in or below the view moves nothing; one wholly above it still keeps the view in place.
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
