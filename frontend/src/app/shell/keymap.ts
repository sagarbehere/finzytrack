// The shell's keyboard map (INV-33, ADR-0071; S0175), as the owner reviewed it on the board `Shortcuts.dc.html`
// (2026-11-29): ⌘1-⌘8 the pages, ⌘, Settings, ⌘K search, ⌘[ and ⌘] back and forward, ⌘R refresh, ⌘O the workspace,
// `?` the shortcut list, Esc closes; Ctrl instead of ⌘ on Windows and Linux. ⌥T (Alt+T) moves focus to the newest
// toast (S0198; the owner's pick D5a on the toasts canvas, 2026-12-01). Shortcuts are silent while the user types
// in a field, except ⌘K (Esc belongs to each field, menu and dialog) and ⌘R, and silent inside an open dialog except
// ⌘R (S0203). Pure: a key
// press's facts in, the shell's action (or nothing) out; `useShortcuts` listens and runs the action.
import type { KeyChord } from '../../components/app/keyGroups'
import { PAGES, SETTINGS, type PageId } from './pages'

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

const CHORDS: Record<string, ShortcutAction> = {
  ...Object.fromEntries(PAGES.map((p) => [p.key, { kind: 'page', page: p.id } as const])),
  [SETTINGS.key]: { kind: 'page', page: SETTINGS.id },
  k: { kind: 'search' },
  '[': { kind: 'back' },
  ']': { kind: 'forward' },
  r: { kind: 'refresh' },
  o: { kind: 'workspace' },
}

/** The shell's chords, for the key registry (S0233; overflow O4): a page key may take none of them. */
export const SHELL_CHORDS: readonly KeyChord[] = [
  ...Object.keys(CHORDS).map((key) => ({ key, mod: true })),
  { key: '?' },
  { key: 't', alt: true },
  { key: 'Escape' },
]

export function shortcutFor(e: KeyFacts, apple: boolean): ShortcutAction | null {
  const mod = apple ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey
  // ⌘R is the app's everywhere, in a field and under a dialog too (S0203, E10a; the orchestrator's Q1): it reads the
  // data on screen again, and the browser's own reload is never its effect.
  if (mod && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'r') return { kind: 'refresh' }
  if (e.inDialog) return null
  if (e.altKey) {
    // ⌥T / Alt+T alone: never while typing (⌥T types a character on a Mac), never with another modifier.
    const toasts = e.code === 'KeyT' && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.inField
    return toasts ? { kind: 'toasts' } : null
  }
  if (!mod) {
    // `?` is Shift with / on most layouts; no ⌘ or Ctrl with it.
    if (e.key === '?' && !e.metaKey && !e.ctrlKey && !e.inField) return { kind: 'help' }
    if (e.key === 'Escape' && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.inField) return { kind: 'escape' }
    return null
  }
  if (e.shiftKey) return null
  const action = CHORDS[e.key.toLowerCase()]
  if (action === undefined) return null
  if (e.inField && action.kind !== 'search') return null
  return action
}

/** Keys the UI writes as they are: no ⌘ or Ctrl with them. */
const PLAIN = new Set(['?', 'Esc', '1–3'])

/** A shortcut as the UI writes it: `⌘1` on Apple systems, `Ctrl+1` elsewhere; `?`, `Esc` and the blocked screen's
 * number keys as they are; the toasts' `⌥T` as `Alt+T` off Apple systems. */
export function keyHint(key: string, apple: boolean): string {
  if (PLAIN.has(key)) return key
  if (key.startsWith('⌥')) return apple ? key : `Alt+${key.slice(1)}`
  return apple ? `⌘${key}` : `Ctrl+${key}`
}

interface ShortcutRow {
  readonly what: string
  readonly key: string
}

export interface ShortcutGroup {
  readonly name: string
  readonly rows: readonly ShortcutRow[]
}

/** The `?` list, in the board's groups. ⌘O opens the workspace menu (its list of workspaces is BL-0342's); Esc and
 * the number keys are the switch screens' (S0195; the switch mock-up's Keyboard board). */
export const SHORTCUT_GROUPS: readonly ShortcutGroup[] = [
  { name: 'Go to', rows: [...PAGES, SETTINGS].map((p) => ({ what: p.label, key: p.key })) },
  {
    name: 'Find and move',
    rows: [
      { what: 'Search for a page', key: 'K' },
      { what: 'Go back', key: '[' },
      { what: 'Go forward', key: ']' },
      { what: 'Refresh the page', key: 'R' },
    ],
  },
  {
    name: 'Workspace',
    rows: [
      { what: 'Open the workspace menu', key: 'O' },
      { what: 'Stay in the current workspace while switching', key: 'Esc' },
      { what: 'Go to a choice on the blocked screen', key: '1–3' },
    ],
  },
  {
    name: 'Messages',
    rows: [
      { what: 'Go to the newest message', key: '⌥T' },
      { what: 'Leave the messages', key: 'Esc' },
    ],
  },
  {
    name: 'Help',
    rows: [
      { what: 'Show this list', key: '?' },
      { what: 'Close a dialog, menu or this list', key: 'Esc' },
    ],
  },
]
