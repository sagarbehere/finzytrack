// What an apply's answer says happened (S0264, S-U2 U2-8; Part A "ProposalReview": Saved, Failed, Stale, Cannot tell;
// INV-22; IMP-0078: the outcome is exact, its cause best effort), pure (INV-12).
// - An answer (`Applied`): `applied` is Saved; `not_applied` is Not saved (a repeat apply of a change that saved
//   nothing); `unknown`, and `queued` or `pending` (not settled yet), are Cannot tell, with the change's id.
// - A refusal: Not saved only when its code is one the server answers only when nothing was saved, by the backend's own
//   rule, not by the code's words: the confirm's checks before the queue, a refusal before the save's pending record,
//   every `NotDone` the trail records `not_applied` (`app.workspaces.applies.settled_of`), and the scheduler's ends for
//   a job that never ran or wrote nothing (a cancel before the commit point, an engine that stopped before its gate, a
//   closing or missing engine, a switch's quiesce). `WRITES_PAUSED` is Not saved only when an earlier unfinished save
//   paused writing (`earlier_unfinished`); without it, this save's own journal was left open and recovery decides.
//   The stale codes are Not saved too, and a fresh preview cures them ("Preview again").
// - Everything else is Cannot tell: `CHANGE_OUTCOME_UNKNOWN`; `INTERNAL` (a job that raised after its pending record is
//   `unknown` in the trail); every client code (a lost connection, an answer that cannot be read: the save may have
//   run); a code not listed here, so a code added to the operation later fails closed until it is classified.
import { AppError, type ErrorCode } from '../../api/errors'
import type { Applied } from '../../api/schemas'

export type ApplyOutcome =
  | { readonly kind: 'saved'; readonly changeId: string }
  /** `error`: the refusal (its registry words and `data_safe`), or null for a `not_applied` status. */
  | { readonly kind: 'not-saved'; readonly error: AppError | null; readonly changeId: string | null }
  | { readonly kind: 'stale'; readonly error: AppError }
  | { readonly kind: 'unknown'; readonly changeId: string | null }

/** Refusals that prove nothing was saved (the module's comment). */
const NOT_SAVED: ReadonlySet<ErrorCode> = new Set<ErrorCode>([
  'ACK_REQUIRED',
  'ACK_UNEXPECTED',
  'AGENT_APPLY_NOT_YET',
  'CHANGE_NOT_SAVED',
  'ENCRYPTED_FILE_NOT_EDITABLE',
  'ENGINE_QUEUE_FULL',
  'ENGINE_STOPPED',
  'ENGINE_UNAVAILABLE',
  'JOB_CANCELLED',
  'MIRROR_UNAVAILABLE',
  'TRAIL_RECORD_UNREADABLE',
  'TRAIL_UNAVAILABLE',
  'UNPROMOTED_MUTATOR_ON_REAL_LEDGER',
  'VALIDATION_FAILED',
  'WORKSPACE_NOT_OPEN',
  'WORKSPACE_NOT_READY',
  'WORKSPACE_UNKNOWN',
  'WRITE_REFUSED_CHECK_FAILED',
])

/** Refusals of a plan that no longer holds: nothing was saved, and a fresh preview cures them. */
const STALE: ReadonlySet<ErrorCode> = new Set<ErrorCode>([
  'PREVIEW_STALE',
  'PLAN_EXPIRED',
  'PLAN_UNKNOWN',
  'LEDGER_EXTERNALLY_CHANGED',
])

export function outcomeOfAnswer(a: Applied): ApplyOutcome {
  switch (a.status) {
    case 'applied':
      return { kind: 'saved', changeId: a.change_id }
    case 'not_applied':
      return { kind: 'not-saved', error: null, changeId: a.change_id }
    default:
      return { kind: 'unknown', changeId: a.change_id }
  }
}

/** Whether a `WRITES_PAUSED` refusal names an earlier unfinished save (backend `WritesPausedDetails.reason`). */
function earlierUnfinished(details: unknown): boolean {
  return (
    typeof details === 'object' && details !== null && (details as { reason?: unknown }).reason === 'earlier_unfinished'
  )
}

export function outcomeOfError(thrown: unknown): ApplyOutcome {
  if (!(thrown instanceof AppError)) return { kind: 'unknown', changeId: null }
  if (STALE.has(thrown.code)) return { kind: 'stale', error: thrown }
  if (NOT_SAVED.has(thrown.code)) return { kind: 'not-saved', error: thrown, changeId: null }
  if (thrown.code === 'WRITES_PAUSED' && earlierUnfinished(thrown.details))
    return { kind: 'not-saved', error: thrown, changeId: null }
  return { kind: 'unknown', changeId: null }
}
