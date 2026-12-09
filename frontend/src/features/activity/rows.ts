// What one row of the Activity list says (S0252; S-U2 Part A "Words used on these screens", "The Activity page" table,
// "Outside-change rows"; boards 1, 3, 7), pure (INV-12): who made a change, its status markers, its review mark, how
// many net-effect lines are not drawn, and an outside row's sentence and details. Every text a change holds is ledger or
// caller text (`UntrustedText`): it is only ever drawn as text. The window adds, compares or rounds no amount (EP-23):
// the counts here are counts of lines.
import type { ListedChange, OutsideChange } from '../../api/schemas'
import { partyView, plainParty, type PartyView } from '../../components/app/party'
import { formatCount } from '../../domain/format'

// S0280: the party words moved to `components/app/party.ts` (the Undo preview in `features/changes` names who made
// the change it undoes, and a feature reaches only the shared layer); re-exported here for the list's modules.
export { ASSISTANT, claimedName, partyName, partyView, YOU, type PartyView } from '../../components/app/party'

/** The two parties of a change: the applier only when another party saved it (drawn "…, saved by …"). */
export function whoParts(c: Pick<ListedChange, 'proposer' | 'applier'>): {
  proposer: PartyView
  applier: PartyView | null
} {
  const same = c.proposer.kind === c.applier.kind && c.proposer.client === c.applier.client
  return { proposer: partyView(c.proposer), applier: same ? null : partyView(c.applier) }
}

/** The words between the two parties. */
export const SAVED_BY = ', saved by '

/** The Who cell in plain text: the proposer, and "saved by" the applier when another party saved it. */
export function whoText(c: Pick<ListedChange, 'proposer' | 'applier'>): string {
  const w = whoParts(c)
  return w.applier === null ? plainParty(w.proposer) : `${plainParty(w.proposer)}${SAVED_BY}${plainParty(w.applier)}`
}

/** A status marker: its short words, what a screen reader hears, and whether it is a problem drawn in red. */
export interface Marker {
  readonly id: 'breaks' | 'unknown' | 'not-saved' | 'saving' | 'undone' | 'undone-unknown'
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

const UNDONE: Marker = { id: 'undone', text: 'Undone', spoken: 'Undone', danger: false }
const UNDONE_UNKNOWN: Marker = {
  id: 'undone-unknown',
  text: 'Cannot tell whether undone',
  spoken: 'Cannot tell whether undone',
  danger: false,
}

/** The Status cell's markers, problems first; none for a saved change. A change that was not saved broke no balance
 * (its plan's flag says what saving it would have done), so it shows "Not saved" alone (S0252, Decisions). S0280
 * (U2-10): the server's `undone` (S0261's undone rule) adds "Undone" (true) or "Cannot tell whether undone" (null: an
 * undo of it whose outcome is not known, or a later record by a newer Finzytrack; one text true for both until
 * BL-0465); an undone change no longer breaks a balance in the ledger, so it shows "Undone" without "Breaks balance". */
export function markers(c: ListedChange): Marker[] {
  const status = STATUS[c.status]
  const undone = c.undone === true ? [UNDONE] : c.undone === null ? [UNDONE_UNKNOWN] : []
  const breaks =
    c.status !== 'not_applied' && c.undone !== true && c.breaks_reconciled !== null && c.breaks_reconciled > 0
  return [...(breaks ? [BREAKS] : []), ...(status === null ? [] : [status]), ...undone]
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
