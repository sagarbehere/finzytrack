// [INV-33] [L9-15] The DataTable's row-mode key map (S0223; A-transactions.md Part B, B.1.5), pure: every key of the
// map at the first, a middle and the last block, on Apple and elsewhere; the keys that are never the table's (a field,
// IME composition, a modifier the map does not use, ← → in row mode) pass on untouched.
import { describe, expect, it } from 'vitest'

import { gridKey, type GridKeyFacts, type RowState } from '../../../../src/components/app/table/gridKeys'

const press = (key: string, more: Partial<GridKeyFacts> = {}): GridKeyFacts => ({
  key,
  code: '',
  metaKey: false,
  ctrlKey: false,
  altKey: false,
  shiftKey: false,
  isComposing: false,
  inField: false,
  ...more,
})
const at = (active: number | null, more: Partial<RowState> = {}): RowState => ({
  active,
  count: 10,
  page: 4,
  selectable: true,
  hasSelection: false,
  canFilter: true,
  canOpen: true,
  canMenu: true,
  ...more,
})
const row = (e: GridKeyFacts, s: RowState, apple = true) => gridKey(e, s, apple)

describe('row mode moves by block', () => {
  it('↑ and ↓ move one block and stop at the ends', () => {
    expect(row(press('ArrowDown'), at(3))).toEqual({ kind: 'move', to: 4 })
    expect(row(press('ArrowUp'), at(3))).toEqual({ kind: 'move', to: 2 })
    expect(row(press('ArrowUp'), at(0))).toEqual({ kind: 'move', to: 0 })
    expect(row(press('ArrowDown'), at(9))).toEqual({ kind: 'move', to: 9 })
  })
  it('with no active block, ↑ and ↓ start at the first', () => {
    expect(row(press('ArrowDown'), at(null))).toEqual({ kind: 'move', to: 0 })
    expect(row(press('ArrowUp'), at(null))).toEqual({ kind: 'move', to: 0 })
  })
  it('Home and End, and ⌘↑ ⌘↓ (Ctrl off Apple), go to the first and last loaded block', () => {
    expect(row(press('Home'), at(5))).toEqual({ kind: 'move', to: 0 })
    expect(row(press('End'), at(5))).toEqual({ kind: 'move', to: 9 })
    expect(row(press('ArrowUp', { metaKey: true }), at(5))).toEqual({ kind: 'move', to: 0 })
    expect(row(press('ArrowDown', { metaKey: true }), at(5))).toEqual({ kind: 'move', to: 9 })
    expect(row(press('ArrowDown', { ctrlKey: true }), at(5), false)).toEqual({ kind: 'move', to: 9 })
  })
  it('PageUp and PageDown move one screen, clamped', () => {
    expect(row(press('PageDown'), at(1))).toEqual({ kind: 'move', to: 5 })
    expect(row(press('PageDown'), at(8))).toEqual({ kind: 'move', to: 9 })
    expect(row(press('PageUp'), at(2))).toEqual({ kind: 'move', to: 0 })
    expect(row(press('PageDown'), at(1, { page: 0 }))).toEqual({ kind: 'move', to: 2 })
  })
})

describe('row mode selects, opens, copies and filters', () => {
  it('Space toggles the active block; Shift+↑/↓ extend', () => {
    expect(row(press(' '), at(2))).toEqual({ kind: 'toggle' })
    expect(row(press(' '), at(null))).toBeNull()
    expect(row(press('ArrowDown', { shiftKey: true }), at(2))).toEqual({ kind: 'extend', to: 3 })
    expect(row(press('ArrowUp', { shiftKey: true }), at(0))).toEqual({ kind: 'extend', to: 0 })
  })
  it('a table that selects nothing leaves Space and Shift+↑/↓ alone', () => {
    expect(row(press(' '), at(2, { selectable: false }))).toBeNull()
    expect(row(press('ArrowDown', { shiftKey: true }), at(2, { selectable: false }))).toBeNull()
  })
  it('Enter opens the active row when the page opens rows', () => {
    expect(row(press('Enter'), at(2))).toEqual({ kind: 'open' })
    expect(row(press('Enter'), at(2, { canOpen: false }))).toBeNull()
    expect(row(press('Enter'), at(null))).toBeNull()
  })
  it('⌘C copies on Apple, Ctrl+C elsewhere; by its place only on a non-Latin layout', () => {
    expect(row(press('c', { metaKey: true }), at(2))).toEqual({ kind: 'copy' })
    expect(row(press('c', { ctrlKey: true }), at(2), false)).toEqual({ kind: 'copy' })
    expect(row(press('с', { metaKey: true, code: 'KeyC' }), at(2))).toEqual({ kind: 'copy' }) // Cyrillic es
    expect(row(press('j', { metaKey: true, code: 'KeyC' }), at(2))).toBeNull() // Dvorak's ⌘J
  })
  it('Esc clears a selection, and is not the table’s when nothing is selected', () => {
    expect(row(press('Escape'), at(2, { hasSelection: true }))).toEqual({ kind: 'clear' })
    expect(row(press('Escape'), at(2))).toBeNull()
  })
  it('`/` goes to the filter bar when the page has one, with or without Shift', () => {
    expect(row(press('/'), at(2))).toEqual({ kind: 'filter' })
    expect(row(press('/', { shiftKey: true }), at(2))).toEqual({ kind: 'filter' })
    expect(row(press('/'), at(2, { canFilter: false }))).toBeNull()
  })
})

describe('must not pass: keys that are never the table’s', () => {
  it('← → in row mode', () => {
    expect(row(press('ArrowLeft'), at(2))).toBeNull()
    expect(row(press('ArrowRight'), at(2))).toBeNull()
  })
  it('a key from a field, or during IME composition', () => {
    expect(row(press('ArrowDown', { inField: true }), at(2))).toBeNull()
    expect(row(press(' ', { inField: true }), at(2))).toBeNull()
    expect(row(press('c', { metaKey: true, inField: true }), at(2))).toBeNull()
    expect(row(press('ArrowDown', { isComposing: true }), at(2))).toBeNull()
  })
  it('a modifier the map does not use', () => {
    expect(row(press('ArrowDown', { altKey: true }), at(2))).toBeNull()
    expect(row(press('ArrowDown', { ctrlKey: true }), at(2))).toBeNull() // Ctrl on a Mac
    expect(row(press('ArrowDown', { metaKey: true }), at(2), false)).toBeNull() // the Windows key elsewhere
    expect(row(press(' ', { metaKey: true }), at(2))).toBeNull()
    expect(row(press('ArrowDown', { metaKey: true, shiftKey: true }), at(2))).toBeNull()
    expect(row(press('c'), at(2))).toBeNull()
  })
  it('the shell’s chords (⌘1, ⌘K, ⌘R, ⌘O, ?) and letters', () => {
    for (const key of ['1', '7', 'k', 'r', 'o', ',', '[', ']'])
      expect(row(press(key, { metaKey: true }), at(2))).toBeNull()
    expect(row(press('?', { shiftKey: true }), at(2))).toBeNull()
    expect(row(press('t', { altKey: true }), at(2))).toBeNull()
    expect(row(press('a'), at(2))).toBeNull()
  })
  it('an empty table takes no key', () => {
    for (const key of ['ArrowDown', 'Home', ' ', 'Enter', '/'])
      expect(row(press(key), at(null, { count: 0 }))).toBeNull()
  })
})

describe('S0233: the ⋯ menu and select all loaded', () => {
  it('`.` and Shift+F10 open the active row’s menu (`.` with or without Shift: a layout may need it)', () => {
    expect(row(press('.'), at(2))).toEqual({ kind: 'menu' })
    expect(row(press('.', { shiftKey: true }), at(2))).toEqual({ kind: 'menu' })
    expect(row(press('F10', { shiftKey: true }), at(2))).toEqual({ kind: 'menu' })
  })
  it('⌘A (Ctrl+A off Apple) selects every loaded block, by the letter or, on a non-Latin layout, its place', () => {
    expect(row(press('a', { metaKey: true }), at(2))).toEqual({ kind: 'selectAll' })
    expect(row(press('a', { metaKey: true }), at(null))).toEqual({ kind: 'selectAll' })
    expect(row(press('a', { ctrlKey: true }), at(2), false)).toEqual({ kind: 'selectAll' })
    expect(row(press('ф', { metaKey: true, code: 'KeyA' }), at(2))).toEqual({ kind: 'selectAll' })
  })
})

describe('must not pass (S0233): the menu and select all where they are not the table’s', () => {
  it('`.` and Shift+F10 in a table with no row menu, or with no active block', () => {
    expect(row(press('.'), at(2, { canMenu: false }))).toBeNull()
    expect(row(press('F10', { shiftKey: true }), at(2, { canMenu: false }))).toBeNull()
    expect(row(press('.'), at(null))).toBeNull()
    expect(row(press('F10', { shiftKey: true }), at(null))).toBeNull()
  })
  it('`.` from a field, F10 without Shift, ⌘. and ⌥.', () => {
    expect(row(press('.', { inField: true }), at(2))).toBeNull()
    expect(row(press('F10'), at(2))).toBeNull()
    expect(row(press('.', { metaKey: true }), at(2))).toBeNull()
    expect(row(press('.', { altKey: true }), at(2))).toBeNull()
  })
  it('⌘A in a table that selects nothing, ⌘⇧A, Ctrl+A on a Mac, a bare a, and Dvorak’s ⌘A on QWERTY’s place', () => {
    expect(row(press('a', { metaKey: true }), at(2, { selectable: false }))).toBeNull()
    expect(row(press('a', { metaKey: true, shiftKey: true }), at(2))).toBeNull()
    expect(row(press('a', { ctrlKey: true }), at(2))).toBeNull()
    expect(row(press('a'), at(2))).toBeNull()
    expect(row(press('o', { metaKey: true, code: 'KeyA' }), at(2))).toBeNull()
  })
})
