// The cell picker's highlight and what its exits keep (S1055, A-transactions TS15; B.2.3 "Editors in cells": `account`,
// `commodity`; conventions "Every dropdown filters as you type"; INV-15). Pure: the picker (`CellCombobox.vue`) holds
// the highlight as an index here, never in a widget library's state (the account field's Reka highlight needed four
// slices of fixes, S0245-S0302).
// - The list filters by what the user typed; an edit started by Enter or F2 shows the cell's text, selected, and the
//   whole list until the user types (typing replaces the text, as in every cell).
// - Nothing is highlighted until the user types or moves; typing highlights the first match, none when nothing matches.
//   ↑ ↓ move one option and stop at the ends (from none, ↓ the first, ↑ the last); Home and End the ends.
// - An exit (Enter, Tab) keeps the highlighted option; with none, the value the cell held, unless the user typed text:
//   typed text is never the value (INV-15), so text with no highlight keeps the editor open (the list says why).
// - A pick is only Enter, Tab, Shift+Tab, ⌘F or a press on an option (S1055 round 1, V2): a highlight is not a choice,
//   so leaving the editor any other way (a press elsewhere, ⌘K, ⌘/, Esc) keeps the held value.

export type HighlightMove = 'up' | 'down' | 'home' | 'end'

/** The one cap on a typed cell editor's text (IMP-0146; S1055): the chips box and a picker's search take at most this
 * many characters (UTF-16 units); longer text is refused with `TOO_LONG`, never cut or searched. */
export const CELL_TEXT_MAX = 4096
export const TOO_LONG = 'Too long: at most 4,096 characters.'

/** One option of a cell picker: its name (ledger text, drawn as text), its mark ("closed") and its badge (an
 * account's kind). */
export interface PickOption {
  readonly name: string
  readonly mark?: string | null
  readonly badge?: string | null
}

/** The highlight after the user typed `text`, over `count` options now shown: the first match, none when nothing
 * matches or the text is empty (S1055 round 1, V1: an emptied box holds no highlight, so an exit keeps the held value). */
export function highlightAfterTyping(count: number, text: string): number | null {
  return count > 0 && text !== '' ? 0 : null
}

/** The highlighted option's place in `names` now, for the name highlighted (S1055 round 1: the highlight is held by
 * name, so a list read again while the picker is open never moves it onto another name); null when it is gone. */
export function highlightIndex(names: readonly string[], name: string | null): number | null {
  if (name === null) return null
  const at = names.indexOf(name)
  return at < 0 ? null : at
}

/** The highlight after a move, over `count` options. */
export function moveHighlight(at: number | null, move: HighlightMove, count: number): number | null {
  if (count === 0) return null
  const last = count - 1
  const from = at === null ? null : Math.min(at, last)
  switch (move) {
    case 'home':
      return 0
    case 'end':
      return last
    case 'down':
      return from === null ? 0 : Math.min(last, from + 1)
    case 'up':
      return from === null ? last : Math.max(0, from - 1)
  }
}

/** What the list filters by: the typed text, or nothing before the user typed. */
export function filterOf(state: { readonly text: string; readonly typed: boolean }): string {
  return state.typed ? state.text : ''
}

export type ExitValue = { readonly keep: string } | { readonly stay: true }

/** What an exit keeps: the highlighted option, else the held value; typed text with no highlight keeps the editor
 * open. */
export function exitValue(state: {
  readonly shown: readonly string[]
  readonly highlight: number | null
  readonly held: string
  readonly text: string
  readonly typed: boolean
}): ExitValue {
  const { shown, highlight } = state
  if (highlight !== null) {
    const name = shown[highlight]
    return name === undefined ? { stay: true } : { keep: name }
  }
  if (state.typed && state.text !== '') return { stay: true }
  return { keep: state.held }
}

const folded = (text: string) => text.normalize('NFC').toLowerCase()

/** Whether `name` matches `search`: it contains it anywhere, case ignored, both in NFC (conventions, MR2-12, as the
 * account picker's `choices.ts`). An empty search matches everything. */
export function matches(name: string, search: string): boolean {
  return folded(name).includes(folded(search))
}

/** `name` cut around its first match of `search` (before, match, after), for drawing the match in bold; the whole name
 * alone when nothing is typed, nothing matches, or folding changes its length (then a cut could split a character). */
export function matchParts(name: string, search: string): readonly string[] {
  const f = folded(name)
  const s = folded(search)
  const at = s === '' || f.length !== name.length ? -1 : f.indexOf(s)
  return at < 0 ? [name] : [name.slice(0, at), name.slice(at, at + s.length), name.slice(at + s.length)]
}
