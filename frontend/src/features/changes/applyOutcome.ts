// What an apply's answer says happened (S0264, S-U2 U2-8; Part A "ProposalReview": Saved, Failed, Stale, Cannot tell;
// INV-22; IMP-0078: the outcome is exact, its cause best effort), pure (INV-12).
// - An answer (`Applied`): `applied` is Saved; `not_applied` is Not saved (a repeat apply of a change that saved
//   nothing); `unknown`, and `queued` or `pending` (not settled yet), are Cannot tell, with the change's id.
// - A refusal: as the server's `outcome` for it says (S1052, BL-1041; the error registry's `outcome`, what each code
//   proves about the save it was asked for, `app.platform.errors.registry`; G2-broad-review R-16): `not_saved` is Not
//   saved, `stale` is Stale (nothing saved; a fresh preview cures it: "Preview again"), and `unknown` or none is Cannot
//   tell. The window keeps no list of codes: which code proves what is the backend's, each `not_saved` and `stale`
//   shown by a backend test raising it where nothing was written (`tests/workspaces/test_apply_outcomes.py`), and the
//   decoder keeps an `outcome` only when it is one its code may carry (`api/errors.ts`, `errors.gen.ts`), so a code
//   added later, or an answer that claims what its code never proves, fails closed. `WRITES_PAUSED` is Not saved only
//   when the server says so for an earlier unfinished save (`earlier_unfinished`); for this save's own journal left
//   open, recovery decides (`unknown`).
// - Everything else is Cannot tell: every client code (a lost connection, an answer that cannot be read: the save may
//   have run; their `outcome` is null) and any value thrown that is not an AppError. An answer that is not an
//   `Applied` (fix round 1, red team RT-3: a body the window cannot read, a status it does not know) is Cannot tell
//   too.
// - **A held plan re-sent** (`recheckOfError`; owner, 2026-12-08, "Check again, same plan"): its answer proves what the
//   earlier apply did only when it is about the plan itself: an `Applied` (the server's repeat answers the change the
//   plan made, `app.workspaces.applies._repeat`; or the plan, never claimed, is applied now, once), or a refusal the
//   server gives only after it found the plan never claimed (`PREVIEW_STALE`, `PLAN_EXPIRED`: let go unconfirmed). Any
//   other refusal may come before the server looks at the plan (a workspace not open, a busy engine, the dispatcher's
//   read), and `PLAN_UNKNOWN` is a plan the server no longer knows (a restart): Cannot tell, and the plan stays held;
//   the server answers a plan it no longer knows from the activity trail when the trail holds its record (S1054,
//   BL-1153: an `Applied` with that change's status), so `PLAN_UNKNOWN` means the trail has no record of it either
//   (`unknown` on a first apply too), and its check ends in the review that warns, never waits.
//   Its `Applied` answer `queued` or `pending` (`recheckOfAnswer`; fix round 2, owner 2026-12-08: "Wait and check
//   again") says the first save still runs: the window waits and re-sends the same plan, never starts a new save beside
//   it. A first apply never answers so for its own save (the window's apply waits for its job), so there it stays Cannot
//   tell.
// - **No answer about the plan** (`lost`; fix round 3, owner 2026-12-08: "Keep waiting": "Only a real server answer ends
//   the wait"; fix round 4: on a first check too, the orchestrator applying that rule): a re-send whose answer never
//   came (a lost connection, any client code, anything thrown that is not an AppError), a 200 the window cannot read,
//   or a refusal the server says may pass on its own. The machine waits and asks again; the refusal or the client's
//   failure is kept (`error`; null for a thrown value or an unreadable 200), so the dialog says why it waits. The
//   refusals that may pass are those the server marks `retryable` for this answer (its own word, as its reason words
//   it: `ENGINE_UNAVAILABLE` passes for `stopped_often` and `cannot_start`, never for `incompatible`, `closing` or
//   `app_folder_missing`, `app.platform.engine_jobs.text.UNAVAILABLE`) among the refusals of a save (an `outcome`
//   that is not null: only `changes.apply`'s answers carry one, S1052): `ENGINE_QUEUE_FULL`, `ENGINE_STOPPED`,
//   `ENGINE_UNAVAILABLE`, `MIRROR_UNAVAILABLE` and `WORKSPACE_NOT_READY` today. Asking again after any of them never
//   saves twice: the plan is claimed at most once, and a re-send of a claimed plan is answered from its claim
//   (`applies._repeat`). Where each comes from: before this request's own save starts (`ENGINE_QUEUE_FULL` at submit;
//   `ENGINE_UNAVAILABLE` for a job that never started, whose claim is let go, `_never_started`; `MIRROR_UNAVAILABLE`
//   from the run's read, `ctx.read()`, before the apply), or from the save job after it took the plan:
//   `WORKSPACE_NOT_READY` is the save's own gate (`engine_jobs.save.answer_of`, a mirror not yet current; the access
//   gate no longer answers it since S0205), and `ENGINE_STOPPED` can be the job's `NotDone` (an engine that died
//   before its gate). Those end the change `not_applied` with its claim kept, so the next re-send answers
//   `not_applied` from `_repeat` (Not saved, proven). A re-send's Stale is `RECHECK_STALE`'s two codes, each also
//   `stale` by the server (a fact about the plan, not this request: BL-1152). Every other refusal is the server's own
//   word that it cannot tell, or one that will not pass without the person (`PLAN_UNKNOWN`: a restart;
//   `WORKSPACE_NOT_OPEN`: another workspace is open; `PLAN_ALREADY_CONFIRMED`: another hash for a claimed plan;
//   `INTERNAL`; a code with no outcome).
import { AppError, isServerCode, type ErrorCode } from '../../api/errors'

export type ApplyOutcome =
  | { readonly kind: 'saved'; readonly changeId: string }
  /** `error`: the refusal (its registry words and `data_safe`), or null for a `not_applied` status. */
  | { readonly kind: 'not-saved'; readonly error: AppError | null; readonly changeId: string | null }
  | { readonly kind: 'stale'; readonly error: AppError }
  | { readonly kind: 'unknown'; readonly changeId: string | null }

/** An apply's answer (`Applied`), read as data that may not be one: Saved only for `applied` with a change id. */
export function outcomeOfAnswer(answer: unknown): ApplyOutcome {
  if (typeof answer !== 'object' || answer === null) return { kind: 'unknown', changeId: null }
  const { status, change_id: id } = answer as { status?: unknown; change_id?: unknown }
  const changeId = typeof id === 'string' && id !== '' ? id : null
  if (status === 'applied' && changeId !== null) return { kind: 'saved', changeId }
  if (status === 'not_applied') return { kind: 'not-saved', error: null, changeId }
  return { kind: 'unknown', changeId }
}

/** A refusal by the server's `outcome` for it (the module's comment); anything else Cannot tell. */
export function outcomeOfError(thrown: unknown): ApplyOutcome {
  if (!(thrown instanceof AppError)) return { kind: 'unknown', changeId: null }
  if (thrown.outcome === 'stale') return { kind: 'stale', error: thrown }
  if (thrown.outcome === 'not_saved') return { kind: 'not-saved', error: thrown, changeId: null }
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

/** A refusal the server says may pass on its own, of a code a save answers (the module's comment). */
const mayPass = (e: AppError): boolean => e.retryable && e.outcome !== null

/** A re-sent held plan's failure (the module's comment): no answer about the plan for anything the server did not
 * answer and for a refusal that may pass; stale only when it proves the plan was never claimed; every other refusal
 * Cannot tell. Its `Applied` answer is read by `recheckOfAnswer`. */
export function recheckOfError(thrown: unknown): ApplyOutcome | NoAnswer {
  if (!(thrown instanceof AppError)) return LOST
  if (!isServerCode(thrown.code) || mayPass(thrown)) return { kind: 'lost', error: thrown }
  if (thrown.outcome === 'stale' && RECHECK_STALE.has(thrown.code)) return { kind: 'stale', error: thrown }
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
