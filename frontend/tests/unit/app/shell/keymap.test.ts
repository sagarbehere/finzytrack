// [INV-33] The shell's keyboard map as the owner reviewed it (S0175; canvas board `Shortcuts.dc.html`, owner
// 2026-11-29): ⌘1-⌘8 the pages, ⌘, Settings, ⌘K search, ⌘[ and ⌘] back and forward, ⌘R refresh, ⌘O the workspace,
// `?` the shortcut list; Ctrl instead of ⌘ on Windows and Linux; silent while typing in a field, except ⌘K (Esc is
// each dialog's and field's own). Pure: the event's facts in, an action or nothing out.
import { describe, expect, it } from 'vitest'

import { type KeyFacts, SHELL_GROUPS, shortcutFor } from '../../../../src/app/shell/keymap'
import { KEYS } from '../../../../src/components/app/keyActions'
import { keysText } from '../../../../src/components/app/keyGroups'

const none = {
  code: '',
  metaKey: false,
  ctrlKey: false,
  altKey: false,
  shiftKey: false,
  inField: false,
  inDialog: false,
}
const mac = (key: string, extra: Partial<KeyFacts> = {}): KeyFacts => ({ ...none, key, metaKey: true, ...extra })
const pc = (key: string, extra: Partial<KeyFacts> = {}): KeyFacts => ({ ...none, key, ctrlKey: true, ...extra })

describe('[INV-33] the shell keymap', () => {
  it('maps ⌘1-⌘8 to the pages in sidebar order and ⌘, to Settings; ⌘7 is Activity (S0252, the slot Query left)', () => {
    const pages = ['1', '2', '3', '4', '5', '6', '7', '8'].map((k) => shortcutFor(mac(k), true))
    expect(pages).toEqual([
      { kind: 'page', page: 'dashboards' },
      { kind: 'page', page: 'import' },
      { kind: 'page', page: 'transactions' },
      { kind: 'page', page: 'accounts' },
      { kind: 'page', page: 'budgets' },
      { kind: 'page', page: 'investments' },
      { kind: 'page', page: 'activity' },
      { kind: 'page', page: 'assistant' },
    ])
    expect(shortcutFor(mac(','), true)).toEqual({ kind: 'page', page: 'settings' })
    expect(shortcutFor(mac('9'), true)).toBeNull()
  })

  it('maps search, back, forward, refresh, the workspace and the shortcut list', () => {
    expect(shortcutFor(mac('k'), true)).toEqual({ kind: 'search' })
    expect(shortcutFor(mac('K', { shiftKey: false }), true)).toEqual({ kind: 'search' })
    expect(shortcutFor(mac('['), true)).toEqual({ kind: 'back' })
    expect(shortcutFor(mac(']'), true)).toEqual({ kind: 'forward' })
    expect(shortcutFor(mac('r'), true)).toEqual({ kind: 'refresh' })
    expect(shortcutFor(mac('o'), true)).toEqual({ kind: 'workspace' })
    expect(shortcutFor({ ...none, key: '?', shiftKey: true }, true)).toEqual({ kind: 'help' })
    expect(shortcutFor({ ...none, key: '?', shiftKey: true }, false)).toEqual({ kind: 'help' })
  })

  it('S1046 (R2-D1): ⌘/ lists the keys everywhere, also while typing in a field (where `?` types)', () => {
    expect(shortcutFor(mac('/'), true)).toEqual({ kind: 'help' })
    expect(shortcutFor(pc('/'), false)).toEqual({ kind: 'help' })
    expect(shortcutFor(mac('/', { inField: true }), true)).toEqual({ kind: 'help' })
    expect(shortcutFor(pc('/', { inField: true }), false)).toEqual({ kind: 'help' })
    // must not pass: `?` in a field types; a plain `/` is typing
    expect(shortcutFor({ ...none, key: '?', shiftKey: true, inField: true }, true)).toBeNull()
    expect(shortcutFor({ ...none, key: '/' }, true)).toBeNull()
  })

  it('S1046 (Q1): ⌘/ where `/` takes Shift (German ⇧7), on a Mac and with Ctrl elsewhere, in a field too', () => {
    const german = { code: 'Digit7', shiftKey: true }
    expect(shortcutFor(mac('/', german), true)).toEqual({ kind: 'help' })
    expect(shortcutFor(mac('/', { ...german, inField: true }), true)).toEqual({ kind: 'help' })
    expect(shortcutFor(pc('/', { ...german, inField: true }), false)).toEqual({ kind: 'help' })
    // must not pass: German ⇧7 alone types "/"; US ⌘⇧/ makes "?", which is no chord
    expect(shortcutFor({ ...none, ...german, key: '/', inField: true }, true)).toBeNull()
    expect(shortcutFor(mac('?', { code: 'Slash', shiftKey: true }), true)).toBeNull()
  })

  it('uses Ctrl, not ⌘, on Windows and Linux, and ⌘, not Ctrl, on Apple systems', () => {
    expect(shortcutFor(pc('1'), false)).toEqual({ kind: 'page', page: 'dashboards' })
    expect(shortcutFor(pc('k'), false)).toEqual({ kind: 'search' })
    expect(shortcutFor(pc('1'), true)).toBeNull() // Ctrl+1 on a Mac is not ⌘1
    expect(shortcutFor(mac('1'), false)).toBeNull() // the Windows key is not Ctrl
    expect(shortcutFor({ ...none, key: '1' }, true)).toBeNull() // a plain digit is typing
  })

  it('ignores a chord with another modifier: Alt, Shift (except ?), or both ⌘ and Ctrl', () => {
    expect(shortcutFor(mac('1', { altKey: true }), true)).toBeNull()
    // (S1046 Q1: a ⌘ digit's Shift is the layout's; US ⌘⇧1 makes "!", which is no chord)
    expect(shortcutFor(mac('!', { shiftKey: true }), true)).toBeNull()
    expect(shortcutFor(mac('1', { ctrlKey: true }), true)).toBeNull()
    expect(shortcutFor(pc('r', { shiftKey: true }), false)).toBeNull()
    expect(shortcutFor({ ...none, key: '?', shiftKey: true, altKey: true }, true)).toBeNull()
    expect(shortcutFor(mac('?', { shiftKey: true }), true)).toBeNull()
  })

  it('is silent while the user types in a field, except ⌘K and ⌘R', () => {
    for (const key of ['1', ',', '[', ']', 'o']) expect(shortcutFor(mac(key, { inField: true }), true)).toBeNull()
    expect(shortcutFor({ ...none, key: '?', shiftKey: true, inField: true }, true)).toBeNull()
    expect(shortcutFor(mac('k', { inField: true }), true)).toEqual({ kind: 'search' })
  })

  it('is silent inside an open dialog: the dialog owns the keyboard until it closes', () => {
    expect(shortcutFor(mac('1', { inDialog: true }), true)).toBeNull()
    expect(shortcutFor(mac('k', { inDialog: true }), true)).toBeNull()
    expect(shortcutFor({ ...none, key: '?', shiftKey: true, inDialog: true }, true)).toBeNull()
  })

  it('[S0203 Q1] claims ⌘R / Ctrl+R everywhere, in a field and inside a dialog: the browser never reloads by it', () => {
    for (const where of [{}, { inField: true }, { inDialog: true }, { inField: true, inDialog: true }]) {
      expect(shortcutFor(mac('r', where), true)).toEqual({ kind: 'refresh' })
      expect(shortcutFor(mac('R', where), true)).toEqual({ kind: 'refresh' })
      expect(shortcutFor({ ...none, key: 'r', ctrlKey: true, ...where }, false)).toEqual({ kind: 'refresh' })
    }
    expect(shortcutFor(mac('r', { shiftKey: true }), true)).toBeNull() // ⇧⌘R is not ours
  })

  it('[L9-13] maps ⌥T (Alt+T) to the toasts by the key code: on a Mac ⌥T types "†" (S0198, D5a)', () => {
    const altT = (extra: Partial<KeyFacts> = {}): KeyFacts => ({
      ...none,
      key: '†',
      code: 'KeyT',
      altKey: true,
      ...extra,
    })
    expect(shortcutFor(altT(), true)).toEqual({ kind: 'toasts' })
    expect(shortcutFor(altT({ key: 't' }), false)).toEqual({ kind: 'toasts' })
    expect(shortcutFor(altT({ inField: true }), true)).toBeNull() // typing: ⌥T is a character
    expect(shortcutFor(altT({ inDialog: true }), true)).toBeNull() // the dialog keeps focus (D6i)
    expect(shortcutFor(altT({ shiftKey: true }), true)).toBeNull()
    expect(shortcutFor(altT({ metaKey: true }), true)).toBeNull()
    expect(shortcutFor(altT({ ctrlKey: true }), false)).toBeNull()
    expect(shortcutFor(mac('t'), true)).toBeNull() // ⌘T is not it
    expect(shortcutFor({ ...none, key: '®', code: 'KeyR', altKey: true }, true)).toBeNull()
    expect(keysText(KEYS.shell.toasts, true)).toBe('⌥T')
    expect(keysText(KEYS.shell.toasts, false)).toBe('Alt+T')
  })

  it('writes each hint with the platform key', () => {
    expect(keysText(KEYS.shell.go.dashboards, true)).toBe('⌘1')
    expect(keysText(KEYS.shell.go.dashboards, false)).toBe('Ctrl+1')
    expect(keysText(KEYS.shell.go.settings, true)).toBe('⌘,')
    expect(keysText(KEYS.shell.help, false)).toBe('? Ctrl+/')
    expect(keysText(KEYS.shell.help, true)).toBe('? ⌘/')
    expect(keysText(KEYS.shell.escape, true)).toBe('Esc')
  })

  it('maps a plain Esc outside fields and dialogs to the shell (S0195, D1: Stay while a switch offers it)', () => {
    expect(shortcutFor({ ...none, key: 'Escape' }, true)).toEqual({ kind: 'escape' })
    expect(shortcutFor({ ...none, key: 'Escape' }, false)).toEqual({ kind: 'escape' })
    expect(shortcutFor({ ...none, key: 'Escape', inField: true }, true)).toBeNull() // the field's own
    expect(shortcutFor({ ...none, key: 'Escape', inDialog: true }, true)).toBeNull() // the dialog's own
    expect(shortcutFor(mac('Escape'), true)).toBeNull()
    expect(shortcutFor({ ...none, key: 'Escape', shiftKey: true }, true)).toBeNull()
  })

  it("writes the blocked screen's number keys as they are", () => {
    expect(keysText(KEYS.switch.choice, true)).toBe('1–4')
    expect(keysText(KEYS.switch.choice, false)).toBe('1–4')
  })

  it("lists every shortcut of the map in the ? list, in the board's groups", () => {
    expect(SHELL_GROUPS.map((g) => g.name)).toEqual(['Go to', 'Find and move', 'Workspace', 'Messages', 'Help'])
    const keys = SHELL_GROUPS.flatMap((g) => g.rows.map((r) => keysText(r.action, true)))
    expect(keys).toEqual([
      '⌘1',
      '⌘2',
      '⌘3',
      '⌘4',
      '⌘5',
      '⌘6',
      '⌘7',
      '⌘8',
      '⌘,',
      '⌘K',
      '⌘[',
      '⌘]',
      '⌘R',
      '⌘O',
      'Esc',
      '1–4',
      '⌥T',
      'Esc',
      '? ⌘/',
      'Esc',
    ])
    const rows = (name: string) =>
      SHELL_GROUPS.find((g) => g.name === name)?.rows.map((r) => ({ what: r.what, key: keysText(r.action, true) }))
    expect(rows('Messages')).toEqual([
      { what: 'Go to the newest message', key: '⌥T' },
      { what: 'Leave the messages', key: 'Esc' },
    ])
    // Every listed ⌘ chord reaches an action, except the plain keys a screen or a dialog handles itself.
    for (const r of SHELL_GROUPS.flatMap((g) => g.rows).filter((x) => x.action.chords[0]?.mod === true)) {
      const key = r.action.chords[0]?.key ?? ''
      expect(shortcutFor(mac(key), true), key).not.toBeNull()
    }
    expect(rows('Workspace')).toEqual([
      { what: 'Open the workspace menu', key: '⌘O' },
      { what: 'Stay in the current workspace while switching', key: 'Esc' },
      { what: 'Go to a choice on the blocked screen', key: '1–4' },
    ])
  })
})
