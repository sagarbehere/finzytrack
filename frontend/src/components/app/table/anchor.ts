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
