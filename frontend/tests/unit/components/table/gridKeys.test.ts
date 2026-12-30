// [INV-33] [L9-15] The DataTable's row-mode key map (S0223; A-transactions.md Part B, B.1.5), pure: every key of the
// map at the first, a middle and the last block, on Apple and elsewhere; the keys that are never the table's (a field,
// IME composition, a modifier the map does not use, ← → in row mode) pass on untouched.
import { describe, expect, it } from 'vitest'

import {
  editorKey,
  editorMove,
  gridKey,
  nextSort,
  type GridKeyFacts,
  type RowState,
} from '../../../../src/components/app/table/gridKeys'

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
  it('⌘F (Ctrl+F off Apple) goes to the filter bar when the page has one (S1027: `/` is retired, JA-24)', () => {
    expect(row(press('f', { metaKey: true }), at(2))).toEqual({ kind: 'filter' })
    expect(row(press('f', { ctrlKey: true }), at(2), false)).toEqual({ kind: 'filter' })
    expect(row(press('f', { metaKey: true }), at(2, { canFilter: false }))).toBeNull()
    // must not pass: the retired `/` still goes there
    expect(row(press('/'), at(2))).toBeNull()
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
  it('Shift+F10 opens the active row’s menu (S1027: `.` is retired, JA-24)', () => {
    expect(row(press('F10', { shiftKey: true }), at(2))).toEqual({ kind: 'menu' })
    // must not pass: the retired `.` still opens it
    expect(row(press('.'), at(2))).toBeNull()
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

// --- S0237: the header row as a stop, cell mode, the editor's keys, the next sort ------------------------------------

/** The columns of a cell-mode table: the checkbox, Date and Payee (block), Account and Amount (line), Currency (line,
 * not editable); Date, Payee and Amount are sortable. Block 1 (and 4, 7) has three lines, the others two. */
const COLS = [
  { scope: 'block', editable: false },
  { scope: 'block', editable: true },
  { scope: 'block', editable: true },
  { scope: 'line', editable: true },
  { scope: 'line', editable: true },
  { scope: 'line', editable: false },
] as const
const SORTABLE = [1, 2, 4]
const linesOf = (i: number) => (i % 3 === 1 ? 3 : 2)
const cellAt = (active: number | null, line: number, col: number, more: Partial<RowState> = {}): RowState =>
  at(active, { cell: { line, col, columns: COLS, lines: linesOf }, sortable: SORTABLE, ...more })
const inHeader = (header: number, more: Partial<RowState> = {}): RowState =>
  at(2, { sortable: SORTABLE, header, ...more })

describe('S0237: ↑ on the first row reaches the header row (B.1.5)', () => {
  it('row mode: ↑ on the first block goes to the sorted header, else the first sortable one', () => {
    expect(row(press('ArrowUp'), at(0, { sortable: SORTABLE }))).toEqual({ kind: 'header', to: 0 })
    expect(row(press('ArrowUp'), at(0, { sortable: SORTABLE, sorted: 2 }))).toEqual({ kind: 'header', to: 2 })
    expect(row(press('ArrowUp'), at(3, { sortable: SORTABLE }))).toEqual({ kind: 'move', to: 2 })
  })
  it('cell mode: from the first line of the first block, the header of the active column when it is sortable', () => {
    expect(row(press('ArrowUp'), cellAt(0, 0, 4))).toEqual({ kind: 'header', to: 2 })
    expect(row(press('ArrowUp'), cellAt(0, 0, 2))).toEqual({ kind: 'header', to: 1 })
    expect(row(press('ArrowUp'), cellAt(0, 0, 3, { sorted: 1 }))).toEqual({ kind: 'header', to: 1 })
    expect(row(press('ArrowUp'), cellAt(0, 0, 5))).toEqual({ kind: 'header', to: 0 })
    // a line below the first stays in the block
    expect(row(press('ArrowUp'), cellAt(0, 1, 3))).toEqual({ kind: 'cell', to: 0, line: 0, col: 3 })
  })
  it('must not pass: a table with no sortable column has no header stop; ↑ on the first row stays', () => {
    expect(row(press('ArrowUp'), at(0))).toEqual({ kind: 'move', to: 0 })
    expect(row(press('ArrowUp'), at(0, { sortable: [] }))).toEqual({ kind: 'move', to: 0 })
    expect(row(press('ArrowUp'), cellAt(0, 0, 3, { sortable: [] }))).toEqual({ kind: 'cell', to: 0, line: 0, col: 3 })
  })
})

describe('S0237: in the header row', () => {
  it('← → Home End move among the sortable headers, clamped', () => {
    expect(row(press('ArrowRight'), inHeader(0))).toEqual({ kind: 'header', to: 1 })
    expect(row(press('ArrowRight'), inHeader(2))).toEqual({ kind: 'header', to: 2 })
    expect(row(press('ArrowLeft'), inHeader(1))).toEqual({ kind: 'header', to: 0 })
    expect(row(press('ArrowLeft'), inHeader(0))).toEqual({ kind: 'header', to: 0 })
    expect(row(press('Home'), inHeader(2))).toEqual({ kind: 'header', to: 0 })
    expect(row(press('End'), inHeader(0))).toEqual({ kind: 'header', to: 2 })
  })
  it('Enter sorts; ↓ returns to the first row (cell mode: in that header’s column)', () => {
    expect(row(press('Enter'), inHeader(1))).toEqual({ kind: 'sort' })
    expect(row(press('ArrowDown'), inHeader(1))).toEqual({ kind: 'move', to: 0 })
    expect(row(press('ArrowDown'), cellAt(2, 0, 3, { header: 2 }))).toEqual({ kind: 'cell', to: 0, line: 0, col: 4 })
  })
  it('⌘A, ⌘C, ⌘F and Esc keep their meaning; a header works with no block loaded', () => {
    expect(row(press('a', { metaKey: true }), inHeader(0))).toEqual({ kind: 'selectAll' })
    expect(row(press('c', { metaKey: true }), inHeader(0))).toEqual({ kind: 'copy' })
    expect(row(press('f', { metaKey: true }), inHeader(0))).toEqual({ kind: 'filter' })
    expect(row(press('Escape'), inHeader(0, { hasSelection: true }))).toEqual({ kind: 'clear' })
    expect(row(press('Enter'), inHeader(0, { count: 0, active: null }))).toEqual({ kind: 'sort' })
    expect(row(press('ArrowDown'), inHeader(0, { count: 0, active: null }))).toBeNull()
  })
  it('must not pass: ↑, Space, `.`, Shift+F10, Shift+↓, F2 and letters are not the header’s', () => {
    for (const e of [
      press('ArrowUp'),
      press(' '),
      press('.'),
      press('F10', { shiftKey: true }),
      press('ArrowDown', { shiftKey: true }),
      press('F2'),
      press('x'),
      press('ArrowDown', { inField: true }),
    ])
      expect(row(e, inHeader(1)), e.key).toBeNull()
  })
})

describe('S0237: cell mode moves (B.1.5; v0.3 inventory 8.2-8.6)', () => {
  it('← → move between visible columns, clamped at the row’s ends', () => {
    expect(row(press('ArrowRight'), cellAt(2, 0, 3))).toEqual({ kind: 'cell', to: 2, line: 0, col: 4 })
    expect(row(press('ArrowLeft'), cellAt(2, 0, 0))).toEqual({ kind: 'cell', to: 2, line: 0, col: 0 })
    expect(row(press('ArrowRight'), cellAt(2, 1, 5))).toEqual({ kind: 'cell', to: 2, line: 1, col: 5 })
  })
  it('between line columns the line is kept; into a line column from a block column, the first line (8.6)', () => {
    expect(row(press('ArrowRight'), cellAt(1, 2, 3))).toEqual({ kind: 'cell', to: 1, line: 2, col: 4 })
    expect(row(press('ArrowRight'), cellAt(1, 0, 2))).toEqual({ kind: 'cell', to: 1, line: 0, col: 3 })
    expect(row(press('ArrowLeft'), cellAt(1, 2, 3))).toEqual({ kind: 'cell', to: 1, line: 0, col: 2 })
  })
  it('↑ ↓ in a line column move by line across blocks (8.3)', () => {
    expect(row(press('ArrowDown'), cellAt(1, 0, 3))).toEqual({ kind: 'cell', to: 1, line: 1, col: 3 })
    expect(row(press('ArrowDown'), cellAt(1, 2, 3))).toEqual({ kind: 'cell', to: 2, line: 0, col: 3 })
    expect(row(press('ArrowUp'), cellAt(2, 0, 4))).toEqual({ kind: 'cell', to: 1, line: 2, col: 4 })
    expect(row(press('ArrowDown'), cellAt(9, 1, 3))).toEqual({ kind: 'cell', to: 9, line: 1, col: 3 })
  })
  it('↑ ↓ in a block column move by block (8.2)', () => {
    expect(row(press('ArrowDown'), cellAt(1, 0, 2))).toEqual({ kind: 'cell', to: 2, line: 0, col: 2 })
    expect(row(press('ArrowUp'), cellAt(3, 0, 1))).toEqual({ kind: 'cell', to: 2, line: 0, col: 1 })
    expect(row(press('ArrowDown'), cellAt(9, 0, 1))).toEqual({ kind: 'cell', to: 9, line: 0, col: 1 })
  })
  it('Home End go to the row’s first or last column; ⌘↑ ⌘↓ to the first or last row; PageUp PageDown by a screen', () => {
    expect(row(press('Home'), cellAt(1, 2, 4))).toEqual({ kind: 'cell', to: 1, line: 0, col: 0 })
    expect(row(press('End'), cellAt(1, 2, 4))).toEqual({ kind: 'cell', to: 1, line: 2, col: 5 })
    expect(row(press('End'), cellAt(1, 0, 1))).toEqual({ kind: 'cell', to: 1, line: 0, col: 5 })
    expect(row(press('ArrowUp', { metaKey: true }), cellAt(5, 1, 3))).toEqual({ kind: 'cell', to: 0, line: 0, col: 3 })
    expect(row(press('ArrowDown', { metaKey: true }), cellAt(5, 0, 3))).toEqual({
      kind: 'cell',
      to: 9,
      line: 1,
      col: 3,
    })
    expect(row(press('ArrowDown', { metaKey: true }), cellAt(5, 0, 2))).toEqual({
      kind: 'cell',
      to: 9,
      line: 0,
      col: 2,
    })
    expect(row(press('PageDown'), cellAt(1, 2, 3))).toEqual({ kind: 'cell', to: 5, line: 0, col: 3 })
    expect(row(press('PageUp'), cellAt(1, 1, 3))).toEqual({ kind: 'cell', to: 0, line: 0, col: 3 })
  })
  it('Space, Shift+↑/↓, ⌘A, ⌘C, ⌘F, Shift+F10 and Esc are the same as in row mode; `/` types (S1027)', () => {
    expect(row(press(' '), cellAt(2, 0, 3))).toEqual({ kind: 'toggle' })
    expect(row(press('ArrowDown', { shiftKey: true }), cellAt(2, 0, 3))).toEqual({ kind: 'extend', to: 3 })
    expect(row(press('a', { metaKey: true }), cellAt(2, 0, 3))).toEqual({ kind: 'selectAll' })
    expect(row(press('c', { metaKey: true }), cellAt(2, 0, 3))).toEqual({ kind: 'copy' })
    expect(row(press('f', { metaKey: true }), cellAt(2, 0, 3))).toEqual({ kind: 'filter' })
    expect(row(press('F10', { shiftKey: true }), cellAt(2, 0, 3))).toEqual({ kind: 'menu' })
    expect(row(press('/'), cellAt(2, 0, 3))).toEqual({ kind: 'edit', text: '/' })
    expect(row(press('Escape'), cellAt(2, 0, 3, { hasSelection: true }))).toEqual({ kind: 'clear' })
  })
})

describe('S0237: cell mode starts an edit (Enter, F2, a typed character)', () => {
  it('Enter and F2 edit an editable cell, keeping its text', () => {
    expect(row(press('Enter'), cellAt(2, 0, 3))).toEqual({ kind: 'edit', text: null })
    expect(row(press('F2'), cellAt(2, 0, 2))).toEqual({ kind: 'edit', text: null })
  })
  it('a typed character edits, replacing the text: a capital, a digit, a minus, #, ^, *, !', () => {
    for (const ch of ['E', 'M', '4', '-', '#', '^', '*', '!', 'é'])
      expect(row(press(ch, { shiftKey: ch !== ch.toLowerCase() }), cellAt(2, 0, 3)), ch).toEqual({
        kind: 'edit',
        text: ch,
      })
    expect(row(press('q'), cellAt(2, 0, 3))).toEqual({ kind: 'edit', text: 'q' })
  })
  it('the owner’s rule (2026-12-04, "Typing always edits"): every lower-case letter edits too, the page’s letters included', () => {
    for (const ch of ['o', 'a', 'n', 'u', 'h', 'k', 'r'])
      expect(row(press(ch), cellAt(2, 0, 3)), ch).toEqual({ kind: 'edit', text: ch })
  })
  it('must not pass: an edit started on a cell that is not editable, or by Enter in cell mode opening the row', () => {
    expect(row(press('Enter'), cellAt(2, 0, 5))).toBeNull()
    expect(row(press('F2'), cellAt(2, 0, 0))).toBeNull()
    expect(row(press('E'), cellAt(2, 0, 5))).toBeNull()
    expect(row(press('Enter'), cellAt(2, 0, 3, { canOpen: true }))).toEqual({ kind: 'edit', text: null })
  })
  it('S1046 (R2-D1): `?` types on an editable cell; on a cell that is not editable it passes on to the shell (the key list)', () => {
    expect(row(press('?', { shiftKey: true, shellKey: true }), cellAt(2, 0, 3))).toEqual({ kind: 'edit', text: '?' })
    expect(row(press('?', { shiftKey: true, shellKey: true }), cellAt(2, 0, 0))).toBeNull()
    expect(row(press('?', { shiftKey: true, shellKey: true }), cellAt(2, 0, 5))).toBeNull()
    // row mode has no editable cell: `?` is the shell's
    expect(row(press('?', { shiftKey: true, shellKey: true }), at(2))).toBeNull()
  })
  it('must not pass: Space, a key with ⌘, Ctrl or ⌥, a dead key, IME composition or a field', () => {
    expect(row(press('ø', { altKey: true, code: 'KeyO' }), cellAt(2, 0, 3))).toBeNull() // a Mac's ⌥O: the page's
    expect(row(press('Dead', { altKey: true, code: 'KeyU' }), cellAt(2, 0, 3))).toBeNull() // a Mac's ⌥U
    expect(row(press(' '), cellAt(2, 0, 3))).toEqual({ kind: 'toggle' })
    expect(row(press('e', { metaKey: true }), cellAt(2, 0, 3))).toBeNull()
    expect(row(press('e', { ctrlKey: true }), cellAt(2, 0, 3))).toBeNull()
    expect(row(press('€', { altKey: true }), cellAt(2, 0, 3))).toBeNull()
    expect(row(press('Dead'), cellAt(2, 0, 3))).toBeNull()
    expect(row(press('E', { isComposing: true }), cellAt(2, 0, 3))).toBeNull()
    expect(row(press('E', { inField: true }), cellAt(2, 0, 3))).toBeNull()
  })
  it('must not pass: F2 or a character in row mode', () => {
    expect(row(press('F2'), at(2))).toBeNull()
    expect(row(press('E', { shiftKey: true }), at(2))).toBeNull()
  })
})

describe('S0237: the editor’s keys', () => {
  it('Enter keeps and moves down, Tab right, Shift+Tab left, Esc cancels', () => {
    expect(editorKey(press('Enter'))).toBe('down')
    expect(editorKey(press('Tab'))).toBe('right')
    expect(editorKey(press('Tab', { shiftKey: true }))).toBe('left')
    expect(editorKey(press('Escape'))).toBe('cancel')
  })
  it('must not pass: a letter, an arrow, Enter during IME composition, or Enter with a modifier', () => {
    for (const e of [
      press('a'),
      press('ArrowDown'),
      press('Enter', { isComposing: true }),
      press('Escape', { isComposing: true }),
      press('Enter', { metaKey: true }),
      press('Enter', { shiftKey: true }),
      press('Tab', { altKey: true }),
    ])
      expect(editorKey(e), e.key).toBeNull()
  })
})

describe('S0237: the next sort (B.1.4: the header raises a sort request; the server sorts)', () => {
  it('a new key starts ascending; the same key again reverses', () => {
    expect(nextSort(null, 'amount')).toEqual({ key: 'amount', direction: 'asc' })
    expect(nextSort({ key: 'date', direction: 'desc' }, 'amount')).toEqual({ key: 'amount', direction: 'asc' })
    expect(nextSort({ key: 'date', direction: 'asc' }, 'amount')).toEqual({ key: 'amount', direction: 'asc' })
    expect(nextSort({ key: 'date', direction: 'desc' }, 'date')).toEqual({ key: 'date', direction: 'asc' })
    expect(nextSort({ key: 'date', direction: 'asc' }, 'date')).toEqual({ key: 'date', direction: 'desc' })
  })
  it('S1045 V6: a column may start descending; the same key again still reverses', () => {
    expect(nextSort({ key: 'date', direction: 'desc' }, 'amount', 'desc')).toEqual({ key: 'amount', direction: 'desc' })
    expect(nextSort({ key: 'amount', direction: 'desc' }, 'amount', 'desc')).toEqual({
      key: 'amount',
      direction: 'asc',
    })
    expect(nextSort({ key: 'amount', direction: 'asc' }, 'amount', 'desc')).toEqual({
      key: 'amount',
      direction: 'desc',
    })
  })
})

// S0313 (A-accounts.md "Keyboard maps", B.10 UI0b; conventions §5 JA-37): a tree's keys in row mode
describe('[CAP-ACCT-KEYBOARD] tree keys', () => {
  const closedParent = at(3, { tree: { expanded: false, parent: 1 } })
  const openParent = at(3, { tree: { expanded: true, parent: 1 } })
  const leaf = at(3, { tree: { expanded: null, parent: 1 } })
  const closedRoot = at(0, { tree: { expanded: false, parent: null } })
  const rootLeaf = at(0, { tree: { expanded: null, parent: null } })

  it('→ opens a closed row; on an open row it goes to the first child; on a leaf it does nothing', () => {
    expect(row(press('ArrowRight'), closedParent)).toEqual({ kind: 'expand' })
    expect(row(press('ArrowRight'), openParent)).toEqual({ kind: 'move', to: 4 })
    expect(row(press('ArrowRight'), leaf)).toBeNull()
  })

  it('← closes an open row; on a closed row or a leaf it goes to the parent; on a root it does nothing', () => {
    expect(row(press('ArrowLeft'), openParent)).toEqual({ kind: 'collapse' })
    expect(row(press('ArrowLeft'), closedParent)).toEqual({ kind: 'move', to: 1 })
    expect(row(press('ArrowLeft'), leaf)).toEqual({ kind: 'move', to: 1 })
    expect(row(press('ArrowLeft'), closedRoot)).toBeNull()
    expect(row(press('ArrowLeft'), rootLeaf)).toBeNull()
  })

  it('`*` opens the siblings (Shift+8 types it on most layouts); ⇧← closes every row', () => {
    expect(row(press('*'), leaf)).toEqual({ kind: 'expandSiblings' })
    expect(row(press('*', { shiftKey: true, code: 'Digit8' }), leaf)).toEqual({ kind: 'expandSiblings' })
    expect(row(press('ArrowLeft', { shiftKey: true }), leaf)).toEqual({ kind: 'collapseAll' })
  })

  it('a typed letter or digit is type-ahead; the shell’s `?`, ⌘F, Shift+F10 and Space keep their meaning', () => {
    expect(row(press('c'), leaf)).toEqual({ kind: 'find', text: 'c' })
    expect(row(press('C', { shiftKey: true }), leaf)).toEqual({ kind: 'find', text: 'C' })
    expect(row(press('2'), leaf)).toEqual({ kind: 'find', text: '2' })
    expect(row(press('?', { shellKey: true }), leaf)).toBeNull()
    expect(row(press('f', { metaKey: true }), leaf)).toEqual({ kind: 'filter' })
    expect(row(press('F10', { shiftKey: true }), leaf)).toEqual({ kind: 'menu' })
    // S1027: the retired `/` and `.` are typed characters now (type-ahead)
    expect(row(press('/'), leaf)).toEqual({ kind: 'find', text: '/' })
    expect(row(press(' '), leaf)).toEqual({ kind: 'toggle' })
  })

  it('must not pass: no tree key fires while typing, composing, or with ⌘, Ctrl or ⌥', () => {
    for (const key of ['ArrowRight', 'ArrowLeft', '*', 'c']) {
      expect(row(press(key, { inField: true }), closedParent)).toBeNull()
      expect(row(press(key, { isComposing: true }), closedParent)).toBeNull()
      expect(row(press(key, { altKey: true }), closedParent)).toBeNull()
    }
    // Ctrl on a Mac is not the command key: no table action, no type-ahead (⌘C stays the copy)
    expect(row(press('c', { ctrlKey: true }), leaf)).toBeNull()
    expect(row(press('c', { metaKey: true }), leaf)).toEqual({ kind: 'copy' })
    expect(row(press('ArrowLeft', { metaKey: true }), openParent)).toBeNull()
  })

  it('must not pass: without a tree, → ← `*` ⇧← and letters are not the row-mode table’s', () => {
    for (const key of ['ArrowRight', 'ArrowLeft', '*', 'c']) expect(row(press(key), at(3))).toBeNull()
    expect(row(press('ArrowLeft', { shiftKey: true }), at(3))).toBeNull()
  })

  it('in the header row ← → keep moving among the sort headers', () => {
    const header = at(0, { tree: { expanded: false, parent: null }, sortable: [0, 1], header: 1 })
    expect(row(press('ArrowLeft'), header)).toEqual({ kind: 'header', to: 0 })
  })
})

// --- S1055 (A-transactions TS15): ⌫ clears (R2-D27), Tab from the last column (R2-D39), ⌘-keys in an open cell (R2-D1)

describe('S1055: ⌫ clears the cell and starts editing it, empty (R2-D27)', () => {
  it('on an editable cell, ⌫ edits it with nothing in it', () => {
    expect(row(press('Backspace'), cellAt(2, 0, 1))).toEqual({ kind: 'edit', text: '' })
    expect(row(press('Backspace'), cellAt(1, 2, 4), false)).toEqual({ kind: 'edit', text: '' })
  })
  it('must not pass: ⌫ on a read-only cell, in row mode, in a field, or ⌘⌫ (Delete, TS19)', () => {
    expect(row(press('Backspace'), cellAt(2, 0, 5))).toBeNull()
    expect(row(press('Backspace'), cellAt(2, 0, 0))).toBeNull()
    expect(row(press('Backspace'), at(2))).toBeNull()
    expect(row(press('Backspace', { inField: true }), cellAt(2, 0, 1))).toBeNull()
    expect(row(press('Backspace', { metaKey: true }), cellAt(2, 0, 1))).toBeNull()
    expect(row(press('Backspace', { ctrlKey: true }), cellAt(2, 0, 1), false)).toBeNull()
    expect(row(press('Backspace', { altKey: true }), cellAt(2, 0, 1))).toBeNull()
  })
})

describe('S1055: where an editor’s exit moves (R2-D22, R2-D39)', () => {
  // the columns' editable ones: 1 and 2 (block), 3 and 4 (line); the last column (5) is read-only
  const last = COLS.length - 1
  it('Enter keeps and moves down; Tab right and Shift+Tab left inside the row, as before', () => {
    expect(editorMove('down', cellAt(2, 0, 3))).toEqual({ kind: 'cell', to: 2, line: 1, col: 3 })
    expect(editorMove('right', cellAt(2, 0, 1))).toEqual({ kind: 'cell', to: 2, line: 0, col: 2 })
    expect(editorMove('left', cellAt(2, 1, 4))).toEqual({ kind: 'cell', to: 2, line: 1, col: 3 })
    expect(editorMove('left', cellAt(2, 0, 0))).toEqual({ kind: 'cell', to: 2, line: 0, col: 0 })
  })
  it('Tab in the last column goes to the next posting line’s first editable posting cell', () => {
    expect(editorMove('right', cellAt(2, 0, last))).toEqual({ kind: 'cell', to: 2, line: 1, col: 3 })
    expect(editorMove('right', cellAt(1, 1, last))).toEqual({ kind: 'cell', to: 1, line: 2, col: 3 })
  })
  it('Tab in the last column of a transaction’s last line goes to the next transaction’s first editable cell', () => {
    expect(editorMove('right', cellAt(2, 1, last))).toEqual({ kind: 'cell', to: 3, line: 0, col: 1 })
    expect(editorMove('right', cellAt(1, 2, last))).toEqual({ kind: 'cell', to: 2, line: 0, col: 1 })
  })
  it('on the last loaded row, Tab in the last column keeps the edit and stays', () => {
    expect(editorMove('right', cellAt(9, 1, last))).toEqual({ kind: 'cell', to: 9, line: 1, col: last })
  })
  it('a block column last: its row is the transaction’s first line, so Tab goes to the next transaction', () => {
    const blockLast = [...COLS.slice(0, 5), { scope: 'block', editable: true }] as const
    const s = at(2, { cell: { line: 0, col: 5, columns: blockLast, lines: linesOf } })
    expect(editorMove('right', s)).toEqual({ kind: 'cell', to: 3, line: 0, col: 1 })
  })
  it('must not pass: Tab from a column that is not the last wraps; a table with no editable column wraps anywhere', () => {
    expect(editorMove('right', cellAt(2, 0, 4))).toEqual({ kind: 'cell', to: 2, line: 0, col: 5 })
    const none = COLS.map((c) => ({ ...c, editable: false }))
    const s = at(2, { cell: { line: 0, col: last, columns: none, lines: linesOf } })
    expect(editorMove('right', s)).toEqual({ kind: 'cell', to: 2, line: 0, col: last })
  })
})

describe('S1055: ⌘-keys in an open cell (R2-D1)', () => {
  it('⌘F (Ctrl+F elsewhere) keeps the edit and goes to the filter bar', () => {
    expect(editorKey(press('f', { metaKey: true }), true)).toBe('filter')
    expect(editorKey(press('f', { ctrlKey: true }), false)).toBe('filter')
  })
  it('must not pass: the text’s own ⌘-keys and the silent ones are no exit (they stay in the field)', () => {
    for (const key of ['a', 'c', 'x', 'v', 'z', 'Backspace', 'ArrowUp', 'ArrowDown', 'd', 'e', '[', 's'])
      expect(editorKey(press(key, { metaKey: true }), true), key).toBeNull()
    expect(editorKey(press('f', { ctrlKey: true }), true)).toBeNull()
    expect(editorKey(press('f'), true)).toBeNull()
  })
})

// --- S1058 (A-transactions TS16): ⌘E opens the posting editor (conventions §5, JA-37)

describe('S1058: ⌘E opens the line’s posting editor', () => {
  // the same columns, Amount (4) the posting editor's
  const POSTING_COLS = COLS.map((c, i) => (i === 4 ? { ...c, posting: true } : c))
  const on = (active: number, line: number, col: number) =>
    at(active, { cell: { line, col, columns: POSTING_COLS, lines: linesOf }, sortable: SORTABLE })
  it('from any cell of a line: the posting column on that line; from a transaction’s own cell, its first line', () => {
    expect(row(press('e', { metaKey: true }), on(1, 2, 3))).toEqual({ kind: 'posting', line: 2, col: 4 })
    expect(row(press('e', { metaKey: true }), on(1, 1, 5))).toEqual({ kind: 'posting', line: 1, col: 4 })
    expect(row(press('e', { metaKey: true }), on(2, 0, 2))).toEqual({ kind: 'posting', line: 0, col: 4 })
    expect(row(press('e', { ctrlKey: true }), on(2, 1, 4), false)).toEqual({ kind: 'posting', line: 1, col: 4 })
  })
  it('must not pass: in row mode, with no posting column, while typing in a field, or a plain e (it types)', () => {
    expect(row(press('e', { metaKey: true }), at(2))).toBeNull()
    expect(row(press('e', { metaKey: true }), cellAt(2, 0, 3))).toBeNull()
    expect(row(press('e', { metaKey: true, inField: true }), on(2, 0, 3))).toBeNull()
    expect(row(press('e'), on(2, 0, 4))).toEqual({ kind: 'edit', text: 'e' })
    expect(row(press('e', { ctrlKey: true }), on(2, 0, 4))).toBeNull()
  })
})
