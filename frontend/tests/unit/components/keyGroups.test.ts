// [INV-33] [L9-15] The key registry (S0233; A-transactions.md Part B, B.1.5 "The page's keys", overflow O4): the `?`
// list's groups (the shell's, then each mounted table's "This table"), the chords they reserve, how a chord is written
// on Apple and elsewhere, and the check that refuses a page key equal to a table key or a shell chord.
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, ref } from 'vue'

import {
  chordId,
  chordText,
  createKeyRegistry,
  keepAccepted,
  matchesChord,
  pageKeyProblems,
  provideKeyGroups,
  useKeyGroup,
  type KeyChord,
  type KeyGroup,
} from '../../../src/components/app/keyGroups'

const SHELL: KeyGroup = { name: 'Go to', rows: [{ what: 'Dashboards', keys: '⌘1' }] }
const RESERVED: KeyChord[] = [
  { key: '1', mod: true },
  { key: 'k', mod: true },
  { key: '?' },
  { key: 't', alt: true },
  { key: 'Escape' },
]
const TABLE: KeyChord[] = [
  { key: 'ArrowDown' },
  { key: ' ' },
  { key: 'F10', shift: true },
  { key: 'c', mod: true },
  { key: 'ArrowDown', shift: true },
]

describe('chords', () => {
  it('are written as the UI shows them, ⌘ on Apple and Ctrl elsewhere', () => {
    expect(chordText({ key: 'c', mod: true }, true)).toBe('⌘C')
    expect(chordText({ key: 'c', mod: true }, false)).toBe('Ctrl+C')
    expect(chordText({ key: 'ArrowDown', shift: true }, true)).toBe('⇧↓')
    expect(chordText({ key: 'F10', shift: true }, false)).toBe('Shift+F10')
    expect(chordText({ key: 't', alt: true }, false)).toBe('Alt+T')
    expect(chordText({ key: ' ' }, true)).toBe('Space')
    expect(chordText({ key: 'Escape' }, true)).toBe('Esc')
    expect(chordText({ key: 'o' }, true)).toBe('o')
    expect(chordText({ key: 'R' }, true)).toBe('R')
  })
  it('a printable key carries its own Shift; a letter with ⌘ or ⌥ is one key whatever its case', () => {
    expect(chordId({ key: 'R' })).not.toBe(chordId({ key: 'r' }))
    expect(chordId({ key: 'K', mod: true })).toBe(chordId({ key: 'k', mod: true }))
    expect(chordId({ key: '?', shift: true })).toBe(chordId({ key: '?' }))
    expect(chordId({ key: 'ArrowDown', shift: true })).not.toBe(chordId({ key: 'ArrowDown' }))
  })
  it('a key press matches its chord, with ⌘ on Apple and Ctrl elsewhere', () => {
    const e = (key: string, more: Partial<KeyboardEventInit> = {}) =>
      ({ key, code: '', metaKey: false, ctrlKey: false, altKey: false, shiftKey: false, ...more }) as const
    expect(matchesChord({ key: 's', mod: true }, e('s', { metaKey: true }), true)).toBe(true)
    expect(matchesChord({ key: 's', mod: true }, e('s', { ctrlKey: true }), false)).toBe(true)
    expect(matchesChord({ key: 's', mod: true }, e('s', { ctrlKey: true }), true)).toBe(false)
    expect(matchesChord({ key: 'o' }, e('o'), true)).toBe(true)
    expect(matchesChord({ key: 'R' }, e('R', { shiftKey: true }), true)).toBe(true)
    expect(matchesChord({ key: 'o' }, e('o', { altKey: true }), true)).toBe(false)
    expect(matchesChord({ key: 'o' }, e('o', { metaKey: true }), true)).toBe(false)
    expect(matchesChord({ key: 'r' }, e('R', { shiftKey: true }), true)).toBe(false)
  })
  it('S0237: ⌥+letter matches by the key’s place, whatever character the layout makes of it (ø, a dead key)', () => {
    const e = (key: string, code: string, more: Partial<KeyboardEventInit> = {}) =>
      ({ key, code, metaKey: false, ctrlKey: false, altKey: true, shiftKey: false, ...more }) as const
    expect(matchesChord({ key: 'o', alt: true }, e('ø', 'KeyO'), true)).toBe(true) // a Mac's ⌥O
    expect(matchesChord({ key: 'u', alt: true }, e('Dead', 'KeyU'), true)).toBe(true) // a Mac's ⌥U, a dead key
    expect(matchesChord({ key: 'o', alt: true }, e('o', 'KeyO'), false)).toBe(true) // Alt+O elsewhere
    // S2538: ⌥[ and ⌥] are the two keys right of P, whatever they type
    expect(matchesChord({ key: '[', alt: true }, e('“', 'BracketLeft'), true)).toBe(true)
    expect(matchesChord({ key: ']', alt: true }, e('+', 'BracketRight'), false)).toBe(true)
    expect(matchesChord({ key: '[', alt: true }, e('[', 'Digit8'), false)).toBe(false)
    expect(matchesChord({ key: 'r', alt: true, shift: true }, e('®', 'KeyR', { shiftKey: true }), true)).toBe(true)
    // must not pass: another place, no ⌥, or ⌥ with ⌘
    expect(matchesChord({ key: 'o', alt: true }, e('o', 'KeyP'), true)).toBe(false)
    expect(matchesChord({ key: 'o', alt: true }, e('o', 'KeyO', { altKey: false }), true)).toBe(false)
    expect(matchesChord({ key: 'o', alt: true }, e('o', 'KeyO', { metaKey: true }), true)).toBe(false)
  })
})

describe('must not pass (O4): a page key equal to a table key or a shell chord', () => {
  it.each<[string, KeyChord]>([
    ['⌘K, the shell’s search', { key: 'k', mod: true }],
    ['⌘K written in capitals', { key: 'K', mod: true }],
    ['?, the shortcut list', { key: '?' }],
    ['⌥T, the toasts', { key: 't', alt: true }],
    ['⌘1, a page', { key: '1', mod: true }],
    ['Esc', { key: 'Escape' }],
    ['Space, select', { key: ' ' }],
    ['⇧F10, the row menu', { key: 'F10', shift: true }],
    ['⌘C, copy', { key: 'c', mod: true }],
    ['↓, the next row', { key: 'ArrowDown' }],
    ['⇧↓, extend', { key: 'ArrowDown', shift: true }],
  ])('%s is refused', (_name, chord) => {
    expect(pageKeyProblems([{ key: chord }], TABLE, RESERVED)).toHaveLength(1)
  })
  it('two page keys on one chord are refused', () => {
    expect(
      pageKeyProblems([{ key: { key: 'o', alt: true } }, { key: { key: 'O', alt: true } }], TABLE, RESERVED),
    ).toHaveLength(1)
  })
  it('the page’s own ⌥+letters and ⌘ chords the shell does not use are accepted', () => {
    const keys = [
      { key: 'o', alt: true },
      { key: 'a', alt: true },
      { key: 'R', alt: true },
      { key: 's', mod: true },
      { key: 'z', mod: true },
    ]
    expect(
      pageKeyProblems(
        keys.map((key) => ({ key })),
        TABLE,
        RESERVED,
      ),
    ).toEqual([])
  })
  it('must not pass (S0237, the owner’s rule): a printable page key with neither ⌘ nor ⌥', () => {
    for (const key of ['o', 'a', 'R', 'n', '1', '#'])
      expect(pageKeyProblems([{ key: { key } }], TABLE, RESERVED, true), key).toEqual([
        `the page key ${key} needs ⌥: on a table every typed character edits (a letter shortcut is ⌥+letter)`,
      ])
  })
  it('the problem names the key and whose it is', () => {
    expect(pageKeyProblems([{ key: { key: 'k', mod: true } }], TABLE, RESERVED, true)).toEqual([
      'the page key ⌘K is the shell’s',
    ])
    expect(pageKeyProblems([{ key: { key: ' ' } }], TABLE, RESERVED, true)).toEqual([
      'the page key Space is the table’s',
    ])
  })
})

describe('the registry', () => {
  it('lists the shell’s groups, then a mounted component’s group while it is mounted', async () => {
    const registry = createKeyRegistry([SHELL], RESERVED)
    const shown = ref(true)
    // a plain options object, so the file declares one component (vue/one-component-per-file)
    const Child = {
      setup() {
        useKeyGroup(() => ({ name: 'This table', rows: [{ what: 'Next row', keys: '↓' }] }))
        return () => h('div')
      },
    }
    const Host = defineComponent({
      setup() {
        provideKeyGroups(registry)
        return () => (shown.value ? h(Child) : h('div'))
      },
    })
    const wrapper = mount(Host)
    expect(registry.groups.value.map((g) => g.name)).toEqual(['Go to', 'This table'])
    shown.value = false
    await nextTick()
    expect(registry.groups.value.map((g) => g.name)).toEqual(['Go to'])
    wrapper.unmount()
  })
  it('two tables on a page show one "This table" group, its rows not repeated', () => {
    const registry = createKeyRegistry([SHELL], RESERVED)
    const group = (what: string): KeyGroup => ({
      name: 'This table',
      rows: [
        { what: 'Next row', keys: '↓' },
        { what, keys: 'o' },
      ],
    })
    registry.add(group('Open the details'))
    registry.add(group('Open the details'))
    const tables = registry.groups.value.filter((g) => g.name === 'This table')
    expect(tables).toHaveLength(1)
    expect(tables[0]?.rows).toHaveLength(2)
  })
  it('reserves the shell’s chords', () => {
    const registry = createKeyRegistry([SHELL], RESERVED)
    expect(registry.reserved.has(chordId({ key: 'k', mod: true }))).toBe(true)
    expect(registry.reserved.has(chordId({ key: 'o' }))).toBe(false)
  })
})

describe('S0233 verifier F3: a shipped build drops only the refused page key', () => {
  it('keeps every valid key after a refused one, and the first of two equal keys', () => {
    const keys = [
      { key: { key: 'k', mod: true }, label: 'Shadow' },
      { key: { key: 'o', alt: true }, label: 'Show details' },
      { key: { key: 'h', alt: true }, label: 'Show in Activity' },
      { key: { key: 'o', alt: true }, label: 'Twice' },
      { key: { key: 'x' }, label: 'Bare' },
      { key: { key: ' ' }, label: 'Space' },
    ]
    expect(keepAccepted(keys, TABLE, RESERVED).map((k) => k.label)).toEqual(['Show details', 'Show in Activity'])
  })
})
