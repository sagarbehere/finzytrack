// [INV-33] ⌘ keys as Ctrl keys on Windows and Linux (S0315, BL-0510; ADR-0075 item 4; conventions §5 "On Windows and
// Linux"). Over every action of the key registry with a ⌘ chord (`KEY_ACTIONS`), in the Windows form (`apple` false):
// the chord is the same key with Ctrl; the Windows key (Linux's Super, `metaKey` there) never stands in for Ctrl, nor
// joins it; Ctrl+Alt is no ⌘ chord. A character typed with AltGr, as Chromium (WebView2) reports it, with neither
// Ctrl nor Alt (`PlatformKeyMap::ReplaceControlAndAltWithAltGraph`), is a typed character and no shortcut.
// @regression-guard (S0315): the slice checks the built matcher; these pass on its base by design (D3, D4).
import { describe, expect, it } from 'vitest'

import { KEY_ACTIONS } from '../../../src/components/app/keyActions'
import { matchesChord, typedCharacter, type KeyChord, type PressFacts } from '../../../src/components/app/keyGroups'

const letter = (k: string) => /^[a-z]$/i.test(k)
/** The press of `c` with the given modifiers, as a keyboard with a US layout sends it. */
function pressOf(c: KeyChord, mods: { ctrl?: boolean; meta?: boolean; alt?: boolean }): PressFacts {
  return {
    key: c.key,
    code: letter(c.key) ? `Key${c.key.toUpperCase()}` : '',
    ctrlKey: mods.ctrl === true,
    metaKey: mods.meta === true,
    altKey: mods.alt === true,
    shiftKey: c.shift === true,
  }
}

const MOD_CHORDS: readonly (readonly [string, KeyChord])[] = KEY_ACTIONS.flatMap((a) =>
  a.chords.filter((c) => c.mod === true).map((c) => [a.id, c] as const),
)
const ALL_CHORDS = KEY_ACTIONS.flatMap((a) => a.chords)
const anyChord = (e: PressFacts, apple: boolean) => ALL_CHORDS.some((c) => matchesChord(c, e, apple))

describe('[INV-33] S0315: ⌘ chords in the Windows and Linux form', () => {
  it('the inventory: every built ⌘ chord of the registry (the shell, the table, the review)', () => {
    // 9 Go to (⌘1-⌘8, ⌘,), ⌘K ⌘[ ⌘] ⌘R ⌘O, ⌘/ (S1046: the key list, R2-D1), ⌘↑ ⌘↓ ⌘A ⌘C ⌘F (S1027: the filter bar,
    // JA-24), ⌘↵ ⌘S, ⌘E (S1058: the posting editor, JA-37), ⌘S (S1066: the Transactions page's Save, Δ1), ⌘⌫ and ⌘Z
    // (S1067: Delete in the draft, R2-D32; the draft's last step, J-D4): 26. A new ⌘ chord joins the checks below by
    // itself.
    expect(MOD_CHORDS.length).toBe(26)
  })

  it.each(MOD_CHORDS)('%s: Ctrl is the chord; Win, Ctrl+Win and Ctrl+Alt are not; Ctrl is not the Mac form', (_, c) => {
    expect(matchesChord(c, pressOf(c, { ctrl: true }), false)).toBe(true)
    expect(matchesChord(c, pressOf(c, { meta: true }), false)).toBe(false)
    expect(matchesChord(c, pressOf(c, { ctrl: true, meta: true }), false)).toBe(false)
    expect(matchesChord(c, pressOf(c, { ctrl: true, alt: true }), false)).toBe(false)
    expect(matchesChord(c, pressOf(c, { ctrl: true }), true)).toBe(false)
  })

  it('the Windows key with a letter is no shortcut (Win+D shows the desktop; Super+A on Linux)', () => {
    for (const key of ['a', 'c', 'd', 'k', 'r', '1'])
      expect(anyChord({ key, code: '', metaKey: true, ctrlKey: false, altKey: false, shiftKey: false }, false)).toBe(
        false,
      )
  })

  it('a character typed with AltGr (Chromium on Windows: neither Ctrl nor Alt) types and is no shortcut', () => {
    // Polish ą (AltGr+A), German @ (AltGr+Q) and € (AltGr+E), { (AltGr+7)
    for (const [key, code] of [
      ['ą', 'KeyA'],
      ['@', 'KeyQ'],
      ['€', 'KeyE'],
      ['{', 'Digit7'],
    ] as const) {
      const e: PressFacts = { key, code, metaKey: false, ctrlKey: false, altKey: false, shiftKey: false }
      expect(typedCharacter(e)).toBe(key)
      expect(anyChord(e, false)).toBe(false)
    }
  })

  it('Ctrl+Alt with a letter (a press that types nothing, or AltGr as another engine reports it) is no shortcut', () => {
    for (const key of ['a', 'c', 'j', 'k', 'o', 'r', 's', 't'])
      for (const apple of [false, true]) {
        const e: PressFacts = {
          key,
          code: `Key${key.toUpperCase()}`,
          metaKey: false,
          ctrlKey: true,
          altKey: true,
          shiftKey: false,
        }
        expect(anyChord(e, apple)).toBe(false)
        expect(typedCharacter(e)).toBeNull()
      }
  })
})
