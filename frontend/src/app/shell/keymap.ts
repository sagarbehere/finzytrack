// The shell's keyboard map (INV-33, ADR-0071; S0175), as the owner reviewed it on the board `Shortcuts.dc.html`
// (2026-11-29): ⌘1-⌘8 the pages, ⌘, Settings, ⌘K search, ⌘[ and ⌘] back and forward, ⌘R refresh, ⌘O the workspace,
// `?` the shortcut list, Esc closes; Ctrl instead of ⌘ on Windows and Linux. ⌥T (Alt+T) moves focus to the newest
// toast (S0198; the owner's pick D5a on the toasts canvas, 2026-12-01). Shortcuts are silent while the user types
// in a field, except ⌘K (Esc belongs to each field, menu and dialog) and ⌘R, and silent inside an open dialog except
// ⌘R (S0203). The keys are the key registry's shell actions (`KEYS.shell`, ADR-0075, S0295): this map asks the
// registry which action a press is and never compares a key itself. Pure: a key press's facts in, the shell's action
// (or nothing) out; `useShortcuts` listens and runs the action.
import { KEYS } from '../../components/app/keyActions'
import { actionFor, chordOf, pressIs, type KeyAction, type KeyChord } from '../../components/app/keyGroups'
import { ALL_PAGES, type PageId } from './pages'

export type ShortcutAction =
  | { kind: 'page'; page: PageId }
  | { kind: 'search' }
  | { kind: 'back' }
  | { kind: 'forward' }
  | { kind: 'refresh' }
  | { kind: 'workspace' }
  | { kind: 'help' }
  /** ⌥T / Alt+T: focus the newest toast (S0198, D5a). */
  | { kind: 'toasts' }
  /** A plain Esc nothing else took (S0195, D1): the shell gives it to its screen (Stay while a switch offers it). */
  | { kind: 'escape' }

/** What the listener knows about one key press. */
export interface KeyFacts {
  key: string
  /** The key's place on the keyboard (`KeyT`): on a Mac ⌥T types "†", so the toasts' key is read by its place. */
  code: string
  metaKey: boolean
  ctrlKey: boolean
  altKey: boolean
  shiftKey: boolean
  /** Focus is in a field the user types in (`isTypingTarget`). */
  inField: boolean
  /** Focus is inside an open dialog or menu. */
  inDialog: boolean
}

const S = KEYS.shell
/** Each shell action and what it does (the pages first, in the sidebar's order). */
const ACTIONS: readonly (readonly [KeyAction, ShortcutAction])[] = [
  ...ALL_PAGES.map((p) => [S.go[p.id], { kind: 'page', page: p.id }] as const),
  [S.search, { kind: 'search' }],
  [S.back, { kind: 'back' }],
  [S.forward, { kind: 'forward' }],
  [S.workspace, { kind: 'workspace' }],
  [S.help, { kind: 'help' }],
  [S.toasts, { kind: 'toasts' }],
  [S.escape, { kind: 'escape' }],
]
const SHELL_ACTIONS = [S.refresh, ...ACTIONS.map(([a]) => a)]

/** The shell's chords, for the key registry (S0233; overflow O4): a page key may take none of them. */
export const SHELL_CHORDS: readonly KeyChord[] = SHELL_ACTIONS.flatMap((a) => a.chords)

export function shortcutFor(e: KeyFacts, apple: boolean): ShortcutAction | null {
  // ⌘R is the app's everywhere, in a field and under a dialog too (S0203, E10a; the orchestrator's Q1): it reads the
  // data on screen again, and the browser's own reload is never its effect.
  if (pressIs(S.refresh, e, apple)) return { kind: 'refresh' }
  if (e.inDialog) return null
  const found = actionFor(
    e,
    ACTIONS.map(([a]) => a),
    apple,
  )
  if (found === null) return null
  // silent while typing, but ⌘K (⌥T would type a character on a Mac)
  if (e.inField && found !== S.search) return null
  return ACTIONS.find(([a]) => a === found)?.[1] ?? null
}

/** Keys the UI writes as they are: no ⌘ or Ctrl with them. */
const PLAIN = new Set(['?', 'Esc'])
/** A range of plain number keys (the blocked screen's `1–4`). */
const RANGE = /^\d–\d$/

/** A shortcut as the UI writes it: `⌘1` on Apple systems, `Ctrl+1` elsewhere; `?`, `Esc` and the blocked screen's
 * number keys as they are; the toasts' `⌥T` as `Alt+T` off Apple systems. */
export function keyHint(key: string, apple: boolean): string {
  if (PLAIN.has(key) || RANGE.test(key)) return key
  if (key.startsWith('⌥')) return apple ? key : `Alt+${key.slice(1)}`
  return apple ? `⌘${key}` : `Ctrl+${key}`
}

interface ShellRow {
  readonly what: string
  readonly action: KeyAction
}
const row = (action: KeyAction): ShellRow => ({ what: action.words, action })

interface ShortcutRow {
  readonly what: string
  readonly key: string
}

export interface ShortcutGroup {
  readonly name: string
  readonly rows: readonly ShortcutRow[]
}

/** The `?` list's shell groups, in the board's groups, written from the registry's actions (the shell's key registry,
 * `shellKeys.ts`). ⌘O opens the workspace menu (its list of workspaces is BL-0342's); Esc and the number keys are the
 * switch screens' (S0195; the switch mock-up's Keyboard board). A "Go to" row reads as its page's name. */
export const SHELL_GROUPS: readonly { readonly name: string; readonly rows: readonly ShellRow[] }[] = [
  { name: 'Go to', rows: ALL_PAGES.map((p) => ({ what: p.label, action: S.go[p.id] })) },
  { name: 'Find and move', rows: [S.search, S.back, S.forward, S.refresh].map(row) },
  { name: 'Workspace', rows: [S.workspace, S.escape, KEYS.switch.choice].map(row) },
  { name: 'Messages', rows: [S.toasts, KEYS.messages.leave].map(row) },
  { name: 'Help', rows: [S.help, KEYS.layer.close].map(row) },
]

/** An action's key as `keyHint` takes it: `K` for ⌘K, `⌥T`, `Esc`, `?`, `1–4`. */
function hintKey(a: KeyAction): string {
  const first = chordOf(a)
  const last = a.chords[a.chords.length - 1] ?? first
  if (a.text === 'range') return `${first.key}–${last.key}`
  if (first.key === 'Escape') return 'Esc'
  if (first.alt === true) return `⌥${first.key.toUpperCase()}`
  return first.mod === true ? first.key.toUpperCase() : first.key
}

/** The `?` list's shell groups with each key as `keyHint` takes it (`keyHint(key, apple)` writes what `keysText` does). */
export const SHORTCUT_GROUPS: readonly ShortcutGroup[] = SHELL_GROUPS.map((g) => ({
  name: g.name,
  rows: g.rows.map((r) => ({ what: r.what, key: hintKey(r.action) })),
}))
