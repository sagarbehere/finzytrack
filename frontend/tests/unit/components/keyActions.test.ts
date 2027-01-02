// [INV-33] Every key goes through one registry (ADR-0075; S0295, BL-0508): each shortcut is an action with an id,
// words, a scope, the page or dialog it belongs to and its default chords (`components/app/keyActions.ts`; the
// gallery's specimens in `app/gallery/galleryKeys.ts`). Handlers ask the registry which action a press is (`pressIs`,
// `actionFor`), labels and `aria-keyshortcuts` are written from it (`keysText`, `ariaKeys`), and the clash rules of
// conventions §5 are checked over the whole registry (`registryProblems`).
import { describe, expect, it } from 'vitest'

import { GALLERY_KEY_ACTIONS } from '../../../src/app/gallery/galleryKeys'
import { PAGES, SETTINGS } from '../../../src/app/shell/pages'
import { shellKeyRegistry } from '../../../src/app/shell/shellKeys'
import { KEY_ACTIONS, KEYS } from '../../../src/components/app/keyActions'
import {
  actionFor,
  ariaKeys,
  chordId,
  chordIndex,
  chordText,
  keysText,
  matchesChord,
  pageKeyProblems,
  pressIs,
  registryProblems,
  typedCharacter,
  type KeyAction,
  type KeyChord,
} from '../../../src/components/app/keyGroups'

const press = (key: string, more: Partial<Record<'code' | 'meta' | 'ctrl' | 'alt' | 'shift', unknown>> = {}) => ({
  key,
  code: typeof more.code === 'string' ? more.code : '',
  metaKey: more.meta === true,
  ctrlKey: more.ctrl === true,
  altKey: more.alt === true,
  shiftKey: more.shift === true,
})
const act = (id: string, scope: KeyAction['scope'], where: string, ...chords: KeyChord[]): KeyAction => ({
  id,
  words: id,
  scope,
  where,
  chords,
})

describe('the catalogue', () => {
  const all = [...KEY_ACTIONS, ...GALLERY_KEY_ACTIONS]
  it('gives every action a unique dotted id, words, a scope, a place and at least one chord', () => {
    expect(new Set(all.map((a) => a.id)).size).toBe(all.length)
    for (const a of all) {
      expect(a.id, a.id).toMatch(/^[a-z]+(\.[a-z_]+)+$/)
      expect(a.words.length, a.id).toBeGreaterThan(0)
      expect(['shell', 'table', 'editor', 'page', 'dialog', 'tablist'], a.id).toContain(a.scope)
      expect(a.where.length, a.id).toBeGreaterThan(0)
      expect(a.chords.length, a.id).toBeGreaterThan(0)
    }
  })
  it('keeps the gallery’s specimens out of the product list (a later remapping screen lists the product’s only)', () => {
    expect(KEY_ACTIONS.filter((a) => a.id.startsWith('gallery.'))).toEqual([])
    expect(GALLERY_KEY_ACTIONS.every((a) => a.id.startsWith('gallery.'))).toBe(true)
  })
  it('has no clash: the product and the gallery together pass every rule of conventions §5', () => {
    expect(registryProblems(all)).toEqual([])
  })
  it('names a shell action for every page and Settings, ⌘1-⌘8 and ⌘, in the sidebar’s order', () => {
    expect([...PAGES, SETTINGS].map((p) => keysText(KEYS.shell.go[p.id], true))).toEqual([
      '⌘1',
      '⌘2',
      '⌘3',
      '⌘4',
      '⌘5',
      '⌘6',
      '⌘7',
      '⌘8',
      '⌘,',
    ])
  })
})

describe('must not pass: the clash rules over the whole registry (conventions §5; overflow O4)', () => {
  const base = [...KEY_ACTIONS]
  it.each<[string, KeyAction, RegExp]>([
    [
      'a second meaning of ⌥J on the Activity page',
      act('activity.other', 'page', 'activity', { key: 'j', alt: true }),
      /⌥J/,
    ],
    ['a page key equal to the table’s ↓', act('activity.down', 'page', 'activity', { key: 'ArrowDown' }), /table/],
    ['a page key equal to the editor’s Tab', act('change.tab', 'page', 'change', { key: 'Tab' }), /table/],
    ['a page key equal to the shell’s ⌘K', act('change.search', 'page', 'change', { key: 'k', mod: true }), /shell/],
    ['a printable page key without ⌥', act('activity.bare', 'page', 'activity', { key: 'q' }), /needs ⌥/],
    ['a second shell meaning of ⌘O', act('shell.other', 'shell', 'app', { key: 'o', mod: true }), /⌘O/],
    ['a second table meaning of Space', act('table.other', 'table', 'table', { key: ' ' }), /Space/],
    [
      'a second meaning of ⌘↵ in the review',
      act('review.other', 'dialog', 'review', { key: 'Enter', mod: true }),
      /⌘↵|⌘Enter/,
    ],
  ])('%s is reported', (_name, planted, text) => {
    const problems = registryProblems([...base, planted])
    expect(problems).toHaveLength(1)
    expect(problems[0]).toMatch(text)
  })
  it('the same chord on two pages, or in two scopes, is no clash (⌥J on the list and on a change’s page; Esc)', () => {
    // S0337: Accounts has its own ⌥J now, so the planted one is on a page that has none yet
    expect(registryProblems([...base, act('budgets.next', 'page', 'budgets', { key: 'j', alt: true })])).toEqual([])
  })
})

describe('the matcher (ADR-0075 decision 3; conventions §5)', () => {
  it('⌘ on Apple systems, Ctrl elsewhere; the other one refuses', () => {
    expect(pressIs(KEYS.shell.search, press('k', { meta: true }), true)).toBe(true)
    expect(pressIs(KEYS.shell.search, press('k', { ctrl: true }), false)).toBe(true)
    expect(pressIs(KEYS.shell.search, press('k', { ctrl: true }), true)).toBe(false)
    expect(pressIs(KEYS.shell.search, press('k', { meta: true, ctrl: true }), true)).toBe(false)
  })
  it('with ⌘ or ⌥ the Shift is exactly the chord’s shift (a letter’s case is not Shift)', () => {
    expect(pressIs(KEYS.shell.search, press('K', { meta: true, shift: true }), true)).toBe(false)
    expect(pressIs(KEYS.shell.search, press('K', { meta: true }), true)).toBe(true) // Caps Lock
    expect(pressIs(KEYS.activity.next_not_reviewed, press('Ô', { code: 'KeyJ', alt: true, shift: true }), true)).toBe(
      false,
    )
    expect(matchesChord({ key: 'R', alt: true }, press('®', { code: 'KeyR', alt: true }), true)).toBe(true) // case is no Shift
    expect(matchesChord({ key: 'r', alt: true, shift: true }, press('‰', { code: 'KeyR', alt: true }), true)).toBe(
      false,
    )
    // (a ⌘ chord on a digit or another character that is not a letter reads the layout's Shift: S1046 Q1 below)
    expect(matchesChord({ key: 'ArrowDown', mod: true }, press('ArrowDown', { meta: true, shift: true }), true)).toBe(
      false,
    )
  })
  it('⌥+letter by its place; ⌘+letter by its letter, by its place only when the key is not a Latin letter', () => {
    expect(pressIs(KEYS.activity.next_not_reviewed, press('∆', { code: 'KeyJ', alt: true }), true)).toBe(true)
    expect(pressIs(KEYS.table.copy, press('с', { code: 'KeyC', meta: true }), true)).toBe(true) // Cyrillic es
    expect(pressIs(KEYS.table.copy, press('j', { code: 'KeyC', meta: true }), true)).toBe(false) // Dvorak's ⌘J
    expect(pressIs(KEYS.shell.search, press('л', { code: 'KeyK', meta: true }), true)).toBe(true)
  })
  it('without ⌘ or ⌥ a printable key carries its own Shift; a named key’s Shift is exact, Space’s too', () => {
    expect(pressIs(KEYS.shell.help, press('?', { shift: true }), true)).toBe(true)
    expect(pressIs(KEYS.table.expand_siblings, press('*', { shift: true }), true)).toBe(true) // Shift+8 on US
    expect(pressIs(KEYS.table.select, press(' ', { shift: true }), true)).toBe(false)
    expect(pressIs(KEYS.table.down, press('ArrowDown', { shift: true }), true)).toBe(false)
    expect(pressIs(KEYS.table.extend_down, press('ArrowDown', { shift: true }), true)).toBe(true)
    expect(pressIs(KEYS.shell.help, press('?', { alt: true, shift: true }), true)).toBe(false)
  })
  it('actionFor gives the first action the press is, and chordIndex which of an action’s chords', () => {
    const choices = KEYS.switch.choice
    expect(actionFor(press('f', { meta: true }), [KEYS.table.filter, KEYS.table.menu], true)).toBe(KEYS.table.filter)
    expect(actionFor(press('F10', { shift: true }), [KEYS.table.filter, KEYS.table.menu], true)).toBe(KEYS.table.menu)
    expect(actionFor(press('x'), [KEYS.table.filter, KEYS.table.menu], true)).toBeNull()
    expect(chordIndex(choices, press('2'), true)).toBe(1)
    expect(chordIndex(choices, press('5'), true)).toBe(-1)
    expect(chordIndex(choices, press('2', { alt: true }), true)).toBe(-1)
  })
  it('a typed character is a printable key with no ⌘, Ctrl or ⌥ (Space and named keys are not typed)', () => {
    expect(typedCharacter(press('e'))).toBe('e')
    expect(typedCharacter(press('E', { shift: true }))).toBe('E')
    expect(typedCharacter(press('é'))).toBe('é')
    for (const p of [press(' '), press('F2'), press('Dead'), press('e', { alt: true }), press('e', { ctrl: true })])
      expect(typedCharacter(p), p.key).toBeNull()
  })
})

describe('labels are written from the registry', () => {
  it('keysText: ⌘ and ⌥ on Apple systems, Ctrl+ and Alt+ elsewhere; several chords spaced; a range with a dash', () => {
    expect(keysText(KEYS.shell.search, true)).toBe('⌘K')
    expect(keysText(KEYS.shell.search, false)).toBe('Ctrl+K')
    expect(keysText(KEYS.activity.next_not_reviewed, true)).toBe('⌥J')
    expect(keysText(KEYS.activity.next_not_reviewed, false)).toBe('Alt+J')
    expect(keysText(KEYS.table.menu, true)).toBe('⇧F10')
    expect(keysText(KEYS.table.filter, false)).toBe('Ctrl+F')
    expect(keysText(KEYS.switch.choice, false)).toBe('1–4')
    expect(keysText(KEYS.review.confirm, true)).toBe('⌘↵')
    expect(keysText(KEYS.review.confirm, false)).toBe('Ctrl+Enter')
  })
  it('ariaKeys: aria-keyshortcuts’ names (Meta, Control, Alt, Shift), alternatives spaced', () => {
    expect(ariaKeys(KEYS.shell.go.dashboards, true)).toBe('Meta+1')
    expect(ariaKeys(KEYS.shell.go.settings, false)).toBe('Control+,')
    expect(ariaKeys(KEYS.change.looks_right, true)).toBe('Alt+R')
    expect(ariaKeys(KEYS.table.filter, true)).toBe('Meta+F')
    expect(ariaKeys(KEYS.table.menu, true)).toBe('Shift+F10')
    expect(ariaKeys(KEYS.switch.choice, true, 2)).toBe('3')
  })
  it('@regression-guard: the `?` list’s shell groups keep their words, keys and order', () => {
    const rows = (apple: boolean) =>
      shellKeyRegistry(apple).groups.value.map((g) => [g.name, g.rows.map((r) => `${r.what}: ${r.keys}`)])
    expect(rows(true)).toEqual([
      [
        'Go to',
        [
          'Dashboards: ⌘1',
          'Import: ⌘2',
          'Transactions: ⌘3',
          'Accounts: ⌘4',
          'Budgets: ⌘5',
          'Investments: ⌘6',
          'Activity: ⌘7',
          'AI Assistant: ⌘8',
          'Settings: ⌘,',
        ],
      ],
      ['Find and move', ['Search for a page: ⌘K', 'Go back: ⌘[', 'Go forward: ⌘]', 'Refresh the page: ⌘R']],
      [
        'Workspace',
        [
          'Open the workspace menu: ⌘O',
          'Stay in the current workspace while switching: Esc',
          'Go to a choice on the blocked screen: 1–4',
        ],
      ],
      ['Messages', ['Go to the newest message: ⌥T', 'Leave the messages: Esc']],
      ['Help', ['Show this list: ? ⌘/', 'Close a dialog, menu or this list: Esc']],
    ])
    expect(rows(false)[1]).toEqual([
      'Find and move',
      ['Search for a page: Ctrl+K', 'Go back: Ctrl+[', 'Go forward: Ctrl+]', 'Refresh the page: Ctrl+R'],
    ])
    expect(rows(false)[3]).toEqual(['Messages', ['Go to the newest message: Alt+T', 'Leave the messages: Esc']])
  })
})

// S0295 verifier V1: a Shift with a letter and ⌘ or ⌥ is one press to the matcher, the clash rules and the labels alike.
describe('must not pass (verifier V1): Shift on a letter chord read one way everywhere', () => {
  const plainR: KeyChord = { key: 'r', alt: true }
  const shiftR: KeyChord = { key: 'r', alt: true, shift: true }
  it('the matcher, chordId and chordText all tell ⌥⇧R from ⌥R', () => {
    expect(matchesChord(shiftR, press('‰', { code: 'KeyR', alt: true, shift: true }), true)).toBe(true)
    expect(matchesChord(plainR, press('‰', { code: 'KeyR', alt: true, shift: true }), true)).toBe(false)
    expect(chordId(shiftR)).not.toBe(chordId(plainR))
    expect(chordText(shiftR, true)).toBe('⌥⇧R')
    expect(chordText(shiftR, false)).toBe('Alt+Shift+R')
  })
  it('keysText and ariaKeys agree on a Shift letter chord, and on an upper-case one (case is no Shift)', () => {
    const shifted = act('x.shifted', 'page', 'x', shiftR)
    const upper = act('x.upper', 'page', 'x', { key: 'R', alt: true })
    expect([keysText(shifted, true), ariaKeys(shifted, true)]).toEqual(['⌥⇧R', 'Alt+Shift+R'])
    expect([keysText(upper, true), ariaKeys(upper, true)]).toEqual(['⌥R', 'Alt+R'])
  })
  it('a page key ⌥⇧T is no clash with the shell’s ⌥T; ⌥⇧R beside Activity’s ⌥R is none either', () => {
    expect(pageKeyProblems([{ key: { key: 't', alt: true, shift: true } }], [], [{ key: 't', alt: true }])).toEqual([])
    expect(registryProblems([...KEY_ACTIONS, act('activity.shift_r', 'page', 'activity', shiftR)])).toEqual([])
    // must not pass: the same chord written in capitals is the same chord
    expect(
      registryProblems([...KEY_ACTIONS, act('activity.upper_r', 'page', 'activity', { key: 'R', alt: true })]),
    ).toHaveLength(1)
  })
})

// S0295 verifier V3: ⌘+letter by place only on a layout whose key types no ASCII character (conventions §5).
describe('must not pass (verifier V3): ⌘+letter by place on a Latin layout', () => {
  const mac = (key: string, code: string) => press(key, { code, meta: true })
  it('Dvorak’s ⌘. (QWERTY’s E place) is not ⌘E; its ⌘, (W place) is Settings only, not ⌘W', () => {
    expect(matchesChord({ key: 'e', mod: true }, mac('.', 'KeyE'), true)).toBe(false)
    expect(matchesChord({ key: ',', mod: true }, mac(',', 'KeyW'), true)).toBe(true)
    expect(matchesChord({ key: 'w', mod: true }, mac(',', 'KeyW'), true)).toBe(false)
  })
  it('a non-Latin layout still matches by place (Cyrillic ⌘С is ⌘C, Greek ⌘Κ is ⌘K)', () => {
    expect(matchesChord({ key: 'c', mod: true }, mac('с', 'KeyC'), true)).toBe(true)
    expect(matchesChord({ key: 'k', mod: true }, mac('κ', 'KeyK'), true)).toBe(true)
  })
})

// S1027 (the UX red team's UX-13; JA-24, conventions §5): the keys the design names. Must not pass: `/` or `.` still an
// action of the registry (they would still work and still show in the `?` list).
describe('S1027: the retired `/` and `.`', () => {
  it('the filter bar is ⌘F and the row menu Shift+F10 only', () => {
    expect(KEYS.table.filter.chords).toEqual([{ key: 'f', mod: true }])
    expect(KEYS.table.menu.chords).toEqual([{ key: 'F10', shift: true }])
    expect(actionFor(press('/'), [KEYS.table.filter, KEYS.table.menu], true)).toBeNull()
    expect(actionFor(press('.'), [KEYS.table.filter, KEYS.table.menu], true)).toBeNull()
  })
})

// S1046 Q1 (the owner: Finzytrack is never English-only): a ⌘ chord on a character that is not a letter (`/`, `,`, a
// digit) is matched by the character the layout makes, whatever Shift that took: ⌘/ is ⌘⇧7 on a German keyboard, and
// the digits take Shift on a French one. Letters and named keys keep their exact Shift (conventions §5).
describe('S1046 (Q1): ⌘ with a character the layout makes, on every layout', () => {
  it('⌘/ on a US layout (no Shift) and on a German one (⇧7 makes "/"), on a Mac and with Ctrl elsewhere', () => {
    expect(pressIs(KEYS.shell.help, press('/', { code: 'Slash', meta: true }), true)).toBe(true)
    expect(pressIs(KEYS.shell.help, press('/', { code: 'Digit7', meta: true, shift: true }), true)).toBe(true)
    expect(pressIs(KEYS.shell.help, press('/', { code: 'Digit7', ctrl: true, shift: true }), false)).toBe(true)
    // a French layout's digits take Shift: ⌘⇧& makes "1"
    expect(pressIs(KEYS.shell.go.dashboards, press('1', { code: 'Digit1', meta: true, shift: true }), true)).toBe(true)
  })
  it('must not pass: another character, an extra ⌥ or the other platform’s modifier is still not the chord', () => {
    // US ⌘⇧/ makes "?": not ⌘/
    expect(pressIs(KEYS.shell.help, press('?', { code: 'Slash', meta: true, shift: true }), true)).toBe(false)
    // German ⇧7 with no ⌘ types "/": not the key list's ⌘/
    expect(pressIs(KEYS.shell.help, press('/', { code: 'Digit7', shift: true }), true)).toBe(false)
    expect(pressIs(KEYS.shell.help, press('/', { code: 'Digit7', meta: true, alt: true, shift: true }), true)).toBe(
      false,
    )
    expect(pressIs(KEYS.shell.help, press('/', { code: 'Digit7', ctrl: true, shift: true }), true)).toBe(false)
  })
  it('⌥ chords keep their exact Shift: ⌥ makes another character, so the rule is ⌘’s only', () => {
    expect(matchesChord({ key: '[', alt: true }, press('[', { code: 'BracketLeft', alt: true }), true)).toBe(true)
    expect(
      matchesChord({ key: '[', alt: true }, press('[', { code: 'BracketLeft', alt: true, shift: true }), true),
    ).toBe(false)
  })
  it('letters and named keys keep their exact Shift (⌘⇧K is not ⌘K; ⇧F10 is not F10)', () => {
    expect(pressIs(KEYS.shell.search, press('K', { code: 'KeyK', meta: true, shift: true }), true)).toBe(false)
    expect(pressIs(KEYS.table.menu, press('F10'), true)).toBe(false)
    expect(pressIs(KEYS.table.menu, press('F10', { shift: true }), true)).toBe(true)
  })
  it('the clash rules and the labels read it the same way: such a chord’s Shift is no Shift', () => {
    const slash: KeyChord = { key: '/', mod: true }
    const slashShift: KeyChord = { key: '/', mod: true, shift: true }
    expect(chordId(slashShift)).toBe(chordId(slash))
    expect(chordText(slashShift, true)).toBe('⌘/')
    expect(matchesChord(slashShift, press('/', { meta: true }), true)).toBe(true)
    // must not pass: a page key ⌘⇧/ beside the shell's ⌘/ is the same press, so a clash
    expect(
      registryProblems([...KEY_ACTIONS, act('activity.slash_shift', 'page', 'activity', slashShift)]),
    ).toHaveLength(1)
  })
})
