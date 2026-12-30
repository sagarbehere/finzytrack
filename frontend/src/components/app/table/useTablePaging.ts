// Paging (S0226; `paging`, from `api/pages.ts`' `useCursorPages`), split from `DataTable.vue` by S1049 (BL-1046),
// unchanged: when the rows in view come within the overscan of the last loaded block, the table asks for the next page
// (the first: the previous page), once that end is idle and nothing is being read; the wish is checked again in the
// next frame before it is acted on, at the place the region is scrolled to then (S1032). An end being read shows
// "Loading more…" at that end, outside the scroll region; a failed end shows "Could not load more." with Try again
// there, and the rows stay (no toast, no stale strip: that is the read's, B.1.3).
// S1032: the blocks in view are found where the region is scrolled now, not from the virtualizer's range: when pages
// leave or come back above, the table scrolls back to its row after the redraw, and the virtualizer hears of that
// scroll only at its scroll event (seen in WebKit: the frame's check read the range at the old place, near the new end,
// asked for another page, and a second page left at the top; P7's Home then found row 201 first).
import { onBeforeUnmount, ref, watch, type ComputedRef, type Ref } from 'vue'

import type { QueryKind } from '../useQueryState'
import type { TableBlock, TablePaging } from './types'
import { OVERSCAN, type TableVirtual } from './useTableVirtual'

type End = 'next' | 'previous'

/** The end to ask for, given the first and last blocks in view of `count` loaded (the paging is not busy): the next
 * page when the last in view is within `OVERSCAN` of the last block and that end is idle; else the previous page when
 * the first in view is within `OVERSCAN` of the first and that end is idle; else none. A failed end waits for its Try
 * again (it is not idle). */
export function endWanted(p: TablePaging, first: number, last: number, count: number): End | null {
  if (p.hasNext && p.next === 'idle' && last >= count - 1 - OVERSCAN) return 'next'
  if (p.hasPrevious && p.previous === 'idle' && first <= OVERSCAN) return 'previous'
  return null
}

export interface TablePagingView {
  /** An end's state as drawn: idle while the read is not showing data. */
  readonly endState: (end: End) => 'idle' | 'loading' | 'failed'
  /** Try again at an end. */
  readonly retryEnd: (end: End, e?: Event) => void
}

export function useTablePaging<B, L>(
  paging: () => TablePaging | null,
  kind: ComputedRef<QueryKind>,
  shown: ComputedRef<readonly TableBlock<B, L>[]>,
  scroller: Readonly<Ref<HTMLElement | null>>,
  virtual: TableVirtual<B, L>,
  /** Focuses the table's active cell (`useTableFocus`, made later; called only after setup). */
  focusActiveCell: () => void,
): TablePagingView {
  function wantedEnd(): End | null {
    const p = paging()
    const v = virtual.virtualizer.value
    const el = scroller.value
    const count = shown.value.length
    if (p === null || v.range === null || el === null || count === 0 || p.busy) return null
    const first = v.getVirtualItemForOffset(el.scrollTop)?.index ?? 0
    const last = v.getVirtualItemForOffset(el.scrollTop + el.clientHeight)?.index ?? count - 1
    return endWanted(p, first, last, count)
  }
  let endFrame: number | null = null
  watch(
    wantedEnd,
    (end) => {
      if (end === null || endFrame !== null) return
      endFrame = requestAnimationFrame(() => {
        endFrame = null
        const now = wantedEnd()
        if (now === 'next') paging()?.loadNext()
        else if (now === 'previous') paging()?.loadPrevious()
      })
    },
    { immediate: true },
  )
  onBeforeUnmount(() => {
    if (endFrame !== null) cancelAnimationFrame(endFrame)
  })
  const endState = (end: End) => {
    const p = paging()
    return p === null || kind.value !== 'data' ? 'idle' : end === 'next' ? p.next : p.previous
  }
  /** Try again at an end. The button goes while the page is read ("Loading more…"), so focus, if it was on it, goes to
   * the table's active cell once it has gone: a keyboard user goes on from the rows, never from the page's body
   * (INV-33; verifier F4). */
  const refocusAfter = ref<End | null>(null)
  function retryEnd(end: End, e?: Event): void {
    const button = e?.currentTarget
    refocusAfter.value = button instanceof HTMLElement && document.activeElement === button ? end : null
    if (end === 'next') paging()?.loadNext()
    else paging()?.loadPrevious()
  }
  watch(
    () => (refocusAfter.value === null ? null : endState(refocusAfter.value)),
    (state) => {
      if (state === null || state === 'failed') return
      refocusAfter.value = null
      if (document.activeElement === null || document.activeElement === document.body) focusActiveCell()
    },
    { flush: 'post' },
  )
  return { endState, retryEnd }
}
