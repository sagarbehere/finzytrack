// The DataTable's keys (B.1.5; the key map pure in `gridKeys.ts`), split from `DataTable.vue` by S1049 (BL-1046),
// unchanged.
// - **Precedence in a keydown:** a press already handled is left alone; the page's Esc first (`escapeFirst`, S1046:
//   ⌥U's search stops and the selection stays; never while typing or composing); then the table's key map; a page key
//   only when the map has no effect for the press (a page key equal to a table key or a shell chord is refused, O4).
// - The table marks each key it uses handled (`preventDefault`), so the shell's window listener skips it and every
//   other key (⌘1-⌘8, ⌘K, ⌘R, `?`, ⌥T) still reaches the shell; Esc is marked only when it cleared a selection.
// - **⌘C** copies the selected blocks, else the active block, as TSV through the app's port; the toast says exactly
//   what was written (T3); a refused copy says "The system did not allow copying." and claims nothing. Text the user
//   selected in the table, and a press with nothing to copy, are left to the browser (`copy.ts` writes text a
//   spreadsheet would run as a formula as text).
// - **The `?` group** "This table" (or the page's `keysTitle`) lists the table's keys and the page's while the table is
//   mounted (S0233); the page's keys are refused at mount, not at the first press.
import { computed, watch } from 'vue'

import { KEYS } from '../keyActions'
import {
  chordText,
  keepAccepted,
  keysText,
  matchesChord,
  pageKeyProblems,
  pressFacts,
  pressIs,
  useKeyGroup,
  type KeyAction,
  type KeyChord,
  type KeyRegistry,
} from '../keyGroups'
import { imeKey, isTypingTarget } from '../typing'
import { showToast } from '../useToasts'
import type { CopyText } from '../clipboard'
import { COPY_REFUSED, copyPlan, tsv } from './copy'
import { gridKey, type RowEffect, type RowState } from './gridKeys'
import type { TableProps } from './props'
import { clear, extend, selectLoaded, toggle } from './selection'
import { nextMatch } from './tree'
import type { PageKey, TableColumn } from './types'
import type { CellEditing } from './useCellEdit'
import type { RowMenuState } from './useRowMenu'
import type { SortHeaders } from './useSortHeaders'
import type { TableBlocks } from './useTableBlocks'
import type { TableCursor } from './useTableCursor'
import type { TableFocus } from './useTableFocus'
import type { TableSelection } from './useTableSelection'

/** Every key the table and its editor read, whatever their options: a page key may take none of them (O4). */
const TABLE_CHORDS: readonly KeyChord[] = [...Object.values(KEYS.table), ...Object.values(KEYS.editor)].flatMap(
  (a: KeyAction) => a.chords,
)

/** The user has selected text inside `table` (a drag or a double click). */
export function textSelectedIn(table: HTMLElement | null): boolean {
  const s = window.getSelection()
  if (s === null || s.isCollapsed || s.toString() === '' || table === null) return false
  return s.anchorNode !== null && table.contains(s.anchorNode)
}

export interface TableKeys {
  readonly onKeydown: (e: KeyboardEvent) => void
  /** ⌘C's copy (also the page's Copy button, S1045). */
  readonly copy: () => Promise<void>
}

export interface KeyInputs<B, L> {
  readonly props: TableProps<B, L>
  readonly apple: boolean
  readonly registry: KeyRegistry | null
  readonly copyText: CopyText
  readonly copyColumns: () => readonly TableColumn<B, L>[]
  readonly hasMenu: () => boolean
  readonly tableEl: () => HTMLElement | null
  readonly cursor: TableCursor<B, L>
  readonly blocks: TableBlocks<B, L>
  readonly selection: TableSelection
  readonly sort: SortHeaders<B, L>
  readonly focus: TableFocus
  readonly menu: RowMenuState<B, L>
  readonly edit: CellEditing
  readonly keyState: (e: KeyboardEvent | null) => RowState
}

export function useTableKeys<B, L>(k: KeyInputs<B, L>): TableKeys {
  const { props, apple, registry, cursor, selection, focus } = k
  const { cellMode, activeId, activeIndex, activeLine, activeHeader } = cursor
  const order = k.blocks.order

  /** The page's keys this table accepts: in development and tests a key equal to a table key or a shell chord throws;
   * a shipped build says so in the console and leaves that key out (the table's or the shell's meaning stays). */
  const pageKeys = computed((): readonly PageKey<B>[] => {
    const shell = registry?.chords ?? []
    const problems = pageKeyProblems(props.keys, TABLE_CHORDS, shell, apple)
    if (problems.length === 0) return props.keys
    const text = `DataTable: ${problems.join('; ')}`
    if (import.meta.env.DEV) throw new Error(text)
    console.error(text)
    return keepAccepted(props.keys, TABLE_CHORDS, shell)
  })
  // refused at mount, not at the first key press
  watch(pageKeys, () => undefined, { immediate: true })
  useKeyGroup(() => {
    const T = KEYS.table
    const E = KEYS.editor
    const kt = (...actions: KeyAction[]) => actions.map((a) => keysText(a, apple)).join(' ')
    const rows = cellMode
      ? [
          { what: 'Move by line or row', keys: kt(T.up, T.down) },
          { what: 'Previous or next column', keys: kt(T.left, T.right) },
          { what: 'First or last column', keys: kt(T.home, T.end) },
          { what: 'First or last row', keys: kt(T.first_row, T.last_row) },
          { what: 'One screen up or down', keys: kt(T.page_up, T.page_down) },
          { what: 'Edit the cell', keys: `${kt(T.enter, T.edit)}, or type` },
          // S1055 (R2-D27)
          { what: T.clear_cell.words, keys: kt(T.clear_cell) },
          { what: 'In a cell: keep and move down, right or left; cancel', keys: kt(E.down, E.right, E.left, E.cancel) },
          // S1055 (R2-D39, R2-D1)
          { what: 'In the last column: keep and go to the next row', keys: kt(E.right) },
          // S1058 (TS16)
          ...(props.columns.some((c) => c.editor?.kind === 'posting')
            ? [{ what: T.posting.words, keys: kt(T.posting) }]
            : []),
        ]
      : [
          { what: 'Previous or next row', keys: kt(T.up, T.down) },
          { what: 'First or last row', keys: kt(T.home, T.end, T.first_row, T.last_row) },
          { what: 'One screen up or down', keys: kt(T.page_up, T.page_down) },
        ]
    if (k.sort.sortable.value.length > 0)
      rows.push({ what: 'Sort by a column (↑ from the first row to the headers; again reverses)', keys: kt(T.enter) })
    if (props.onOpen !== null && !cellMode) rows.push({ what: props.openWords, keys: kt(T.enter) })
    // S0313: a tree's keys
    if (props.tree !== null)
      rows.push(
        { what: 'Open the row, or go to its first row inside', keys: kt(T.right) },
        { what: 'Close the row, or go to the row it is in', keys: kt(T.left) },
        { what: T.expand_siblings.words, keys: kt(T.expand_siblings) },
        { what: T.collapse_all.words, keys: kt(T.collapse_all) },
        { what: 'Go to the next row starting with a letter', keys: 'a letter' },
      )
    if (props.selectable)
      rows.push(
        { what: T.select.words, keys: kt(T.select) },
        { what: 'Extend the selection', keys: kt(T.extend_up, T.extend_down) },
        { what: T.select_all.words, keys: kt(T.select_all) },
        { what: T.clear.words, keys: kt(T.clear) },
      )
    rows.push({ what: T.copy.words, keys: kt(T.copy) })
    if (props.focusFilter !== null) rows.push({ what: T.filter.words, keys: kt(T.filter) })
    if (k.hasMenu()) rows.push({ what: T.menu.words, keys: kt(T.menu) })
    for (const p of pageKeys.value) rows.push({ what: p.label, keys: chordText(p.key, apple) })
    return { name: props.keysTitle, rows }
  })

  async function copy(): Promise<void> {
    const plan = copyPlan(
      props.blocks,
      selection.selection.value,
      activeId.value,
      props.total,
      props.noun,
      props.nounOf ?? undefined,
    )
    if (plan === null) return
    const ok = await k.copyText(tsv(k.copyColumns(), plan.blocks))
    if (ok) showToast({ tone: 'info', title: plan.copied })
    else showToast({ tone: 'error', title: COPY_REFUSED })
  }
  function run(effect: RowEffect): void {
    const active = activeIndex.value
    const activeEntry = active === null ? undefined : props.blocks[active]
    const setSelection = selection.setSelection
    switch (effect.kind) {
      case 'move':
        activeLine.value = 0
        void focus.activate(effect.to)
        return
      case 'cell':
        void focus.activateCell(effect.to, effect.line, effect.col)
        return
      case 'header':
        void focus.activateHeader(effect.to)
        return
      case 'sort':
        k.sort.sortBy(activeHeader.value)
        return
      case 'edit':
        k.edit.startEdit(effect.text)
        return
      case 'posting':
        // S1058: ⌘E moves to the line's posting cell, then edits it
        if (active !== null)
          void focus.activateCell(active, effect.line, effect.col).then(() => {
            k.edit.startEdit(null)
          })
        return
      case 'extend': {
        activeLine.value = 0
        const from = activeEntry ?? props.blocks[0]
        const to = props.blocks[effect.to]
        if (from !== undefined && to !== undefined)
          setSelection(extend(selection.selection.value, order.value, from.id, to.id))
        void focus.activate(effect.to)
        return
      }
      case 'toggle':
        if (activeEntry !== undefined) setSelection(toggle(selection.selection.value, activeEntry.id))
        return
      case 'clear':
        setSelection(clear(selection.selection.value))
        return
      case 'open':
        if (activeEntry !== undefined) props.onOpen?.(activeEntry.block)
        return
      case 'copy':
        void copy()
        return
      case 'filter':
        props.focusFilter?.()
        return
      case 'menu':
        if (activeEntry !== undefined) void k.menu.openMenu(activeEntry.id)
        return
      case 'selectAll':
        setSelection(selectLoaded(selection.selection.value, order.value))
        return
      // S0313: a tree's keys
      case 'expand':
      case 'collapse':
        if (activeEntry !== undefined) props.tree?.setExpanded(activeEntry.id, effect.kind === 'expand')
        return
      case 'expandSiblings':
        if (activeEntry !== undefined) props.tree?.expandSiblings(activeEntry.id)
        return
      case 'collapseAll':
        props.tree?.collapseAll()
        return
      case 'find': {
        const tree = props.tree
        if (tree === null) return
        const to = nextMatch(
          props.blocks.map((b) => tree.name(b.id)),
          active,
          effect.text,
        )
        if (to !== null) void focus.activate(to)
        return
      }
    }
  }
  /** A page key for this press, if one matches (never while typing or composing). */
  function pageKeyFor(e: KeyboardEvent): PageKey<B> | undefined {
    if (e.isComposing || imeKey(e) || isTypingTarget(e.target)) return undefined
    return pageKeys.value.find((p) => matchesChord(p.key, e, apple))
  }
  /** The press is one of the shell's chords with no modifier (`?`, the key list; B.1.5: it works from the table). */
  function shellPlainKey(e: KeyboardEvent): boolean {
    if (pressIs(KEYS.shell.help, e, apple)) return true
    return (registry?.chords ?? []).some((c) => c.mod !== true && c.alt !== true && matchesChord(c, e, apple))
  }
  function onKeydown(e: KeyboardEvent): void {
    if (e.defaultPrevented) return
    // S1046: a page that takes Esc first (⌥U's search), never while typing or composing
    if (
      props.escapeFirst !== null &&
      !e.isComposing &&
      !imeKey(e) &&
      !isTypingTarget(e.target) &&
      pressIs(KEYS.table.clear, e, apple) &&
      props.escapeFirst()
    ) {
      e.preventDefault()
      return
    }
    const page = pageKeyFor(e)
    const effect = gridKey(
      {
        ...pressFacts(e),
        isComposing: e.isComposing || imeKey(e),
        inField: isTypingTarget(e.target),
        shellKey: shellPlainKey(e),
      },
      k.keyState(e),
      apple,
    )
    if (effect === null) {
      if (page === undefined) return
      e.preventDefault()
      const i = activeHeader.value === null ? activeIndex.value : null
      page.run({ block: i === null ? null : (props.blocks[i]?.block ?? null), selection: selection.selection.value })
      return
    }
    // ⌘C is left to the browser when the user selected text in the table (it copies that text), and when there is
    // nothing to copy.
    if (
      effect.kind === 'copy' &&
      (textSelectedIn(k.tableEl()) ||
        copyPlan(
          props.blocks,
          selection.selection.value,
          activeId.value,
          props.total,
          props.noun,
          props.nounOf ?? undefined,
        ) === null)
    )
      return
    e.preventDefault()
    run(effect)
  }
  return { onKeydown, copy }
}
