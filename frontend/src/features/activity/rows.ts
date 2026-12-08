// What one row of the Activity list says (S0252; S-U2 Part A "Words used on these screens", "The Activity page" table,
// "Outside-change rows"; boards 1, 3, 7), pure (INV-12): who made a change, its status markers, its review mark, how
// many net-effect lines are not drawn, and an outside row's sentence and details. Every text a change holds is ledger or
// caller text (`UntrustedText`): it is only ever drawn as text. The window adds, compares or rounds no amount (EP-23):
// the counts here are counts of lines.
import type { ChangeParty, ListedChange, OutsideChange } from '../../api/schemas'
import { formatCount } from '../../domain/format'

/** The names of the two fixed parties; an agent that claims one of them is told apart ("You (an agent)"). */
export const YOU = 'You'
export const ASSISTANT = 'AI Assistant'
const AN_AGENT = ' (an agent)'

/** A claimed name folded as a reader may take it: letters only, case folded, the look-alike digits and signs read as
 * the letters they pass for (0 as o; 1, l, | and ! as i), white space and punctuation gone. */
const fold = (name: string): string =>
  name
    .toLowerCase()
    .replace(/0/g, 'o')
    .replace(/[1l|!]/g, 'i')
    .replace(/[^a-z]/g, '')
const FIXED = [fold(YOU), fold(ASSISTANT)]
const PRINTABLE = /^[\x20-\x7e]*$/

/** The words a claimed name is drawn with (S0255, BL-0441; S-U2 Part A "Words used on these screens": "You" comes only
 * from the window, "AI Assistant" only from the built-in assistant). A claimed name is free text (the server takes 1 to
 * 100 printable ASCII characters, `claimed_client`), drawn where the browser folds white space and a screen reader
 * reads it as words. So a name that holds a fixed party's words as a reader may take them ("AI  Assistant", "you",
 * "Y0u", "Claude Desktop, saved by You"), or a character the server never sends, is followed by "(an agent)": the
 * window's words are then never read from a claimed name alone, and "saved by You" never ends a name. A character
 * outside printable ASCII is drawn as U+FFFD, so no direction mark turns the words around. Every place that draws a
 * claimed name uses this (the Who column, the card, ⌘C, the Who menu and its button). */
export function claimedName(name: string): string {
  const printable = PRINTABLE.test(name)
  const drawn = printable ? name : name.replace(/[^\x20-\x7e]/g, '\ufffd')
  const folded = fold(name)
  const fixed = !printable || FIXED.some((f) => folded.includes(f))
  return fixed ? `${drawn}${AN_AGENT}` : drawn
}

/** A party as the list names it: the window is "You" (only `kind: window` is, never a claimed name); the built-in
 * assistant "AI Assistant"; an agent the name it gave (`claimedName`), or "An agent" when it gave none. */
export function partyName(p: ChangeParty): string {
  if (p.kind === 'window') return YOU
  if (p.kind === 'assistant') return ASSISTANT
  const name = p.client
  return name === null || name === '' ? 'An agent' : claimedName(name)
}

/** The Who cell: the proposer, and "saved by" the applier when another party saved it. */
export function whoText(c: ListedChange): string {
  const a = partyName(c.proposer)
  const b = partyName(c.applier)
  const same = c.proposer.kind === c.applier.kind && c.proposer.client === c.applier.client
  return same ? a : `${a}, saved by ${b}`
}

/** A status marker: its short words, what a screen reader hears, and whether it is a problem drawn in red. */
export interface Marker {
  readonly id: 'breaks' | 'unknown' | 'not-saved' | 'saving'
  readonly text: string
  readonly spoken: string
  readonly danger: boolean
}

const BREAKS: Marker = {
  id: 'breaks',
  text: 'Breaks balance',
  spoken: 'Breaks a reconciled balance',
  danger: true,
}
const STATUS: Readonly<Record<ListedChange['status'], Marker | null>> = {
  applied: null,
  unknown: { id: 'unknown', text: 'Cannot tell', spoken: 'Cannot tell whether it was saved', danger: false },
  not_applied: { id: 'not-saved', text: 'Not saved', spoken: 'Not saved', danger: false },
  pending: { id: 'saving', text: 'Saving…', spoken: 'Saving', danger: false },
  queued: { id: 'saving', text: 'Saving…', spoken: 'Saving', danger: false },
}

/** The Status cell's markers, problems first; none for a saved change. A change that was not saved broke no balance
 * (its plan's flag says what saving it would have done), so it shows "Not saved" alone (S0252, Decisions). */
export function markers(c: ListedChange): Marker[] {
  const status = STATUS[c.status]
  const breaks = c.status !== 'not_applied' && c.breaks_reconciled !== null && c.breaks_reconciled > 0
  return [...(breaks ? [BREAKS] : []), ...(status === null ? [] : [status])]
}

/** The Reviewed cell: "Not reviewed" when the server says so; "Review mark unreadable" when it cannot tell (listed under
 * "Not reviewed" by the server); nothing when reviewed (a change saved in the window is: the person pressed Save). */
export function reviewMark(c: Pick<ListedChange, 'reviewed'>): { text: string; help: string | null } | null {
  if (c.reviewed === true) return null
  if (c.reviewed === false) return { text: 'Not reviewed', help: null }
  return { text: 'Review mark unreadable', help: 'Finzytrack cannot read this change’s review mark.' }
}

/** How many net-effect lines the server answered: the row draws the first `shown`; "+3 more" counts the rest, those
 * answered and not drawn plus the server's `net_effect_more` (lines it did not answer). */
export function moreText(c: ListedChange, shown: number): string | null {
  const more = Math.max(0, c.net_effect.length - shown) + c.net_effect_more
  return more === 0 ? null : `+${formatCount(more)} more`
}

/** A change the outside row names, as the list shows it: its time and summary (null: not among the loaded rows). */
export interface Neighbour {
  readonly when: string
  readonly summary: string
}

/** An outside row's sentence (board 1, 7): the files, and the change after which they were changed when they all share
 * it and it is loaded ("…after the change of 2026-12-01 18:20."). */
export function outsideText(o: OutsideChange, find: (changeId: string) => Neighbour | null): string {
  const names = o.files.map((f) => f.path).join(', ')
  const verb = o.files.length === 1 ? 'was' : 'were'
  const lasts = new Set(o.files.map((f) => f.last_change))
  const [only] = [...lasts]
  const last = lasts.size === 1 && only !== undefined ? find(only) : null
  return last === null
    ? `${names} ${verb} changed outside Finzytrack.`
    : `${names} ${verb} changed outside Finzytrack after the change of ${last.when}.`
}

/** An outside row's details, shown on Enter (board 7): the files, the last Finzytrack change before it (per file when
 * they differ), the next one, and the stated limits. */
export function outsideDetails(o: OutsideChange, find: (changeId: string) => Neighbour | null): string[] {
  const out = [`Files changed outside: ${o.files.map((f) => f.path).join(', ')}`]
  const byLast = new Map<string, string[]>()
  for (const f of o.files) byLast.set(f.last_change, [...(byLast.get(f.last_change) ?? []), f.path])
  for (const [id, paths] of byLast) {
    const n = find(id)
    const what = n === null ? 'a change not loaded here' : `${n.when}, ${n.summary}`
    out.push(
      byLast.size === 1
        ? `Last Finzytrack change before it: ${what}`
        : `Last Finzytrack change before it (${paths.join(', ')}): ${what}`,
    )
  }
  const next = find(o.next_change)
  out.push(`Next Finzytrack change: ${next === null ? 'a change not loaded here' : next.when}`)
  out.push(OUTSIDE_LIMITS)
  return out
}

const OUTSIDE_LIMITS =
  'Outside changes show only with no filter but the period. An edit made after the last change shows once the next change exists.'
