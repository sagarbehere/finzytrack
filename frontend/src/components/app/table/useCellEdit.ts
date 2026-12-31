// The edit (cell mode, S0237; B.1.5 "In an editor"), split from `DataTable.vue` by S1049 (BL-1046). S1058 (TS16): the
// posting editor gives its change beside the text (`CellEdit.posting`), kept whenever it gives one. S1055 (TS15):
// the column's editor may be typed (`CellEditorHost`: text, flag, chips, account, commodity), each giving back text;
// Tab from the last column moves by `editorMove` (R2-D39); ⌘F keeps the edit and goes to the filter bar (R2-D1); a
// picker's pick by pointer keeps the edit with focus back on the cell. Enter,
// F2, any typed character (the page's letter shortcuts are ⌥+letter, owner 2026-12-04) or a double click edits an
// editable cell with the plain text editor (`CellEditor`): a typed character replaces the text, else the text is
// selected. Enter keeps and moves down, Tab and Shift+Tab keep and move, Esc cancels with focus back on the cell, a
// press elsewhere keeps. A kept, changed edit goes to the page through `onCommit`; a cancelled or unchanged one, or one
// whose block left the data or came back with other lines or another value there (`editStale`, read by the focus
// restore), sends nothing; a column hidden while it is edited ends the edit with nothing kept. The edited block is
// always drawn (`useTableVirtual`), and an edit redraws only its block (P3).
import { watch } from 'vue'

import type { PostingChange } from '../editors/postingForm'
import { showToast } from '../useToasts'
import { editorMove, type EditorExit, type RowState } from './gridKeys'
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

export interface CellEditing {
  /** Starts editing the active cell: with `text` (a typed character) in place of its text, or its text selected. */
  readonly startEdit: (text: string | null) => void
  /** The editor ended (a stable function: every block takes it, P3); the posting editor also gives its change. */
  readonly editDone: (how: EditorExit | 'blur', value: string, posting?: PostingChange) => void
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
    // S1067 (BL-1165): a cell the page holds read-only now says why, and opens no editor
    const refused = props.readOnly?.(entry.block, column.scope === 'line' ? entry.lines[line] : undefined, column.id)
    if (refused != null) {
      showToast({ tone: 'info', title: refused })
      return
    }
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
  function editDone(how: EditorExit | 'blur', value: string, posting?: PostingChange): void {
    const e = editing.value
    if (e === null) return
    editing.value = null
    if (how === 'cancel' || how === 'keep' || how === 'save') void focus.focusSoon(e.blockId)
    else if (how === 'filter') {
      // R2-D1 (S1055): ⌘F keeps the edit, then goes to the filter bar; a table with none keeps focus on the cell
      if (props.focusFilter === null) void focus.focusSoon(e.blockId)
      else props.focusFilter()
    } else if (how !== 'blur') {
      const effect = editorMove(how, keyState())
      if (effect?.kind === 'cell') void focus.activateCell(effect.to, effect.line, effect.col)
      else void focus.focusSoon(e.blockId)
    }
    if (how === 'cancel') return
    const line = e.scope === 'line' ? e.line : null
    // S1058: the posting editor's change is kept whenever it gives one (it gives none for an unchanged posting)
    if (posting !== undefined) props.onCommit?.({ blockId: e.blockId, line, columnId: e.columnId, value, posting })
    else if (value !== e.original) props.onCommit?.({ blockId: e.blockId, line, columnId: e.columnId, value })
    // R2-T8 (S1066): ⌘S and ⌘↵ keep the edit first (above), then save; a value its editor refuses never gets here
    if (how === 'save') props.onSave?.()
  }
  return { startEdit, editDone }
}
