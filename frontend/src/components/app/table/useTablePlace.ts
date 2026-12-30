// The view keeps its place (S1032, BL-1076; the rules pure in `anchor.ts`), split from `DataTable.vue` by S1049
// (BL-1046), unchanged. One mechanism, by what the page shows: the virtualizer never moves the view itself; the table
// notes the row at the top of the view at every scroll and after every check, and after each redraw and each change of
// the table's height scrolls by however far that row moved in the region's content (pages leaving or coming back above,
// rows arriving in front, a block measured or re-estimated above the view, a row that grew in the web font, also when
// the virtualizer learns the sizes late: CI's Linux WebKit reported them late, S1030). A scroll the table has not heard
// of yet is a new place and is never undone (a clamp is put back); the noted row is always drawn (`useTableVirtual`).
// Two exceptions: while a key's scroll command runs, the command owns the view (a write of ours would retire it short
// of its target: S1030's first try lost End that way), and when blocks change meanwhile (a page arrives or leaves
// within it: the local server answers in milliseconds) it follows its block to its new index (`followCommand`, S1032
// fix round 1, verifier F1), so the focused row stays in view rather than the row at the top; read before the redraw,
// against the old ids; carried out after it, over the new layout. A row above the view that changes size with no
// redraw moves the view until the browser reports the table's new size, then the place is put back.
// A new density changes every block's height: the sizes kept for blocks not drawn are estimated again.
import { nextTick, onBeforeUnmount, onUpdated, watch, type ComputedRef, type Ref } from 'vue'

import { commandOf, commandUnderWay, followCommand, placeTarget, rowAtTop, type Command, type DrawnRow } from './anchor'
import type { Density } from './tableSettings'
import type { TableBlock } from './types'
import type { TableVirtual } from './useTableVirtual'

export interface TablePlace {
  /** Notes the row at the top of the view (the region's scroll). */
  readonly notePlace: (el: HTMLElement) => void
}

export function useTablePlace<B, L>(
  shown: ComputedRef<readonly TableBlock<B, L>[]>,
  pageAbove: () => boolean,
  scroller: Readonly<Ref<HTMLElement | null>>,
  tableEl: Readonly<Ref<HTMLElement | null>>,
  prefix: string,
  density: ComputedRef<Density>,
  virtual: TableVirtual<B, L>,
): TablePlace {
  const { instance, kept, headHeight } = virtual
  /** The drawn blocks, in the region's content, and the view's top edge there (under the sticky header). */
  function view(el: HTMLElement): { rows: DrawnRow[]; viewTop: number; scrollTop: number } {
    const scrollTop = el.scrollTop
    const origin = el.getBoundingClientRect().top + el.clientTop - scrollTop
    const rows: DrawnRow[] = []
    for (const body of tableEl.value?.querySelectorAll<HTMLElement>(':scope > tbody[id]') ?? []) {
      if (!body.id.startsWith(prefix)) continue
      const box = body.getBoundingClientRect()
      rows.push({
        id: decodeURIComponent(body.id.slice(prefix.length)),
        top: box.top - origin,
        bottom: box.bottom - origin,
      })
    }
    return { rows, viewTop: scrollTop + headHeight.value, scrollTop }
  }
  /** Notes the row at the top of the view, or nothing when no drawn row holds the view's top yet. */
  function notePlace(el: HTMLElement, seen = view(el)): void {
    const row = rowAtTop(seen.rows, seen.viewTop)
    kept.place = row === null ? null : { id: row.id, top: row.top, scrollTop: seen.scrollTop, pageAbove: pageAbove() }
  }
  let followed: Command | 'drop' | null = null
  watch(
    () => shown.value.map((b) => b.id),
    (next, previous) => {
      followed = followCommand(commandOf(instance), previous, next)
    },
    { flush: 'pre' },
  )
  /** After a redraw or a change of the table's height: a command that follows its block goes on from its new index;
   * else scrolls by however far the noted row moved, then notes again. */
  function keepPlace(): void {
    const el = scroller.value
    if (el === null) return
    const follow = followed
    followed = null
    if (follow === 'drop') instance.cancelScroll()
    else if (follow !== null) {
      instance.scrollToIndex(follow.index, { align: follow.align })
      notePlace(el)
      return
    }
    const seen = view(el)
    const place = kept.place
    const target =
      place === null || commandUnderWay(instance)
        ? null
        : placeTarget(
            place,
            seen.rows.find((r) => r.id === place.id),
            { scrollTop: seen.scrollTop, max: el.scrollHeight - el.clientHeight, pageAbove: pageAbove() },
          )
    if (target === null) {
      notePlace(el, seen)
      return
    }
    el.scrollTop = target
    notePlace(el)
  }
  onUpdated(keepPlace)
  const heightSeen = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(keepPlace)
  watch(tableEl, (el, old) => {
    if (old) heightSeen?.unobserve(old)
    if (el) heightSeen?.observe(el)
  })
  onBeforeUnmount(() => {
    heightSeen?.disconnect()
  })
  watch(density, () => {
    void nextTick(() => {
      instance.measure()
    })
  })
  return { notePlace }
}
