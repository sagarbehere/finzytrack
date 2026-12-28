// The edit (cell mode, S0237; B.1.5 "In an editor"), split from `DataTable.vue` by S1049 (BL-1046), unchanged. Enter,
// F2, any typed character (the page's letter shortcuts are ⌥+letter, owner 2026-12-04) or a double click edits an
// editable cell with the plain text editor (`CellEditor`): a typed character replaces the text, else the text is
// selected. Enter keeps and moves down, Tab and Shift+Tab keep and move, Esc cancels with focus back on the cell, a
// press elsewhere keeps. A kept, changed edit goes to the page through `onCommit`; a cancelled or unchanged one, or one
// whose block left the data or came back with other lines or another value there (`editStale`, read by the focus
// restore), sends nothing; a column hidden while it is edited ends the edit with nothing kept. The edited block is
// always drawn (`useTableVirtual`), and an edit redraws only its block (P3).
import { watch } from 'vue'

import { KEYS } from '../keyActions'
import type { KeyAction } from '../keyGroups'
import { gridEffect, type EditorExit, type RowState } from './gridKeys'
import type { TableProps } from './props'
import type { TableBlock, TableColumn } from './types'
import type { ColumnModel } from './useColumnModel'
import type { Editing, TableCursor } from './useTableCursor'
import type { TableFocus } from './useTableFocus'

/** The edit no longer names what the user started editing: its block left, or the block's line count or the edited
 * cell's value is not what it was when the edit began (or its column no longer edits). */
export function editStale<B, L>(
  e: Editing,
  now: readonly TableBlock<B, L>[],
  columns: readonly TableColumn<B, L>[],
): boolean {
  const entry = now.find((b) => b.id === e.blockId)
  if (entry === undefined) return true
  if (entry.lines.length !== e.lineCount) return true
  const column = columns.find((c) => c.id === e.columnId)
  if (column?.editor === undefined) return true
  return column.editor.value(entry.block, e.scope === 'line' ? entry.lines[e.line] : undefined) !== e.original
}

/** The table action an editor's exit moves by (Enter down, Tab right, Shift+Tab left). */
const EXIT_MOVE: Record<'down' | 'right' | 'left', KeyAction> = {
  down: KEYS.table.down,
  right: KEYS.table.right,
  left: KEYS.table.left,
}

export interface CellEditing {
  /** Starts editing the active cell: with `text` (a typed character) in place of its text, or its text selected. */
  readonly startEdit: (text: string | null) => void
  /** The editor ended (a stable function: every block takes it, P3). */
  readonly editDone: (how: EditorExit | 'blur', value: string) => void
}

export function useCellEdit<B, L>(
  props: TableProps<B, L>,
  cursor: TableCursor<B, L>,
  model: ColumnModel<B, L>,
  focus: TableFocus,
  /** The table's position for the key map, as a key press with no page size reads it. */
  keyState: () => RowState,
): CellEditing {
  const { editing } = cursor
  // A hidden column cannot hold an edit: it ends with nothing kept.
  watch(
    () => model.layout.value,
    (layout) => {
      const e = editing.value
      if (e !== null && !layout.some((c) => c.column.id === e.columnId)) editing.value = null
    },
  )
  function startEdit(text: string | null): void {
    const index = cursor.activeIndex.value
    const entry = index === null ? undefined : props.blocks[index]
    const column = cursor.activeColumn.value
    if (entry === undefined || column?.editor === undefined) return
    const line = cursor.lineIn(entry.id)
    const original = column.editor.value(entry.block, column.scope === 'line' ? entry.lines[line] : undefined)
    editing.value = {
      blockId: entry.id,
      line,
      columnId: column.id,
      start: text ?? original,
      selectAll: text === null,
      original,
      scope: column.scope,
      lineCount: entry.lines.length,
    }
  }
  /** The move is made first, so a page whose `onCommit` throws still finds the table moved on; the error goes on to
   * Vue's handler. */
  function editDone(how: EditorExit | 'blur', value: string): void {
    const e = editing.value
    if (e === null) return
    editing.value = null
    if (how === 'cancel') void focus.focusSoon(e.blockId)
    else if (how !== 'blur') {
      const effect = gridEffect(EXIT_MOVE[how], null, keyState())
      if (effect?.kind === 'cell') void focus.activateCell(effect.to, effect.line, effect.col)
      else void focus.focusSoon(e.blockId)
    }
    if (how !== 'cancel' && value !== e.original)
      props.onCommit?.({ blockId: e.blockId, line: e.scope === 'line' ? e.line : null, columnId: e.columnId, value })
  }
  return { startEdit, editDone }
}
