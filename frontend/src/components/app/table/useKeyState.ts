// The table's position as the key map reads it (`gridKeys.ts`' `RowState`): the active block, the selection, what the
// table can do (filter, open, the ⋯ menu), the sortable headers, cell mode's active cell and a tree row's state. Read
// at each key press and at an editor's exit. Split from `DataTable.vue` by S1049 (BL-1046), unchanged.
import type { ComputedRef } from 'vue'

import type { CellState, RowState, TreeKeyState } from './gridKeys'
import type { TableProps } from './props'
import { isEmpty } from './selection'
import type { ColumnModel } from './useColumnModel'
import type { SortHeaders } from './useSortHeaders'
import type { TableCursor } from './useTableCursor'
import type { TableSelection } from './useTableSelection'

export interface KeyStateInputs<B, L> {
  readonly props: TableProps<B, L>
  readonly cursor: TableCursor<B, L>
  readonly model: ColumnModel<B, L>
  readonly indexById: ComputedRef<Map<string, number>>
  readonly selection: TableSelection
  readonly sort: SortHeaders<B, L>
  readonly hasMenu: ComputedRef<boolean>
  /** Blocks per screen (PageUp, PageDown). */
  readonly pageSize: () => number
}

/** The table's position for the key map; `e` null (an editor's exit) reads a page of 1. */
export function useKeyState<B, L>(k: KeyStateInputs<B, L>): (e: KeyboardEvent | null) => RowState {
  const { props, cursor, model, sort } = k
  /** S0313: the active tree row's state for the key map; null without a tree (or in cell mode, which a tree refuses). */
  function treeKeyState(index: number | null): TreeKeyState | null {
    const tree = props.tree
    if (tree === null || cursor.cellMode) return null
    const id = index === null ? null : (props.blocks[index]?.id ?? null)
    const f = id === null ? undefined : tree.facts(id)
    const parent = f?.parentId ?? null
    return { expanded: f?.expanded ?? null, parent: parent === null ? null : (k.indexById.value.get(parent) ?? null) }
  }
  return (e) => {
    const headerIndex =
      cursor.activeHeader.value === null
        ? -1
        : model.layout.value.findIndex((c) => c.column.id === cursor.activeHeader.value)
    const place = sort.sortable.value.indexOf(headerIndex)
    const index = cursor.activeIndex.value
    const cell: CellState | null =
      cursor.cellMode && index !== null
        ? {
            line: cursor.lineIn(cursor.activeId.value),
            col: cursor.activeColIndex.value,
            columns: model.layout.value.map((c) => ({
              scope: c.column.scope,
              editable: c.column.editor !== undefined,
              posting: c.column.editor?.kind === 'posting',
            })),
            lines: (i) => Math.max(1, props.blocks[i]?.lines.length ?? 1),
          }
        : null
    return {
      active: index,
      count: props.blocks.length,
      page: e === null ? 1 : k.pageSize(),
      selectable: props.selectable,
      hasSelection: props.selectable && !isEmpty(k.selection.selection.value, props.total),
      canFilter: props.focusFilter !== null,
      canOpen: props.onOpen !== null,
      canMenu: k.hasMenu.value,
      sortable: sort.sortable.value,
      sorted: sort.sortedPlace.value,
      header: place < 0 ? null : place,
      cell,
      tree: treeKeyState(index),
    }
  }
}
