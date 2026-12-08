// The window save's words (S0264, S-U2 U2-8; Part A "ProposalReview"; board 4), pure (INV-12): why the review opened,
// the Save button's label, each outcome as it is (INV-22; IMP-0078: the outcome exact, its cause the registry's words or
// one generic text), the saved toast, and the proposal as ChangeView draws it. Nothing here counts money (EP-23): the
// counts are of transactions and warnings.
import type { AppError } from '../../api/errors'
import type { Proposal } from '../../api/schemas'
import type { OldField, ShownChange, ShownEntry, ShownOld } from '../../components/app/change/types'
import { formatCount } from '../../domain/format'
import type { ReviewReason } from './decideSave'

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
    case 'offscreen':
      if (r.total === null || r.unseen === null) return 'This save may change transactions that are not on screen.'
      if (r.unseen === 0) return 'This save changes transactions that are not on screen.'
      return (
        `This save changes ${plural(r.total, 'transaction', 'transactions')}, and ${formatCount(r.unseen)} of ` +
        `them ${r.unseen === 1 ? 'is' : 'are'} not on screen.`
      )
  }
}

/** How many warnings one press accepts: each new ledger error and each broken balance once (a broken balance is also
 * one of the new errors, under the same key). */
export function warningCount(p: Pick<Proposal, 'new_errors' | 'breaks_reconciled'>): number {
  return new Set([...p.new_errors.map((e) => e.key), ...p.breaks_reconciled.map((b) => b.key)]).size
}

/** The primary button's words, before its key: "Save" or "Save with 2 warnings". */
export function saveLabel(warnings: number): string {
  return warnings === 0 ? 'Save' : `Save with ${plural(warnings, 'warning', 'warnings')}`
}

/** ⌘↵ on Apple systems, Ctrl+Enter elsewhere. */
export const saveKey = (apple: boolean): string => (apple ? '⌘↵' : 'Ctrl+Enter')

/** The saved toast: "Saved 3 transactions." (the plan's entries), or "Saved." with the plan's summary when it lists
 * none. No Undo yet (U2-10). */
export function savedToast(p: Pick<Proposal, 'entries' | 'summary'>): { title: string; body?: string } {
  if (p.entries === null) return { title: 'Saved.', body: p.summary }
  return { title: `Saved ${plural(p.entries.length, 'transaction', 'transactions')}.` }
}

const NOTHING_SAVED = 'Nothing was saved.'
export const CANNOT_TELL = 'Finzytrack cannot tell whether this change was saved.'
export const FILES_SAFE = 'Your ledger files are safe.'

/** The stale state's sentence: why the plan no longer holds (the cause best effort), then the outcome. */
export function staleLine(error: AppError): string {
  const gone = error.code === 'PLAN_EXPIRED' || error.code === 'PLAN_UNKNOWN'
  return `${gone ? 'This preview is no longer available.' : 'The ledger changed since this preview.'} ${NOTHING_SAVED}`
}

/** A refusal's reason: the registry's words, or one generic text for a status with none. */
export function notSavedReason(error: AppError | null): string {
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

/** The proposal as ChangeView draws it (its `ShownChange`): the new errors are the warnings to accept; the broken
 * balances carry no `sense` yet, so the strip shows the facts (BL-0470). */
export function shownOfProposal(p: Proposal): ShownChange {
  return {
    breaks_reconciled: p.breaks_reconciled.map((b) => ({ ...b, sense: null })),
    acknowledged_error_keys: p.new_errors.map((e) => e.key),
    acknowledged_errors: p.new_errors,
    net_effect: p.net_effect,
    entries: p.entries === null ? null : p.entries.map(entryOf),
    entries_total: null,
    diff: p.diff,
    diff_truncated: false,
  }
}
