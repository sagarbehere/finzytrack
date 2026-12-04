// The DataTable's key map (INV-33; A-transactions.md Part B, B.1.5; shared-layer §6 "DataTable (D7)"), pure: one key
// press's facts and the table's position in, the effect out (or null: the key is not the table's, and it passes on to
// the shell's listener untouched). Row mode (S0223, S0233); the header row as a stop and cell mode (S0237).
//
// Row mode: ↑ ↓ the previous or next block; Home End and ⌘↑ ⌘↓ (Ctrl off Apple) the first or last loaded block;
// PageUp PageDown one screen; Shift+↑/↓ extend the selection; Space selects; ⌘A selects every loaded block (S0233,
// the header checkbox's keyboard path); Enter opens; ⌘C copies; `/` goes to the filter bar; `.` and Shift+F10 open the
// active row's ⋯ menu (S0233); Esc clears the selection. A key while typing in a field or during IME composition is never the table's,
// and neither is a key with a modifier the map does not use (⌥↓, ⌘Space, Ctrl+↓ on a Mac).
//
// S0237, both modes: ↑ on the first row reaches the header row when a column is sortable (the active column's header
// when it is sortable, else the sorted one's, else the first sortable); there ← → Home End move among the sortable
// headers, Enter sorts (again reverses: `nextSort`), ↓ returns to the first row; ⌘A, ⌘C, `/` and Esc keep their meaning.
// Cell mode: ← → the previous or next visible column; ↑ ↓ by line in a line column and by block in a block column
// (into a line column from a block column, the first line: v0.3's 8.2-8.6); Home End the row's first or last column;
// ⌘↑ ⌘↓ the first or last row; PageUp PageDown a screen of blocks; Enter and F2 edit an editable cell, and so does
// every typed character, replacing its text (owner, 2026-12-04: "Typing always edits; the shortcuts move to ⌥+letter
// everywhere on the grid"): the page's letter shortcuts are ⌥+letter (`keyGroups.ts`), and only the shell's own plain
// chord (`?`, the key list) is not typed into a cell (S0237 verifier V1). A key that belongs to an IME composition
// (`isComposing`, or WebKit's keyCode 229) is never the table's.
// In an editor, `editorKey`: Enter keeps and moves down, Tab right, Shift+Tab left, Esc cancels.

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
  /** The page has a filter bar for `/`. */
  canFilter: boolean
  /** The page opens a row on Enter. */
  canOpen: boolean
  /** The page gives rows a ⋯ menu (`.`, Shift+F10). */
  canMenu: boolean
  /** The visible columns' indexes whose headers sort (S0237), in order; none: the header row is no stop. */
  sortable?: readonly number[]
  /** The sorted header's place in `sortable`, if it is one of them. */
  sorted?: number | null
  /** The active header's place in `sortable` while focus is in the header row. */
  header?: number | null
  /** Cell mode's active cell (S0237); absent in row mode. */
  cell?: CellState | null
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

/** The next sort a press on a header asks for: a new key starts ascending; the same key again reverses. */
export interface SortState {
  readonly key: string
  readonly direction: 'asc' | 'desc'
}
export function nextSort(current: SortState | null, key: string): SortState {
  if (current?.key !== key) return { key, direction: 'asc' }
  return { key, direction: current.direction === 'asc' ? 'desc' : 'asc' }
}

/** The editor's own keys (S0237; B.1.5 "In an editor"): null for every other key, which stays in the editor. */
export type EditorExit = 'down' | 'right' | 'left' | 'cancel'
export function editorKey(e: GridKeyFacts): EditorExit | null {
  if (e.isComposing || e.metaKey || e.ctrlKey || e.altKey) return null
  if (e.key === 'Tab') return e.shiftKey ? 'left' : 'right'
  if (e.shiftKey) return null
  if (e.key === 'Enter') return 'down'
  if (e.key === 'Escape') return 'cancel'
  return null
}

const clamp = (n: number, count: number) => Math.min(count - 1, Math.max(0, n))

export function gridKey(e: GridKeyFacts, s: RowState, apple: boolean): RowEffect | null {
  if (e.isComposing || e.inField) return null
  const mod = apple ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey
  const otherMod = apple ? e.ctrlKey : e.metaKey
  if (e.altKey || otherMod) return null
  const sortable = s.sortable ?? []
  const header = s.header ?? null
  if (header !== null && sortable.length > 0) return headerKey(e, s, mod, header, sortable.length - 1)
  if (s.count === 0) return null
  const from = s.active
  const step = (delta: number) => (from === null ? 0 : clamp(from + delta, s.count))
  const cell = s.cell ?? null

  if (mod) {
    if (e.shiftKey) return null
    if (cell !== null && from !== null && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) {
      const to = e.key === 'ArrowUp' ? 0 : s.count - 1
      return { kind: 'cell', to, line: e.key === 'ArrowUp' ? 0 : lastLine(cell, cell.col, to), col: cell.col }
    }
    if (e.key === 'ArrowUp') return { kind: 'move', to: 0 }
    if (e.key === 'ArrowDown') return { kind: 'move', to: s.count - 1 }
    // By the letter; by its place only when the layout's key is not a Latin letter (Cyrillic, Greek), so Dvorak's ⌘J,
    // on the place of QWERTY's C, does not copy.
    const letter = e.key.toLowerCase()
    const latin = /^[a-z]$/.test(letter)
    if (letter === 'c' || (!latin && e.code === 'KeyC')) return { kind: 'copy' }
    if (letter === 'a' || (!latin && e.code === 'KeyA')) return s.selectable ? { kind: 'selectAll' } : null
    return null
  }
  // `/` is Shift+7 on some layouts (German), and `.` is shifted on others (French), so their Shift is not read.
  if (e.key === '/' && s.canFilter) return { kind: 'filter' }
  if (e.key === '.' && s.canMenu && from !== null) return { kind: 'menu' }
  // A typed character edits the active cell, replacing its text (S0237); the shell's `?` passes on.
  if (cell !== null && from !== null && typed(e) && e.shellKey !== true)
    return editable(cell) ? { kind: 'edit', text: e.key } : null
  if (e.key === '/' || e.key === '.') return null
  if (e.shiftKey) {
    if (e.key === 'F10') return s.canMenu && from !== null ? { kind: 'menu' } : null
    if (!s.selectable) return null
    if (e.key === 'ArrowUp') return { kind: 'extend', to: step(-1) }
    if (e.key === 'ArrowDown') return { kind: 'extend', to: step(1) }
    return null
  }
  if (cell !== null && from !== null) {
    const moved = cellKey(e.key, s, cell, from, sortable)
    if (moved !== undefined) return moved
  }
  switch (e.key) {
    case 'ArrowUp':
      if (from === 0 && sortable.length > 0) return { kind: 'header', to: s.sorted ?? 0 }
      return { kind: 'move', to: step(-1) }
    case 'ArrowDown':
      return { kind: 'move', to: step(1) }
    case 'Home':
      return { kind: 'move', to: 0 }
    case 'End':
      return { kind: 'move', to: s.count - 1 }
    case 'PageUp':
      return { kind: 'move', to: step(-Math.max(1, s.page)) }
    case 'PageDown':
      return { kind: 'move', to: step(Math.max(1, s.page)) }
    case ' ':
      return from === null || !s.selectable ? null : { kind: 'toggle' }
    case 'Enter':
      if (cell !== null) return null
      return from === null || !s.canOpen ? null : { kind: 'open' }
    case 'Escape':
      return s.hasSelection ? { kind: 'clear' } : null
    default:
      return null
  }
}

/** A printable character the user typed: not Space, and not a named key (`Dead`, `F2`, `Enter`, `Unidentified`: every
 * named key is two or more ASCII letters and digits; a typed character, an emoji included, never is). */
function typed(e: GridKeyFacts): boolean {
  return e.key !== '' && e.key !== ' ' && !/^[A-Za-z][A-Za-z0-9]+$/.test(e.key)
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

/** Cell mode's moves and edits; undefined for a key that is the same in both modes. */
function cellKey(
  key: string,
  s: RowState,
  cell: CellState,
  from: number,
  sortable: readonly number[],
): RowEffect | null | undefined {
  const last = cell.columns.length - 1
  const at = (to: number, line: number, col: number): RowEffect => ({ kind: 'cell', to, line, col })
  const across = (col: number) => at(from, lineInto(cell, col), col)
  const lineCol = scopeOf(cell, cell.col) === 'line'
  switch (key) {
    case 'ArrowLeft':
      return across(Math.max(0, cell.col - 1))
    case 'ArrowRight':
      return across(Math.min(last, cell.col + 1))
    case 'Home':
      return across(0)
    case 'End':
      return across(last)
    case 'ArrowDown':
      if (lineCol && cell.line < cell.lines(from) - 1) return at(from, cell.line + 1, cell.col)
      return at(Math.min(s.count - 1, from + 1), from + 1 < s.count ? 0 : cell.line, cell.col)
    case 'ArrowUp':
      if (lineCol && cell.line > 0) return at(from, cell.line - 1, cell.col)
      if (from === 0) {
        if (sortable.length === 0) return at(0, cell.line, cell.col)
        const own = sortable.indexOf(cell.col)
        return { kind: 'header', to: own >= 0 ? own : (s.sorted ?? 0) }
      }
      return at(from - 1, lastLine(cell, cell.col, from - 1), cell.col)
    case 'PageUp':
      return at(clamp(from - Math.max(1, s.page), s.count), 0, cell.col)
    case 'PageDown':
      return at(clamp(from + Math.max(1, s.page), s.count), 0, cell.col)
    case 'Enter':
    case 'F2':
      return editable(cell) ? { kind: 'edit', text: null } : null
    default:
      return undefined
  }
}

/** The header row's keys (S0237): ← → Home End among the sortable headers, Enter sorts, ↓ back to the first row. */
function headerKey(e: GridKeyFacts, s: RowState, mod: boolean, header: number, last: number): RowEffect | null {
  if (mod) {
    if (e.shiftKey) return null
    const letter = e.key.toLowerCase()
    const latin = /^[a-z]$/.test(letter)
    if (letter === 'c' || (!latin && e.code === 'KeyC')) return { kind: 'copy' }
    if (letter === 'a' || (!latin && e.code === 'KeyA')) return s.selectable ? { kind: 'selectAll' } : null
    return null
  }
  if (e.key === '/') return s.canFilter ? { kind: 'filter' } : null
  if (e.shiftKey) return null
  switch (e.key) {
    case 'ArrowLeft':
      return { kind: 'header', to: Math.max(0, header - 1) }
    case 'ArrowRight':
      return { kind: 'header', to: Math.min(last, header + 1) }
    case 'Home':
      return { kind: 'header', to: 0 }
    case 'End':
      return { kind: 'header', to: last }
    case 'Enter':
      return { kind: 'sort' }
    case 'ArrowDown': {
      if (s.count === 0) return null
      const col = (s.sortable ?? [])[header] ?? 0
      return s.cell === null || s.cell === undefined ? { kind: 'move', to: 0 } : { kind: 'cell', to: 0, line: 0, col }
    }
    case 'Escape':
      return s.hasSelection ? { kind: 'clear' } : null
    default:
      return null
  }
}
