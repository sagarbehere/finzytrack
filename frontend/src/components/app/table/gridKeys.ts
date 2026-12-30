// The DataTable's key map (INV-33; A-transactions.md Part B, B.1.5; shared-layer §6 "DataTable (D7)"), pure: one key
// press's facts and the table's position in, the effect out (or null: the key is not the table's, and it passes on to
// the shell's listener untouched). Row mode (S0223, S0233); the header row as a stop and cell mode (S0237).
//
// Row mode: ↑ ↓ the previous or next block; Home End and ⌘↑ ⌘↓ (Ctrl off Apple) the first or last loaded block;
// PageUp PageDown one screen; Shift+↑/↓ extend the selection; Space selects; ⌘A selects every loaded block (S0233,
// the header checkbox's keyboard path); Enter opens; ⌘C copies; ⌘F goes to the filter bar; Shift+F10 opens the
// active row's ⋯ menu (S0233); Esc clears the selection. A key while typing in a field or during IME composition is
// never the table's, and neither is a key with a modifier the map does not use (⌥↓, ⌘Space, Ctrl+↓ on a Mac).
//
// S0237, both modes: ↑ on the first row reaches the header row when a column is sortable (the active column's header
// when it is sortable, else the sorted one's, else the first sortable); there ← → Home End move among the sortable
// headers, Enter sorts (again reverses: `nextSort`), ↓ returns to the first row; ⌘A, ⌘C, ⌘F and Esc keep their meaning.
// Cell mode: ← → the previous or next visible column; ↑ ↓ by line in a line column and by block in a block column
// (into a line column from a block column, the first line: v0.3's 8.2-8.6); Home End the row's first or last column;
// ⌘↑ ⌘↓ the first or last row; PageUp PageDown a screen of blocks; Enter and F2 edit an editable cell, and so does
// every typed character, replacing its text (owner, 2026-12-04: "Typing always edits; the shortcuts move to ⌥+letter
// everywhere on the grid"): the page's letter shortcuts are ⌥+letter (`keyGroups.ts`); the shell's own plain chord
// (`?`, the key list) types into an editable cell and passes on to the shell from any other (S1046, R2-D1, which
// replaces S0237 verifier V1's rule; ⌘/ lists the keys from anywhere). A key that belongs to an IME composition
// (`isComposing`, or WebKit's keyCode 229) is never the table's.
// In an editor, `editorKey`: Enter keeps and moves down, Tab right, Shift+Tab left, Esc cancels.
// S1055 (A-transactions TS15): ⌫ on an editable cell clears it and starts editing it, empty (R2-D27; ⌘⌫ is Delete,
// TS19). In an editor, ⌘F (Ctrl+F elsewhere) keeps the edit and goes to the filter bar (R2-D1: ⌘K, ⌘R and ⌘/ are the
// shell's from a field already; every other ⌘-key stays in the field, on its text). `editorMove`: where an exit moves;
// Tab in the last column goes to the next row's first editable cell (R2-D39): the grid draws a transaction's own
// cells across its postings, so the next row is the next posting line (its first editable posting cell) and, after the
// last line, the next transaction (its first editable cell), as v0.3's browser order went (8.11); on the last loaded
// row the edit is kept and the cell stays.
// S1058 (A-transactions TS16): ⌘E in cell mode opens the posting editor (the column whose editor is `posting`) on the
// active line, from any cell of it; nothing in row mode or in a table without one.
// S0295 (ADR-0075): the keys are the key registry's table and editor actions (`KEYS.table`, `KEYS.editor`): `gridKey`
// asks the registry which action a press is (or which character it types) and `gridEffect` says what that action does
// at the table's position; no key is compared here.
// S0313, a tree's keys (row mode with `tree`; A-accounts.md "Keyboard maps", WAI-ARIA treegrid): → opens a closed row,
// or on an open row goes to its first child (the next row), nothing on a leaf; ← closes an open row, or goes to its
// parent, nothing on a root that is closed or a leaf; `*` opens the row's siblings; ⇧← closes every row; a typed
// character (not Space or the shell's `?`; S1027: `/` and `.` are typed now) is type-ahead (`find`), since a read-only
// tree's letters do not type (conventions §5, JA-37).
import { KEYS } from '../keyActions'
import { actionFor, typedCharacter, type KeyAction } from '../keyGroups'

export interface GridKeyFacts {
  key: string
  /** The key's place on the keyboard (`KeyC`): ⌘C is read by its place on a non-Latin layout. */
  code: string
  metaKey: boolean
  ctrlKey: boolean
  altKey: boolean
  shiftKey: boolean
  isComposing: boolean
  /** The key came from a field the user types in (`isTypingTarget`). */
  inField: boolean
  /** The press is one of the shell's plain chords (`?`): it reaches the shell and never starts an edit (S0237 V1). */
  shellKey?: boolean
}

/** A cell-mode table's visible column, as the key map needs it. */
interface CellColumn {
  readonly scope: 'block' | 'line'
  readonly editable: boolean
  /** S1058: the column's editor is the posting editor (⌘E opens it on the active line). */
  readonly posting?: boolean
}

/** Where the active cell is in cell mode (S0237). */
export interface CellState {
  /** The active line in the active block (0 in a block column). */
  line: number
  /** The active column's index among the visible columns. */
  col: number
  columns: readonly CellColumn[]
  /** How many lines block `index` draws (at least 1). */
  lines(index: number): number
}

export interface RowState {
  /** The active block's index among the loaded blocks, or null when no block is active. */
  active: number | null
  /** How many blocks are loaded. */
  count: number
  /** How many blocks one screen holds (PageUp, PageDown); at least 1. */
  page: number
  /** Blocks can be selected (Space, Shift+↑/↓); otherwise those keys are not the table's. */
  selectable: boolean
  /** Something is selected (Esc clears it; otherwise Esc is not the table's). */
  hasSelection: boolean
  /** The page has a filter bar for ⌘F. */
  canFilter: boolean
  /** The page opens a row on Enter. */
  canOpen: boolean
  /** The page gives rows a ⋯ menu (Shift+F10). */
  canMenu: boolean
  /** The visible columns' indexes whose headers sort (S0237), in order; none: the header row is no stop. */
  sortable?: readonly number[]
  /** The sorted header's place in `sortable`, if it is one of them. */
  sorted?: number | null
  /** The active header's place in `sortable` while focus is in the header row. */
  header?: number | null
  /** Cell mode's active cell (S0237); absent in row mode. */
  cell?: CellState | null
  /** S0313: the active row of a tree: whether it is expanded (null: a leaf) and its parent's index among the loaded
   * blocks (null: a root, or its parent not shown). Absent without a tree. */
  tree?: TreeKeyState | null
}

export interface TreeKeyState {
  readonly expanded: boolean | null
  readonly parent: number | null
}

export type RowEffect =
  | { kind: 'move'; to: number }
  | { kind: 'extend'; to: number }
  | { kind: 'toggle' }
  | { kind: 'clear' }
  | { kind: 'open' }
  | { kind: 'copy' }
  | { kind: 'filter' }
  | { kind: 'menu' }
  | { kind: 'selectAll' }
  | { kind: 'header'; to: number }
  | { kind: 'sort' }
  | { kind: 'cell'; to: number; line: number; col: number }
  | { kind: 'edit'; text: string | null }
  | { kind: 'posting'; line: number; col: number }
  | { kind: 'expand' }
  | { kind: 'collapse' }
  | { kind: 'expandSiblings' }
  | { kind: 'collapseAll' }
  | { kind: 'find'; text: string }

/** The next sort a press on a header asks for: a new key starts in its column's `first` direction (ascending unless
 * the column says otherwise; S1045 V6: Amount starts largest first); the same key again reverses. */
export interface SortState {
  readonly key: string
  readonly direction: 'asc' | 'desc'
}
export function nextSort(current: SortState | null, key: string, first: 'asc' | 'desc' = 'asc'): SortState {
  if (current?.key !== key) return { key, direction: first }
  return { key, direction: current.direction === 'asc' ? 'desc' : 'asc' }
}

/** The editor's own keys (S0237; B.1.5 "In an editor"; S1066: the page's save keys it is given): null for every other key, which stays in the editor. The
 * moving keys take no ⌘ or Ctrl; ⌘F (S1055) is the table's filter chord on the platform. `keep` is no key: a picker's
 * pick by pointer keeps the edit where it is (S1055). */
export type EditorExit = 'down' | 'right' | 'left' | 'cancel' | 'filter' | 'keep' | 'save'
const E = KEYS.editor
const EXITS: readonly (readonly [KeyAction, EditorExit])[] = [
  [E.down, 'down'],
  [E.right, 'right'],
  [E.left, 'left'],
  [E.cancel, 'cancel'],
]
export function editorKey(e: GridKeyFacts, apple = true, save: readonly KeyAction[] = []): EditorExit | null {
  if (e.isComposing) return null
  if (actionFor(e, [KEYS.table.filter], apple) !== null) return 'filter'
  // S1066 (R2-T8, R2-D1): the page's save keys, which the table is given (`saveActions`): keep the edit, then save
  if (save.length > 0 && actionFor(e, save, apple) !== null) return 'save'
  const found = actionFor(
    e,
    EXITS.map(([a]) => a),
    true,
  )
  return EXITS.find(([a]) => a === found)?.[1] ?? null
}

/** Where an editor's exit moves the active cell (S0237; S1055, R2-D39): Enter down, Shift+Tab left, Tab right, and
 * Tab in the last column to the next row's first editable cell (the module's comment); null when no block is active. */
export function editorMove(exit: 'down' | 'right' | 'left', s: RowState): RowEffect | null {
  const cell = s.cell ?? null
  const from = s.active
  const last = cell === null ? -1 : cell.columns.length - 1
  if (exit !== 'right' || cell === null || from === null || cell.col < last)
    return gridEffect(exit === 'down' ? T.down : exit === 'right' ? T.right : T.left, null, s)
  const firstEditable = (scope?: 'line') =>
    cell.columns.findIndex((c) => c.editable && (scope === undefined || c.scope === scope))
  const stay: RowEffect = { kind: 'cell', to: from, line: cell.line, col: cell.col }
  const lineCol = firstEditable('line')
  if (scopeOf(cell, cell.col) === 'line' && cell.line < cell.lines(from) - 1 && lineCol >= 0)
    return { kind: 'cell', to: from, line: cell.line + 1, col: lineCol }
  const first = firstEditable()
  if (from + 1 >= s.count || first < 0) return stay
  return { kind: 'cell', to: from + 1, line: 0, col: first }
}

const clamp = (n: number, count: number) => Math.min(count - 1, Math.max(0, n))

const T = KEYS.table
const TABLE_ACTIONS: readonly KeyAction[] = Object.values(T)

export function gridKey(e: GridKeyFacts, s: RowState, apple: boolean): RowEffect | null {
  if (e.isComposing || e.inField) return null
  // a typed character edits the active cell, replacing its text (S0237); the shell's `?` passes on, except on an
  // editable cell, where it types (S1046, A-transactions R2-D1: `?` lists the keys only off an editable cell; ⌘/ does
  // everywhere)
  const cell = s.cell ?? null
  const onEditable = cell !== null && s.active !== null && editable(cell)
  const typed = e.shellKey === true && !onEditable ? null : typedCharacter(e)
  return gridEffect(actionFor(e, TABLE_ACTIONS, apple), typed, s)
}

/** What table action `a` (or the typed character `typed`) does at the table's position `s`; null: nothing, and the key
 * passes on. The editor's exits run it with the move they ask for (Enter down, Tab right, Shift+Tab left). */
function gridEffect(a: KeyAction | null, typed: string | null, s: RowState): RowEffect | null {
  const sortable = s.sortable ?? []
  const header = s.header ?? null
  if (header !== null && sortable.length > 0) return headerEffect(a, s, header, sortable.length - 1)
  if (s.count === 0) return null
  const from = s.active
  const step = (delta: number) => (from === null ? 0 : clamp(from + delta, s.count))
  const cell = s.cell ?? null

  if (a === T.first_row || a === T.last_row) {
    const top = a === T.first_row
    if (cell !== null && from !== null) {
      const to = top ? 0 : s.count - 1
      return { kind: 'cell', to, line: top ? 0 : lastLine(cell, cell.col, to), col: cell.col }
    }
    return { kind: 'move', to: top ? 0 : s.count - 1 }
  }
  if (a === T.copy) return { kind: 'copy' }
  if (a === T.select_all) return s.selectable ? { kind: 'selectAll' } : null
  // ⌘F goes to the filter bar and Shift+F10 opens the row's menu (S1027: `/` and `.` retired, JA-24)
  if (a === T.filter && s.canFilter) return { kind: 'filter' }
  if (a === T.menu && s.canMenu && from !== null) return { kind: 'menu' }
  if (cell !== null && from !== null && typed !== null) return editable(cell) ? { kind: 'edit', text: typed } : null
  if (a === T.filter || a === T.menu) return null
  const tree = s.tree ?? null
  if (tree !== null && cell === null) {
    const moved = treeEffect(a, typed, tree, from, s.count)
    if (moved !== undefined) return moved
  }
  if (a === T.extend_up || a === T.extend_down) {
    if (!s.selectable) return null
    return { kind: 'extend', to: step(a === T.extend_up ? -1 : 1) }
  }
  if (cell !== null && from !== null) {
    const moved = cellEffect(a, s, cell, from, sortable)
    if (moved !== undefined) return moved
  }
  switch (a) {
    case T.up:
      if (from === 0 && sortable.length > 0) return { kind: 'header', to: s.sorted ?? 0 }
      return { kind: 'move', to: step(-1) }
    case T.down:
      return { kind: 'move', to: step(1) }
    case T.home:
      return { kind: 'move', to: 0 }
    case T.end:
      return { kind: 'move', to: s.count - 1 }
    case T.page_up:
      return { kind: 'move', to: step(-Math.max(1, s.page)) }
    case T.page_down:
      return { kind: 'move', to: step(Math.max(1, s.page)) }
    case T.select:
      return from === null || !s.selectable ? null : { kind: 'toggle' }
    case T.enter:
      if (cell !== null) return null
      return from === null || !s.canOpen ? null : { kind: 'open' }
    case T.clear:
      return s.hasSelection ? { kind: 'clear' } : null
    default:
      return null
  }
}

/** A tree's keys (S0313); undefined for an action that is not a tree key. */
function treeEffect(
  a: KeyAction | null,
  typed: string | null,
  tree: TreeKeyState,
  from: number | null,
  count: number,
): RowEffect | null | undefined {
  if (a === T.expand_siblings) return from === null ? null : { kind: 'expandSiblings' }
  if (a === T.collapse_all) return { kind: 'collapseAll' }
  if (a === T.right) {
    if (from === null || tree.expanded === null) return null
    return tree.expanded ? { kind: 'move', to: clamp(from + 1, count) } : { kind: 'expand' }
  }
  if (a === T.left) {
    if (from === null) return null
    if (tree.expanded === true) return { kind: 'collapse' }
    return tree.parent === null ? null : { kind: 'move', to: tree.parent }
  }
  if (a === null && typed !== null) return { kind: 'find', text: typed }
  return undefined
}

const editable = (cell: CellState) => cell.columns[cell.col]?.editable === true
const scopeOf = (cell: CellState, col: number) => cell.columns[col]?.scope ?? 'block'
/** The last line of block `index` in column `col` (0 in a block column). */
const lastLine = (cell: CellState, col: number, index: number) =>
  scopeOf(cell, col) === 'line' ? Math.max(1, cell.lines(index)) - 1 : 0

/** The line to land on in column `to` of the same block: a line column keeps a line column's line (8.6: from a block
 * column, the first line); a block column is its first line. */
function lineInto(cell: CellState, to: number): number {
  return scopeOf(cell, to) === 'line' && scopeOf(cell, cell.col) === 'line' ? cell.line : 0
}

/** Cell mode's moves and edits; undefined for an action that is the same in both modes. */
function cellEffect(
  a: KeyAction | null,
  s: RowState,
  cell: CellState,
  from: number,
  sortable: readonly number[],
): RowEffect | null | undefined {
  const last = cell.columns.length - 1
  const at = (to: number, line: number, col: number): RowEffect => ({ kind: 'cell', to, line, col })
  const across = (col: number) => at(from, lineInto(cell, col), col)
  const lineCol = scopeOf(cell, cell.col) === 'line'
  switch (a) {
    case T.left:
      return across(Math.max(0, cell.col - 1))
    case T.right:
      return across(Math.min(last, cell.col + 1))
    case T.home:
      return across(0)
    case T.end:
      return across(last)
    case T.down:
      if (lineCol && cell.line < cell.lines(from) - 1) return at(from, cell.line + 1, cell.col)
      return at(Math.min(s.count - 1, from + 1), from + 1 < s.count ? 0 : cell.line, cell.col)
    case T.up:
      if (lineCol && cell.line > 0) return at(from, cell.line - 1, cell.col)
      if (from === 0) {
        if (sortable.length === 0) return at(0, cell.line, cell.col)
        const own = sortable.indexOf(cell.col)
        return { kind: 'header', to: own >= 0 ? own : (s.sorted ?? 0) }
      }
      return at(from - 1, lastLine(cell, cell.col, from - 1), cell.col)
    case T.page_up:
      return at(clamp(from - Math.max(1, s.page), s.count), 0, cell.col)
    case T.page_down:
      return at(clamp(from + Math.max(1, s.page), s.count), 0, cell.col)
    case T.enter:
    case T.edit:
      return editable(cell) ? { kind: 'edit', text: null } : null
    case T.clear_cell:
      return editable(cell) ? { kind: 'edit', text: '' } : null
    case T.posting: {
      // S1058 (TS16): ⌘E opens the line's posting editor, from any cell of the line (a block column: its first line)
      const col = cell.columns.findIndex((c) => c.posting === true)
      return col < 0 ? null : { kind: 'posting', line: lineCol ? cell.line : 0, col }
    }
    default:
      return undefined
  }
}

/** The header row's keys (S0237): ← → Home End among the sortable headers, Enter sorts, ↓ back to the first row. */
function headerEffect(a: KeyAction | null, s: RowState, header: number, last: number): RowEffect | null {
  switch (a) {
    case T.copy:
      return { kind: 'copy' }
    case T.select_all:
      return s.selectable ? { kind: 'selectAll' } : null
    case T.filter:
      return s.canFilter ? { kind: 'filter' } : null
    case T.left:
      return { kind: 'header', to: Math.max(0, header - 1) }
    case T.right:
      return { kind: 'header', to: Math.min(last, header + 1) }
    case T.home:
      return { kind: 'header', to: 0 }
    case T.end:
      return { kind: 'header', to: last }
    case T.enter:
      return { kind: 'sort' }
    case T.down: {
      if (s.count === 0) return null
      const col = (s.sortable ?? [])[header] ?? 0
      return s.cell === null || s.cell === undefined ? { kind: 'move', to: 0 } : { kind: 'cell', to: 0, line: 0, col }
    }
    case T.clear:
      return s.hasSelection ? { kind: 'clear' } : null
    default:
      return null
  }
}
