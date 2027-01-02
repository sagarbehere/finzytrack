// The key registry (INV-33; ADR-0075; A-transactions.md Part B, B.1.5 "The page's keys", overflow O4; S0233, S0295):
// every keyboard shortcut is an action (`KeyAction`: an id, its words, its scope, the page or dialog it belongs to, and
// its default chords), listed once in the catalogue `keyActions.ts` (the gallery's specimens in
// `app/gallery/galleryKeys.ts`). A handler asks this module which action a press is (`pressIs`, `actionFor`,
// `chordIndex`) and never compares a key itself: the lint rule `ft/keys-through-registry` (`scripts/keys-rule.mjs`)
// refuses a key read anywhere else in src but a widget's own WAI-ARIA keys, each marked native on its line. Labels,
// `aria-keyshortcuts`, menu hints and the `?` list are written from the actions (`keysText`, `ariaKeys`), and the
// clash rules (conventions §5: one meaning per key in a scope; a page key takes no table or shell key; a page's letter
// takes ⌥) are checked over the whole registry (`registryProblems`, in tests). The app provides one `KeyRegistry`
// (`provideKeyGroups`) holding the shell's `?` groups and chords (`app/shell/shellKeys.ts`); a component adds a group
// while it is mounted (`useKeyGroup`: a DataTable's "This table"), and ShortcutsDialog lists `groups`. components/app
// reaches neither the shell nor the platform, so the registry is a port, as the table's clipboard is.
//
// A chord is a key with its modifiers: `mod` is ⌘ on Apple systems and Ctrl elsewhere (the other one refuses). How a
// press matches (ADR-0075 decision 3; conventions §5, owner 2026-12-04): ⌥ is exact; ⌥+letter is matched by the key's
// place (`code`: `KeyO`), never its character (on a Mac ⌥O types ø, ⌥J types ∆, ⌥U starts a dead key); ⌘+letter by its
// letter, and by its place only when the layout's key types no ASCII character (Cyrillic, Greek), so Dvorak's ⌘J on
// QWERTY's C is not ⌘C and Dvorak's ⌘. on QWERTY's E is not ⌘E. A letter's case never matters (Caps Lock): with ⌘ or
// ⌥ the Shift is exactly the chord's `shift`, and the chord's identity (`chordId`, the clash rules) and its labels
// (`chordText`, `ariaKeys`) read the same `shift`. Without ⌘ or ⌥ a printable key carries its own Shift (`?` is Shift+/ on most
// layouts, `/` Shift+7 on German), and a named key's Shift is exact (Space counts as named). `pageKeyProblems` refuses
// a page key that equals a table key or a shell chord (O4): the DataTable throws on it in development and tests.
// **A page's letter shortcuts are ⌥+letter** (owner, 2026-12-04: "Typing always edits; the shortcuts move to
// ⌥+letter everywhere on the grid"; S0237): a page key that is a printable key with neither ⌘ nor ⌥ is refused too.
import { computed, getCurrentInstance, inject, onBeforeUnmount, provide, shallowRef, watch } from 'vue'
import type { ComputedRef, InjectionKey } from 'vue'

export interface KeyChord {
  /** `KeyboardEvent.key`: a printable character (`o`, `R`, `.`, ` `) or a named key (`ArrowDown`, `F10`). */
  readonly key: string
  /** ⌘ on Apple systems, Ctrl elsewhere. */
  readonly mod?: boolean
  /** ⌥ on Apple systems, Alt elsewhere. */
  readonly alt?: boolean
  /** Shift: with a named key, or with ⌘ or ⌥ (a plain printable key carries its own, `?`; so does ⌘ with a character
   * that is not a letter, `/`, S1046). A letter's case is not Shift (`K` and `k` are one chord). */
  readonly shift?: boolean
}

interface KeyRow {
  readonly what: string
  /** The keys as the UI writes them on this platform: `⌘C`, `↑ ↓`, `. ⇧F10`. */
  readonly keys: string
}

export interface KeyGroup {
  readonly name: string
  readonly rows: readonly KeyRow[]
}

const printable = (key: string) => /^.$/u.test(key)
/** A key whose Shift is read exactly without ⌘ or ⌥: a named key, and Space (Shift+Space types no other character). */
const named = (key: string) => !printable(key) || key === ' '
const letter = (key: string) => /^[a-z]$/i.test(key)
/** The other characters a ⌥ chord may have, by their key's place: a Mac's ⌥[ types “ (S2538; the two keys right of P). */
const PLACES: Readonly<Record<string, string>> = { '[': 'BracketLeft', ']': 'BracketRight' }
/** A ⌘ chord on a printable character that is not a letter (`/`, `?`, `,`, `[`, a digit): it is matched by the
 * character the layout makes, whatever Shift it took (S1046, Q1; conventions §5): a German Mac types `/` with ⇧7, so
 * ⌘/ is ⌘⇧7 there, and on a French one the digits take Shift. Its Shift never counts, in the matcher, the clash rules
 * and the labels alike. */
const produced = (c: KeyChord) => c.mod === true && c.alt !== true && !named(c.key) && !letter(c.key)
/** The chord's Shift counts: with a named key, or with ⌘ or ⌥ (never on a `produced` chord). */
const shifted = (c: KeyChord) => c.shift === true && !produced(c) && (named(c.key) || c.mod === true || c.alt === true)

/** One string per chord, equal for two chords that are the same key press. */
export function chordId(c: KeyChord): string {
  const letter = printable(c.key) && (c.mod === true || c.alt === true) ? c.key.toLowerCase() : c.key
  const shift = shifted(c)
  return [c.mod === true ? 'mod' : '', c.alt === true ? 'alt' : '', shift ? 'shift' : '', letter].join('+')
}

const NAMES: Readonly<Record<string, string>> = {
  ArrowUp: '↑',
  ArrowDown: '↓',
  ArrowLeft: '←',
  ArrowRight: '→',
  ' ': 'Space',
  Escape: 'Esc',
}

/** A chord as the UI writes it: `⌘C` and `⇧↓` on Apple systems, `Ctrl+C` and `Shift+↓` elsewhere; ⌘ with Enter is
 * `⌘↵` there (a Mac's way), `Ctrl+Enter` elsewhere, and a plain Enter is `Enter`. */
export function chordText(c: KeyChord, apple: boolean): string {
  const name =
    (apple && c.mod === true && c.key === 'Enter' ? '↵' : undefined) ??
    NAMES[c.key] ??
    (printable(c.key) && (c.mod === true || c.alt === true) ? c.key.toUpperCase() : c.key)
  const mods = [
    c.mod === true ? (apple ? '⌘' : 'Ctrl+') : '',
    c.alt === true ? (apple ? '⌥' : 'Alt+') : '',
    shifted(c) ? (apple ? '⇧' : 'Shift+') : '',
  ]
  return `${mods.join('')}${name}`
}

/** What a key press is, as the matcher reads it. */
export interface PressFacts {
  readonly key: string
  readonly code: string
  readonly metaKey: boolean
  readonly ctrlKey: boolean
  readonly altKey: boolean
  readonly shiftKey: boolean
}

/** A key press's facts, copied from its event (a pure key map takes these with its own facts beside them). */
export function pressFacts(e: PressFacts): PressFacts {
  return { key: e.key, code: e.code, metaKey: e.metaKey, ctrlKey: e.ctrlKey, altKey: e.altKey, shiftKey: e.shiftKey }
}

/** The press is this chord: the same key and exactly its modifiers (⌘ on Apple, Ctrl elsewhere; the rules above;
 * Shift as the layout needs it for a ⌘ chord on a character that is not a letter). */
export function matchesChord(c: KeyChord, e: PressFacts, apple: boolean): boolean {
  const mod = apple ? e.metaKey : e.ctrlKey
  const other = apple ? e.ctrlKey : e.metaKey
  if (other || mod !== (c.mod === true) || e.altKey !== (c.alt === true)) return false
  if (c.mod === true || c.alt === true) {
    // ⌘ with a character the layout makes (⌘/ is ⌘⇧7 on a German Mac): the character, Shift as the layout needs it
    if (produced(c)) return e.key === c.key
    if (e.shiftKey !== (c.shift === true)) return false
    if (c.alt === true && Object.hasOwn(PLACES, c.key)) return e.code === PLACES[c.key]
    if (!letter(c.key)) return e.key === c.key
    const place = `Key${c.key.toUpperCase()}`
    // ⌥+letter by its place on the keyboard, whatever character the layout makes of it (ø, a dead key)
    if (c.alt === true) return e.code === place
    // ⌘+letter by its letter, whatever its case; by its place only on a layout whose key types no ASCII character
    return e.key.toLowerCase() === c.key.toLowerCase() || (/^[^\x00-\x7f]$/u.test(e.key) && e.code === place)
  }
  if (named(c.key) && e.shiftKey !== (c.shift === true)) return false
  return e.key === c.key
}

/** The scope an action's chord means something in (conventions §5): the shell everywhere; the table on a DataTable;
 * the editor in a table's open cell (its Enter, Tab and Esc keep, move and cancel); a page's own keys; a dialog's or a
 * popup's while it is open; a tab list's on a focused tab (S2538). */
export type KeyScope = 'shell' | 'table' | 'editor' | 'page' | 'dialog' | 'tablist'

/** One shortcut (ADR-0075): its id (`activity.next_not_reviewed`), its words, its scope, the page or dialog it belongs
 * to (`app` for the shell, `table`, `editor`, `activity`, `review`), and its default chords. */
export interface KeyAction {
  readonly id: string
  readonly words: string
  readonly scope: KeyScope
  readonly where: string
  readonly chords: readonly KeyChord[]
  /** How its chords are written together: each one, spaced (`. ⇧F10`), or as a range (`1–4`). */
  readonly text?: 'range'
  /** The widget library handles it (Reka closes a popup on Esc); it is listed for the `?` list and the clash rules. */
  readonly native?: true
}

/** The action's first chord (a page key or a menu item names one). */
export function chordOf(action: KeyAction): KeyChord {
  const first = action.chords[0]
  if (first === undefined) throw new Error(`key action ${action.id} has no chord`)
  return first
}

/** A page key for a DataTable (its `keys`): the action's chord and words, and what it runs. */
export function pageKey<R>(
  action: KeyAction,
  run: R,
): { readonly key: KeyChord; readonly label: string; readonly run: R } {
  return { key: chordOf(action), label: action.words, run }
}

/** The press is this action (one of its chords). */
export function pressIs(action: KeyAction, e: PressFacts, apple: boolean): boolean {
  return action.chords.some((c) => matchesChord(c, e, apple))
}

/** The first of `actions` the press is, or null. */
export function actionFor<A extends KeyAction>(e: PressFacts, actions: readonly A[], apple: boolean): A | null {
  return actions.find((a) => pressIs(a, e, apple)) ?? null
}

/** Which of the action's chords the press is (the blocked screen's 1-3), or -1. */
export function chordIndex(action: KeyAction, e: PressFacts, apple: boolean): number {
  return action.chords.findIndex((c) => matchesChord(c, e, apple))
}

/** The action's keys as the UI writes them on this platform: `⌘K`, `Alt+J`, `. ⇧F10`, `1–3`. */
export function keysText(action: KeyAction, apple: boolean): string {
  const texts = action.chords.map((c) => chordText(c, apple))
  return action.text === 'range' && texts.length > 1
    ? `${texts[0] ?? ''}–${texts[texts.length - 1] ?? ''}`
    : texts.join(' ')
}

const ARIA_NAMES: Readonly<Record<string, string>> = { ' ': 'Space' }
function ariaChord(c: KeyChord, apple: boolean): string {
  const parts = [
    c.mod === true ? (apple ? 'Meta' : 'Control') : '',
    c.alt === true ? 'Alt' : '',
    shifted(c) ? 'Shift' : '',
    ARIA_NAMES[c.key] ?? (letter(c.key) && (c.mod === true || c.alt === true) ? c.key.toUpperCase() : c.key),
  ]
  return parts.filter((p) => p !== '').join('+')
}

/** The action's keys as `aria-keyshortcuts` names them (`Meta+K`, `Control+,`, `Alt+J`, `. Shift+F10`); `index`: one
 * chord only (a choice's own number). */
export function ariaKeys(action: KeyAction, apple: boolean, index?: number): string {
  const chords = index === undefined ? action.chords : action.chords.slice(index, index + 1)
  return chords.map((c) => ariaChord(c, apple)).join(' ')
}

/** The press has ⌘, Ctrl or ⌥ (a widget's own keys take none: a roving list ignores ⌥↓). */
export function withModifier(e: PressFacts): boolean {
  return e.metaKey || e.ctrlKey || e.altKey
}

/** A character the press types into a field or an editable cell: a printable key with no ⌘, Ctrl or ⌥; not Space, and
 * not a named key (`Dead`, `F2`, `Enter`, `Unidentified`: every named key is two or more ASCII letters and digits; a
 * typed character, an emoji included, never is). Native typing, read here so no handler reads the key itself. */
export function typedCharacter(e: PressFacts): string | null {
  if (e.metaKey || e.ctrlKey || e.altKey) return null
  return e.key !== '' && e.key !== ' ' && !/^[A-Za-z][A-Za-z0-9]+$/.test(e.key) ? e.key : null
}

/** Every clash in a registry (conventions §5; in tests over the product's and the gallery's actions): a chord with
 * two meanings in one scope and place, and each page's keys against the table's and the editor's keys and the shell's
 * chords (`pageKeyProblems`). Each problem names the key, as `chordText` writes it on `apple`. */
export function registryProblems(actions: readonly KeyAction[], apple = true): string[] {
  const out: string[] = []
  const seen = new Map<string, string>()
  for (const a of actions.filter((x) => x.scope !== 'page'))
    for (const c of a.chords) {
      const at = `${a.scope}:${a.where}:${chordId(c)}`
      const before = seen.get(at)
      if (before !== undefined) out.push(`${chordText(c, apple)} is both ${before} and ${a.id}`)
      else seen.set(at, a.id)
    }
  const chordsOf = (scopes: readonly KeyScope[]) =>
    actions.filter((a) => scopes.includes(a.scope)).flatMap((a) => a.chords)
  const table = chordsOf(['table', 'editor'])
  const shell = chordsOf(['shell'])
  const pages = new Map<string, KeyAction[]>()
  for (const a of actions.filter((x) => x.scope === 'page')) pages.set(a.where, [...(pages.get(a.where) ?? []), a])
  for (const [where, keys] of pages)
    for (const p of pageKeyProblems(
      keys.flatMap((a) => a.chords.map((key) => ({ key }))),
      table,
      shell,
      apple,
    ))
      out.push(`${where}: ${p}`)
  return out
}

/** The page keys that may not be declared (O4): one equal to a table key, a shell chord or another page key. Each
 * problem names the key, as `chordText` writes it on `apple`. */
export function pageKeyProblems(
  page: readonly { readonly key: KeyChord }[],
  table: readonly KeyChord[],
  shell: readonly KeyChord[],
  apple = true,
): string[] {
  const tableIds = new Set(table.map(chordId))
  const shellIds = new Set(shell.map(chordId))
  const seen = new Set<string>()
  const out: string[] = []
  for (const { key } of page) {
    const id = chordId(key)
    const text = chordText(key, apple)
    if (shellIds.has(id)) out.push(`the page key ${text} is the shell’s`)
    else if (tableIds.has(id)) out.push(`the page key ${text} is the table’s`)
    else if (seen.has(id)) out.push(`the page key ${text} is declared twice`)
    else if (printable(key.key) && key.mod !== true && key.alt !== true)
      out.push(`the page key ${text} needs ⌥: on a table every typed character edits (a letter shortcut is ⌥+letter)`)
    seen.add(id)
  }
  return out
}

/** The page keys a shipped build keeps (O4): each one on its own against the table's keys, the shell's chords and the
 * keys kept before it, so one refused key never drops the keys after it (S0233 verifier F3). */
export function keepAccepted<K extends { readonly key: KeyChord }>(
  page: readonly K[],
  table: readonly KeyChord[],
  shell: readonly KeyChord[],
): K[] {
  const kept: K[] = []
  for (const k of page) if (pageKeyProblems([...kept, k], table, shell).length === 0) kept.push(k)
  return kept
}

export interface KeyRegistry {
  /** The `?` list's groups: the shell's, then each mounted component's; groups of one name are merged, a row shown
   * once. */
  readonly groups: ComputedRef<readonly KeyGroup[]>
  /** The shell's chords. */
  readonly chords: readonly KeyChord[]
  /** `chordId` of each of the shell's chords. */
  readonly reserved: ReadonlySet<string>
  /** Adds a group; the function returned removes it. */
  add(group: KeyGroup): () => void
}

export function createKeyRegistry(shell: readonly KeyGroup[], chords: readonly KeyChord[]): KeyRegistry {
  const added = shallowRef<readonly { readonly group: KeyGroup }[]>([])
  const groups = computed(() => {
    const byName = new Map<string, KeyRow[]>()
    for (const g of [...shell, ...added.value.map((a) => a.group)]) {
      const rows = byName.get(g.name) ?? []
      for (const r of g.rows) if (!rows.some((x) => x.what === r.what && x.keys === r.keys)) rows.push(r)
      byName.set(g.name, rows)
    }
    return [...byName].map(([name, rows]) => ({ name, rows }))
  })
  return {
    groups,
    chords,
    reserved: new Set(chords.map(chordId)),
    add(group) {
      const entry = { group }
      added.value = [...added.value, entry]
      return () => {
        added.value = added.value.filter((a) => a !== entry)
      }
    },
  }
}

const registryKey: InjectionKey<KeyRegistry> = Symbol('ft-key-groups')

export function provideKeyGroups(registry: KeyRegistry): void {
  provide(registryKey, registry)
}

/** The app's registry, or null where none is provided (a component mounted alone: nothing is listed). */
export function useKeyRegistry(): KeyRegistry | null {
  return inject(registryKey, null)
}

/** Lists `group()` in the `?` list while the calling component is mounted (null: nothing), following its changes. */
export function useKeyGroup(group: () => KeyGroup | null): void {
  const registry = useKeyRegistry()
  if (registry === null || getCurrentInstance() === null) return
  let remove: (() => void) | null = null
  watch(
    group,
    (g) => {
      remove?.()
      remove = g === null ? null : registry.add(g)
    },
    { immediate: true },
  )
  onBeforeUnmount(() => {
    remove?.()
    remove = null
  })
}
