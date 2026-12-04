// The DataTable's key map (INV-33; A-transactions.md Part B, B.1.5; shared-layer §6 "DataTable (D7)"), pure: one key
// press's facts and the table's position in, the effect out (or null: the key is not the table's, and it passes on to
// the shell's listener untouched). Row mode only (S0223); cell mode's ← → and editing come with S0225, the header row
// as a stop with the sort headers (S0225).
//
// Row mode: ↑ ↓ the previous or next block; Home End and ⌘↑ ⌘↓ (Ctrl off Apple) the first or last loaded block;
// PageUp PageDown one screen; Shift+↑/↓ extend the selection; Space selects; ⌘A selects every loaded block (S0233,
// the header checkbox's keyboard path); Enter opens; ⌘C copies; `/` goes to the filter bar; `.` and Shift+F10 open the
// active row's ⋯ menu (S0233); Esc clears the selection. A key while typing in a field or during IME composition is never the table's,
// and neither is a key with a modifier the map does not use (⌥↓, ⌘Space, Ctrl+↓ on a Mac).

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

const clamp = (n: number, count: number) => Math.min(count - 1, Math.max(0, n))

export function gridKey(e: GridKeyFacts, s: RowState, apple: boolean): RowEffect | null {
  if (e.isComposing || e.inField || s.count === 0) return null
  const mod = apple ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey
  const otherMod = apple ? e.ctrlKey : e.metaKey
  if (e.altKey || otherMod) return null
  const from = s.active
  const step = (delta: number) => (from === null ? 0 : clamp(from + delta, s.count))

  if (mod) {
    if (e.shiftKey) return null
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
  if (e.key === '/') return s.canFilter ? { kind: 'filter' } : null
  if (e.key === '.') return s.canMenu && from !== null ? { kind: 'menu' } : null
  if (e.shiftKey) {
    if (e.key === 'F10') return s.canMenu && from !== null ? { kind: 'menu' } : null
    if (!s.selectable) return null
    if (e.key === 'ArrowUp') return { kind: 'extend', to: step(-1) }
    if (e.key === 'ArrowDown') return { kind: 'extend', to: step(1) }
    return null
  }
  switch (e.key) {
    case 'ArrowUp':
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
      return from === null || !s.canOpen ? null : { kind: 'open' }
    case 'Escape':
      return s.hasSelection ? { kind: 'clear' } : null
    default:
      return null
  }
}
