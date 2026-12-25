// How the DataTable keeps the view's place (S1032, BL-1076; it replaces S0226's virtualizer anchor, S1023's end rule
// and S1030's `placeKeeper`). Pure (INV-12); `DataTable.vue` wires it.
//
// One mechanism, by what the page shows: the virtualizer never moves the view itself (`STILL`); the table notes the
// row at the top of the view (`rowAtTop`) where it is drawn, in the region's content (its top plus the region's
// `scrollTop`, so a scroll does not move it there), at every scroll and after every check; after each redraw and each
// change of the table's height it scrolls by however far that row moved (`placeTarget`): rows put in front, pages leaving
// or coming back above the view, a block measured or re-estimated above it (a density switch), a row that grew in the
// web font. It reads the drawn page, so it is right whenever the browser reports a size: CI's Linux WebKit reported
// sizes late (S1030: the virtualizer, judging blocks where the view was when it measured them, moved the view by the
// growth of rows that grew before a script scrolled: 900 → 1044 → 1235).
//
// While the virtualizer carries out a scroll command (a key's `scrollToIndex`), the command owns the view: it writes its
// target again as blocks are measured, and a write of the table's would retire it short of its target
// (`commandUnderWay`). It never undoes a scroll, but a clamp is no scroll: when the content shrinks under the view (blocks leave), the browser
// pulls the region's position in to what is left, and the table puts the view back where its row is.
// A scroll the table has not heard of yet (the region's `scrollTop` is not where it was at
// the note: a key's `scrollToIndex`, the "N new ↑" line, a script, a wheel whose event is still to come) is a new
// place, not a moved row: the check notes the new place and moves nothing. S1030's first try at this keeper measured
// the row against the window: a scroll whose event had not come yet looked like the row moving, and the keeper
// scrolled back to the old place (End never reached the end of the list, so the next page was never asked for: the 9
// flows it broke, this slice's journal). The row it notes is always drawn (the table pins it, as it pins the active
// block), so a change far above the view, such as a page leaving at the top, is measured on the page too.
//
// The view is not kept at the list's very top (`atVeryTop`, S1027, BL-1067; owner, 2026-12-19: "C"): rows that arrive
// in front show there, the newest the first row seen. A page that comes back in front (one was left above until the
// change) is kept, as anywhere else (S0226).

/** The virtualizer's option that anchors nothing when blocks come or go: its offset stays (the list's start). */
export const STILL = { anchorTo: 'start' } as const

/** The virtualizer's `shouldAdjustScrollPositionOnItemSizeChange`: a block's size change never moves the view. */
export const neverAdjust = (): boolean => false

/** Whether the virtualizer is carrying out one of its scroll commands (`scrollToIndex`, which a key, ⌥J, the "N new ↑"
 * line and focus restore use): from its first write until it has rested on its target, it writes the target again as
 * blocks are measured, and any other write retires the command where it is (End then stops short of the end and the
 * next page is never asked for). The command owns the view meanwhile: the table notes, and keeps nothing. Reads the
 * command the pinned library keeps (`scrollState`, not part of its typed surface: `anchor.test.ts` holds it, so an
 * upgrade that renames it fails there). */
export const commandUnderWay = (virtualizer: object): boolean =>
  (virtualizer as { readonly scrollState?: unknown }).scrollState != null

/** The view is at the list's very top: at offset 0 (within a pixel's fraction, a zoomed window) with no page of the
 * list left above the loaded blocks. */
export const atVeryTop = (scrollTop: number, pageAbove: boolean): boolean => scrollTop < 1 && !pageAbove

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

/** A drawn block, its top and bottom in the region's content (from the region's top edge, plus its `scrollTop`). */
export interface DrawnRow {
  readonly id: string
  readonly top: number
  readonly bottom: number
}

/** The place the table keeps: the row at the top of the view, its top in the content, and where the region was
 * scrolled (`scrollTop`) and whether a page was left above the loaded blocks when it was noted. */
export interface Place {
  readonly id: string
  readonly top: number
  readonly scrollTop: number
  readonly pageAbove: boolean
}

/** The row at the top of the view: the drawn block that holds the view's top edge (`viewTop`, in the content: under
 * the sticky header), or null when none does (the rows there are not drawn yet). */
export function rowAtTop(rows: readonly DrawnRow[], viewTop: number): DrawnRow | null {
  return rows.find((r) => r.top <= viewTop + 0.5 && r.bottom > viewTop) ?? null
}

/** Where to scroll to keep `place` (the region's new `scrollTop`), or null to leave the view where it is. The row
 * (`row`, where it is drawn now; undefined when it is not) moved by its new top less its noted one, and the view moves
 * with it from where it was at the note. Null when the region was scrolled since the note (a new place, never undone),
 * except when the browser only clamped it, the content having shrunk under the place (the noted place is past the
 * region's greatest `scrollTop`, `max`, and the region is at that greatest one); null when the row is not drawn, when
 * the view is at the list's very top (rows that arrive there show: `pageAbove` now or at the note keeps it), and for a
 * move under half a pixel (a rounded write). */
export function placeTarget(
  place: Place,
  row: DrawnRow | undefined,
  view: { readonly scrollTop: number; readonly max: number; readonly pageAbove: boolean },
): number | null {
  if (row === undefined) return null
  const scrolled = Math.round(view.scrollTop - place.scrollTop) !== 0
  const clamped = Math.round(place.scrollTop - view.max) > 0 && Math.round(view.max - view.scrollTop) === 0
  if (scrolled && !clamped) return null
  if (atVeryTop(place.scrollTop, view.pageAbove || place.pageAbove)) return null
  const target = place.scrollTop + row.top - place.top
  return Math.round(target - view.scrollTop) === 0 ? null : target
}
