// [CAP-TXN-SAVE] [INV-22] [EP-17] The window save's statechart (S0264, S-U2 U2-8; B.4: `idle → proposing → (applying |
// reviewing → applying) → saved | failed | unknown`, stale back to proposing): a pure table, tested exhaustively
// (every state × every event, against the table the brief writes) and by random walks over every answer.
// Must not pass: an apply without the user's press while the review is open; a second apply while one is in flight;
// Esc (Cancel) ending a save in flight; a late answer of an earlier attempt taken as this one's; a direct save that
// acknowledges warnings; a review save that does not.
import { describe, expect, it } from 'vitest'

import { clientError } from '../../../../src/api/errors'
import type { ApplyOutcome } from '../../../../src/features/changes/applyOutcome'
import type { Decision } from '../../../../src/features/changes/decideSave'
import {
  IDLE,
  isOpen,
  transition,
  type ProposalEvent,
  type ProposalState,
} from '../../../../src/features/changes/proposalMachine'
import { breaking, proposal } from './proposalFixtures'

const DIRECT: Decision = { kind: 'direct' }
const REVIEW: Decision = { kind: 'review', reasons: [{ kind: 'breaks', count: 1 }] }
const P = proposal()
const shown = { proposal: P, reasons: [] }
const stale = clientError('CLIENT_ABORTED') // any error object; the outcome's kind is what the machine reads
const OUTCOMES = {
  saved: { kind: 'saved', changeId: 'c1' },
  notSaved: { kind: 'not-saved', error: null, changeId: null },
  stale: { kind: 'stale', error: stale },
  unknown: { kind: 'unknown', changeId: null },
} satisfies Record<string, ApplyOutcome>

/** One state of each tag; each carries the last attempt it issued (1 here; idle 0). */
const STATES = {
  idle: IDLE,
  proposingSave: { tag: 'proposing', mode: 'save', shown: null, attempt: 1 },
  proposingReview: { tag: 'proposing', mode: 'review', shown: null, attempt: 1 },
  proposingAgain: { tag: 'proposing', mode: 'review', shown, attempt: 1 },
  reviewing: { tag: 'reviewing', shown, attempt: 1 },
  applyingDirect: { tag: 'applying', shown, dialog: false, attempt: 1 },
  applyingDialog: { tag: 'applying', shown, dialog: true, attempt: 1 },
  notSavedRetry: { tag: 'notSaved', shown, error: stale, canRetry: true, attempt: 1 },
  notSavedFinal: { tag: 'notSaved', shown, error: stale, canRetry: false, attempt: 1 },
  stale: { tag: 'stale', shown, error: stale, attempt: 1 },
  unknown: { tag: 'unknown', shown, changeId: 'c1', attempt: 1 },
} satisfies Record<string, ProposalState>

const EVENTS = {
  SAVE: { type: 'SAVE' },
  REVIEW: { type: 'REVIEW' },
  PROPOSED_DIRECT: { type: 'PROPOSED', attempt: 1, proposal: P, decision: DIRECT },
  PROPOSED_REVIEW: { type: 'PROPOSED', attempt: 1, proposal: P, decision: REVIEW },
  PROPOSED_LATE: { type: 'PROPOSED', attempt: 0, proposal: P, decision: DIRECT },
  PROPOSE_FAILED: { type: 'PROPOSE_FAILED', attempt: 1, error: stale },
  CONFIRM: { type: 'CONFIRM' },
  ANSWERED_SAVED: { type: 'ANSWERED', attempt: 1, outcome: OUTCOMES.saved },
  ANSWERED_NOT_SAVED: { type: 'ANSWERED', attempt: 1, outcome: OUTCOMES.notSaved },
  ANSWERED_STALE: { type: 'ANSWERED', attempt: 1, outcome: OUTCOMES.stale },
  ANSWERED_UNKNOWN: { type: 'ANSWERED', attempt: 1, outcome: OUTCOMES.unknown },
  ANSWERED_LATE: { type: 'ANSWERED', attempt: 0, outcome: OUTCOMES.saved },
  CANCEL: { type: 'CANCEL' },
  PREVIEW_AGAIN: { type: 'PREVIEW_AGAIN' },
} satisfies Record<string, ProposalEvent>

/** The brief's table: for each (state, event) the next state's tag (or '=' for ignored: same state, no effect) and
 * the effects' kinds. Every pair not listed is ignored. */
const TABLE: Record<string, Record<string, [string, string[]]>> = {
  idle: { SAVE: ['proposing', ['propose']], REVIEW: ['proposing', ['propose']] },
  proposingSave: {
    PROPOSED_DIRECT: ['applying', ['apply']],
    PROPOSED_REVIEW: ['reviewing', []],
    PROPOSE_FAILED: ['idle', ['proposeFailed']],
  },
  proposingReview: {
    PROPOSED_DIRECT: ['reviewing', []],
    PROPOSED_REVIEW: ['reviewing', []],
    PROPOSE_FAILED: ['idle', ['proposeFailed']],
  },
  proposingAgain: {
    PROPOSED_DIRECT: ['reviewing', []],
    PROPOSED_REVIEW: ['reviewing', []],
    PROPOSE_FAILED: ['notSaved', ['settled']],
    CANCEL: ['idle', ['closed']],
  },
  reviewing: { CONFIRM: ['applying', ['apply']], CANCEL: ['idle', ['closed']] },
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
  notSavedRetry: {
    CONFIRM: ['applying', ['apply']],
    PREVIEW_AGAIN: ['proposing', ['propose']],
    CANCEL: ['idle', ['closed']],
  },
  notSavedFinal: { PREVIEW_AGAIN: ['proposing', ['propose']], CANCEL: ['idle', ['closed']] },
  stale: { PREVIEW_AGAIN: ['proposing', ['propose']], CANCEL: ['idle', ['closed']] },
  unknown: { CANCEL: ['idle', ['closed']] },
}

describe('[EP-17] the window save’s table, every state × every event', () => {
  for (const [sName, state] of Object.entries(STATES)) {
    for (const [eName, event] of Object.entries(EVENTS)) {
      const want = TABLE[sName]?.[eName]
      it(`${sName} × ${eName} → ${want === undefined ? 'ignored' : want[0]}`, () => {
        const next = transition(state, event)
        if (want === undefined) {
          expect(next.state).toBe(state)
          expect(next.effects).toEqual([])
          return
        }
        expect(next.state.tag).toBe(want[0])
        expect(next.effects.map((e) => e.kind)).toEqual(want[1])
      })
    }
  }
})

describe('[CAP-TXN-SAVE] what each transition carries', () => {
  it('a direct save acknowledges nothing; a press in the review acknowledges every warning', () => {
    const direct = transition(STATES.proposingSave, EVENTS.PROPOSED_DIRECT)
    expect(direct.effects).toEqual([{ kind: 'apply', attempt: 2, proposal: P, acknowledge: false }])
    expect(direct.state).toEqual({ tag: 'applying', shown: { proposal: P, reasons: [] }, dialog: false, attempt: 2 })
    const pressed = transition(STATES.reviewing, { type: 'CONFIRM' })
    expect(pressed.effects).toEqual([{ kind: 'apply', attempt: 2, proposal: P, acknowledge: true }])
    const retried = transition(STATES.notSavedRetry, { type: 'CONFIRM' })
    expect(retried.effects).toEqual([{ kind: 'apply', attempt: 2, proposal: P, acknowledge: true }])
  })

  it('a save asked for (⌘S) that needs a look opens the review with its reasons, and saves nothing', () => {
    const b = breaking()
    const next = transition(STATES.proposingSave, {
      type: 'PROPOSED',
      attempt: 1,
      proposal: b,
      decision: REVIEW,
    })
    expect(next.state).toEqual({ tag: 'reviewing', shown: { proposal: b, reasons: REVIEW.reasons }, attempt: 1 })
    expect(next.effects).toEqual([])
  })

  it('Review… opens the dialog even when nothing needs a look (no reasons)', () => {
    const next = transition(STATES.proposingReview, EVENTS.PROPOSED_DIRECT)
    expect(next.state).toEqual({ tag: 'reviewing', shown: { proposal: P, reasons: [] }, attempt: 1 })
  })

  it('a refusal may be retried only when the server says it may pass', () => {
    const retryable = clientError('CLIENT_NETWORK') // the server says it may pass (retryable)
    const a = transition(STATES.applyingDialog, {
      type: 'ANSWERED',
      attempt: 1,
      outcome: { kind: 'not-saved', error: retryable, changeId: null },
    })
    expect(a.state).toMatchObject({ tag: 'notSaved', canRetry: true })
    const b = transition(STATES.applyingDialog, EVENTS.ANSWERED_NOT_SAVED)
    expect(b.state).toMatchObject({ tag: 'notSaved', canRetry: false })
  })

  it('a saved answer tells the change and the proposal; Cannot tell keeps the change id', () => {
    const saved = transition(STATES.applyingDialog, EVENTS.ANSWERED_SAVED)
    expect(saved.effects).toEqual([{ kind: 'saved', changeId: 'c1', proposal: P, dialog: true }])
    const unknown = transition(STATES.applyingDirect, {
      type: 'ANSWERED',
      attempt: 1,
      outcome: { kind: 'unknown', changeId: 'c9' },
    })
    expect(unknown.state).toEqual({ tag: 'unknown', shown, changeId: 'c9', attempt: 1 })
  })

  it('Preview again keeps the old proposal on screen while it runs', () => {
    const next = transition(STATES.stale, { type: 'PREVIEW_AGAIN' })
    expect(next.state).toEqual({ tag: 'proposing', mode: 'review', shown, attempt: 2 })
    expect(next.effects).toEqual([{ kind: 'propose', attempt: 2 }])
  })

  it('the dialog is open exactly in the states that show a proposal', () => {
    const open = Object.entries(STATES)
      .filter(([, s]) => isOpen(s))
      .map(([n]) => n)
    expect(open).toEqual([
      'proposingAgain',
      'reviewing',
      'applyingDialog',
      'notSavedRetry',
      'notSavedFinal',
      'stale',
      'unknown',
    ])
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

describe('[INV-22] random walks: no apply without a press, one apply at a time', () => {
  it('over 300 walks of 40 steps, with answers of every kind arriving late or out of turn', () => {
    const decisions: Decision[] = [DIRECT, REVIEW]
    const outcomes = Object.values(OUTCOMES)
    for (let seed = 1; seed <= 300; seed += 1) {
      const rnd = numbers(seed)
      const pick = <T>(xs: readonly T[]): T => xs[(rnd.next().value as number) % xs.length] as T
      let state: ProposalState = IDLE
      let inFlight = 0
      let lastAttempt = 0
      for (let step = 0; step < 40; step += 1) {
        const attempt = pick([lastAttempt, lastAttempt - 1, lastAttempt + 1])
        const event: ProposalEvent = pick<ProposalEvent>([
          { type: 'SAVE' },
          { type: 'REVIEW' },
          { type: 'CONFIRM' },
          { type: 'CANCEL' },
          { type: 'PREVIEW_AGAIN' },
          { type: 'PROPOSED', attempt, proposal: pick([P, breaking()]), decision: pick(decisions) },
          { type: 'PROPOSE_FAILED', attempt, error: stale },
          { type: 'ANSWERED', attempt, outcome: pick(outcomes) },
        ])
        const before = state
        const next = transition(state, event)
        const applies = next.effects.filter((e) => e.kind === 'apply')
        for (const a of applies) {
          lastAttempt = a.attempt
          // an apply follows the user's press, or a direct save of a plan that needs no look (and then acknowledges
          // nothing)
          if (event.type === 'CONFIRM') expect(a.acknowledge).toBe(true)
          else {
            expect(event.type).toBe('PROPOSED')
            expect(before.tag === 'proposing' && before.mode === 'save' && before.shown === null).toBe(true)
            expect(event.type === 'PROPOSED' && event.decision.kind).toBe('direct')
            expect(a.acknowledge).toBe(false)
          }
          // never while the review is open with no press
          expect(before.tag).not.toBe('applying')
          inFlight += 1
        }
        for (const p of next.effects) if (p.kind === 'propose') lastAttempt = p.attempt
        if (before.tag === 'applying' && next.state.tag !== 'applying') inFlight -= 1
        expect(inFlight).toBeLessThanOrEqual(1)
        // Cancel never ends a save in flight
        if (event.type === 'CANCEL' && before.tag === 'applying') expect(next.state).toBe(before)
        state = next.state
      }
    }
  })
})
