// Rows that arrive in front (S1027, BL-1067; owner, 2026-12-19: "C"), split from `DataTable.vue` by S1049 (BL-1046),
// unchanged: a list at its very top (offset 0, no page left above) shows the rows that arrive in front (the table keeps
// nothing there), so the newest row is the first one seen; a list scrolled down keeps its place and draws one line
// "N new <noun> ↑" over the top of its rows ("3 new changes ↑", "1 new transaction ↑"), a button reached by Tab before
// the rows (never by hover), which goes to the top and focuses the first row (Enter or a press); it leaves at the top,
// by hand or by it, and at a new read. The region's scroll also notes the place the table keeps (`useTablePlace`).
import { computed, shallowRef, watch, type ComputedRef, type Ref, type ShallowRef } from 'vue'

import { formatCount } from '../../../domain/format'
import { arrivedInFront, atVeryTop } from './anchor'
import type { TableProps } from './props'
import type { TableBlock } from './types'
import type { TableCursor } from './useTableCursor'
import type { TableFocus } from './useTableFocus'
import type { TablePlace } from './useTablePlace'

export interface NewRows {
  /** How many blocks came in front while the view was not at its very top, since it last was. */
  readonly newAbove: Readonly<ShallowRef<number>>
  readonly newAboveText: ComputedRef<string>
  /** The line's press: to the top, focus on the first row. */
  readonly toNewRows: () => Promise<void>
  /** The region's scroll. */
  readonly onScroll: () => void
}

export function useNewRows<B, L>(
  props: TableProps<B, L>,
  shown: ComputedRef<readonly TableBlock<B, L>[]>,
  scroller: Readonly<Ref<HTMLElement | null>>,
  cursor: TableCursor<B, L>,
  focus: TableFocus,
  place: TablePlace,
): NewRows {
  const newAbove = shallowRef(0)
  /** A new read began: its first blocks (after a placeholder of the old read's) are never "new". */
  let newRead = false
  watch(
    () => props.readKey,
    () => {
      newAbove.value = 0
      newRead = true
    },
    { flush: 'pre' },
  )
  watch(
    () => [shown.value.map((b) => b.id), props.paging?.hasPrevious === true] as const,
    ([next, pageAbove], [previous, pageAboveBefore]) => {
      const fresh = newRead
      newRead = false
      const el = scroller.value
      // a page that came back at the top (one was above until now) is no news
      if (fresh || pageAboveBefore || el === null || atVeryTop(el.scrollTop, pageAbove)) return
      newAbove.value += arrivedInFront(previous, next)
    },
    { flush: 'pre' },
  )
  function onScroll(): void {
    const el = scroller.value
    if (el !== null) place.notePlace(el)
    if (newAbove.value > 0 && el !== null && atVeryTop(el.scrollTop, props.paging?.hasPrevious === true))
      newAbove.value = 0
  }
  const newAboveText = computed(() => {
    const n = newAbove.value
    return `${formatCount(n)} new ${n === 1 ? props.noun.one : props.noun.other} ↑`
  })
  async function toNewRows(): Promise<void> {
    newAbove.value = 0
    const el = scroller.value
    if (el !== null) el.scrollTop = 0
    if (props.blocks.length === 0) return
    cursor.activeLine.value = 0
    await focus.activate(0)
  }
  return { newAbove, newAboveText, toNewRows, onScroll }
}
