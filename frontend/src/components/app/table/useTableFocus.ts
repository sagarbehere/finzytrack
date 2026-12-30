// The DataTable's focus (B.1.5; INV-33), split from `DataTable.vue` by S1049 (BL-1046), unchanged:
// - **Moving the Tab stop:** a block, a cell (cell mode) or a sortable header becomes the active position, is scrolled
//   into view (the active block is always drawn) and focused. The mark follows real focus: focus that arrives on a
//   block's cell by any way (Tab, a click, a screen reader's own move) makes it active; on a sortable header, that
//   header. Focus leaving for somewhere outside a block of this table unmarks the row.
// - **Focus restore** (S0224; B.1.5, B.1.16 Q2): when the active id leaves the data, the position goes to the page's
//   `remapFocus(oldId)` if the data has it, else (S0312) to the nearest shown tree ancestor, else to the block now at
//   the old index, else the last (`focusRestore.ts`); focus follows only when it was in the table or its ⋯ menu, never
//   scrolling (the new active block is the pinned one, so it is drawn where it is). Found from the data before the DOM
//   changes (a `pre` watcher), never from `focusout` (WebKit sends none for a removed element, S0198 F1). The ⋯ menu's
//   row gone closes the menu; an edit whose block left or changed ends with nothing kept (`editStale`). With no block
//   left, focus goes to the table's region, which takes focus from a script only. Focus on a header stays there.
// - `activeCell()` is a dialog's return target: a dialog opened from a row whose block left meanwhile returns focus to
//   the neighbour.
// - **A switch between the table and the cards** (S0249) redraws every block: the sizes are estimated again, an open ⋯
//   menu closes (its anchor is redrawn; its close handler gives focus back to the row), and focus that was in the table
//   goes to the active row's new cell. Read before the DOM changes (`pre`), as the focus restore does.
// - The active header's column hidden, or the table no longer sorting: the Tab stop goes back to the rows, and focus
//   with it when the header had it (S0237 verifier V4: the table kept no Tab stop).
import { nextTick, ref, watch, type ComputedRef, type Ref } from 'vue'

import { restoreTarget } from './focusRestore'
import type { TableProps } from './props'
import { shownAncestor } from './tree'
import type { TableBlocks } from './useTableBlocks'
import type { TableCursor } from './useTableCursor'
import { editStale } from './useCellEdit'
import type { ColumnModel } from './useColumnModel'
import type { SortHeaders } from './useSortHeaders'
import type { TableVirtual } from './useTableVirtual'

export interface TableFocus {
  /** The region is focusable (`tabindex="-1"`): only while focus must go there with no block left. */
  readonly regionStop: Ref<boolean>
  /** Focus is on a cell of this table or in its ⋯ menu (read before the DOM changes). */
  readonly focusInTable: () => boolean
  /** Focuses block `id`'s cell once it is drawn (the next render or two), or the region when `id` is null. */
  readonly focusSoon: (id: string | null) => Promise<void>
  /** Focuses block `id`'s cell if it is drawn; whether focus is now there. */
  readonly focusCell: (id: string) => boolean
  /** Makes block `index` active, scrolls it into view and focuses it. */
  readonly activate: (index: number) => Promise<void>
  /** Makes cell (`index`, `line`, `col`) active, scrolls its block into view and focuses it. */
  readonly activateCell: (index: number, line: number, col: number) => Promise<void>
  /** Makes the sortable header at `place` the active position and focuses it. */
  readonly activateHeader: (place: number) => Promise<void>
  /** Header `index`'s cell. */
  readonly headerCellOf: (index: number) => HTMLElement | null
  /** Cell mode: the cell an event happened in becomes the active cell (its line and column). */
  readonly cellFrom: (target: EventTarget | null) => void
  /** The cell that holds the Tab stop, for a dialog to return focus to (S0224 verifier Q1). */
  readonly activeCell: () => HTMLElement | null
  /** Makes the loaded block `id` the active one and focuses it (S0257); false when no loaded block has that id. */
  readonly activateBlock: (id: string) => Promise<boolean>
  readonly onFocusin: (e: FocusEvent) => void
  readonly onFocusout: (e: FocusEvent) => void
}

export interface FocusInputs<B, L> {
  readonly props: TableProps<B, L>
  readonly cursor: TableCursor<B, L>
  readonly blocks: TableBlocks<B, L>
  readonly model: ColumnModel<B, L>
  readonly cardMode: ComputedRef<boolean>
  readonly sort: SortHeaders<B, L>
  readonly virtual: TableVirtual<B, L>
  readonly scroller: Readonly<Ref<HTMLElement | null>>
  readonly tableEl: Readonly<Ref<HTMLElement | null>>
}

export function useTableFocus<B, L>(f: FocusInputs<B, L>): TableFocus {
  const { props, cursor, model, sort, virtual, scroller, tableEl } = f
  const { cellMode, activeId, focusedId, tabStopId, activeLine, activeColumnId, activeHeader, focusedHeader } = cursor
  const { menuOpen, menuFor, editing } = cursor
  const { indexById, domId, blockOf } = f.blocks

  watch(
    f.cardMode,
    () => {
      const wasIn = focusInTable() && focusedHeader.value === null
      if (menuOpen.value) menuOpen.value = false
      if (wasIn) void focusSoon(tabStopId.value)
      void nextTick(() => {
        virtual.instance.measure()
      })
    },
    { flush: 'pre' },
  )

  /** Block `id`'s focus cell: its first cell in row mode; in cell mode the active cell (its line kept within the block). */
  function cellOf(id: string): HTMLElement | null {
    const body = document.getElementById(domId(id))
    if (body === null) return null
    if (!cellMode) return body.querySelector<HTMLElement>('.ft-cell-focus')
    const line = cursor.lineIn(id)
    // the line rows only (a group header row may come first; S0249)
    const row = body.querySelectorAll(':scope > tr.ft-line')[line]
    return (
      row?.querySelector<HTMLElement>(`:scope > td[aria-colindex="${String(cursor.activeColIndex.value + 1)}"]`) ?? null
    )
  }
  const headerCellOf = (index: number) =>
    tableEl.value?.querySelector<HTMLElement>(`thead th[aria-colindex="${String(index + 1)}"]`) ?? null
  async function activateHeader(place: number): Promise<void> {
    const index = sort.sortable.value[place]
    const column = index === undefined ? undefined : model.layout.value[index]?.column
    if (index === undefined || column === undefined) return
    activeHeader.value = column.id
    await nextTick()
    headerCellOf(index)?.focus({ preventScroll: true })
  }
  function activateCell(index: number, line: number, col: number): Promise<void> {
    activeLine.value = line
    activeColumnId.value = model.layout.value[col]?.column.id ?? activeColumnId.value
    return activate(index)
  }
  function focusCell(id: string): boolean {
    const cell = cellOf(id)
    cell?.focus({ preventScroll: true })
    // The mark follows real focus (focusin sets it too; this covers an engine that sends no focusin for a script's move).
    const done = cell !== null && document.activeElement === cell
    if (done) focusedId.value = id
    return done
  }
  async function activate(index: number): Promise<void> {
    const entry = props.blocks[index]
    if (entry === undefined) return
    activeId.value = entry.id
    activeHeader.value = null
    await nextTick()
    virtual.virtualizer.value.scrollToIndex(index, { align: 'auto' })
    await nextTick()
    focusCell(entry.id)
  }

  /** The region takes focus from a script only, when no block is left to hold it; it is never a Tab stop. */
  const regionStop = ref(false)
  function focusInTable(): boolean {
    const el = document.activeElement
    return menuOpen.value || (el !== null && (tableEl.value?.contains(el) ?? false))
  }
  async function focusSoon(id: string | null): Promise<void> {
    for (let i = 0; i < 3; i++) {
      await nextTick()
      if (id === null) {
        regionStop.value = true
        await nextTick()
        scroller.value?.focus({ preventScroll: true })
        return
      }
      if (focusCell(id)) return
    }
  }
  // A `pre` watcher runs before this component's DOM is patched, so the removed block's cell is still in the document
  // and `focusInTable` sees where focus was, in every engine.
  watch(
    f.blocks.shown,
    (now, before) => {
      const ids = new Set(now.map((b) => b.id))
      // the menu's block left the data (or no block is drawn): the menu closes, and its close handler focuses the cell
      const menuGone = menuFor.value !== null && !ids.has(menuFor.value)
      const old = activeId.value
      const gone = old !== null && !ids.has(old)
      // focus on a header stays there: only a cell's focus follows its block (S0237)
      const wasIn = gone && focusInTable() && focusedHeader.value === null
      if (menuGone) menuOpen.value = false
      // the block being edited left the data, or came back with its lines or the edited value changed (a line added or
      // removed above it: the line index would name another posting; S0237 verifier V2, V3): the edit ends with nothing
      // kept; a cell's focus in the editor goes back to the active cell (its line kept within the block)
      const ended = editing.value !== null && editStale(editing.value, now, props.columns)
      const editorFocused = ended && focusInTable()
      if (ended) editing.value = null
      if (editorFocused && !gone && old !== null) void focusSoon(old)
      if (!gone) return
      let remapped: string | null = null
      let failure: { error: unknown } | null = null
      if (props.remapFocus !== null) {
        try {
          remapped = props.remapFocus(old)
        } catch (error) {
          failure = { error } // the restore still happens; the page's error is thrown on below
        }
      }
      // S0312: a row hidden because an ancestor closed gives its place to that ancestor (the nearest shown one)
      if (remapped === null && props.tree !== null) remapped = shownAncestor(old, (id) => props.tree?.facts(id), ids)
      const target = restoreTarget(
        before.map((b) => b.id),
        now.map((b) => b.id),
        old,
        remapped,
      )
      activeId.value = target
      if (wasIn) void focusSoon(target)
      if (failure !== null) throw failure.error
    },
    { flush: 'pre' },
  )
  /** The cell that holds the table's Tab stop (the active block's, after a restore the neighbour's), for a dialog
   * opened from a row to return focus to (`useConfirm`'s `returnFocus`); with no block drawn, the table's region, made
   * focusable for that focus as the table's own restore does (S0224 verifier Q1). */
  function activeCell(): HTMLElement | null {
    const id = tabStopId.value
    const cell = id === null ? null : cellOf(id)
    if (cell !== null) return cell
    const region = scroller.value
    if (region === null) return null
    // the dialog focuses it at once, before a render would add the attribute
    regionStop.value = true
    region.setAttribute('tabindex', '-1')
    return region
  }
  watch(
    sort.sortable,
    () => {
      const id = activeHeader.value
      if (id === null) return
      const still = sort.sortable.value.some((i) => model.layout.value[i]?.column.id === id)
      if (still) return
      const hadFocus = focusedHeader.value === id
      activeHeader.value = null
      focusedHeader.value = null
      if (hadFocus) void focusSoon(tabStopId.value)
    },
    { flush: 'pre' },
  )

  /** The id of the sortable header an event happened on, if it is one of this table's. */
  function sortHeaderOf(target: EventTarget | null): string | null {
    const th = target instanceof Element ? target.closest('th') : null
    if (th === null || th.closest('table') !== tableEl.value) return null
    const index = Number(th.getAttribute('aria-colindex')) - 1
    return sort.isSortable(index) ? (model.layout.value[index]?.column.id ?? null) : null
  }
  function cellFrom(target: EventTarget | null): void {
    const td = target instanceof Element ? target.closest('td') : null
    const tr = td === null ? null : td.closest('tr')
    const body = tr === null ? null : tr.closest('tbody')
    if (td === null || tr === null || body === null) return
    const column = model.layout.value[Number(td.getAttribute('aria-colindex')) - 1]?.column
    if (column === undefined) return // the ⋯ cell
    activeColumnId.value = column.id
    activeLine.value = column.scope === 'line' ? [...body.querySelectorAll(':scope > tr.ft-line')].indexOf(tr) : 0
  }
  function onFocusin(e: FocusEvent): void {
    // S1058 fix round 2 (A14), the guard's other half (`useTablePointer.onClick`): while an editor stays open, focus
    // that a press moves onto the grid does not move the active cell, so the edit's Enter still moves from its line
    if (editing.value !== null) return
    const header = sortHeaderOf(e.target)
    focusedHeader.value = header
    if (header !== null) {
      activeHeader.value = header
      focusedId.value = null
      return
    }
    const id = blockOf(e.target)
    if (id !== null) {
      activeId.value = id
      activeHeader.value = null
      if (cellMode) cellFrom(e.target)
    }
    focusedId.value = id
  }
  function onFocusout(e: FocusEvent): void {
    if (blockOf(e.relatedTarget) === null) focusedId.value = null
    if (sortHeaderOf(e.relatedTarget) === null) focusedHeader.value = null
  }
  async function activateBlock(id: string): Promise<boolean> {
    const index = indexById.value.get(id)
    if (index === undefined) return false
    activeLine.value = 0
    await activate(index)
    return true
  }

  return {
    regionStop,
    focusInTable,
    focusSoon,
    focusCell,
    activate,
    activateCell,
    activateHeader,
    headerCellOf,
    cellFrom,
    activeCell,
    activateBlock,
    onFocusin,
    onFocusout,
  }
}
