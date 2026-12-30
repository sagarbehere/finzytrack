// Sort headers (S0237; B.1.4, B.1.5; shared-layer §5 SQ5: the server sorts): a column with a `sortKey` in a table with
// `onSort` sorts from its header (none in card mode, which draws no header row). The sorted header shows ↑ or ↓ and
// carries `aria-sort`; a focused header takes the active cell's ring (board 1's `.foc`). A press asks the page for the
// next sort (`nextSort`: a new key in its `firstSort` direction, ascending by default; the same key reversed); the
// table never reorders its blocks. Split from `DataTable.vue` by S1049 (BL-1046), unchanged.
import { computed, type ComputedRef, type Ref } from 'vue'

import { nextSort } from './gridKeys'
import type { TableProps } from './props'
import type { TableColumn, TableSort } from './types'
import type { ColumnModel } from './useColumnModel'

export interface SortHeaders<B, L> {
  /** The visible columns whose headers sort (indexes into the layout): none without `onSort`. */
  readonly sortable: ComputedRef<number[]>
  readonly isSortable: (index: number) => boolean
  /** The sorted column's place among the sortable ones; null when none is. */
  readonly sortedPlace: ComputedRef<number | null>
  /** Column `column`'s direction when the table is sorted by it. */
  readonly sortOf: (column: TableColumn<B, L>) => TableSort['direction'] | null
  /** Asks the page for the next sort by column `id`'s key (the server sorts). */
  readonly sortBy: (id: string | null) => void
  /** The header cell's ring when it holds focus, with its sticky offset. */
  readonly headerStyle: (id: string, left: number | null) => Record<string, string> | undefined
}

export function useSortHeaders<B, L>(
  props: TableProps<B, L>,
  model: ColumnModel<B, L>,
  cardMode: ComputedRef<boolean>,
  focusedHeader: Readonly<Ref<string | null>>,
): SortHeaders<B, L> {
  const sortable = computed(() =>
    props.onSort === null || cardMode.value
      ? []
      : model.layout.value.flatMap((c, i) => (c.column.sortKey === undefined ? [] : [i])),
  )
  const isSortable = (index: number) => sortable.value.includes(index)
  const sortedPlace = computed(() => {
    const key = props.sort?.key
    if (key === undefined) return null
    const i = sortable.value.findIndex((ci) => model.layout.value[ci]?.column.sortKey === key)
    return i < 0 ? null : i
  })
  const sortOf = (column: TableColumn<B, L>) =>
    props.onSort !== null && column.sortKey !== undefined && column.sortKey === props.sort?.key
      ? props.sort.direction
      : null
  function sortBy(id: string | null): void {
    const column = model.layout.value.find((c) => c.column.id === id)?.column
    if (column?.sortKey === undefined || props.onSort === null) return
    props.onSort(nextSort(props.sort, column.sortKey, column.firstSort))
  }
  function headerStyle(id: string, left: number | null): Record<string, string> | undefined {
    const style: Record<string, string> = {}
    if (left !== null) style['left'] = `${String(left)}px`
    if (focusedHeader.value === id)
      style['box-shadow'] = 'inset 0 0 0 2px color-mix(in oklab, var(--ring) 55%, transparent)'
    return Object.keys(style).length > 0 ? style : undefined
  }
  return { sortable, isSortable, sortedPlace, sortOf, sortBy, headerStyle }
}
