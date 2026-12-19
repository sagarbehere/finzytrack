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
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

import { AppError, clientError, type ClientErrorCode, type ErrorCode } from '../../../../src/api/errors'
import { serverErrorClasses } from '../../../../src/api/generated/errors.gen'
import {
  outcomeOfAnswer,
  outcomeOfError,
  recheckOfAnswer,
  recheckOfError,
} from '../../../../src/features/changes/applyOutcome'

const serverError = (code: ErrorCode, details: unknown = null, retryable = false): AppError =>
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
  PLAN_UNKNOWN: 'stale',
  PREVIEW_STALE: 'stale',
  TRAIL_RECORD_UNREADABLE: 'not-saved', // refused before the pending record
  TRAIL_UNAVAILABLE: 'not-saved',
  UNPROMOTED_MUTATOR_ON_REAL_LEDGER: 'not-saved',
  VALIDATION_FAILED: 'not-saved',
  WORKSPACE_NOT_OPEN: 'not-saved', // the gate before the run, or a switch's quiesce of a job that never ran
  WORKSPACE_NOT_READY: 'not-saved',
  WORKSPACE_UNKNOWN: 'not-saved',
  WRITES_PAUSED: 'unknown', // without `earlier_unfinished`: this save's own journal left open (below)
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
    for (const code of codes) {
      const o = outcomeOfError(serverError(code as ErrorCode))
      expect([code, o.kind]).toEqual([code, EXPECTED[code]])
    }
  })

  it('a refusal keeps its error (the registry’s reason and next step, and data_safe)', () => {
    const e = serverError('TRAIL_UNAVAILABLE')
    expect(outcomeOfError(e)).toEqual({ kind: 'not-saved', error: e, changeId: null })
    const s = serverError('PREVIEW_STALE')
    expect(outcomeOfError(s)).toEqual({ kind: 'stale', error: s })
  })

  it('WRITES_PAUSED is Not saved only when an earlier unfinished save paused writing', () => {
    const earlier = serverError('WRITES_PAUSED', { reason: 'earlier_unfinished' })
    expect(outcomeOfError(earlier).kind).toBe('not-saved')
    // must-not-pass: this save's own journal left open (recovery decides) told "Not saved"
    for (const details of [{ reason: 'unfinished_save' }, null, {}, { reason: 7 }, 'earlier_unfinished']) {
      expect(outcomeOfError(serverError('WRITES_PAUSED', details)).kind).toBe('unknown')
    }
  })

  it('every server code changes.apply does not declare is Cannot tell (a code added later fails closed)', () => {
    const codes = new Set(declared())
    for (const code of Object.keys(serverErrorClasses)) {
      if (codes.has(code)) continue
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

/** Every server code's `retryable` flag, read from the error registry's own source (backend
 * `app.platform.errors.registry`): the contract types `retryable` as a plain boolean, so the flag is nowhere else. Each
 * `ErrorSpec(` must be read, so a change of its form fails here, never silently; a comment line may stand before
 * `retryable` (S0267's `CHANGE_NOT_SETTLED`). */
const retryableOf = (): Map<string, boolean> => {
  const path = resolve(import.meta.dirname, '../../../../../backend/src/app/platform/errors/registry.py')
  const source = readFileSync(path, 'utf8')
  const read = [
    ...source.matchAll(
      /ErrorSpec\(\s*ErrorCode\.(\w+),\s*ErrorClass\.\w+,\s*(?:#[^\n]*\n\s*)*retryable=(True|False),/g,
    ),
  ]
  expect(read.length).toBe(source.split('ErrorSpec(').length - 1)
  return new Map(read.map((m) => [m[1] ?? '', m[2] === 'True']))
}

/** What a re-sent held plan's refusal proves (owner, 2026-12-08; `applyOutcome.ts`): only the plan codes the server
 * answers after it found the plan never claimed. Fix round 3 (owner, 2026-12-08: "Keep waiting"): the refusals the
 * server says may pass on their own (the registry's `retryable: true` among the codes `changes.apply` declares:
 * backend `app.platform.errors.registry`) are no answer about the plan (`lost`): the check asks again. Fix round 4: the
 * list is tied to the registry by the test "the refusals that may pass are exactly…" below. */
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
      const o = recheckOfError(serverError(code as ErrorCode))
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

  // the verifier's test note (round 4): a code `changes.apply` declares that the registry later marks retryable (or no
  // longer does) must be classified again, never silently left as Cannot tell or as no answer
  it('the refusals that may pass are exactly the codes changes.apply declares that the registry marks retryable', () => {
    const retryable = retryableOf()
    for (const code of Object.keys(serverErrorClasses)) expect([code, retryable.has(code)]).toEqual([code, true])
    const fromRegistry = declared().filter((code) => retryable.get(code) === true)
    expect([...fromRegistry].sort()).toEqual([...PASSING].sort())
    for (const code of declared())
      expect([code, recheckOfError(serverError(code as ErrorCode)).kind === 'lost']).toEqual([
        code,
        retryable.get(code) === true,
      ])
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
    expect(recheckOfError(serverError('WRITES_PAUSED', { reason: 'earlier_unfinished' })).kind).toBe('unknown')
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
