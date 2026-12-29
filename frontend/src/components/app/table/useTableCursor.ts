// Where the DataTable is (S1049, BL-1046: split from `DataTable.vue`, unchanged): the one Tab stop and what holds it,
// shared by the focus, the keys, the pointer, the edit, the ⋯ menu and the virtualizer's pinned rows.
// - **One Tab stop, roving** (INV-33; B.1.5): the active block's focus cell holds it, else the first block's. The active
//   position is a block id, never an index: new data with the same id keeps it (a refetch, a sort, a new page).
// - **Cell mode** (S0237; `mode: 'cell'`, read at mount): the active position is a cell (block id, line, column id);
//   the line is kept, but never past the block's last line, and is 0 in a block column; a column no longer shown gives
//   way to the first visible one.
// - **The header row** (S0237): while a sortable header is the active position it holds the Tab stop instead.
// - The edit under way and the ⋯ menu's row: the focus restore reads both before the DOM changes.
import { computed, ref, shallowRef, type ComputedRef, type Ref, type ShallowRef } from 'vue'

import type { TableProps } from './props'
import type { TableColumn } from './types'
import type { ColumnModel } from './useColumnModel'

/** The edit under way: the cell (its block is the active one), what the editor starts with, and the cell's text. */
export interface Editing {
  readonly blockId: string
  readonly line: number
  readonly columnId: string
  readonly start: string
  readonly selectAll: boolean
  readonly original: string
  readonly scope: 'block' | 'line'
  /** The block's line count when the edit began. */
  readonly lineCount: number
}

export interface TableCursor<B, L> {
  /** `mode: 'cell'`, read at mount. */
  readonly cellMode: boolean
  readonly activeId: Ref<string | null>
  /** The block whose cell holds real focus: the whole row is marked (owner, 2026-12-04: "Mark the whole row"). */
  readonly focusedId: Ref<string | null>
  readonly activeIndex: ComputedRef<number | null>
  /** The block that holds the Tab stop: the active one, else the first. */
  readonly tabStopId: ComputedRef<string | null>
  /** Cell mode's active line and column (with the active block, the active cell). */
  readonly activeLine: Ref<number>
  readonly activeColumnId: Ref<string | null>
  /** The header that holds the Tab stop, while the header row is the active position; and the one with focus. */
  readonly activeHeader: Ref<string | null>
  readonly focusedHeader: Ref<string | null>
  /** The active column's place among the visible columns: the first when it is not shown (any more). */
  readonly activeColIndex: ComputedRef<number>
  readonly activeColumn: ComputedRef<TableColumn<B, L> | null>
  /** The active line within block `id`: kept, but never past its last line; 0 in a block column. */
  readonly lineIn: (id: string | null) => number
  readonly tabLine: ComputedRef<number>
  readonly editing: ShallowRef<Editing | null>
  /** The ⋯ menu is open, and on which block. */
  readonly menuOpen: Ref<boolean>
  readonly menuFor: Ref<string | null>
}

export function useTableCursor<B, L>(
  props: TableProps<B, L>,
  indexById: ComputedRef<Map<string, number>>,
  model: ColumnModel<B, L>,
): TableCursor<B, L> {
  const activeId = ref<string | null>(null)
  const focusedId = ref<string | null>(null)
  const activeIndex = computed(() => (activeId.value === null ? null : (indexById.value.get(activeId.value) ?? null)))
  const tabStopId = computed(() => (activeIndex.value === null ? (props.blocks[0]?.id ?? null) : activeId.value))
  const cellMode = props.mode === 'cell'
  const activeLine = ref(0)
  const activeColumnId = ref<string | null>(null)
  const activeHeader = ref<string | null>(null)
  const focusedHeader = ref<string | null>(null)
  const activeColIndex = computed(() => {
    const i = model.layout.value.findIndex((c) => c.column.id === activeColumnId.value)
    return i < 0 ? 0 : i
  })
  const activeColumn = computed(() => model.layout.value[activeColIndex.value]?.column ?? null)
  function lineIn(id: string | null): number {
    if (activeColumn.value?.scope !== 'line' || id === null) return 0
    const i = indexById.value.get(id)
    const lines = i === undefined ? 1 : Math.max(1, props.blocks[i]?.lines.length ?? 1)
    return Math.min(activeLine.value, lines - 1)
  }
  const tabLine = computed(() => lineIn(tabStopId.value))
  const editing = shallowRef<Editing | null>(null)
  const menuOpen = ref(false)
  const menuFor = ref<string | null>(null)
  return {
    cellMode,
    activeId,
    focusedId,
    activeIndex,
    tabStopId,
    activeLine,
    activeColumnId,
    activeHeader,
    focusedHeader,
    activeColIndex,
    activeColumn,
    lineIn,
    tabLine,
    editing,
    menuOpen,
    menuFor,
  }
}
