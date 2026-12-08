// The window save's statechart (S0264, S-U2 U2-8; B.4: `idle → proposing → (applying | reviewing → applying) → saved |
// failed | unknown`, stale back to proposing; EP-17), pure (INV-12): `transition(state, event) → {state, effects}` over a
// tagged union, every (state, event) pair decided by the table below and tested exhaustively, with random walks
// (`tests/unit/features/changes/proposalMachine.test.ts`). It is EP-17's table form, not an XState machine (S0264
// Decisions; ARCHITECTURE §7's row). `useProposal` runs it: it performs the effects and sends the answers back.
//
// | state | event | next | effects |
// |---|---|---|---|
// | idle | SAVE, REVIEW | proposing (save, review) | propose |
// | proposing, no dialog | PROPOSED | save and direct: applying (no dialog); else reviewing | save and direct: apply, acknowledging nothing |
// | proposing, no dialog | PROPOSE_FAILED | idle | proposeFailed (the app's error path) |
// | proposing, dialog (Preview again) | PROPOSED | reviewing | — |
// | proposing, dialog | PROPOSE_FAILED | notSaved (no retry: the old plan no longer holds) | settled |
// | proposing, dialog | CANCEL | idle (a late proposal is dropped) | closed |
// | reviewing | CONFIRM | applying (dialog) | apply, acknowledging every warning |
// | reviewing | CANCEL | idle | closed |
// | applying | ANSWERED | saved: idle; not saved: notSaved (retry when the refusal may pass); stale; unknown | saved, or settled |
// | notSaved | CONFIRM (only when it may pass) | applying (dialog) | apply, acknowledging every warning |
// | notSaved, stale | PREVIEW_AGAIN | proposing (dialog) | propose |
// | notSaved, stale, unknown | CANCEL | idle | closed |
// Every other pair is ignored (the same state, no effect): a second Save while one runs, ⌘↵ with nothing to save, Esc
// while saving (the save runs to its end, ADR-0063). Each propose and apply is an attempt with its own number; an answer
// for another attempt (a late one, after a Cancel or a Preview again) is ignored.
import { AppError } from '../../api/errors'
import type { Proposal } from '../../api/schemas'
import type { ApplyOutcome } from './applyOutcome'
import type { Decision, ReviewReason } from './decideSave'

/** What the dialog shows: the plan and why it opened (no reasons: opened on request). */
interface Shown {
  readonly proposal: Proposal
  readonly reasons: readonly ReviewReason[]
}

/** Every state carries `attempt`: the number of the last propose or apply it started. */
export type ProposalState =
  | { readonly tag: 'idle'; readonly attempt: number }
  /** `shown`: the dialog stays open on the old plan while Preview again runs (else null: no dialog yet). */
  | {
      readonly tag: 'proposing'
      readonly mode: 'save' | 'review'
      readonly shown: Shown | null
      readonly attempt: number
    }
  | { readonly tag: 'reviewing'; readonly shown: Shown; readonly attempt: number }
  /** `dialog`: false for a direct save (no dialog until its answer). */
  | { readonly tag: 'applying'; readonly shown: Shown; readonly dialog: boolean; readonly attempt: number }
  /** `error`: the refusal (null for a `not_applied` status); `canRetry`: the server says it may pass. */
  | {
      readonly tag: 'notSaved'
      readonly shown: Shown
      readonly error: AppError | null
      readonly canRetry: boolean
      readonly attempt: number
    }
  | { readonly tag: 'stale'; readonly shown: Shown; readonly error: AppError; readonly attempt: number }
  | { readonly tag: 'unknown'; readonly shown: Shown; readonly changeId: string | null; readonly attempt: number }

export type ProposalEvent =
  | { readonly type: 'SAVE' }
  | { readonly type: 'REVIEW' }
  | { readonly type: 'PROPOSED'; readonly attempt: number; readonly proposal: Proposal; readonly decision: Decision }
  | { readonly type: 'PROPOSE_FAILED'; readonly attempt: number; readonly error: unknown }
  | { readonly type: 'CONFIRM' }
  | { readonly type: 'ANSWERED'; readonly attempt: number; readonly outcome: ApplyOutcome }
  | { readonly type: 'CANCEL' }
  | { readonly type: 'PREVIEW_AGAIN' }

export type ProposalEffect =
  | { readonly kind: 'propose'; readonly attempt: number }
  /** `acknowledge`: send every new error's key (a press in the dialog); a direct save sends none. */
  | { readonly kind: 'apply'; readonly attempt: number; readonly proposal: Proposal; readonly acknowledge: boolean }
  | { readonly kind: 'proposeFailed'; readonly error: unknown }
  | { readonly kind: 'saved'; readonly changeId: string; readonly proposal: Proposal; readonly dialog: boolean }
  | { readonly kind: 'settled'; readonly outcome: ApplyOutcome }
  | { readonly kind: 'closed' }

export interface Step {
  readonly state: ProposalState
  readonly effects: readonly ProposalEffect[]
}

export const IDLE: ProposalState = { tag: 'idle', attempt: 0 }

const ignored = (state: ProposalState): Step => ({ state, effects: [] })

function propose(state: ProposalState, mode: 'save' | 'review', shown: Shown | null): Step {
  const attempt = state.attempt + 1
  return { state: { tag: 'proposing', mode, shown, attempt }, effects: [{ kind: 'propose', attempt }] }
}

function apply(state: ProposalState, shown: Shown, dialog: boolean): Step {
  const attempt = state.attempt + 1
  return {
    state: { tag: 'applying', shown, dialog, attempt },
    effects: [{ kind: 'apply', attempt, proposal: shown.proposal, acknowledge: dialog }],
  }
}

function answered(state: ProposalState & { tag: 'applying' }, outcome: ApplyOutcome): Step {
  const { shown, attempt } = state
  switch (outcome.kind) {
    case 'saved':
      return {
        state: { tag: 'idle', attempt },
        effects: [{ kind: 'saved', changeId: outcome.changeId, proposal: shown.proposal, dialog: state.dialog }],
      }
    case 'not-saved':
      return {
        state: { tag: 'notSaved', shown, error: outcome.error, canRetry: outcome.error?.retryable === true, attempt },
        effects: [{ kind: 'settled', outcome }],
      }
    case 'stale':
      return { state: { tag: 'stale', shown, error: outcome.error, attempt }, effects: [{ kind: 'settled', outcome }] }
    case 'unknown':
      return {
        state: { tag: 'unknown', shown, changeId: outcome.changeId, attempt },
        effects: [{ kind: 'settled', outcome }],
      }
  }
}

const closed = (state: ProposalState): Step => ({
  state: { tag: 'idle', attempt: state.attempt },
  effects: [{ kind: 'closed' }],
})

export function transition(state: ProposalState, event: ProposalEvent): Step {
  switch (state.tag) {
    case 'idle':
      if (event.type === 'SAVE') return propose(state, 'save', null)
      if (event.type === 'REVIEW') return propose(state, 'review', null)
      return ignored(state)
    case 'proposing':
      if (event.type === 'CANCEL') return state.shown === null ? ignored(state) : closed(state)
      if (event.type === 'PROPOSED' && event.attempt === state.attempt) {
        const reasons = event.decision.kind === 'review' ? event.decision.reasons : []
        const shown = { proposal: event.proposal, reasons }
        if (state.shown === null && state.mode === 'save' && event.decision.kind === 'direct')
          return apply(state, shown, false)
        return { state: { tag: 'reviewing', shown, attempt: state.attempt }, effects: [] }
      }
      if (event.type === 'PROPOSE_FAILED' && event.attempt === state.attempt) {
        if (state.shown === null)
          return {
            state: { tag: 'idle', attempt: state.attempt },
            effects: [{ kind: 'proposeFailed', error: event.error }],
          }
        const error = event.error instanceof AppError ? event.error : null
        const outcome: ApplyOutcome = { kind: 'not-saved', error, changeId: null }
        return {
          state: { tag: 'notSaved', shown: state.shown, error, canRetry: false, attempt: state.attempt },
          effects: [{ kind: 'settled', outcome }],
        }
      }
      return ignored(state)
    case 'reviewing':
      if (event.type === 'CONFIRM') return apply(state, state.shown, true)
      if (event.type === 'CANCEL') return closed(state)
      return ignored(state)
    case 'applying':
      if (event.type === 'ANSWERED' && event.attempt === state.attempt) return answered(state, event.outcome)
      return ignored(state)
    case 'notSaved':
      if (event.type === 'CONFIRM' && state.canRetry) return apply(state, state.shown, true)
      if (event.type === 'PREVIEW_AGAIN') return propose(state, 'review', state.shown)
      if (event.type === 'CANCEL') return closed(state)
      return ignored(state)
    case 'stale':
      if (event.type === 'PREVIEW_AGAIN') return propose(state, 'review', state.shown)
      if (event.type === 'CANCEL') return closed(state)
      return ignored(state)
    case 'unknown':
      if (event.type === 'CANCEL') return closed(state)
      return ignored(state)
  }
}

/** Whether the dialog is open: in every state that shows a plan, except a direct save in flight. */
export function isOpen(state: ProposalState): boolean {
  switch (state.tag) {
    case 'idle':
      return false
    case 'proposing':
      return state.shown !== null
    case 'applying':
      return state.dialog
    default:
      return true
  }
}
