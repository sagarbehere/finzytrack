// [CAP-TXN-SAVE] [INV-22] [EP-17] The window save's statechart (S0264, S-U2 U2-8; B.4: `idle → proposing → (applying |
// reviewing → applying) → saved | failed | unknown`, stale back to proposing; fix round 1: an XState v5 machine, and the
// hold of a plan whose save cannot be told, owner 2026-12-08), tested four ways: every state × every event against the
// table the brief writes; what each transition carries; model-based coverage with @xstate/graph (every state and every
// transition reached, and the safety rules checked on every edge of the reachable graph); random walks with answers
// arriving late or out of turn.
// Must not pass: an apply without the user's press while the review is open; a second apply while one is in flight;
// Esc (Cancel) ending a save or a check in flight; a late answer of an earlier attempt taken as this one's; a direct
// save that acknowledges warnings, or a review save that does not; a new save started while a plan whose save cannot be
// told is held (before its check); a direct save after a check that still cannot tell. Fix round 2 (owner, 2026-12-08):
// a check answered "still saving" (`queued`, `pending`) taken as Cannot tell (a new save could then write twice) instead
// of waiting and re-sending the same plan; Review… re-sending a held plan; a caller that left asked to propose. Fix
// round 3 (owner, 2026-12-08: "Keep waiting"): once the server has said the held plan's first save still runs, a lost
// answer (`CHECK_LOST`: no answer about the plan) ends the wait in the review that warns, or proposes anew. Fix round 4
// (the owner's "Only a real server answer ends the wait", applied by the orchestrator to the first check too): a first
// check's lost answer opens the review that warns (verifier round 4, F1); "still running" said after a later answer
// that did not say so (F2).
import { adjacencyMapToArray, getAdjacencyMap, getShortestPaths } from '@xstate/graph'
import { describe, expect, it } from 'vitest'
import { initialTransition } from 'xstate'

import { AppError, clientError } from '../../../../src/api/errors'
import type { ApplyOutcome } from '../../../../src/features/changes/applyOutcome'
import type { Decision } from '../../../../src/features/changes/decideSave'
import {
  isOpen,
  proposalMachine,
  step,
  viewOf,
  type Held,
  type ProposalContext,
  type ProposalEffect,
  type ProposalEvent,
  type ProposalSnapshot,
  type ProposalStateName,
  type Shown,
} from '../../../../src/features/changes/proposalMachine'
import { breaking, proposal } from './proposalFixtures'

const WS = '0123456789abcdef'
const DIRECT: Decision = { kind: 'direct' }
const REVIEW: Decision = { kind: 'review', reasons: [{ kind: 'breaks', count: 1 }] }
const P = proposal()
const shown: Shown = { proposal: P, reasons: [], ws: WS }
const anError = clientError('CLIENT_ABORTED') // any error object; the outcome's kind is what the machine reads
const OUTCOMES = {
  saved: { kind: 'saved', changeId: 'c1' },
  notSaved: { kind: 'not-saved', error: null, changeId: null },
  stale: { kind: 'stale', error: anError },
  unknown: { kind: 'unknown', changeId: null },
} satisfies Record<string, ApplyOutcome>
const held: Held = { shown, acknowledge: false, changeId: 'c0', heard: null }
/** The server has said this held plan's first save still runs (fix round 3). */
const RUNNING = { kind: 'running' } as const
const heldRunning: Held = { ...held, heard: RUNNING }
/** A refusal that may pass, answered to a re-send (fix round 4: its words are shown while the check waits). */
const passing = new AppError({
  code: 'MIRROR_UNAVAILABLE',
  errorClass: 'unavailable',
  message: 'The registry’s reason.',
  dataSafe: true,
  nextStep: 'The registry’s next step.',
  issues: [],
  retryable: true,
  retryAfterMs: null,
  details: null,
  correlationId: 'c',
  status: 503,
  outcome: 'not_saved', // S1052: the server's outcome for it
})

const [START] = initialTransition(proposalMachine)
const at = (value: ProposalStateName, over: Partial<ProposalContext> = {}): ProposalSnapshot =>
  proposalMachine.resolveState({ value, context: { ...START.context, attempt: 1, ...over } })

/** One snapshot of each state and of each case a guard tells apart; each carries the last attempt it issued (1). */
const STATES = {
  idle: at('idle', { attempt: 0 }),
  idleHeld: at('idle', { held }),
  proposingSave: at('proposing', { mode: 'save' }),
  proposingReview: at('proposing', { mode: 'review' }),
  proposingAgain: at('proposing', { mode: 'review', shown }),
  proposingUnsure: at('proposing', { mode: 'review', shown, held, unsure: true }),
  reviewing: at('reviewing', { shown }),
  reviewingUnsure: at('reviewing', { shown, held, unsure: true }),
  applyingDirect: at('applying', { shown, dialog: false }),
  applyingDialog: at('applying', { shown, dialog: true }),
  checking: at('checking', { shown, held }),
  checkingRunning: at('checking', { shown, held: heldRunning }),
  notSavedRetry: at('notSaved', { shown, last: OUTCOMES.notSaved, canRetry: true }),
  notSavedFinal: at('notSaved', { shown, last: OUTCOMES.notSaved, canRetry: false }),
  stale: at('stale', { shown, last: OUTCOMES.stale }),
  unknown: at('unknown', { shown, changeId: 'c1', held }),
  checkingLeft: at('checking', { shown, held, left: true }),
  checkingRunningLeft: at('checking', { shown, held: heldRunning, left: true }),
  waiting: at('waiting', { shown, held: heldRunning }),
} satisfies Record<string, ProposalSnapshot>

const EVENTS = {
  SAVE: { type: 'SAVE' },
  REVIEW: { type: 'REVIEW' },
  PROPOSED_DIRECT: { type: 'PROPOSED', attempt: 1, proposal: P, decision: DIRECT, ws: WS },
  PROPOSED_REVIEW: { type: 'PROPOSED', attempt: 1, proposal: P, decision: REVIEW, ws: WS },
  PROPOSED_LATE: { type: 'PROPOSED', attempt: 0, proposal: P, decision: DIRECT, ws: WS },
  PROPOSE_FAILED: { type: 'PROPOSE_FAILED', attempt: 1, error: anError },
  PROPOSE_FAILED_LATE: { type: 'PROPOSE_FAILED', attempt: 0, error: anError },
  CONFIRM: { type: 'CONFIRM' },
  ANSWERED_SAVED: { type: 'ANSWERED', attempt: 1, outcome: OUTCOMES.saved },
  ANSWERED_NOT_SAVED: { type: 'ANSWERED', attempt: 1, outcome: OUTCOMES.notSaved },
  ANSWERED_STALE: { type: 'ANSWERED', attempt: 1, outcome: OUTCOMES.stale },
  ANSWERED_UNKNOWN: { type: 'ANSWERED', attempt: 1, outcome: OUTCOMES.unknown },
  ANSWERED_LATE: { type: 'ANSWERED', attempt: 0, outcome: OUTCOMES.saved },
  CANCEL: { type: 'CANCEL' },
  PREVIEW_AGAIN: { type: 'PREVIEW_AGAIN' },
  DISCARD: { type: 'DISCARD' },
  STILL_SAVING: { type: 'STILL_SAVING', attempt: 1, changeId: 'c3' },
  STILL_SAVING_LATE: { type: 'STILL_SAVING', attempt: 0, changeId: 'c3' },
  WAITED: { type: 'WAITED', attempt: 1 },
  WAITED_LATE: { type: 'WAITED', attempt: 0 },
  CHECK_LOST: { type: 'CHECK_LOST', attempt: 1, error: passing },
  CHECK_LOST_LATE: { type: 'CHECK_LOST', attempt: 0, error: passing },
  LEFT: { type: 'LEFT' },
} satisfies Record<string, ProposalEvent>

/** The brief's table: for each (state, event) the next state (or '=' when it stays) and the effects' kinds. Every pair
 * not listed is ignored: the same snapshot, no effect. */
const TABLE: Record<string, Record<string, [string, string[]]>> = {
  idle: { SAVE: ['proposing', ['propose']], REVIEW: ['proposing', ['propose']] },
  // fix round 2 (owner, 2026-12-08: "Review… disabled while held"): only Save checks a held plan
  idleHeld: { SAVE: ['checking', ['apply']], DISCARD: ['idle', []] },
  proposingSave: {
    PROPOSED_DIRECT: ['applying', ['apply']],
    PROPOSED_REVIEW: ['reviewing', []],
    PROPOSE_FAILED: ['idle', []],
  },
  proposingReview: {
    PROPOSED_DIRECT: ['reviewing', []],
    PROPOSED_REVIEW: ['reviewing', []],
    PROPOSE_FAILED: ['idle', []],
  },
  proposingAgain: {
    PROPOSED_DIRECT: ['reviewing', []],
    PROPOSED_REVIEW: ['reviewing', []],
    PROPOSE_FAILED: ['notSaved', ['settled']],
    CANCEL: ['idle', []],
  },
  proposingUnsure: {
    PROPOSED_DIRECT: ['reviewing', []],
    PROPOSED_REVIEW: ['reviewing', []],
    PROPOSE_FAILED: ['unknown', []],
    CANCEL: ['idle', []],
  },
  reviewing: { CONFIRM: ['applying', ['apply']], CANCEL: ['idle', []] },
  reviewingUnsure: { CONFIRM: ['applying', ['apply']], CANCEL: ['idle', []] },
  applyingDirect: {
    ANSWERED_SAVED: ['idle', ['saved']],
    ANSWERED_NOT_SAVED: ['notSaved', ['settled']],
    ANSWERED_STALE: ['stale', ['settled']],
    ANSWERED_UNKNOWN: ['unknown', ['settled']],
  },
  applyingDialog: {
    ANSWERED_SAVED: ['idle', ['saved']],
    ANSWERED_NOT_SAVED: ['notSaved', ['settled']],
    ANSWERED_STALE: ['stale', ['settled']],
    ANSWERED_UNKNOWN: ['unknown', ['settled']],
  },
  checking: {
    ANSWERED_SAVED: ['idle', ['saved']],
    ANSWERED_NOT_SAVED: ['notSaved', ['settled']],
    ANSWERED_STALE: ['stale', ['settled']],
    ANSWERED_UNKNOWN: ['proposing', ['propose']],
    // fix round 2 (owner, 2026-12-08: "Wait and check again"): the first save still runs; Close keeps the hold
    STILL_SAVING: ['waiting', ['wait']],
    // fix round 4 (the owner's "Only a real server answer ends the wait"): a first check's lost answer asks again too
    CHECK_LOST: ['waiting', ['wait']],
    CANCEL: ['idle', []],
    LEFT: ['checking', []],
  },
  // fix round 3 (owner, 2026-12-08: "Keep waiting"): the server has said the first save still runs; only its answer
  // ends the wait, so a lost one waits and asks again
  checkingRunning: {
    ANSWERED_SAVED: ['idle', ['saved']],
    ANSWERED_NOT_SAVED: ['notSaved', ['settled']],
    ANSWERED_STALE: ['stale', ['settled']],
    ANSWERED_UNKNOWN: ['proposing', ['propose']],
    STILL_SAVING: ['waiting', ['wait']],
    CHECK_LOST: ['waiting', ['wait']],
    CANCEL: ['idle', []],
    LEFT: ['checking', []],
  },
  // the caller left while the check was in flight: its answer is told (a toast), and nothing new is proposed
  checkingLeft: {
    ANSWERED_SAVED: ['idle', ['saved']],
    ANSWERED_NOT_SAVED: ['notSaved', ['settled']],
    ANSWERED_STALE: ['stale', ['settled']],
    ANSWERED_UNKNOWN: ['idle', ['settled']],
    STILL_SAVING: ['idle', ['settled']],
    CHECK_LOST: ['idle', ['settled']],
    CANCEL: ['idle', []],
    LEFT: ['checking', []],
  },
  // a departed caller's wait ends at once, as Cannot tell, whatever the server said before
  checkingRunningLeft: {
    ANSWERED_SAVED: ['idle', ['saved']],
    ANSWERED_NOT_SAVED: ['notSaved', ['settled']],
    ANSWERED_STALE: ['stale', ['settled']],
    ANSWERED_UNKNOWN: ['idle', ['settled']],
    STILL_SAVING: ['idle', ['settled']],
    CHECK_LOST: ['idle', ['settled']],
    CANCEL: ['idle', []],
    LEFT: ['checking', []],
  },
  waiting: {
    WAITED: ['checking', ['apply']],
    CANCEL: ['idle', []],
    LEFT: ['idle', ['settled']],
  },
  notSavedRetry: {
    CONFIRM: ['applying', ['apply']],
    PREVIEW_AGAIN: ['proposing', ['propose']],
    CANCEL: ['idle', []],
  },
  notSavedFinal: { PREVIEW_AGAIN: ['proposing', ['propose']], CANCEL: ['idle', []] },
  stale: { PREVIEW_AGAIN: ['proposing', ['propose']], CANCEL: ['idle', []] },
  unknown: { CANCEL: ['idle', []] },
}

const kinds = (effects: readonly ProposalEffect[]) => effects.map((e) => e.kind)
/** The events a call's answer or the wait sends (no press). */
const ANSWERS: ReadonlySet<ProposalEvent['type']> = new Set([
  'PROPOSED',
  'PROPOSE_FAILED',
  'ANSWERED',
  'STILL_SAVING',
  'WAITED',
  'CHECK_LOST',
])

describe('[EP-17] the window save’s table, every state × every event', () => {
  for (const [sName, state] of Object.entries(STATES)) {
    for (const [eName, event] of Object.entries(EVENTS)) {
      const want = TABLE[sName]?.[eName]
      it(`${sName} × ${eName} → ${want === undefined ? 'ignored' : want[0]}`, () => {
        const next = step(state, event)
        if (want === undefined) {
          expect(next.snapshot).toBe(state)
          expect(next.effects).toEqual([])
          return
        }
        expect(next.snapshot.value).toBe(want[0])
        expect(kinds(next.effects)).toEqual(want[1])
      })
    }
  }
})

describe('[CAP-TXN-SAVE] what each transition carries', () => {
  it('a direct save acknowledges nothing; a press in the review acknowledges every warning', () => {
    const direct = step(STATES.proposingSave, EVENTS.PROPOSED_DIRECT)
    expect(direct.effects).toEqual([{ kind: 'apply', attempt: 2, shown, acknowledge: false, recheck: false }])
    expect(viewOf(direct.snapshot)).toEqual({ tag: 'applying', shown, dialog: false })
    const pressed = step(STATES.reviewing, EVENTS.CONFIRM)
    expect(pressed.effects).toEqual([{ kind: 'apply', attempt: 2, shown, acknowledge: true, recheck: false }])
    const retried = step(STATES.notSavedRetry, EVENTS.CONFIRM)
    expect(retried.effects).toEqual([{ kind: 'apply', attempt: 2, shown, acknowledge: true, recheck: false }])
  })

  it('a plan is applied in the workspace it was proposed in', () => {
    const elsewhere = { ...EVENTS.PROPOSED_DIRECT, ws: 'cccccccccccccccc' }
    const next = step(STATES.proposingSave, elsewhere)
    expect(next.effects).toEqual([
      { kind: 'apply', attempt: 2, shown: { ...shown, ws: 'cccccccccccccccc' }, acknowledge: false, recheck: false },
    ])
  })

  it('a save asked for (⌘S) that needs a look opens the review with its reasons, and saves nothing', () => {
    const b = breaking()
    const next = step(STATES.proposingSave, { ...EVENTS.PROPOSED_REVIEW, proposal: b })
    expect(viewOf(next.snapshot)).toEqual({
      tag: 'reviewing',
      shown: { proposal: b, reasons: REVIEW.reasons, ws: WS },
      unsure: null,
    })
    expect(next.effects).toEqual([])
  })

  it('Review… opens the dialog even when nothing needs a look (no reasons)', () => {
    const next = step(STATES.proposingReview, EVENTS.PROPOSED_DIRECT)
    expect(viewOf(next.snapshot)).toEqual({ tag: 'reviewing', shown, unsure: null })
  })

  it('a refusal may be retried only when the server says it may pass', () => {
    const retryable = clientError('CLIENT_NETWORK') // the server says it may pass (retryable)
    const a = step(STATES.applyingDialog, {
      type: 'ANSWERED',
      attempt: 1,
      outcome: { kind: 'not-saved', error: retryable, changeId: null },
    })
    expect(viewOf(a.snapshot)).toMatchObject({ tag: 'notSaved', canRetry: true })
    const b = step(STATES.applyingDialog, EVENTS.ANSWERED_NOT_SAVED)
    expect(viewOf(b.snapshot)).toMatchObject({ tag: 'notSaved', canRetry: false })
  })

  it('a saved answer tells the change and the plan; Cannot tell keeps the change id and holds the plan', () => {
    const saved = step(STATES.applyingDialog, EVENTS.ANSWERED_SAVED)
    expect(saved.effects).toEqual([{ kind: 'saved', changeId: 'c1', shown, recheck: false }])
    const unknown = step(STATES.applyingDirect, {
      type: 'ANSWERED',
      attempt: 1,
      outcome: { kind: 'unknown', changeId: 'c9' },
    })
    expect(viewOf(unknown.snapshot)).toEqual({ tag: 'unknown', shown, changeId: 'c9' })
    expect(unknown.effects).toEqual([{ kind: 'settled', outcome: { kind: 'unknown', changeId: 'c9' }, shown }])
    // the plan is held with what its apply sent (a direct save: no acknowledgement)
    expect(unknown.snapshot.context.held).toEqual({ shown, acknowledge: false, changeId: 'c9', heard: null })
    const pressedUnknown = step(STATES.applyingDialog, EVENTS.ANSWERED_UNKNOWN)
    expect(pressedUnknown.snapshot.context.held).toEqual({ shown, acknowledge: true, changeId: null, heard: null })
  })

  it('Preview again keeps the old plan on screen while it runs', () => {
    const next = step(STATES.stale, EVENTS.PREVIEW_AGAIN)
    expect(viewOf(next.snapshot)).toEqual({ tag: 'proposing', shown, unsure: null })
    expect(next.effects).toEqual([{ kind: 'propose', attempt: 2, dialog: true }])
  })

  it('the dialog is open exactly in the states that show a plan', () => {
    const open = Object.entries(STATES)
      .filter(([, s]) => isOpen(viewOf(s)))
      .map(([n]) => n)
    expect(open).toEqual([
      'proposingAgain',
      'proposingUnsure',
      'reviewing',
      'reviewingUnsure',
      'applyingDialog',
      'checking',
      'checkingRunning',
      'notSavedRetry',
      'notSavedFinal',
      'stale',
      'unknown',
      'checkingLeft',
      'checkingRunningLeft',
      'waiting',
    ])
  })
})

describe('[INV-22] the hold: a save that cannot be told is checked before any new save (owner, 2026-12-08)', () => {
  const unknownAfterDirect = step(STATES.applyingDirect, EVENTS.ANSWERED_UNKNOWN).snapshot
  const closed = step(unknownAfterDirect, EVENTS.CANCEL).snapshot

  it('Close keeps the hold; the next Save re-sends the same plan with the same acknowledgement, no propose', () => {
    expect(viewOf(closed)).toEqual({ tag: 'idle' })
    expect(closed.context.held?.shown).toEqual(shown)
    const next = step(closed, EVENTS.SAVE)
    expect(viewOf(next.snapshot)).toEqual({ tag: 'checking', shown, heard: null })
    expect(next.effects).toEqual([{ kind: 'apply', attempt: 2, shown, acknowledge: false, recheck: true }])
  })

  // must-not-pass: a press of Review… re-sends (so saves) a held plan (owner, 2026-12-08: "Review… disabled while held")
  it('Review… does nothing while a plan is held: no call, the hold stays', () => {
    const next = step(closed, EVENTS.REVIEW)
    expect(next.snapshot).toBe(closed)
    expect(next.effects).toEqual([])
  })

  // must-not-pass: "still saving" taken as Cannot tell, so a new plan is proposed while the first save still runs
  it('still saving: the check waits, then re-sends the same plan, until the server tells the outcome', () => {
    let s = step(closed, EVENTS.SAVE).snapshot
    for (let round = 0; round < 3; round += 1) {
      const a = s.context.attempt
      const waiting = step(s, { type: 'STILL_SAVING', attempt: a, changeId: 'c7' })
      expect(waiting.effects).toEqual([{ kind: 'wait', attempt: a }])
      expect(viewOf(waiting.snapshot)).toEqual({ tag: 'checking', shown, heard: RUNNING })
      expect(waiting.snapshot.context.held).toEqual({ shown, acknowledge: false, changeId: 'c7', heard: RUNNING })
      // ⌘↵, Save and Review… do nothing meanwhile; a late wait does nothing
      for (const e of [EVENTS.CONFIRM, EVENTS.SAVE, EVENTS.REVIEW, { type: 'WAITED', attempt: a - 1 } as const])
        expect(step(waiting.snapshot, e).snapshot).toBe(waiting.snapshot)
      const again = step(waiting.snapshot, { type: 'WAITED', attempt: a })
      expect(again.effects).toEqual([{ kind: 'apply', attempt: a + 1, shown, acknowledge: false, recheck: true }])
      expect(viewOf(again.snapshot)).toEqual({ tag: 'checking', shown, heard: RUNNING })
      s = again.snapshot
    }
    const saved = step(s, { type: 'ANSWERED', attempt: s.context.attempt, outcome: OUTCOMES.saved })
    expect(saved.effects).toEqual([{ kind: 'saved', changeId: 'c1', shown, recheck: true }])
    expect(saved.snapshot.context.held).toBeNull()
  })

  it('Close while the check waits or runs keeps the hold; the next Save checks again', () => {
    const checking = step(closed, EVENTS.SAVE).snapshot
    const waiting = step(checking, { type: 'STILL_SAVING', attempt: 2, changeId: 'c7' }).snapshot
    for (const from of [checking, waiting]) {
      const c = step(from, EVENTS.CANCEL)
      expect(viewOf(c.snapshot)).toEqual({ tag: 'idle' })
      expect(c.snapshot.context.held?.shown).toEqual(shown)
      expect(kinds(step(c.snapshot, EVENTS.SAVE).effects)).toEqual(['apply'])
    }
  })

  // must-not-pass (fix round 3; owner, 2026-12-08: "Keep waiting"): one lost answer while the first save still runs
  // ends the wait in the review that warns, where a press could save a second copy (verifier round 3, F1)
  it('a lost answer while the first save still runs: the check waits and asks again, nothing else starts', () => {
    let s = step(closed, EVENTS.SAVE).snapshot
    s = step(s, { type: 'STILL_SAVING', attempt: 2, changeId: 'c7' }).snapshot
    s = step(s, { type: 'WAITED', attempt: 2 }).snapshot
    expect(s.context.attempt).toBe(3)
    const lost = step(s, { type: 'CHECK_LOST', attempt: 3, error: null })
    expect(lost.effects).toEqual([{ kind: 'wait', attempt: 3 }])
    expect(lost.snapshot.value).toBe('waiting')
    // the last answer said nothing about the save: the dialog no longer says it still runs (fix round 4, F2)
    const nothingHeard = { kind: 'lost', error: null } as const
    expect(viewOf(lost.snapshot)).toEqual({ tag: 'checking', shown, heard: nothingHeard })
    expect(lost.snapshot.context.held).toEqual({ shown, acknowledge: false, changeId: 'c7', heard: nothingHeard })
    for (const e of [
      EVENTS.CONFIRM,
      EVENTS.SAVE,
      EVENTS.REVIEW,
      { type: 'CHECK_LOST', attempt: 3, error: null } as const,
    ])
      expect(step(lost.snapshot, e).snapshot).toBe(lost.snapshot)
    const again = step(lost.snapshot, { type: 'WAITED', attempt: 3 })
    expect(again.effects).toEqual([{ kind: 'apply', attempt: 4, shown, acknowledge: false, recheck: true }])
    // a late lost answer of an earlier re-send changes nothing
    expect(step(again.snapshot, { type: 'CHECK_LOST', attempt: 3, error: null }).snapshot).toBe(again.snapshot)
  })

  it('Close during the wait, then Save: the server’s last word is kept, and a lost answer still waits', () => {
    const waiting = step(step(closed, EVENTS.SAVE).snapshot, { type: 'STILL_SAVING', attempt: 2, changeId: 'c7' })
    const shut = step(waiting.snapshot, EVENTS.CANCEL).snapshot
    expect(shut.context.held?.heard).toEqual(RUNNING)
    const checking = step(shut, EVENTS.SAVE)
    expect(viewOf(checking.snapshot)).toEqual({ tag: 'checking', shown, heard: RUNNING })
    const lost = step(checking.snapshot, { type: 'CHECK_LOST', attempt: 3, error: passing })
    expect(lost.effects).toEqual([{ kind: 'wait', attempt: 3 }])
  })

  it('the server truly cannot tell during the wait: the review that warns, and its "still running" is let go', () => {
    const waiting = step(step(closed, EVENTS.SAVE).snapshot, { type: 'STILL_SAVING', attempt: 2, changeId: 'c7' })
    const checking = step(waiting.snapshot, { type: 'WAITED', attempt: 2 }).snapshot
    const unsure = step(checking, { type: 'ANSWERED', attempt: 3, outcome: OUTCOMES.unknown })
    expect(unsure.effects).toEqual([{ kind: 'propose', attempt: 4, dialog: true }])
    expect(unsure.snapshot.context.held).toEqual({ shown, acknowledge: false, changeId: 'c7', heard: null })
    expect(unsure.snapshot.context.unsure).toBe(true)
  })

  // must-not-pass (fix round 4; verifier round 4, F1; the owner's "Only a real server answer ends the wait", applied by
  // the orchestrator to the first check): a first check's lost answer opens the review that warns, where a press
  // writes a second copy of a save that went through
  it('a first check whose answer is lost waits and asks again, with no propose; the server’s answer ends it', () => {
    const checking = step(closed, EVENTS.SAVE).snapshot
    for (const error of [null, clientError('CLIENT_NETWORK'), passing]) {
      const lost = step(checking, { type: 'CHECK_LOST', attempt: 2, error })
      expect(lost.effects).toEqual([{ kind: 'wait', attempt: 2 }])
      expect(viewOf(lost.snapshot)).toEqual({ tag: 'checking', shown, heard: { kind: 'lost', error } })
      expect(lost.snapshot.context.unsure).toBe(false)
      const again = step(lost.snapshot, { type: 'WAITED', attempt: 2 })
      expect(again.effects).toEqual([{ kind: 'apply', attempt: 3, shown, acknowledge: false, recheck: true }])
      const saved = step(again.snapshot, { type: 'ANSWERED', attempt: 3, outcome: OUTCOMES.saved })
      expect(saved.effects).toEqual([{ kind: 'saved', changeId: 'c1', shown, recheck: true }])
      expect(saved.snapshot.context.held).toBeNull()
    }
  })

  // must-not-pass (fix round 4; verifier round 4, F2): "Your last save is still running." once a later answer no longer
  // says so (a refusal that may pass, a lost answer); the dialog says the refusal's own words instead
  it('what the check last heard: still running, then a refusal that may pass, then still running again', () => {
    let s = step(closed, EVENTS.SAVE).snapshot
    s = step(s, { type: 'STILL_SAVING', attempt: 2, changeId: 'c7' }).snapshot
    expect(viewOf(s)).toMatchObject({ heard: RUNNING })
    s = step(s, { type: 'WAITED', attempt: 2 }).snapshot
    s = step(s, { type: 'CHECK_LOST', attempt: 3, error: passing }).snapshot
    expect(viewOf(s)).toEqual({ tag: 'checking', shown, heard: { kind: 'lost', error: passing } })
    s = step(s, { type: 'WAITED', attempt: 3 }).snapshot
    expect(viewOf(s)).toEqual({ tag: 'checking', shown, heard: { kind: 'lost', error: passing } })
    s = step(s, { type: 'STILL_SAVING', attempt: 4, changeId: 'c7' }).snapshot
    expect(viewOf(s)).toEqual({ tag: 'checking', shown, heard: RUNNING })
  })

  it('a caller that left during the wait: a lost answer ends it at once as Cannot tell, with the change id', () => {
    const waiting = step(step(closed, EVENTS.SAVE).snapshot, { type: 'STILL_SAVING', attempt: 2, changeId: 'c7' })
    const checking = step(step(waiting.snapshot, { type: 'WAITED', attempt: 2 }).snapshot, EVENTS.LEFT).snapshot
    const lost = step(checking, { type: 'CHECK_LOST', attempt: 3, error: null })
    expect(lost.effects).toEqual([{ kind: 'settled', outcome: { kind: 'unknown', changeId: 'c7' }, shown }])
    expect(viewOf(lost.snapshot)).toEqual({ tag: 'idle' })
  })

  // must-not-pass: the departed caller's propose() called after it left (verifier round 2, test A)
  it('a caller that left: the check is told, never followed by a propose', () => {
    const checking = step(step(closed, EVENTS.SAVE).snapshot, EVENTS.LEFT).snapshot
    const unsure = step(checking, { type: 'ANSWERED', attempt: 2, outcome: { kind: 'unknown', changeId: 'c8' } })
    expect(unsure.effects).toEqual([{ kind: 'settled', outcome: { kind: 'unknown', changeId: 'c8' }, shown }])
    expect(viewOf(unsure.snapshot)).toEqual({ tag: 'idle' })
    const running = step(checking, { type: 'STILL_SAVING', attempt: 2, changeId: 'c8' })
    expect(running.effects).toEqual([{ kind: 'settled', outcome: { kind: 'unknown', changeId: 'c8' }, shown }])
    const saved = step(checking, { type: 'ANSWERED', attempt: 2, outcome: OUTCOMES.saved })
    expect(saved.effects).toEqual([{ kind: 'saved', changeId: 'c1', shown, recheck: true }])
    // left while it waited: no more re-sends, Cannot tell with the change's id
    const waiting = step(step(closed, EVENTS.SAVE).snapshot, { type: 'STILL_SAVING', attempt: 2, changeId: 'c9' })
    const left = step(waiting.snapshot, EVENTS.LEFT)
    expect(left.effects).toEqual([{ kind: 'settled', outcome: { kind: 'unknown', changeId: 'c9' }, shown }])
    expect(viewOf(left.snapshot)).toEqual({ tag: 'idle' })
    expect(step(left.snapshot, { type: 'WAITED', attempt: 2 }).effects).toEqual([])
  })

  it('a proven outcome is told and clears the hold; the next Save proposes anew', () => {
    const checking = step(closed, EVENTS.SAVE).snapshot
    const a2 = (outcome: ApplyOutcome): ProposalEvent => ({ type: 'ANSWERED', attempt: 2, outcome })
    const saved = step(checking, a2(OUTCOMES.saved))
    expect(saved.effects).toEqual([{ kind: 'saved', changeId: 'c1', shown, recheck: true }])
    expect(viewOf(saved.snapshot)).toEqual({ tag: 'idle' })
    expect(saved.snapshot.context.held).toBeNull()
    expect(kinds(step(saved.snapshot, EVENTS.SAVE).effects)).toEqual(['propose'])
    const notSaved = step(checking, a2(OUTCOMES.notSaved))
    expect(viewOf(notSaved.snapshot)).toEqual({ tag: 'notSaved', shown, error: null, canRetry: false })
    expect(notSaved.snapshot.context.held).toBeNull()
    const stale = step(checking, a2(OUTCOMES.stale))
    expect(viewOf(stale.snapshot)).toEqual({ tag: 'stale', shown, error: anError })
    expect(stale.snapshot.context.held).toBeNull()
  })

  it('still Cannot tell: the hold stays, a new plan is proposed into the review that warns, never applied directly', () => {
    const checking = step(closed, EVENTS.SAVE).snapshot
    const again = step(checking, { type: 'ANSWERED', attempt: 2, outcome: { kind: 'unknown', changeId: 'c5' } })
    expect(again.effects).toEqual([{ kind: 'propose', attempt: 3, dialog: true }])
    const heldNow = { shown, acknowledge: false, changeId: 'c5', heard: null }
    expect(viewOf(again.snapshot)).toEqual({ tag: 'proposing', shown, unsure: heldNow })
    // the new plan needs no look, yet it is reviewed, not saved
    const proposed = step(again.snapshot, { ...EVENTS.PROPOSED_DIRECT, attempt: 3 })
    expect(proposed.effects).toEqual([])
    expect(viewOf(proposed.snapshot)).toEqual({ tag: 'reviewing', shown, unsure: heldNow })
    // Cancel keeps the hold
    expect(step(proposed.snapshot, EVENTS.CANCEL).snapshot.context.held).toEqual(heldNow)
    // a press after the warning is the person's choice: the new plan is applied, the hold let go
    const pressed = step(proposed.snapshot, EVENTS.CONFIRM)
    expect(pressed.effects).toEqual([{ kind: 'apply', attempt: 4, shown, acknowledge: true, recheck: false }])
    expect(pressed.snapshot.context.held).toBeNull()
  })

  it('a failed propose after a check that could not tell is still Cannot tell about the held plan, never Not saved', () => {
    const checking = step(closed, EVENTS.SAVE).snapshot
    const again = step(checking, { type: 'ANSWERED', attempt: 2, outcome: OUTCOMES.unknown }).snapshot
    const failed = step(again, { type: 'PROPOSE_FAILED', attempt: 3, error: anError })
    expect(viewOf(failed.snapshot)).toEqual({ tag: 'unknown', shown, changeId: null })
    expect(failed.snapshot.context.held).not.toBeNull()
    expect(failed.effects).toEqual([])
  })

  it('the caller’s discard lets the hold go', () => {
    const next = step(closed, EVENTS.DISCARD)
    expect(next.snapshot.context.held).toBeNull()
    expect(kinds(step(next.snapshot, EVENTS.SAVE).effects)).toEqual(['propose'])
  })
})

describe('late answers (verifier V4, a mutant killer: M25)', () => {
  it('a failed Preview again that answers after Cancel and a new Save does not end the new Save', () => {
    // stale, Preview again (attempt 2), Cancel, Save (attempt 3)
    let s = step(STATES.stale, EVENTS.PREVIEW_AGAIN).snapshot
    s = step(s, EVENTS.CANCEL).snapshot
    s = step(s, EVENTS.SAVE).snapshot
    expect([s.value, s.context.attempt]).toEqual(['proposing', 3])
    const late = step(s, { type: 'PROPOSE_FAILED', attempt: 2, error: anError })
    expect(late.snapshot).toBe(s)
    expect(late.effects).toEqual([])
    const next = step(late.snapshot, { ...EVENTS.PROPOSED_DIRECT, attempt: 3 })
    expect(kinds(next.effects)).toEqual(['apply'])
  })
})

// -- model-based coverage (@xstate/graph) -----------------------------------------------------------------------------

/** Every event a person or an answer can send in this snapshot (answers for its own attempt; late ones are the
 * table's and the walks'). */
function eventsOf(s: ProposalSnapshot): ProposalEvent[] {
  const attempt = s.context.attempt
  return [
    EVENTS.SAVE,
    EVENTS.REVIEW,
    EVENTS.CONFIRM,
    EVENTS.CANCEL,
    EVENTS.PREVIEW_AGAIN,
    EVENTS.DISCARD,
    EVENTS.LEFT,
    { type: 'STILL_SAVING', attempt, changeId: 'c3' },
    { type: 'WAITED', attempt },
    { type: 'CHECK_LOST', attempt, error: passing },
    { type: 'PROPOSED', attempt, proposal: P, decision: DIRECT, ws: WS },
    { type: 'PROPOSED', attempt, proposal: P, decision: REVIEW, ws: WS },
    { type: 'PROPOSE_FAILED', attempt, error: anError },
    ...Object.values(OUTCOMES).map((outcome): ProposalEvent => ({ type: 'ANSWERED', attempt, outcome })),
    {
      type: 'ANSWERED',
      attempt,
      outcome: { kind: 'not-saved', error: clientError('CLIENT_NETWORK'), changeId: null },
    },
  ]
}

/** A snapshot as the graph tells it apart: its state and what its guards read, never its attempt number or plan. */
const serial = (s: ProposalSnapshot) =>
  JSON.stringify([
    s.value,
    s.context.mode,
    s.context.shown !== null,
    s.context.dialog,
    s.context.canRetry,
    s.context.held !== null,
    s.context.held?.heard?.kind ?? null,
    s.context.unsure,
    s.context.left,
  ])

const OPTIONS = {
  events: (s: ProposalSnapshot) => eventsOf(s),
  serializeState: serial,
  serializeEvent: (e: ProposalEvent) =>
    JSON.stringify([
      e.type,
      e.type === 'PROPOSED' ? e.decision.kind : null,
      e.type === 'ANSWERED' ? [e.outcome.kind, e.outcome.kind === 'not-saved' && e.outcome.error !== null] : null,
    ]),
}

describe('[EP-17] model-based coverage: every state and every transition reached', () => {
  const edges = adjacencyMapToArray(getAdjacencyMap(proposalMachine, OPTIONS))

  it('every state of the machine is reached by a shortest path', () => {
    const reached = new Set(getShortestPaths(proposalMachine, OPTIONS).map((p) => p.state.value))
    expect([...reached].sort()).toEqual(Object.keys(proposalMachine.root.states).sort())
  })

  it('every transition the machine defines is taken (from, event, to)', () => {
    const defined = new Set<string>()
    for (const [from, node] of Object.entries(proposalMachine.root.states))
      for (const [event, defs] of node.transitions)
        for (const d of defs) defined.add(`${from} ${event} ${d.target?.[0]?.key ?? from}`)
    const taken = new Set<string>()
    for (const e of edges) {
      const next = step(e.state, e.event)
      if (next.snapshot !== e.state) taken.add(`${e.state.value} ${e.event.type} ${next.snapshot.value}`)
    }
    expect([...taken].sort()).toEqual([...defined].sort())
  })

  it('on every edge of the reachable graph: an apply follows a press, a direct save of a plan that needs no look, or a held plan’s check (Save, or the wait before it asks again); one awaited call at a time', () => {
    expect(edges.length).toBeGreaterThan(100)
    for (const e of edges) {
      const before = e.state
      const { snapshot, effects } = step(before, e.event)
      const calls = effects.filter((x) => x.kind === 'apply' || x.kind === 'propose')
      expect(calls.length).toBeLessThanOrEqual(1)
      for (const a of effects) {
        if (a.kind !== 'apply') continue
        if (e.event.type === 'CONFIRM') {
          expect(a.acknowledge).toBe(true)
          expect(a.recheck).toBe(false)
        } else if (e.event.type === 'PROPOSED') {
          // a direct save: a save asked for, no dialog, no plan held or warned about, a plan that needs no look
          expect(before.value).toBe('proposing')
          expect(before.context).toMatchObject({ mode: 'save', shown: null, held: null, unsure: false })
          expect(e.event.decision.kind).toBe('direct')
          expect(a).toMatchObject({ acknowledge: false, recheck: false })
        } else {
          // the held plan re-sent, exactly as its first apply sent it: on Save (never Review…, owner 2026-12-08), or
          // after the wait (the server said it still runs, or the last re-send had no answer about the plan)
          expect(
            (e.event.type === 'SAVE' && before.value === 'idle') ||
              (e.event.type === 'WAITED' && before.value === 'waiting'),
          ).toBe(true)
          expect(a.recheck).toBe(true)
          expect(a.shown).toBe(before.context.held?.shown)
          expect(a.acknowledge).toBe(before.context.held?.acknowledge)
        }
        // never from a state with a call in flight
        expect(['applying', 'checking']).not.toContain(before.value)
      }
      // a held plan is never left behind by a new save: a propose while one is held only after its check could not
      // tell (the review then warns)
      if (before.context.held !== null && calls.some((c) => c.kind === 'propose'))
        expect(snapshot.context.unsure || before.value !== 'idle').toBe(true)
      if (before.value === 'idle' && before.context.held !== null)
        expect(effects.filter((x) => x.kind === 'propose')).toEqual([])
      // Cancel never ends a save in flight; Close during a check keeps the hold
      if (e.event.type === 'CANCEL' && before.value === 'applying') expect(snapshot).toBe(before)
      if (e.event.type === 'CANCEL' && ['checking', 'waiting'].includes(before.value))
        expect(snapshot.context.held).toBe(before.context.held)
      // a caller that left is never asked to propose by an answer (it sends no press any more)
      if (before.context.left && ANSWERS.has(e.event.type))
        expect(effects.filter((x) => x.kind === 'propose')).toEqual([])
      // Review… never sends while a plan is held
      if (e.event.type === 'REVIEW' && before.context.held !== null) expect(effects).toEqual([])
    }
  })
})

/** A small deterministic generator (no clock, no Math.random): a linear congruential sequence. */
function* numbers(seed: number): Generator<number> {
  let x = seed
  for (;;) {
    x = (x * 1103515245 + 12345) % 2147483648
    yield x
  }
}

// "One awaited call": the machine starts a call only from a state that awaits none, and starts at most one per event.
// It is not "one call in flight": Close during a check leaves that re-send running unattended (its answer is dropped by
// its attempt number), so a Save after it may put a second re-send of the same plan in flight. That is harmless: the
// server answers a repeat of a claimed plan from its claim (`app.workspaces.applies._repeat`) and never saves twice.
describe('[INV-22] random walks: no apply without a press, one awaited call at a time, late answers dropped', () => {
  it('over 300 walks of 40 steps, with answers of every kind arriving late or out of turn', () => {
    const decisions: Decision[] = [DIRECT, REVIEW]
    const outcomes = Object.values(OUTCOMES)
    for (let seed = 1; seed <= 300; seed += 1) {
      const rnd = numbers(seed)
      const pick = <T>(xs: readonly T[]): T => xs[(rnd.next().value as number) % xs.length] as T
      let state: ProposalSnapshot = START
      /** Calls the machine awaits (reset when it leaves a state that awaits one: an answer, or a Close). */
      let awaited = 0
      for (let n = 0; n < 40; n += 1) {
        const last = state.context.attempt
        const attempt = pick([last, last - 1, last + 1])
        const event: ProposalEvent = pick<ProposalEvent>([
          EVENTS.SAVE,
          EVENTS.REVIEW,
          EVENTS.CONFIRM,
          EVENTS.CANCEL,
          EVENTS.PREVIEW_AGAIN,
          EVENTS.DISCARD,
          EVENTS.LEFT,
          { type: 'STILL_SAVING', attempt, changeId: 'c3' },
          { type: 'WAITED', attempt },
          { type: 'CHECK_LOST', attempt, error: pick([null, passing]) },
          { type: 'PROPOSED', attempt, proposal: pick([P, breaking()]), decision: pick(decisions), ws: WS },
          { type: 'PROPOSE_FAILED', attempt, error: anError },
          { type: 'ANSWERED', attempt, outcome: pick(outcomes) },
        ])
        const before = state
        const next = step(state, event)
        // an answer for another attempt changes nothing
        if (
          (event.type === 'ANSWERED' ||
            event.type === 'PROPOSED' ||
            event.type === 'PROPOSE_FAILED' ||
            event.type === 'STILL_SAVING' ||
            event.type === 'WAITED' ||
            event.type === 'CHECK_LOST') &&
          attempt !== last
        )
          expect(next.snapshot).toBe(before)
        const calls = next.effects.filter((e) => e.kind === 'apply' || e.kind === 'propose')
        // a caller that left is never asked to propose by an answer (it sends no press any more)
        if (before.context.left && ANSWERS.has(event.type))
          expect(next.effects.filter((e) => e.kind === 'propose')).toEqual([])
        for (const a of next.effects) {
          if (a.kind !== 'apply') continue
          if (event.type === 'CONFIRM') expect(a.acknowledge).toBe(true)
          else if (event.type === 'PROPOSED') {
            expect(before.context).toMatchObject({ mode: 'save', shown: null, unsure: false, held: null })
            expect(event.decision.kind).toBe('direct')
            expect(a.acknowledge).toBe(false)
          } else {
            expect(a.recheck).toBe(true)
            expect(event.type === 'SAVE' || event.type === 'WAITED').toBe(true)
          }
        }
        const busy = (s: ProposalSnapshot) =>
          ['applying', 'checking'].includes(s.value) || (s.value === 'proposing' && s.context.shown === null)
        if (calls.length > 0) {
          expect(busy(before) && before.value !== 'proposing').toBe(false)
          awaited = 1
        } else if (busy(before) && !busy(next.snapshot)) awaited = 0
        expect(awaited).toBeLessThanOrEqual(1)
        if (event.type === 'CANCEL' && before.value === 'applying') expect(next.snapshot).toBe(before)
        state = next.snapshot
      }
    }
  })
})
