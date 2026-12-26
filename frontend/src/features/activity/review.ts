// Marking changes reviewed, pure (S0257; S-U2 Part A "The Activity page" Actions, D1, D2; B.2 item 3 "As built
// (S0254)"; INV-12): what a mark says and what Mark all sends.
// - **The outcome words** are the answer of `changes.mark_reviewed`, told exactly (INV-22): `marked` (the changes
//   chosen that are reviewed now), `not_marked` (their review mark could not be made) and `left_flagged` (Mark all left
//   the changes that broke a reconciled balance: each needs a look, D2). "Could not be marked" names no cause: the
//   server's count covers a mark that cannot be written, one the system refused and a name of another kind, so any one
//   cause would be wrong for some (S0254 verifier F4; IMP-0078: the cause is best effort). A change in neither count
//   was removed from Activity meanwhile (the trail's trim; S0254).
// - **Mark all's body** is the list's own filter input (the very object the list read, so it selects what the list
//   shows), `through` the newest change on screen when pressed (a change applied after is never marked unseen), and
//   `skip_flagged: true` (D2), never the page's cursor or limit (the operation refuses them). Which filters: every
//   field the generated `changes.list` query and `MarkReviewed` body share, less the paging (S1015, the broad review's
//   C-5: a hand list once left out `key`), held equal to them by the compiler (`satisfies`) and a contract test.
// - **⌥J** (S0294; ⌥N before) takes the next loaded change not reviewed after the active row, wrapping to the top;
//   a mark made here counts until a read newer than it says otherwise (`shownReviewed`).
import type { ActivityRow, ChangesListQuery, ListedChange, MarkedReviewed, MarkReviewedBody } from '../../api/schemas'
import { formatCount } from '../../domain/format'

export interface MarkToast {
  readonly tone: 'success' | 'warning' | 'error' | 'info'
  readonly title: string
  readonly body?: string
}

const TRY_AGAIN = 'Try again.'

/** What a mark of one change (⌥R, the menu) says: a live line when it was marked (the pill going is the sight), a
 * toast otherwise. */
export function markOneOutcome(a: MarkedReviewed): { live: string | null; toast: MarkToast | null } {
  if (a.marked > 0) return { live: 'Marked as reviewed.', toast: null }
  if (a.not_marked > 0)
    return { live: null, toast: { tone: 'error', title: 'Could not mark this change as reviewed.', body: TRY_AGAIN } }
  return {
    live: null,
    toast: { tone: 'info', title: 'Not marked: this change is no longer in Activity.' },
  }
}

const changes = (n: number) => `${formatCount(n)} ${n === 1 ? 'change' : 'changes'}`

/** What Mark all says: the counts as the server answered them. */
export function markAllOutcome(a: MarkedReviewed): MarkToast {
  const title = a.marked > 0 ? `Marked ${changes(a.marked)} as reviewed.` : 'No change was marked as reviewed.'
  const parts: string[] = []
  if (a.left_flagged === 1) parts.push('1 that broke a reconciled balance was left: review it.')
  else if (a.left_flagged > 1)
    parts.push(`${formatCount(a.left_flagged)} that broke a reconciled balance were left: review each one.`)
  if (a.not_marked > 0) parts.push(`${formatCount(a.not_marked)} could not be marked. ${TRY_AGAIN}`)
  const tone = a.not_marked > 0 ? (a.marked > 0 ? 'warning' : 'error') : a.marked > 0 ? 'success' : 'info'
  return parts.length === 0 ? { tone, title } : { tone, title, body: parts.join(' ') }
}

/** The button's words (S1027, the UX red team's UX-11): the changes it will mark, the list's count less the ones it
 * leaves (`flagged`: the server's count of the listed changes that broke a reconciled balance, which Mark all leaves,
 * D2): "Mark all reviewed (37)" when it leaves none, "Mark 35 reviewed (2 need a look)" when it leaves some; no number
 * while either count is unknown (never the list's total, which counts the ones it leaves). */
export function markAllLabel(total: number | null, flagged: number | null): string {
  if (total === null || flagged === null) return 'Mark all reviewed'
  if (flagged === 0) return `Mark all reviewed (${formatCount(total)})`
  const left = `${formatCount(flagged)} ${flagged === 1 ? 'needs' : 'need'} a look`
  return `Mark ${formatCount(Math.max(0, total - flagged))} reviewed (${left})`
}

/** The query that counts the changes Mark all leaves (UX-11): the list's own filters that Mark all carries, `flagged`,
 * one row (the count is the answer's `total_changes`). */
export function leftCountQuery(
  input: Readonly<Record<string, unknown>>,
): Partial<Pick<ChangesListQuery, Shared>> & { readonly flagged: true; readonly limit: 1 } {
  const out: Record<string, unknown> = {}
  for (const name of Object.keys(FILTERS)) if (input[name] !== undefined) out[name] = input[name]
  // the values are the list's own input, which `useFilters` built for the same contract fields
  return { ...(out as Partial<Pick<ChangesListQuery, Shared>>), flagged: true, limit: 1 }
}

/** The list's filters Mark all carries: every field of the list's query that `changes.mark_reviewed` takes too, less
 * the page's cursor and limit (the operation refuses them). */
type Shared = Exclude<keyof ChangesListQuery & keyof MarkReviewedBody, 'cursor' | 'limit'>
/** `Shared` at run time: a key missing here, or one that is not shared, fails the type check (S1015, C-5). */
const FILTERS = {
  account: true,
  account_match: true,
  since: true,
  until: true,
  client: true,
  reviewed: true,
  entry: true,
  kind: true,
  flagged: true,
  key: true,
} as const satisfies Record<Shared, true>

export type MarkAllBody = Partial<Pick<MarkReviewedBody, Shared>> & {
  readonly through: string
  readonly skip_flagged: true
}

/** Mark all's body: the list's filter input, through the newest change in `rows` (newest first); null when `rows`
 * holds no change. */
export function markAllBody(
  input: Readonly<Record<string, unknown>>,
  rows: readonly ActivityRow[],
): MarkAllBody | null {
  const newest = rows.find((r) => r.change !== null)?.change
  if (newest === undefined || newest === null) return null
  const filters: Record<string, unknown> = {}
  for (const name of Object.keys(FILTERS)) if (input[name] !== undefined) filters[name] = input[name]
  // the values are the list's own input, which `useFilters` built for the same contract fields
  return { ...(filters as Partial<Pick<MarkReviewedBody, Shared>>), through: newest.change_id, skip_flagged: true }
}

/** Whether a change is reviewed as the page shows it: marked here (`marks`: change id → when its mark was answered)
 * after the list was read (`readAt`), else the server's word (null: its mark cannot be read). */
export function shownReviewed(
  change: ListedChange | null,
  marks: ReadonlyMap<string, number>,
  readAt: number,
): boolean | null {
  if (change === null) return null
  const at = marks.get(change.change_id)
  return at !== undefined && at > readAt ? true : change.reviewed
}

/** The id of the next loaded change not reviewed after `active` (from the top when null), wrapping; never `active`
 * itself, a reviewed change or an outside row; null when there is none. */
export function nextNotReviewed(
  rows: readonly ActivityRow[],
  active: string | null,
  marks: ReadonlyMap<string, number>,
  readAt: number,
): string | null {
  const from = active === null ? -1 : rows.findIndex((r) => r.id === active)
  for (let step = 1; step <= rows.length; step++) {
    const row = rows[(from + step + rows.length) % rows.length]
    if (row === undefined || row.id === active || row.change === null) continue
    if (shownReviewed(row.change, marks, readAt) !== true) return row.id
  }
  return null
}
