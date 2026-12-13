// Undo's words (S0280, S-U2 U2-10; Part A "Undo": the outcomes "said as they are", "When Undo is not offered", D4's
// later changes; S0276's table of the words after an undo, S-U2 B.2 item 7), pure (INV-12). The outcome is exact and its
// cause the registry's words (IMP-0078): "Undone" only for a saved undo, "Not undone" only for an answer that proves
// nothing was saved, or for a refusal of the propose, which writes nothing. Nothing here counts money (EP-23): the
// counts are of transactions and changes. Every summary and name is ledger or caller text, drawn as text (INV-09).
import type { AppError } from '../../api/errors'
import type { Proposal, UndoProposal, UndoRefused } from '../../api/schemas'
import { partyName } from '../../components/app/party'
import { localMinute } from '../../domain/dates'
import { formatCount } from '../../domain/format'
import { staleCause } from './reviewWords'

const plural = (n: number, one: string, other: string) => `${formatCount(n)} ${n === 1 ? one : other}`

/** Why Undo is not offered for a change (the server's `undo_refused`, S0261), as the disabled Undo's help says it.
 * `undoneBy` is the server's `undone_by`: for `cannot_tell` it names the undo whose outcome is not known, when there is
 * one (S0300 fix round 1, F2). */
export function undoReason(r: UndoRefused, undoneBy: string | null): string {
  switch (r) {
    case 'not_applied':
      return 'Nothing to undo: this change was not saved.'
    case 'not_settled':
      return 'Undo is not available: Finzytrack cannot tell whether this change was saved.'
    case 'newer':
      return 'Open it in the newer Finzytrack to undo it.'
    case 'an_undo':
      return 'An undo cannot be undone. To get the change back, apply it again.'
    case 'undone':
      return 'Already undone.'
    case 'newer_after':
      // S0300 (BL-0465): a later record by a newer Finzytrack may be an undo of it (owner, S0267 policy 4)
      return 'Undo is not available: a newer Finzytrack recorded a later change. Open it in the newer Finzytrack to undo it.'
    case 'cannot_tell':
      // an undo of it whose outcome is not known (cut off, or still running): S-U2 Part A's words; with none named
      // (the trail could not be read whole, its own record set aside) a text true for every cause (INV-22)
      return undoneBy === null
        ? 'Undo is not available: Finzytrack cannot tell whether this change was already undone.'
        : 'Undo is not available: Finzytrack cannot tell whether the earlier undo of this change was saved.'
  }
}

/** While an undo of this window runs, every Undo waits (T9: a second press never proposes a second undo). */
export const UNDO_RUNNING = 'Undo is running.'
/** A request made in another workspace than the open one (a toast's Undo after a switch). */
export const OTHER_WORKSPACE = 'This change is in another workspace.'
/** Every refusal and every failed answer before a plan saved nothing: its title. */
export const NOT_UNDONE = 'Not undone.'

/** The toast after a saved undo (S0276's table): "Undone." and the plan's counts ("3 transactions removed.", "1
 * transaction put back.", both for an edit, "2 transactions changed back."); a plan that lists none: the undone
 * change's own summary (S0276 policy 4). */
export function undoneToast(p: Pick<Proposal, 'entries'>, summary: string): { title: string; body: string } {
  if (p.entries === null || p.entries.length === 0) return { title: 'Undone.', body: summary }
  const n = (kind: string) => p.entries?.filter((e) => e.change === kind).length ?? 0
  const parts = [
    [n('removed'), 'removed'],
    [n('added'), 'put back'],
    [n('changed'), 'changed back'],
  ] as const
  const lines = parts
    .filter(([count]) => count > 0)
    .map(([count, what]) => `${plural(count, 'transaction', 'transactions')} ${what}.`)
  return { title: 'Undone.', body: lines.length === 0 ? summary : lines.join(' ') }
}

/** "Undo “<summary>” (<who>, <when>)": the preview's line under its title (board 5), from the plan's `undoing`. */
export function undoingLine(u: UndoProposal['undoing'], timeZone: string): string {
  const who =
    u.proposer.kind === u.applier.kind && u.proposer.client === u.applier.client
      ? partyName(u.proposer)
      : `${partyName(u.proposer)}, saved by ${partyName(u.applier)}`
  return `Undo “${u.summary}” (${who}, ${localMinute(u.at, timeZone) ?? u.at})`
}

/** A later change named in a refusal: its summary, who and when (null: its record could not be read). */
export interface LaterChange {
  readonly id: string
  readonly named: { readonly summary: string; readonly who: string; readonly when: string } | null
}

/** The later changes a `CHANGE_TOUCHED_LATER` refusal names, newest first (its details list them in the trail's
 * order, oldest first; D4: "with each later change by name, newest first"). */
export function laterIds(error: AppError): string[] {
  if (error.code !== 'CHANGE_TOUCHED_LATER') return []
  const later = (error.details as { later?: unknown } | null)?.later
  return Array.isArray(later) ? later.filter((x): x is string => typeof x === 'string').reverse() : []
}

/** How many later changes are named in the toast; the rest are counted. */
export const LATER_NAMED = 3

const laterText = (c: LaterChange) =>
  c.named === null ? 'a change Finzytrack could not read' : `“${c.named.summary}” (${c.named.who}, ${c.named.when})`

/** The toast of a refused propose (`changes.propose_undo` wrote nothing): "Not undone." with the registry's reason and
 * next step; for `CHANGE_TOUCHED_LATER`, the later changes by name, newest first (at most `LATER_NAMED`, the rest
 * counted), in place of the registry's "Undo it first." (`CHANGE_TOUCHED_LATER_UNDONE` keeps its own next step, "Undo
 * this change by hand.", never "Undo it first"). `error` null: a failure that is not the server's (its words are the
 * generic ones). */
export function refusalToast(
  error: AppError | null,
  later: readonly LaterChange[] = [],
): { title: string; body: string } {
  if (error === null) return { title: NOT_UNDONE, body: 'Finzytrack did not undo this change.' }
  if (error.code !== 'CHANGE_TOUCHED_LATER' || later.length === 0)
    return { title: NOT_UNDONE, body: `${error.message} ${error.nextStep}` }
  const named = later.slice(0, LATER_NAMED).map(laterText).join('; ')
  const rest = later.length - LATER_NAMED
  const more = rest > 0 ? `; and ${plural(rest, 'more', 'more')}` : ''
  const first = later.length === 1 ? 'Undo it first: ' : 'Undo them first, newest first: '
  return { title: NOT_UNDONE, body: `${error.message} ${first}${named}${more}.` }
}

/** The change the chain stops before (it cannot be undone now): its summary and the disabled Undo's reason. */
export interface ChainBlocked {
  readonly summary: string
  readonly reason: string
}

/** The chain's question (D8; INV-16: a confirm with Cancel focused, before many undos that cannot be undone). `count`
 * is the changes it will try (S0280 fix round 1, F5): those above the first that cannot be undone now, which the
 * question names. The chain never opens a preview (S0280 fix round 3, owner 2026-12-09: "B: Simplify chain"): it stops
 * before a change whose undo would add a warning, which the person then undoes on its own. */
export function chainQuestion(
  count: number,
  name: string,
  blocked: ChainBlocked | null = null,
): { title: string; body: string; action: string } {
  const changes = plural(count, 'change', 'changes')
  return {
    title: `Undo ${changes} by ${name}?`,
    body:
      'Finzytrack undoes them one at a time, newest first. It stops before any change whose undo would add a ' +
      'warning or that cannot be undone; you undo that one on its own. An undo cannot be undone.' +
      (blocked === null ? '' : ` It stops before “${blocked.summary}”. ${blocked.reason}`),
    action: `Undo ${changes}`,
  }
}

/** How the chain ended, for its one summary toast. Every word is true (INV-22): a change is counted undone only for a
 * saved undo; "not undone" only for a refusal that proves it; Cannot tell otherwise. */
export type ChainStop =
  /** every change undone */
  | { readonly kind: 'done' }
  /** a propose refused, or an apply refused before its save (nothing written): its reason */
  | { readonly kind: 'refused'; readonly summary: string; readonly error: AppError | null }
  /** the apply's plan no longer held (nothing written); `error` names why (S0300, BL-0489) */
  | { readonly kind: 'stale'; readonly summary: string; readonly error: AppError }
  /** its undo would add a warning: nothing was sent for it; the person undoes it on its own, with its preview */
  | { readonly kind: 'look'; readonly changeId: string; readonly summary: string }
  /** the apply's outcome is not known; `undoId`: the undo's change, when the answer named it */
  | { readonly kind: 'unknown'; readonly summary: string; readonly undoId: string | null }
  /** every change above one that cannot be undone now was undone; it stopped before that one */
  | ({ readonly kind: 'blocked' } & ChainBlocked)
  /** the workspace was closed (a switch or a quit) while it ran: after the step in flight, nothing more */
  | { readonly kind: 'left' }

/** Where the summary's one action goes: a change's page ("Open it", to undo it there; "Open in Activity", to check
 * it), or the Activity list when the change is not known. */
export interface ChainLink {
  readonly label: string
  readonly changeId: string | null
}

/** The chain's summary toast (D8): "Undone 4 changes by Claude Desktop (agent)." or "Undid 2 of 4 changes by …" with
 * where and why it stopped. `undone` counts only saved undos. */
export function chainToast(
  undone: number,
  total: number,
  name: string,
  stop: ChainStop,
): { tone: 'success' | 'warning'; title: string; body?: string; link?: ChainLink } {
  if (stop.kind === 'done')
    return { tone: 'success', title: `Undone ${plural(undone, 'change', 'changes')} by ${name}.` }
  const title = `Undid ${formatCount(undone)} of ${plural(total, 'change', 'changes')} by ${name}.`
  switch (stop.kind) {
    case 'refused': {
      const why = refusalToast(stop.error).body
      return { tone: 'warning', title, body: `Stopped at “${stop.summary}”: ${why}` }
    }
    case 'stale': {
      // S0300 (BL-0489): the cause by its code, ProposalReview's rule (`staleCause`); the outcome is the chain's
      const why =
        staleCause(stop.error) === 'gone'
          ? 'the undo prepared for it is no longer available'
          : 'the ledger changed meanwhile'
      return { tone: 'warning', title, body: `Stopped at “${stop.summary}”: ${why}, so it was not undone.` }
    }
    case 'look':
      return {
        tone: 'warning',
        title,
        body: `Stopped before “${stop.summary}”: undoing it would add a warning. Undo it on its own, with its preview.`,
        link: { label: 'Open it', changeId: stop.changeId },
      }
    case 'unknown':
      return {
        tone: 'warning',
        title,
        body: `Cannot tell whether “${stop.summary}” was undone. Open Activity to check it.`,
        link: { label: 'Open in Activity', changeId: stop.undoId },
      }
    case 'blocked':
      return { tone: 'warning', title, body: `Stopped before “${stop.summary}”. ${stop.reason}` }
    case 'left':
      return { tone: 'warning', title, body: 'Stopped: the workspace was closed.' }
  }
}
