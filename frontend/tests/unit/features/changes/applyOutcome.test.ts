// [CAP-TXN-SAVE] [INV-22] What an apply's answer says happened (S0264, S-U2 U2-8; Part A "ProposalReview" Failed,
// Stale, Saved; IMP-0078: the outcome is exact, its cause best effort). "Saved" only for `applied`; "Not saved" only for
// an answer that proves nothing was saved (the backend's own rule: `app.workspaces.applies.settled_of`, the confirm's
// checks before the queue, the scheduler's ends for a job that wrote nothing); everything else is "Cannot tell".
// Built from the contract: every code `changes.apply` declares (contracts/operations.json) is classified here by name,
// and every other code, and every client code, is "Cannot tell".
// Must not pass: "Saved" for `unknown`, `queued` or `pending`; "Not saved" for `CHANGE_OUTCOME_UNKNOWN`, `INTERNAL`, an
// unfinished `WRITES_PAUSED`, a lost connection, an unreadable answer, or a code the window does not know. Fix round 1:
// "Saved" for a 200 whose data is not an `Applied` (red team RT-3); for a held plan re-sent (owner, 2026-12-08), "Not
// saved" for any refusal that may come before the server looks at the plan, or for `PLAN_UNKNOWN`.
// Fix round 2 (owner, 2026-12-08: "Wait and check again"): a re-sent plan answered `queued` or `pending` (its first
// save still runs) read as anything but "still running", or a normal apply's `queued` or `pending` read as "running".
// Fix round 3 (owner, 2026-12-08: "Keep waiting"): a re-send's lost answer (a client code, a thrown value, a 200 the
// window cannot read) or a refusal the server says may pass read as an outcome (it is no answer about the plan).
// Fix round 4 (verifier round 4, F2 and its test note): a lost answer that drops the refusal or failure it came with
// (the dialog says its reason and next step); the list of refusals that may pass drifting from the registry's
// `retryable` flags.
// S1052 (BL-1041; R-16): the window keeps no list of codes; a refusal reads as the server's `outcome` for it says
// (generated per code into errors.gen.ts from the registry, and checked by the decoder). Must not pass: a code read by
// its name against its outcome ("Not saved" for a code whose outcome is `unknown` or none, "Cannot tell" where the
// server says `not_saved`), `WRITES_PAUSED` read from its details instead of its outcome, the generated outcomes
// drifting from the S0264 table below.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

import {
  AppError,
  clientError,
  type ClientErrorCode,
  type ErrorCode,
  type SaveOutcome,
} from '../../../../src/api/errors'
import { serverErrorClasses, serverErrorOutcomes } from '../../../../src/api/generated/errors.gen'
import {
  outcomeOfAnswer,
  outcomeOfError,
  recheckOfAnswer,
  recheckOfError,
} from '../../../../src/features/changes/applyOutcome'

/** The outcomes errors.gen.ts says a code may carry (S1052). */
const outcomesOf = (code: string): readonly SaveOutcome[] =>
  (serverErrorOutcomes as Record<string, readonly SaveOutcome[]>)[code] ?? []

/** A server refusal as the decoder hands it: `outcome` the server's (default: the one its code carries, none for a code
 * that carries none; a code with two, `WRITES_PAUSED`, names it). */
const serverError = (
  code: ErrorCode,
  details: unknown = null,
  retryable = false,
  outcome: SaveOutcome | null = outcomesOf(code).length === 1 ? (outcomesOf(code)[0] ?? null) : null,
): AppError =>
  new AppError({
    code,
    errorClass: 'conflict',
    message: `The registry's words for ${code}.`,
    dataSafe: true,
    nextStep: 'The next step.',
    issues: [],
    retryable,
    retryAfterMs: null,
    details,
    correlationId: 'c',
    status: 409,
    outcome,
  })

/** The brief's table (S0264 Decisions): every code `changes.apply` declares, by what its answer proves. */
const EXPECTED: Record<string, 'not-saved' | 'stale' | 'unknown'> = {
  ACK_REQUIRED: 'not-saved', // the confirm's check, before the queue
  ACK_UNEXPECTED: 'not-saved',
  AGENT_CHANGE_LIMIT: 'not-saved', // S1008: an AI app's apply refused before the claim
  AGENT_NO_KEY: 'not-saved', // S1008: the same, its key revoked or blocked since the dispatch
  AGENT_READ_ONLY: 'not-saved', // S1008: the same, its key set to Read only since the dispatch
  CHANGE_NOT_FOUND: 'unknown', // never answered to a first apply: not proof of anything
  CHANGE_NOT_SAVED: 'not-saved', // the save's own NotDone
  CHANGE_OUTCOME_UNKNOWN: 'unknown',
  ENCRYPTED_FILE_NOT_EDITABLE: 'not-saved',
  ENGINE_QUEUE_FULL: 'not-saved', // refused at submit
  ENGINE_STOPPED: 'not-saved', // before the engine's gate (past it: CHANGE_OUTCOME_UNKNOWN)
  ENGINE_UNAVAILABLE: 'not-saved', // no engine, or closing before anything could be written
  INTERNAL: 'unknown', // a job that raised after its pending record is `unknown` in the trail
  JOB_CANCELLED: 'not-saved', // only before the commit point
  LEDGER_EXTERNALLY_CHANGED: 'stale',
  MIRROR_UNAVAILABLE: 'not-saved', // the run's read, before the apply
  PLAN_EXPIRED: 'stale',
  PLAN_NOT_PROPOSED_BY_CALLER: 'not-saved', // S0286: an AI caller's apply of another's plan, before anything
  // S1052 round 1 (V1; owner, 2026-12-28: "Record plan in the trail (Rec.)", Cannot tell until BL-1153 lands): the
  // server no longer knows the plan (a restart), so an earlier apply may have saved it; was 'stale' in S0264's table
  PLAN_UNKNOWN: 'unknown',
  PLAN_ALREADY_CONFIRMED: 'unknown', // S1052 round 1 (M-1): an earlier apply claimed it and may have saved it
  PREVIEW_STALE: 'stale',
  TRAIL_RECORD_UNREADABLE: 'not-saved', // refused before the pending record
  TRAIL_UNAVAILABLE: 'not-saved',
  UNPROMOTED_MUTATOR_ON_REAL_LEDGER: 'not-saved',
  VALIDATION_FAILED: 'not-saved',
  WORKSPACE_NOT_OPEN: 'not-saved', // the gate before the run, or a switch's quiesce of a job that never ran
  WORKSPACE_NOT_READY: 'not-saved',
  WORKSPACE_UNKNOWN: 'not-saved',
  WRITES_PAUSED: 'unknown', // the server's `unknown`: this save's own journal left open (`not_saved` below)
  WRITE_REFUSED_CHECK_FAILED: 'not-saved',
}

const declared = (): string[] => {
  const path = resolve(import.meta.dirname, '../../../../../contracts/operations.json')
  const ops = (JSON.parse(readFileSync(path, 'utf8')) as { operations: { name: string; errors: string[] }[] })
    .operations
  const apply = ops.find((o) => o.name === 'changes.apply')
  if (apply === undefined) throw new Error('changes.apply is not in the contract')
  return apply.errors
}

describe('[CAP-TXN-SAVE] [INV-22] an apply’s answer', () => {
  it('applied is Saved, with the change id', () => {
    expect(outcomeOfAnswer({ change_id: 'c1', status: 'applied', link: null })).toEqual({
      kind: 'saved',
      changeId: 'c1',
    })
  })

  it('not_applied (a repeat apply of a change that saved nothing) is Not saved, with no reason of its own', () => {
    expect(outcomeOfAnswer({ change_id: 'c1', status: 'not_applied', link: null })).toEqual({
      kind: 'not-saved',
      error: null,
      changeId: 'c1',
    })
  })

  // must-not-pass: "Saved" for an outcome that has not settled or cannot be told
  it.each(['unknown', 'queued', 'pending'] as const)('%s is Cannot tell, with the change id to open', (status) => {
    expect(outcomeOfAnswer({ change_id: 'c1', status, link: null })).toEqual({ kind: 'unknown', changeId: 'c1' })
  })

  it('every code changes.apply declares is classified as the brief’s table says (the contract is the inventory)', () => {
    const codes = declared()
    expect([...codes].sort()).toEqual(Object.keys(EXPECTED).sort())
    const kindOf = { not_saved: 'not-saved', stale: 'stale', unknown: 'unknown' } as const
    for (const code of codes) {
      // S1052: the generated outcomes are the table's (WRITES_PAUSED carries both; its `unknown` is the table's)
      const outcomes = outcomesOf(code)
      const want = code === 'WRITES_PAUSED' ? ['not_saved', 'unknown'] : [EXPECTED[code]?.replace('-', '_')]
      expect([code, outcomes]).toEqual([code, want])
      const outcome = code === 'WRITES_PAUSED' ? 'unknown' : (outcomes[0] ?? null)
      const o = outcomeOfError(serverError(code as ErrorCode, null, false, outcome))
      expect([code, o.kind]).toEqual([code, EXPECTED[code]])
      expect(o.kind).toBe(outcome === null ? 'unknown' : kindOf[outcome])
    }
  })

  // must-not-pass (S1052): a refusal read by its code's name instead of the server's outcome for it
  it.each([
    ['CHANGE_NOT_SAVED', 'unknown', 'unknown'],
    ['ENGINE_STOPPED', null, 'unknown'],
    ['PREVIEW_STALE', 'unknown', 'unknown'],
    ['INTERNAL', 'not_saved', 'not-saved'],
    ['CHANGE_OUTCOME_UNKNOWN', 'stale', 'stale'],
  ] as const)('%s with the outcome %s reads %s', (code, outcome, kind) => {
    expect(outcomeOfError(serverError(code, null, false, outcome)).kind).toBe(kind)
  })

  it('a refusal keeps its error (the registry’s reason and next step, and data_safe)', () => {
    const e = serverError('TRAIL_UNAVAILABLE')
    expect(outcomeOfError(e)).toEqual({ kind: 'not-saved', error: e, changeId: null })
    const s = serverError('PREVIEW_STALE')
    expect(outcomeOfError(s)).toEqual({ kind: 'stale', error: s })
  })

  it('WRITES_PAUSED is Not saved only when the server says so (an earlier unfinished save paused writing)', () => {
    const earlier = serverError('WRITES_PAUSED', { reason: 'earlier_unfinished' }, false, 'not_saved')
    expect(outcomeOfError(earlier).kind).toBe('not-saved')
    // must-not-pass: this save's own journal left open (recovery decides) told "Not saved"; the details are never read
    for (const details of [{ reason: 'unfinished_save' }, { reason: 'earlier_unfinished' }, null, {}]) {
      expect(outcomeOfError(serverError('WRITES_PAUSED', details, false, 'unknown')).kind).toBe('unknown')
    }
  })

  it('every server code changes.apply does not declare carries no outcome and is Cannot tell', () => {
    const codes = new Set(declared())
    for (const code of Object.keys(serverErrorClasses)) {
      if (codes.has(code)) continue
      expect([code, outcomesOf(code)]).toEqual([code, []])
      expect([code, outcomeOfError(serverError(code as ErrorCode)).kind]).toEqual([code, 'unknown'])
    }
  })

  // must-not-pass: a lost connection or an unreadable answer told "Not saved" (the save may have run)
  it.each([
    'CLIENT_NETWORK',
    'CLIENT_DECODE',
    'CLIENT_WRONG_WORKSPACE',
    'CLIENT_UNEXPECTED',
    'CLIENT_ABORTED',
  ] as ClientErrorCode[])('%s is Cannot tell', (code) => {
    expect(outcomeOfError(clientError(code))).toEqual({ kind: 'unknown', changeId: null })
  })

  it('a thrown value that is not an AppError is Cannot tell', () => {
    expect(outcomeOfError(new Error('boom'))).toEqual({ kind: 'unknown', changeId: null })
  })
})

describe('[INV-22] an answer that is not an Applied (fix round 1, red team RT-3)', () => {
  // must-not-pass: "Saved" or "Not saved" for an answer the window cannot read
  it.each([
    ['null', null],
    ['a string', 'applied'],
    ['no status', { change_id: 'c1' }],
    ['a status it does not know', { change_id: 'c1', status: 'done' }],
    ['applied with no change id', { status: 'applied' }],
    ['applied with an empty change id', { status: 'applied', change_id: '' }],
    ['applied with a change id that is not text', { status: 'applied', change_id: 7 }],
  ])('%s is Cannot tell', (_name, data) => {
    expect(outcomeOfAnswer(data).kind).toBe('unknown')
  })
})

/** What a re-sent held plan's refusal proves (owner, 2026-12-08; `applyOutcome.ts`): only the plan codes the server
 * answers after it found the plan never claimed. Fix round 3 (owner, 2026-12-08: "Keep waiting"): the refusals the
 * server says may pass on their own (the registry's `retryable: true` among the codes `changes.apply` declares:
 * backend `app.platform.errors.registry`) are no answer about the plan (`lost`): the check asks again. Since S1052 the
 * window reads the server's `retryable` on each refusal (no list); this list is the oracle of which codes the registry
 * marks so, pinned on the backend (`tests/platform/test_error_outcomes.py`). */
const PASSING = [
  'ENGINE_QUEUE_FULL',
  'ENGINE_STOPPED',
  'ENGINE_UNAVAILABLE',
  'MIRROR_UNAVAILABLE',
  'WORKSPACE_NOT_READY',
]
const RECHECK: Record<string, 'stale' | 'unknown' | 'lost'> = Object.fromEntries(
  Object.keys(EXPECTED).map((code) => [
    code,
    code === 'PREVIEW_STALE' || code === 'PLAN_EXPIRED' ? 'stale' : PASSING.includes(code) ? 'lost' : 'unknown',
  ]),
)

describe('[INV-22] a held plan re-sent (owner, 2026-12-08: "Check again, same plan")', () => {
  it('every code changes.apply declares: stale only for PREVIEW_STALE and PLAN_EXPIRED, no answer for a refusal that may pass, else Cannot tell', () => {
    for (const code of declared()) {
      const o = recheckOfError(serverError(code as ErrorCode, null, PASSING.includes(code)))
      expect([code, o.kind]).toEqual([code, RECHECK[code]])
    }
  })

  // must-not-pass: a refusal that may come before the server looks at the plan told "Not saved" about the earlier save
  it.each(['WORKSPACE_NOT_OPEN', 'PLAN_UNKNOWN', 'TRAIL_UNAVAILABLE', 'INTERNAL', 'CHANGE_OUTCOME_UNKNOWN'] as const)(
    '%s is Cannot tell (the server answered, and cannot tell)',
    (code) => {
      expect(recheckOfError(serverError(code))).toEqual({ kind: 'unknown', changeId: null })
    },
  )

  // must-not-pass (fix round 3): a lost answer, or a refusal the server says may pass, ends the check as Cannot tell;
  // fix round 4 (verifier round 4, F2): the refusal is kept, so the dialog says its reason and next step
  it.each(PASSING)('%s (the server says it may pass) is no answer about the plan, with the refusal', (code) => {
    const e = serverError(code as ErrorCode, null, true)
    expect(recheckOfError(e)).toEqual({ kind: 'lost', error: e })
  })

  // S1052: the server's own `retryable` for this answer decides, on a code a save answers (one with an outcome); the
  // list of the codes it marks so is the backend's (`tests/platform/test_error_outcomes.py`)
  it('a refusal may pass exactly when the server marks it retryable and its code answers a save', () => {
    for (const code of declared()) {
      const outcome = code === 'WRITES_PAUSED' ? 'unknown' : (outcomesOf(code)[0] ?? null)
      expect([code, recheckOfError(serverError(code as ErrorCode, null, true, outcome)).kind]).toEqual([code, 'lost'])
      const kind = recheckOfError(serverError(code as ErrorCode, null, false, outcome)).kind
      expect([code, kind]).toEqual([code, RECHECK[code] === 'lost' ? 'unknown' : RECHECK[code]])
    }
    // ENGINE_UNAVAILABLE for a damaged install: the server says it will not pass, so the check ends Cannot tell
    expect(recheckOfError(serverError('ENGINE_UNAVAILABLE', { reason: 'incompatible' })).kind).toBe('unknown')
  })

  it('every client code and every other thrown value is no answer about the plan (fix round 3), with its words when it has some', () => {
    for (const code of [
      'CLIENT_NETWORK',
      'CLIENT_DECODE',
      'CLIENT_ABORTED',
      'CLIENT_UNEXPECTED',
      'CLIENT_WRONG_WORKSPACE',
    ] as ClientErrorCode[]) {
      const e = clientError(code)
      expect(recheckOfError(e)).toEqual({ kind: 'lost', error: e })
    }
    expect(recheckOfError(new Error('boom'))).toEqual({ kind: 'lost', error: null })
    expect(recheckOfError(null)).toEqual({ kind: 'lost', error: null })
  })

  it('a server code the operation does not declare is Cannot tell, whatever its retryable flag', () => {
    for (const code of Object.keys(serverErrorClasses).filter((c) => !(c in EXPECTED)))
      expect([code, recheckOfError(serverError(code as ErrorCode, null, true)).kind]).toEqual([code, 'unknown'])
    const earlier = serverError('WRITES_PAUSED', { reason: 'earlier_unfinished' }, false, 'not_saved')
    expect(recheckOfError(earlier).kind).toBe('unknown') // about this request, never the earlier one's save
  })

  // must-not-pass (S1052): a re-send's Stale only for the two codes, and only when the server says `stale`
  it('a re-sent plan is Stale only for PREVIEW_STALE and PLAN_EXPIRED that the server calls stale', () => {
    expect(recheckOfError(serverError('PREVIEW_STALE', null, false, 'unknown')).kind).toBe('unknown')
    expect(recheckOfError(serverError('PLAN_UNKNOWN', null, false, 'stale')).kind).toBe('unknown')
    expect(recheckOfError(serverError('LEDGER_EXTERNALLY_CHANGED', null, false, 'stale')).kind).toBe('unknown')
  })

  // S1052 round 1 (V1): a plan the server no longer knows (a restart) is Cannot tell on the first apply and on every
  // re-send, never "still running" or "no answer" (the hold's check would wait and ask for ever), never Stale
  it('PLAN_UNKNOWN is Cannot tell on a first apply and on its re-send, so the hold ends in the review that warns', () => {
    const e = serverError('PLAN_UNKNOWN')
    expect(e.outcome).toBe('unknown')
    expect(outcomeOfError(e)).toEqual({ kind: 'unknown', changeId: null })
    expect(recheckOfError(e)).toEqual({ kind: 'unknown', changeId: null })
  })

  it('a stale answer keeps its error', () => {
    const e = serverError('PLAN_EXPIRED')
    expect(recheckOfError(e)).toEqual({ kind: 'stale', error: e })
  })
})

describe('[INV-22] a held plan re-sent, answered while its first save still runs (owner, 2026-12-08)', () => {
  // must-not-pass: "still saving" read as Cannot tell (a new save could then start beside the running one)
  it.each(['queued', 'pending'] as const)('%s is "still running", with the change id', (status) => {
    expect(recheckOfAnswer({ change_id: 'c4', status, link: null })).toEqual({ kind: 'running', changeId: 'c4' })
  })

  it('every answer the window can read reads as a first answer does', () => {
    for (const data of [
      { change_id: 'c4', status: 'applied' },
      { change_id: 'c4', status: 'not_applied' },
      { change_id: null, status: 'not_applied' },
      { change_id: 'c4', status: 'unknown' },
      { change_id: null, status: 'unknown' },
    ])
      expect(recheckOfAnswer(data)).toEqual(outcomeOfAnswer(data))
  })

  // must-not-pass (fix round 3): a 200 the window cannot read ends the check as Cannot tell; it is no answer about the
  // plan, so the check asks again
  it.each([
    ['a status it does not know', { change_id: 'c4', status: 'done' }],
    ['applied with no change id', { status: 'applied' }],
    ['null', null],
    ['text', 'applied'],
  ])('%s is no answer about the plan', (_name, data) => {
    expect(recheckOfAnswer(data)).toEqual({ kind: 'lost', error: null })
  })

  // a first apply waits for its save: `queued` or `pending` there is not this plan's running save to wait for
  it.each(['queued', 'pending'] as const)('a first apply answered %s is still Cannot tell', (status) => {
    expect(outcomeOfAnswer({ change_id: 'c4', status })).toEqual({ kind: 'unknown', changeId: 'c4' })
  })
})
