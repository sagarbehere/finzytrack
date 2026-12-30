// The DataTable's presses (B.1.5), split from `DataTable.vue` by S1049 (BL-1046), unchanged: a press on a row makes it
// the active one and focuses its cell (cell mode: the pressed cell), unless it selected text (kept for ⌘C); on its
// checkbox it toggles it, with Shift it extends from the block active when the press began; on a tree's chevron it
// opens or closes the row (S0312); a double click edits a cell (cell mode; `click` with its count, EP-31); a press on
// a group header row does nothing (S0249). A press on a sortable header sorts it and focuses it, a press on its grip
// does not (S0237). A right-click on a row opens its ⋯ menu instead of the browser's (S0233). The header checkbox
// selects or clears the loaded blocks (v0.3's 5.2), focus staying on the rows. S1058: while an editor is open (one
// that stays open through a press, the posting editor), a press on the grid does nothing: no new edit, no move (the
// rule's other half, for the focus the press moves, is `useTableFocus.onFocusin`).
import { nextTick } from 'vue'

import type { TableProps } from './props'
import { extend, headerPress, toggle } from './selection'
import type { CellEditing } from './useCellEdit'
import type { ColumnModel } from './useColumnModel'
import type { RowMenuState } from './useRowMenu'
import type { SortHeaders } from './useSortHeaders'
import type { TableBlocks } from './useTableBlocks'
import type { TableCursor } from './useTableCursor'
import type { TableFocus } from './useTableFocus'
import { textSelectedIn } from './useTableKeys'
import type { TableSelection } from './useTableSelection'
import { isTypingTarget } from '../typing'

export interface TablePointer {
  readonly onPointerdown: () => void
  readonly onClick: (e: MouseEvent) => void
  readonly onHeaderClick: (e: MouseEvent, index: number) => void
  readonly onContextmenu: (e: MouseEvent) => void
  /** The header checkbox's press. */
  readonly onHeaderPress: () => void
}

export interface PointerInputs<B, L> {
  readonly props: TableProps<B, L>
  readonly cursor: TableCursor<B, L>
  readonly blocks: TableBlocks<B, L>
  readonly model: ColumnModel<B, L>
  readonly selection: TableSelection
  readonly sort: SortHeaders<B, L>
  readonly focus: TableFocus
  readonly menu: RowMenuState<B, L>
  readonly edit: CellEditing
  readonly tableEl: () => HTMLElement | null
}

export function useTablePointer<B, L>(p: PointerInputs<B, L>): TablePointer {
  const { props, cursor, selection, focus } = p
  const { cellMode, activeId, activeHeader, editing } = cursor
  const { order, blockOf } = p.blocks
  /** The active block when a press began: focus moves on the press, before the click, so a Shift-click extends from the
   * block that was active before it. */
  let activeAtPress: string | null = null
  function onPointerdown(): void {
    activeAtPress = activeId.value
  }
  function onClick(e: MouseEvent): void {
    const id = blockOf(e.target)
    // a press inside the editor is the editor's (a double click there selects a word; it starts no new edit)
    if (id === null || isTypingTarget(e.target)) return
    // S1058 fix round 2 (A13, A14): while an editor stays open through the press (the posting editor; a cell's own
    // editors end on the press's blur, before this click), a press on the grid neither starts another editor nor moves
    // the active cell: the open edit, refused boxes and all, is never replaced, and its Enter still moves from its line
    if (editing.value !== null) return
    // S0312: a press on a tree row's chevron opens or closes it (the row becomes the active one below)
    if (props.tree !== null && e.target instanceof Element && e.target.closest('.ft-tree-toggle') !== null)
      props.tree.toggle(id)
    if (e.target instanceof Element && e.target.closest('.ft-row-actions') !== null) {
      // the ⋯ opens the menu itself (`openMenu`, from the block)
      activeAtPress = null
      return
    }
    if (props.selectable && e.target instanceof Element && e.target.closest('.ft-cell-select') !== null) {
      const from = activeAtPress ?? activeId.value
      if (e.shiftKey && from !== null) selection.setSelection(extend(selection.selection.value, order.value, from, id))
      else selection.setSelection(toggle(selection.selection.value, id))
    }
    activeAtPress = null
    activeId.value = id
    activeHeader.value = null
    if (cellMode) focus.cellFrom(e.target)
    // A press that selected text keeps it: focus is not moved, so the selection stays for ⌘C.
    if (textSelectedIn(p.tableEl())) return
    // a double click edits the cell (cell mode; `click` with its count, EP-31); the editor takes focus itself
    if (cellMode && e.detail === 2 && cursor.activeColumn.value?.editor !== undefined) {
      p.edit.startEdit(null)
      return
    }
    void nextTick(() => {
      // an edit started meanwhile (the second press of a double click) keeps its editor's focus
      if (editing.value === null) focus.focusCell(id)
    })
  }
  function onHeaderClick(e: MouseEvent, index: number): void {
    if (!p.sort.isSortable(index) || (e.target instanceof Element && e.target.closest('.ft-grip') !== null)) return
    const id = p.model.layout.value[index]?.column.id ?? null
    activeHeader.value = id
    focus.headerCellOf(index)?.focus({ preventScroll: true })
    p.sort.sortBy(id)
  }
  function onContextmenu(e: MouseEvent): void {
    // A right-click on a row (or the keyboard's menu key on its cell) opens the row's menu instead of the browser's.
    const id = blockOf(e.target)
    if (id === null || props.rowMenu === null) return
    e.preventDefault()
    void p.menu.openMenu(id)
  }
  function onHeaderPress(): void {
    selection.setSelection(headerPress(selection.selection.value, order.value))
    const id = cursor.tabStopId.value
    if (id !== null)
      void nextTick(() => {
        focus.focusCell(id)
      })
  }
  return { onPointerdown, onClick, onHeaderClick, onContextmenu, onHeaderPress }
}
