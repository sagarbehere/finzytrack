// The window save's words (S0264, S-U2 U2-8; Part A "ProposalReview"; board 4), pure (INV-12): why the review opened,
// the Save button's label, each outcome as it is (INV-22; IMP-0078: the outcome exact, its cause the registry's words or
// one generic text), the saved toast, and the proposal as ChangeView draws it. Nothing here counts money (EP-23): the
// counts are of transactions and warnings.
import type { AppError } from '../../api/errors'
import type { Proposal } from '../../api/schemas'
import type { OldField, ShownChange, ShownEntry, ShownOld } from '../../components/app/change/types'
import { KEYS } from '../../components/app/keyActions'
import { keysText } from '../../components/app/keyGroups'
import { formatCount } from '../../domain/format'
import { otherErrors, warningsOf, type ReviewReason } from './decideSave'

const plural = (n: number, one: string, other: string) => `${formatCount(n)} ${n === 1 ? one : other}`

/** One line under the dialog's title per reason it opened. */
export function reasonLine(r: ReviewReason): string {
  switch (r.kind) {
    case 'breaks':
      return r.count === 1
        ? 'This save breaks a balance that matched your statement.'
        : `This save breaks ${formatCount(r.count)} balances that matched your statements.`
    case 'errors':
      return r.count === 1
        ? 'This save adds a new ledger error.'
        : `This save adds ${formatCount(r.count)} new ledger errors.`
    case 'advice':
      return r.count === 1
        ? 'This save has advice to read first.'
        : `This save has ${formatCount(r.count)} pieces of advice to read first.`
    case 'offscreen':
      if (r.total === null || r.unseen === null) return 'This save may change transactions that are not on screen.'
      if (r.unseen === 0) return 'This save changes transactions that are not on screen.'
      return (
        `This save changes ${plural(r.total, 'transaction', 'transactions')}, and ${formatCount(r.unseen)} of ` +
        `them ${r.unseen === 1 ? 'is' : 'are'} not on screen.`
      )
    case 'server':
      return r.reasons.map(serverReasonLine).join(' ')
  }
}

type ServerReason = Proposal['review_reasons'][number]
/** The words of each reason the server names in the plan (`review_reasons`; B-J9, S1066), as its summary says them;
 * a kind the contract adds fails the type check here until it has its words. */
const SERVER_REASONS: { readonly [K in ServerReason['kind']]: (count: number) => string } = {
  drops_import_key: (n) =>
    n === 1
      ? '1 deleted transaction came from an import: importing that statement again may bring it back.'
      : `${formatCount(n)} deleted transactions came from an import: importing that statement again may bring them back.`,
}
const serverReasonLine = (r: ServerReason): string => SERVER_REASONS[r.kind](r.count)

/** How many warnings one press accepts: each broken balance and each other new ledger error once (`warningsOf`, the
 * count the why-lines and ChangeView say too). */
export function warningCount(p: Pick<Proposal, 'ack_required' | 'new_errors' | 'breaks_reconciled'>): number {
  const w = warningsOf(p)
  return w.breaks + w.errors + w.advice
}

/** The primary button's words, before its key, in the counted form (S1027, the UX red team's UX-17; conventions §1,
 * R2-D37): "Save 42 transactions", "Save 42 transactions, 1 warning"; a plan that lists no transactions: "Save" or
 * "Save with 2 warnings". */
function saveLabel(warnings: number, transactions: number | null): string {
  const w = plural(warnings, 'warning', 'warnings')
  if (transactions === null) return warnings === 0 ? 'Save' : `Save with ${w}`
  const t = `Save ${plural(transactions, 'transaction', 'transactions')}`
  return warnings === 0 ? t : `${t}, ${w}`
}

/** ⌘↵ on Apple systems, Ctrl+Enter elsewhere (the key registry's `review.confirm`). */
export const saveKey = (apple: boolean): string => keysText(KEYS.review.confirm, apple)

/** The saved toast: "Saved 3 transactions." (the plan's entries), or "Saved." with the plan's summary when it lists
 * none. No Undo yet (U2-10). Δ10 (S1067): the transactions the save deleted are said apart, "Saved 42 transactions.
 * 2 deleted." for 44 entries of which 2 are removed, so the first number is the entries added or changed and none is
 * counted twice (fix round 1, V1); a save that only deletes says "Saved. 2 transactions deleted.", never "Saved 0
 * transactions.". Both counts from the same entries (B-J2), never the page's own. */
export function savedToast(p: Pick<Proposal, 'entries' | 'summary'>): { title: string; body?: string } {
  if (p.entries === null) return { title: 'Saved.', body: p.summary }
  const deleted = p.entries.filter((e) => e.change === 'removed').length
  const kept = p.entries.length - deleted
  if (deleted === 0) return { title: `Saved ${plural(kept, 'transaction', 'transactions')}.` }
  if (kept === 0) return { title: `Saved. ${plural(deleted, 'transaction', 'transactions')} deleted.` }
  return { title: `Saved ${plural(kept, 'transaction', 'transactions')}. ${formatCount(deleted)} deleted.` }
}

const NOTHING_SAVED = 'Nothing was saved.'
const CANNOT_TELL = 'Finzytrack cannot tell whether this change was saved.'
export const FILES_SAFE = 'Your ledger files are safe.'
/** The review after a check that still could not tell (owner, 2026-12-08). */
export const LAST_CANNOT_TELL = 'Finzytrack cannot tell whether your last save went through.'
export const CHECK_ACTIVITY = 'Check Activity before saving again.'
/** Under "Checking the last save…" while the server's last word is that the first save still runs (fix round 2). */
export const STILL_RUNNING = 'Your last save is still running.'
/** Under "Checking the last save…" while the last re-send had no answer about the plan; the refusal's or failure's
 * reason follows when there is one (fix round 4, verifier round 4, F2), then `KEEPS_CHECKING` (round 5). */
export const STILL_CHECKING = 'Still checking your last save.'
/** Said in place of any next step while a check waits (round 5, verifier round 5, V5-F1): the hold lives only in this
 * window's memory, so a next step such as "Quit Finzytrack and open it again" or "Reload the page" would drop it and
 * allow a second write after the restart, and "try again" asks for what the check already does by itself. */
export const KEEPS_CHECKING = 'Finzytrack keeps checking.'

/** The stale state's sentence: why the plan no longer holds (the cause best effort), then the outcome. `PLAN_UNKNOWN`
 * never reaches it since S1052 (its outcome is `unknown`: Cannot tell, red team RT-5's concern kept). */
function staleLine(error: AppError): string {
  const gone = staleCause(error) === 'gone'
  return `${gone ? 'This preview is no longer available.' : 'The ledger changed since this preview.'} ${NOTHING_SAVED}`
}

/** Why a plan no longer holds, by its code (the stale state's one rule, shared by the undo chain since S0300, BL-0489):
 * `gone`, the server no longer holds the plan (`PLAN_EXPIRED`); `changed`, the ledger changed since (every other stale
 * code). `PLAN_UNKNOWN` is never stale since S1052. */
export function staleCause(error: AppError): 'gone' | 'changed' {
  return error.code === 'PLAN_EXPIRED' ? 'gone' : 'changed'
}

/** A refusal's reason: the registry's words, or one generic text for a status with none. */
function notSavedReason(error: AppError | null): string {
  return error?.message ?? 'Finzytrack did not save this change.'
}

type ProposalEntry = NonNullable<Proposal['entries']>[number]

/** A proposal entry's earlier values as ChangeView reads them. The `Proposal`'s `old` names no `changed` list and no
 * tags or links (the record's does, S0256): a field it holds is taken as changed. No propose answers `old` yet (BL-0401:
 * `transactions.add` adds only). */
function oldOf(old: ProposalEntry['old']): ShownOld | null {
  if (old === null) return null
  const fields: [OldField, unknown][] = [
    ['date', old.date],
    ['flag', old.flag],
    ['payee', old.payee],
    ['narration', old.narration],
    ['postings', old.postings],
  ]
  return {
    changed: fields.filter(([, v]) => v !== null).map(([f]) => f),
    date: old.date,
    flag: old.flag,
    payee: old.payee,
    narration: old.narration,
    tags: null,
    links: null,
    postings: old.postings,
  }
}

const entryOf = (e: ProposalEntry): ShownEntry => ({ ...e, old: oldOf(e.old) })

/** The proposal as ChangeView draws it (its `ShownChange`): the broken balances in the strip (S0300, BL-0470: their
 * words before a save; S0306: one wording for every kind), and under it the other new errors, so a broken balance's own error is not
 * counted twice (fix round 1, verifier V1: one count on the whole dialog, `warningsOf`). */
export function shownOfProposal(p: Proposal): ShownChange {
  const others = otherErrors(p)
  return {
    breaks_reconciled: p.breaks_reconciled,
    acknowledged_error_keys: others.map((e) => e.key),
    acknowledged_errors: others,
    net_effect: p.net_effect,
    entries: p.entries === null ? null : p.entries.map(entryOf),
    entries_total: null,
    diff: p.diff,
    diff_truncated: false,
  }
}

/** Which write a flow makes (S0280): a save (ProposalReview, "Review before saving") or an undo (the Undo preview). */
export type FlowKind = 'save' | 'undo'

/** The dialog's and the outcome toasts' words for one kind of flow (S0280, S-U2 Part A "Undo": the preview's "stale,
 * saving and failed states as ProposalReview", in the undo's words). The save's words are the ones above, unchanged. */
export interface FlowWords {
  readonly title: string
  reason(r: ReviewReason): string
  /** The primary button before its key: "Save 3 transactions", "Save 3 transactions, 2 warnings", "Undo", "Undo with
   * 1 warning"; `transactions` is the plan's count (null: it lists none). */
  action(warnings: number, transactions: number | null): string
  /** The dialog's title once the outcome is known or lost (S1027, the UX red team's UX-4): never "before saving" or
   * "preview" after the act; in the Status column's words ("Cannot tell", "Not saved"). */
  readonly outcomeTitle: { readonly unknown: string; readonly notDone: string; readonly checking: string }
  /** The primary button while the apply runs. */
  readonly busy: string
  /** A refusal that proves nothing was saved: its title. */
  readonly notDone: string
  /** A refusal's reason for a status with no words. */
  notDoneReason(error: AppError | null): string
  stale(error: AppError): string
  /** Cannot tell: its title, and the line under it in the dialog. */
  readonly cannotTell: string
  readonly cannotTellLine: string
}

const SAVE_WORDS: FlowWords = {
  title: 'Review before saving',
  reason: reasonLine,
  action: saveLabel,
  outcomeTitle: {
    unknown: 'Cannot tell whether it was saved',
    notDone: 'Not saved',
    checking: 'Checking the last save',
  },
  busy: 'Saving…',
  notDone: 'Not saved.',
  notDoneReason: notSavedReason,
  stale: staleLine,
  cannotTell: CANNOT_TELL,
  cannotTellLine: 'Open Activity to check whether it was saved. Your next save checks it first.',
}

/** The undo's why-lines: only a warning opens its preview (`decideUndo`). */
function undoReasonLine(r: ReviewReason): string {
  switch (r.kind) {
    case 'breaks':
      return r.count === 1
        ? 'This undo breaks a balance that matched your statement.'
        : `This undo breaks ${formatCount(r.count)} balances that matched your statements.`
    case 'errors':
      return r.count === 1
        ? 'This undo adds a new ledger error.'
        : `This undo adds ${formatCount(r.count)} new ledger errors.`
    case 'advice':
      return r.count === 1
        ? 'This undo has advice to read first.'
        : `This undo has ${formatCount(r.count)} pieces of advice to read first.`
    case 'offscreen':
      return 'This undo changes transactions that are not on screen.'
    case 'server':
      return r.reasons.map(serverReasonLine).join(' ')
  }
}

const UNDO_WORDS: FlowWords = {
  title: 'Undo preview',
  reason: undoReasonLine,
  action: (warnings) => (warnings === 0 ? 'Undo' : `Undo with ${plural(warnings, 'warning', 'warnings')}`),
  outcomeTitle: {
    unknown: 'Cannot tell whether it was undone',
    notDone: 'Not undone',
    // an undo is never held, so it has no check (S0280)
    checking: 'Checking the last undo',
  },
  busy: 'Undoing…',
  notDone: 'Not undone.',
  notDoneReason: (error) => error?.message ?? 'Finzytrack did not undo this change.',
  stale: (error) => staleLine(error).replace(NOTHING_SAVED, 'Nothing was undone.'),
  cannotTell: 'Finzytrack cannot tell whether this change was undone.',
  cannotTellLine: 'Open Activity to check whether it was undone.',
}

export const flowWords = (kind: FlowKind): FlowWords => (kind === 'undo' ? UNDO_WORDS : SAVE_WORDS)
