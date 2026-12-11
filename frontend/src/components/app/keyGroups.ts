// The key registry (INV-33; A-transactions.md Part B, B.1.5 "The page's keys", overflow O4; S0233): the groups the `?`
// list shows and the chords they reserve, in one place for the shell and the tables. The app provides one registry
// (`provideKeyGroups`) holding the shell's groups and chords (`app/shell/shellKeys.ts`); a component adds a group while
// it is mounted (`useKeyGroup`: a DataTable's "This table"), and ShortcutsDialog lists `groups`. components/app reaches
// neither the shell nor the platform, so the registry is a port, as the table's clipboard is.
//
// A chord is a key with its modifiers: `mod` is ⌘ on Apple systems and Ctrl elsewhere. A printable key carries its own
// Shift (`R` is Shift+r, `?` is Shift+/ on most layouts), so `shift` is read only for named keys (↓, F10); a letter
// with ⌘ or ⌥ is one key whatever its case. `pageKeyProblems` refuses a page key that equals a table key or a shell
// chord (O4): the DataTable throws on it in development and tests. **A page's letter shortcuts on a table are ⌥+letter**
// (owner, 2026-12-04: "Typing always edits; the shortcuts move to ⌥+letter everywhere on the grid"; S0237): a page key
// that is a printable key with neither ⌘ nor ⌥ is refused too, since every printable key on a grid cell types into it.
// ⌥+letter is matched by the key's place (`code`: `KeyO`), never its character: on a Mac ⌥O types ø, ⌥J types ∆,
// and ⌥U or ⌥N starts a dead key (`Dead`).
import { computed, getCurrentInstance, inject, onBeforeUnmount, provide, shallowRef, watch } from 'vue'
import type { ComputedRef, InjectionKey } from 'vue'

export interface KeyChord {
  /** `KeyboardEvent.key`: a printable character (`o`, `R`, `.`, ` `) or a named key (`ArrowDown`, `F10`). */
  readonly key: string
  /** ⌘ on Apple systems, Ctrl elsewhere. */
  readonly mod?: boolean
  /** ⌥ on Apple systems, Alt elsewhere. */
  readonly alt?: boolean
  /** Shift, for a named key only (a printable key carries its own). */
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

/** One string per chord, equal for two chords that are the same key press. */
export function chordId(c: KeyChord): string {
  const letter = printable(c.key) && (c.mod === true || c.alt === true) ? c.key.toLowerCase() : c.key
  const shift = c.shift === true && !printable(c.key)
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

/** A chord as the UI writes it: `⌘C` and `⇧↓` on Apple systems, `Ctrl+C` and `Shift+↓` elsewhere. */
export function chordText(c: KeyChord, apple: boolean): string {
  const name = NAMES[c.key] ?? (printable(c.key) && (c.mod === true || c.alt === true) ? c.key.toUpperCase() : c.key)
  const mods = [
    c.mod === true ? (apple ? '⌘' : 'Ctrl+') : '',
    c.alt === true ? (apple ? '⌥' : 'Alt+') : '',
    c.shift === true && !printable(c.key) ? (apple ? '⇧' : 'Shift+') : '',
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

/** The press is this chord: the same key and exactly its modifiers (⌘ on Apple, Ctrl elsewhere). */
export function matchesChord(c: KeyChord, e: PressFacts, apple: boolean): boolean {
  const mod = apple ? e.metaKey : e.ctrlKey
  const other = apple ? e.ctrlKey : e.metaKey
  if (other || mod !== (c.mod === true) || e.altKey !== (c.alt === true)) return false
  if (!printable(c.key) && e.shiftKey !== (c.shift === true)) return false
  // ⌥+letter by its place on the keyboard (`KeyO`), whatever character the layout makes of it (ø, a dead key)
  if (c.alt === true && /^[a-z]$/i.test(c.key)) return e.code === `Key${c.key.toUpperCase()}`
  // a letter with ⌘ or ⌥ by its letter, whatever its case
  return c.mod === true || c.alt === true ? e.key.toLowerCase() === c.key.toLowerCase() : e.key === c.key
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
