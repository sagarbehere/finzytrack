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
//   run); a code not listed here, so a code added to the operation later fails closed until it is classified. An answer
//   that is not an `Applied` (fix round 1, red team RT-3: a body the window cannot read, a status it does not know) is
//   Cannot tell too.
// - **A held plan re-sent** (`recheckOfError`; owner, 2026-12-08, "Check again, same plan"): its answer proves what the
//   earlier apply did only when it is about the plan itself: an `Applied` (the server's repeat answers the change the
//   plan made, `app.workspaces.applies._repeat`; or the plan, never claimed, is applied now, once), or a refusal the
//   server gives only after it found the plan never claimed (`PREVIEW_STALE`, `PLAN_EXPIRED`: let go unconfirmed). Any
//   other refusal may come before the server looks at the plan (a workspace not open, a busy engine, the dispatcher's
//   read), and `PLAN_UNKNOWN` is a plan the server no longer knows (a restart): Cannot tell, and the plan stays held.
//   Its `Applied` answer `queued` or `pending` (`recheckOfAnswer`; fix round 2, owner 2026-12-08: "Wait and check
//   again") says the first save still runs: the window waits and re-sends the same plan, never starts a new save beside
//   it. A first apply never answers so for its own save (the window's apply waits for its job), so there it stays Cannot
//   tell.
// - **No answer about the plan** (`lost`; fix round 3, owner 2026-12-08: "Keep waiting": "Only a real server answer ends
//   the wait"; fix round 4: on a first check too, the orchestrator applying that rule): a re-send whose answer never
//   came (a lost connection, any client code, anything thrown that is not an AppError), a 200 the window cannot read,
//   or a refusal the server says may pass on its own. The machine waits and asks again; the refusal or the client's
//   failure is kept (`error`; null for a thrown value or an unreadable 200), so the dialog says why it waits. The
//   refusals that may pass are the codes `changes.apply` declares with `retryable: true` in the registry (backend
//   `app.platform.errors.registry`; a test reads the flags there, so the list cannot drift): `ENGINE_QUEUE_FULL`,
//   `ENGINE_STOPPED`, `ENGINE_UNAVAILABLE`, `MIRROR_UNAVAILABLE` and `WORKSPACE_NOT_READY`. Asking again after any of
//   them never saves twice: the plan is claimed at most once, and a re-send of a claimed plan is answered from its
//   claim (`applies._repeat`). Where each comes from: before this request's own save starts (`ENGINE_QUEUE_FULL` at
//   submit; `ENGINE_UNAVAILABLE` for a job that never started, whose claim is let go, `_never_started`;
//   `MIRROR_UNAVAILABLE` from the run's read, `ctx.read()`, before the apply), or from the save job after it took the
//   plan: `WORKSPACE_NOT_READY` is the save's own gate (`engine_jobs.save.answer_of`, a mirror not yet current; the
//   access gate no longer answers it since S0205), and `ENGINE_STOPPED` can be the job's `NotDone` (an engine that
//   died before its gate). Those end the change `not_applied` with its claim kept, so the next re-send answers
//   `not_applied` from `_repeat` (Not saved, proven). Every other refusal is the server's own word that it cannot tell,
//   or one that will not pass without the person (`PLAN_UNKNOWN`: a restart; `WORKSPACE_NOT_OPEN`: another workspace
//   is open; `INTERNAL`; a code not declared).
import { AppError, isServerCode, type ErrorCode } from '../../api/errors'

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
  'AGENT_CHANGE_LIMIT', // S1008: an AI app's apply past its changes per hour, before the claim; never the window's
  'AGENT_NO_KEY', // S1008: an AI app's key revoked before the claim; never the window's
  'AGENT_READ_ONLY', // S1008: an AI app's key set to Read only before the claim; never the window's
  'CHANGE_NOT_SAVED',
  'ENCRYPTED_FILE_NOT_EDITABLE',
  'ENGINE_QUEUE_FULL',
  'ENGINE_STOPPED',
  'ENGINE_UNAVAILABLE',
  'JOB_CANCELLED',
  'MIRROR_UNAVAILABLE',
  'PLAN_NOT_PROPOSED_BY_CALLER', // S0286: an AI caller's apply of another's plan; the window never gets it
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

/** An apply's answer (`Applied`), read as data that may not be one: Saved only for `applied` with a change id. */
export function outcomeOfAnswer(answer: unknown): ApplyOutcome {
  if (typeof answer !== 'object' || answer === null) return { kind: 'unknown', changeId: null }
  const { status, change_id: id } = answer as { status?: unknown; change_id?: unknown }
  const changeId = typeof id === 'string' && id !== '' ? id : null
  if (status === 'applied' && changeId !== null) return { kind: 'saved', changeId }
  if (status === 'not_applied') return { kind: 'not-saved', error: null, changeId }
  return { kind: 'unknown', changeId }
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

/** Refusals of a re-sent held plan that prove the plan was never claimed, so nothing of it was ever saved. */
const RECHECK_STALE: ReadonlySet<ErrorCode> = new Set<ErrorCode>(['PREVIEW_STALE', 'PLAN_EXPIRED'])

/** A re-sent held plan's answer that says nothing about the plan (the module's comment): the check asks again. `error`:
 * the refusal that may pass, or the client's failure (their words say why the check waits); null when there is none. */
export interface NoAnswer {
  readonly kind: 'lost'
  readonly error: AppError | null
}
const LOST: NoAnswer = { kind: 'lost', error: null }

/** Refusals of `changes.apply` the server says may pass on their own (the module's comment). */
const PASSING: ReadonlySet<ErrorCode> = new Set<ErrorCode>([
  'ENGINE_QUEUE_FULL',
  'ENGINE_STOPPED',
  'ENGINE_UNAVAILABLE',
  'MIRROR_UNAVAILABLE',
  'WORKSPACE_NOT_READY',
])

/** A re-sent held plan's failure (the module's comment): no answer about the plan for anything the server did not
 * answer and for a refusal that may pass; stale only when it proves the plan was never claimed; every other refusal
 * Cannot tell. Its `Applied` answer is read by `recheckOfAnswer`. */
export function recheckOfError(thrown: unknown): ApplyOutcome | NoAnswer {
  if (!(thrown instanceof AppError)) return LOST
  if (!isServerCode(thrown.code) || PASSING.has(thrown.code)) return { kind: 'lost', error: thrown }
  if (RECHECK_STALE.has(thrown.code)) return { kind: 'stale', error: thrown }
  return { kind: 'unknown', changeId: null }
}

/** The first save of a re-sent held plan still runs (`queued` or `pending`): wait, then re-send the same plan. */
export interface StillRunning {
  readonly kind: 'running'
  readonly changeId: string | null
}

/** A re-sent held plan's answer (`Applied`, read as data that may not be one): still running for `queued` or
 * `pending`; Saved, Not saved or Cannot tell as `outcomeOfAnswer` reads `applied` (with a change id), `not_applied`
 * and `unknown`; anything else is a 200 the window cannot read, so no answer about the plan (fix round 3). */
export function recheckOfAnswer(answer: unknown): ApplyOutcome | StillRunning | NoAnswer {
  if (typeof answer !== 'object' || answer === null) return LOST
  const { status } = answer as { status?: unknown }
  const outcome = outcomeOfAnswer(answer)
  if (status === 'queued' || status === 'pending')
    return { kind: 'running', changeId: outcome.kind === 'unknown' ? outcome.changeId : null }
  if (outcome.kind === 'saved' || status === 'not_applied' || status === 'unknown') return outcome
  return LOST
}
