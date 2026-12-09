// The window save's statechart (S0264, S-U2 U2-8; B.4: `idle → proposing → (applying | reviewing → applying) → saved |
// failed | unknown`, stale back to proposing; EP-17, ARCHITECTURE §7): an XState v5 machine (fix round 1: ported from
// a hand-written table, ADR-0050 decision 13). It is pure (INV-12): it imports only xstate and types, and its effects are
// named actions with their data as params (`propose`, `apply`, `saved`, `settled`), which `useProposal` provides and
// performs; its answers come back as events. `step` runs it with xstate's pure `transition`, for the tests and the
// generated reference (`design/generated/statecharts/window-save.md`, `frontend/scripts/gen-statecharts.mjs`).
//
// Each propose and apply is an attempt with its own number (`attempt`); an answer for another attempt (a late one, after
// a Cancel or a Preview again) matches no transition and is dropped. A pair with no transition is ignored: XState's
// rule, and here the intent (a second Save while one runs, ⌘↵ with nothing to save, Esc while saving: the save runs to
// its end, ADR-0063). The exhaustive state × event test lists them all.
//
// **The hold** (owner, 2026-12-08: "Check again, same plan (Cleanest, Recommended)"): an apply that ends in Cannot tell
// keeps its plan (`held`: the shown plan with its workspace, the acknowledgement it sent, the change id when known). The
// next Save re-sends that plan first (`checking`, "Checking the last save…"): the server answers what that plan already
// did and never writes twice (`app.workspaces.applies`: a repeat of the same plan id and hash answers its change; a plan
// never claimed is applied once). A proven outcome is told and clears the hold (Saved, Not saved, stale); only then can a
// new save start, with the next press. Still Cannot tell keeps the hold and opens the review of a new plan with "Check
// Activity before saving again." and no direct save (`unsure`); a press of Save there is the person's choice after that
// warning and clears the hold. The caller's `DISCARD` (its draft discarded) clears it too.
//
// **Fix round 2** (owner, 2026-12-08):
// - "Wait and check again (Cleanest, Recommended)": a check answered "still saving" (`queued`, `pending`: the first save
//   still runs; `STILL_SAVING`) is not Cannot tell. The dialog keeps "Checking the last save…" (`waiting`); after
//   about a second (`wait`, then `WAITED`) the same plan is re-sent, until the server tells Saved, Not saved or stale, or
//   truly cannot tell. Close keeps the hold (`checking` and `waiting` alike: the answer of a re-send in flight is
//   dropped, and the next Save asks again).
// - "Review… disabled while held (Cheapest, Cleanest)": while a plan is held only Save checks it; `REVIEW` does nothing.
// - A caller that has left (`LEFT`; verifier round 2, test A): a check in flight is still told (a toast), and nothing new
//   is proposed or re-sent: still running or still Cannot tell is told as Cannot tell.
//
// **Fix round 3** (owner, 2026-12-08: "Keep waiting (Cheapest, Cleanest, Recommended)": "Only a real server answer ends
// the wait"): a re-send whose answer says nothing about the plan (`CHECK_LOST`: a lost connection, a client failure, a
// 200 that cannot be read, a refusal the server says may pass; `applyOutcome.ts`) is no outcome: the check waits and
// asks again. **Fix round 4** (the orchestrator, 2026-12-08, applying that rule to the first check too: "A lost answer
// isn't the server saying it can't tell"; verifier round 4, F1): this holds on every check, the first included, so
// only the server's own Cannot tell (`unknown`, `PLAN_UNKNOWN`, the other refusals) opens the review that warns. A
// caller that left ends at once as Cannot tell. What the check last heard (`Held.heard`: "still running", or no answer
// with the refusal's or failure's words; kept across Close) is only for the dialog's words (verifier round 4, F2):
// "Your last save is still running." only while the server's last word was that.
import { and, assign, not, setup, transition as xTransition, type SnapshotFrom } from 'xstate'

import type { AppError } from '../../api/errors'
import type { Proposal } from '../../api/schemas'
import type { ApplyOutcome } from './applyOutcome'
import type { Decision, ReviewReason } from './decideSave'

/** What the dialog shows: the plan, why it opened (no reasons: opened on request), and the workspace it was proposed
 * in (its apply and its links go there, whatever the window shows by then). */
export interface Shown {
  readonly proposal: Proposal
  readonly reasons: readonly ReviewReason[]
  readonly ws: string
}

/** What a check of the held plan last heard, for the dialog's words (fix round 4): the server said the first save still
 * runs, or the last re-send had no answer about the plan (`error`: the refusal that may pass or the client's failure,
 * whose words say why it waits; null when there are none). */
export type Heard = { readonly kind: 'running' } | { readonly kind: 'lost'; readonly error: AppError | null }

/** A plan whose apply ended in Cannot tell: re-sent before any new save (the module's comment). */
export interface Held {
  readonly shown: Shown
  /** The apply acknowledged every new error (a press), or none (a direct save): the re-send sends the same. */
  readonly acknowledge: boolean
  readonly changeId: string | null
  /** What the last check heard (null: no check has waited yet, or the server's Cannot tell let it go). */
  readonly heard: Heard | null
}

export interface ProposalContext {
  /** The number of the last propose or apply started. */
  readonly attempt: number
  /** proposing: a save (⌘S: direct when nothing needs a look) or a review (Review…, Preview again). */
  readonly mode: 'save' | 'review'
  /** The plan on screen (null: no dialog yet). */
  readonly shown: Shown | null
  /** applying: in the dialog (a press) or not (a direct save). */
  readonly dialog: boolean
  /** notSaved, stale: the last answer. */
  readonly last: ApplyOutcome | null
  /** notSaved: the refusal may pass, so Save stays. */
  readonly canRetry: boolean
  /** unknown: the change's id when known. */
  readonly changeId: string | null
  readonly held: Held | null
  /** The review warns that the held plan still cannot be told (Check Activity before saving again). */
  readonly unsure: boolean
  /** The caller has left (its scope disposed): nothing new is proposed or re-sent. */
  readonly left: boolean
}

export type ProposalEvent =
  | { readonly type: 'SAVE' }
  | { readonly type: 'REVIEW' }
  | {
      readonly type: 'PROPOSED'
      readonly attempt: number
      readonly proposal: Proposal
      readonly decision: Decision
      readonly ws: string
    }
  /** `error`: the call's AppError, or null for anything else thrown. */
  | { readonly type: 'PROPOSE_FAILED'; readonly attempt: number; readonly error: AppError | null }
  | { readonly type: 'CONFIRM' }
  | { readonly type: 'ANSWERED'; readonly attempt: number; readonly outcome: ApplyOutcome }
  | { readonly type: 'CANCEL' }
  | { readonly type: 'PREVIEW_AGAIN' }
  | { readonly type: 'DISCARD' }
  /** A re-sent held plan's first save still runs (`queued`, `pending`); the change's id when the answer names it. */
  | { readonly type: 'STILL_SAVING'; readonly attempt: number; readonly changeId: string | null }
  /** The wait after `STILL_SAVING` is over. */
  | { readonly type: 'WAITED'; readonly attempt: number }
  /** A re-send's answer says nothing about the plan (fix round 3: lost, a client failure, unreadable, may pass), with
   * the refusal's or failure's words when there are some. */
  | { readonly type: 'CHECK_LOST'; readonly attempt: number; readonly error: AppError | null }
  /** The caller has left. */
  | { readonly type: 'LEFT' }

/** The effects, as their params: what `useProposal` does for each. */
export interface ProposeParams {
  readonly attempt: number
  /** The dialog is open while it runs (Preview again, after a check): the dialog tells a failure. */
  readonly dialog: boolean
}
export interface ApplyParams {
  readonly attempt: number
  readonly shown: Shown
  /** Send every new error's key (a press in the dialog); a direct save sends none. */
  readonly acknowledge: boolean
  /** The held plan re-sent: its answer is read by `recheckOfAnswer` and `recheckOfError`. */
  readonly recheck: boolean
}
export interface SavedParams {
  readonly changeId: string
  readonly shown: Shown
  readonly recheck: boolean
}
export interface SettledParams {
  readonly outcome: ApplyOutcome
  readonly shown: Shown
}
/** Wait about a second, then send `WAITED` with this attempt. */
export interface WaitParams {
  readonly attempt: number
}

export type ProposalEffect =
  | ({ readonly kind: 'propose' } & ProposeParams)
  | ({ readonly kind: 'apply' } & ApplyParams)
  | ({ readonly kind: 'saved' } & SavedParams)
  | ({ readonly kind: 'settled' } & SettledParams)
  | ({ readonly kind: 'wait' } & WaitParams)

const INITIAL: ProposalContext = {
  attempt: 0,
  mode: 'save',
  shown: null,
  dialog: false,
  last: null,
  canRetry: false,
  changeId: null,
  held: null,
  unsure: false,
  left: false,
}

type Ev<T extends ProposalEvent['type']> = Extract<ProposalEvent, { type: T }>
type Args = { context: ProposalContext; event: ProposalEvent }

/** The event's answer, when it is the current attempt's. */
const answerOf = ({ context, event }: Args): ApplyOutcome | null =>
  event.type === 'ANSWERED' && event.attempt === context.attempt ? event.outcome : null
const proposedOf = ({ context, event }: Args): Ev<'PROPOSED'> | null =>
  event.type === 'PROPOSED' && event.attempt === context.attempt ? event : null
const shownOf = (context: ProposalContext): Shown => {
  if (context.shown === null) throw new Error('proposalMachine: no plan on screen in a state that shows one')
  return context.shown
}
const heldOf = (context: ProposalContext): Held => {
  if (context.held === null) throw new Error('proposalMachine: no held plan')
  return context.held
}
const shownOfProposed = (event: Ev<'PROPOSED'>, reasons: readonly ReviewReason[]): Shown => ({
  proposal: event.proposal,
  reasons,
  ws: event.ws,
})

type Ctx = { context: ProposalContext }

/** The effects with their params, read after the transition's own context change (XState runs a transition's
 * actions in order). */
const propose = {
  type: 'propose',
  params: ({ context }: Ctx) => ({ attempt: context.attempt, dialog: context.shown !== null }),
} as const
const applyEffect = (acknowledge: (c: ProposalContext) => boolean, recheck: boolean) =>
  ({
    type: 'apply',
    params: ({ context }: Ctx) => ({
      attempt: context.attempt,
      shown: shownOf(context),
      acknowledge: acknowledge(context),
      recheck,
    }),
  }) as const
const savedEffect = (recheck: boolean) =>
  ({
    type: 'saved',
    params: ({ context, event }: Args) => {
      const outcome = (event as Ev<'ANSWERED'>).outcome
      return { changeId: outcome.kind === 'saved' ? outcome.changeId : '', shown: shownOf(context), recheck }
    },
  }) as const
const settled = {
  type: 'settled',
  params: ({ context }: Ctx) => {
    if (context.last === null) throw new Error('proposalMachine: settled with no answer')
    return { outcome: context.last, shown: shownOf(context) }
  },
} as const
/** `settled` for an answer this state keeps no `last` of (Cannot tell). */
const settledAnswer = {
  type: 'settled',
  params: ({ context, event }: Args) => ({ outcome: (event as Ev<'ANSWERED'>).outcome, shown: shownOf(context) }),
} as const
/** `settled` Cannot tell about the held plan (a caller that left while its first save still runs). */
const settledHeldUnknown = {
  type: 'settled',
  params: ({ context }: Ctx) => ({
    outcome: { kind: 'unknown' as const, changeId: heldOf(context).changeId },
    shown: shownOf(context),
  }),
} as const
const wait = {
  type: 'wait',
  params: ({ context }: Ctx) => ({ attempt: context.attempt }),
} as const

export const proposalMachine = setup({
  types: { context: {} as ProposalContext, events: {} as ProposalEvent },
  actions: {
    // Effects: performed by `useProposal` (`provide`); here they only declare their params.
    propose: (...[, params]: [unknown, ProposeParams]) => params,
    apply: (...[, params]: [unknown, ApplyParams]) => params,
    saved: (...[, params]: [unknown, SavedParams]) => params,
    settled: (...[, params]: [unknown, SettledParams]) => params,
    wait: (...[, params]: [unknown, WaitParams]) => params,
    // The context changes, named so each transition reads as a sentence (and the reference lists them).
    proposeSave: assign(({ context }) => ({
      ...context,
      attempt: context.attempt + 1,
      mode: 'save' as const,
      shown: null,
    })),
    proposeReview: assign(({ context }) => ({
      ...context,
      attempt: context.attempt + 1,
      mode: 'review' as const,
      shown: null,
    })),
    previewAgain: assign(({ context }) => ({ ...context, attempt: context.attempt + 1, mode: 'review' as const })),
    showProposed: assign(({ context, event }) => {
      const e = event as Ev<'PROPOSED'>
      return { ...context, shown: shownOfProposed(e, e.decision.kind === 'review' ? e.decision.reasons : []) }
    }),
    close: assign(({ context }) => ({ ...context, shown: null, unsure: false, last: null, changeId: null })),
    applyDirect: assign(({ context, event }) => ({
      ...context,
      attempt: context.attempt + 1,
      shown: shownOfProposed(event as Ev<'PROPOSED'>, []),
      dialog: false,
    })),
    applyPressed: assign(({ context }) => ({
      ...context,
      attempt: context.attempt + 1,
      dialog: true,
      // a press after "Check Activity before saving again." is the person's choice: the held plan is let go
      held: context.unsure ? null : context.held,
      unsure: false,
      last: null,
    })),
    clearShown: assign(({ context }) => ({ ...context, shown: null })),
    keepNotSaved: assign(({ context, event }) => {
      const outcome = (event as Ev<'ANSWERED'>).outcome
      return {
        ...context,
        last: outcome,
        canRetry: outcome.kind === 'not-saved' && outcome.error?.retryable === true,
      }
    }),
    keepStale: assign(({ context, event }) => ({ ...context, last: (event as Ev<'ANSWERED'>).outcome })),
    hold: assign(({ context, event }) => {
      const outcome = (event as Ev<'ANSWERED'>).outcome
      const changeId = outcome.kind === 'unknown' ? outcome.changeId : null
      return {
        ...context,
        changeId,
        held: { shown: shownOf(context), acknowledge: context.dialog, changeId, heard: null },
      }
    }),
    startCheck: assign(({ context }) => ({
      ...context,
      attempt: context.attempt + 1,
      shown: heldOf(context).shown,
      unsure: false,
    })),
    stillRunning: assign(({ context, event }) => {
      const held = heldOf(context)
      const changeId = (event as Ev<'STILL_SAVING'>).changeId ?? held.changeId
      return { ...context, held: { ...held, changeId, heard: { kind: 'running' as const } } }
    }),
    noAnswer: assign(({ context, event }) => ({
      ...context,
      held: { ...heldOf(context), heard: { kind: 'lost' as const, error: (event as Ev<'CHECK_LOST'>).error } },
    })),
    checkAgain: assign(({ context }) => ({ ...context, attempt: context.attempt + 1 })),
    leave: assign(({ context }) => ({ ...context, left: true })),
    letGo: assign(({ context }) => ({ ...context, held: null })),
    keepProven: assign(({ context, event }) => ({
      ...context,
      held: null,
      last: (event as Ev<'ANSWERED'>).outcome,
      canRetry: false,
    })),
    // the server cannot tell: the review that warns; what the check heard is let go
    stillUnsure: assign(({ context, event }) => {
      const outcome = (event as Ev<'ANSWERED'>).outcome
      const held = heldOf(context)
      const changeId = outcome.kind === 'unknown' && outcome.changeId !== null ? outcome.changeId : held.changeId
      return {
        ...context,
        attempt: context.attempt + 1,
        mode: 'review' as const,
        held: { ...held, changeId, heard: null },
        unsure: true,
      }
    }),
    showHeldUnknown: assign(({ context }) => {
      const held = heldOf(context)
      return { ...context, shown: held.shown, changeId: held.changeId, unsure: false }
    }),
    previewFailed: assign(({ context, event }) => ({
      ...context,
      last: { kind: 'not-saved' as const, error: (event as Ev<'PROPOSE_FAILED'>).error, changeId: null },
      canRetry: false,
    })),
  },
  guards: {
    held: ({ context }) => context.held !== null,
    dialogOpen: ({ context }) => context.shown !== null,
    current: (args) => proposedOf(args) !== null,
    /** A save asked for (⌘S) with no dialog open, whose plan the rule lets through. */
    direct: (args) => {
      const e = proposedOf(args)
      const c = args.context
      return e !== null && c.shown === null && c.mode === 'save' && e.decision.kind === 'direct'
    },
    failedNoDialog: ({ context, event }) =>
      event.type === 'PROPOSE_FAILED' && event.attempt === context.attempt && context.shown === null,
    failedUnsure: ({ context, event }) =>
      event.type === 'PROPOSE_FAILED' && event.attempt === context.attempt && context.unsure,
    failedInDialog: ({ context, event }) => event.type === 'PROPOSE_FAILED' && event.attempt === context.attempt,
    left: ({ context }) => context.left,
    stillSaving: ({ context, event }) => event.type === 'STILL_SAVING' && event.attempt === context.attempt,
    lost: ({ context, event }) => event.type === 'CHECK_LOST' && event.attempt === context.attempt,
    waited: ({ context, event }) => event.type === 'WAITED' && event.attempt === context.attempt,
    canRetry: ({ context }) => context.canRetry,
    answeredSaved: (args) => answerOf(args)?.kind === 'saved',
    answeredNotSaved: (args) => answerOf(args)?.kind === 'not-saved',
    answeredStale: (args) => answerOf(args)?.kind === 'stale',
    answeredUnknown: (args) => answerOf(args)?.kind === 'unknown',
  },
}).createMachine({
  id: 'windowSave',
  initial: 'idle',
  context: INITIAL,
  states: {
    idle: {
      description: 'No save in flight and no dialog; a held plan may wait.',
      on: {
        SAVE: [
          {
            guard: 'held',
            target: 'checking',
            actions: ['startCheck', applyEffect((c) => heldOf(c).acknowledge, true)],
          },
          { target: 'proposing', actions: ['proposeSave', propose] },
        ],
        // while a plan is held only Save checks it (owner, 2026-12-08: "Review… disabled while held")
        REVIEW: { guard: not('held'), target: 'proposing', actions: ['proposeReview', propose] },
        DISCARD: { guard: 'held', actions: 'letGo' },
      },
    },
    proposing: {
      description:
        "The caller's propose runs: before any dialog (a save, Review…), or with the dialog open on the old plan " +
        '(Preview again; a check that could not tell).',
      on: {
        CANCEL: { guard: 'dialogOpen', target: 'idle', actions: 'close' },
        PROPOSED: [
          { guard: 'direct', target: 'applying', actions: ['applyDirect', applyEffect(() => false, false)] },
          { guard: 'current', target: 'reviewing', actions: 'showProposed' },
        ],
        PROPOSE_FAILED: [
          // before any dialog: the app's error path tells it (the propose saved nothing)
          { guard: 'failedNoDialog', target: 'idle', actions: 'close' },
          // after a check that could not tell: the held plan is still Cannot tell
          { guard: 'failedUnsure', target: 'unknown', actions: 'showHeldUnknown' },
          // Preview again failed: the old plan no longer holds, so no retry
          { guard: 'failedInDialog', target: 'notSaved', actions: ['previewFailed', settled] },
        ],
      },
    },
    reviewing: {
      description: 'The dialog shows the plan; only a press saves.',
      on: {
        CONFIRM: { target: 'applying', actions: ['applyPressed', applyEffect(() => true, false)] },
        CANCEL: { target: 'idle', actions: 'close' },
      },
    },
    applying: {
      description: 'One apply in flight (a direct save with no dialog, or a press). Cancel does nothing.',
      on: {
        ANSWERED: [
          { guard: 'answeredSaved', target: 'idle', actions: [savedEffect(false), 'clearShown'] },
          { guard: 'answeredNotSaved', target: 'notSaved', actions: ['keepNotSaved', settled] },
          { guard: 'answeredStale', target: 'stale', actions: ['keepStale', settled] },
          { guard: 'answeredUnknown', target: 'unknown', actions: ['hold', settledAnswer] },
        ],
      },
    },
    checking: {
      description:
        'The held plan re-sent, the dialog open on it ("Checking the last save…"). Close keeps the hold (the answer ' +
        'is dropped; the next Save asks again).',
      on: {
        ANSWERED: [
          { guard: 'answeredSaved', target: 'idle', actions: [savedEffect(true), 'letGo', 'clearShown'] },
          { guard: 'answeredNotSaved', target: 'notSaved', actions: ['keepProven', settled] },
          { guard: 'answeredStale', target: 'stale', actions: ['keepProven', settled] },
          // the caller has left: Cannot tell is told, nothing new is proposed
          { guard: and(['answeredUnknown', 'left']), target: 'idle', actions: [settledAnswer, 'close'] },
          { guard: 'answeredUnknown', target: 'proposing', actions: ['stillUnsure', propose] },
        ],
        STILL_SAVING: [
          {
            guard: and(['stillSaving', 'left']),
            target: 'idle',
            actions: ['stillRunning', settledHeldUnknown, 'close'],
          },
          { guard: 'stillSaving', target: 'waiting', actions: ['stillRunning', wait] },
        ],
        // no answer about the plan (fix round 3; owner, 2026-12-08: "Keep waiting"; fix round 4: a first check too)
        CHECK_LOST: [
          // the caller has left: Cannot tell at once, nothing new is proposed or re-sent
          { guard: and(['lost', 'left']), target: 'idle', actions: [settledHeldUnknown, 'close'] },
          // only the server's answer ends the check: wait, then ask again
          { guard: 'lost', target: 'waiting', actions: ['noAnswer', wait] },
        ],
        CANCEL: { target: 'idle', actions: 'close' },
        LEFT: { actions: 'leave' },
      },
    },
    waiting: {
      description:
        "The server said the held plan's first save still runs, or the last re-send had no answer about the plan: " +
        '"Checking the last save…" stays, and the same plan is re-sent after about a second. Close keeps the hold.',
      on: {
        WAITED: {
          guard: 'waited',
          target: 'checking',
          actions: ['checkAgain', applyEffect((c) => heldOf(c).acknowledge, true)],
        },
        CANCEL: { target: 'idle', actions: 'close' },
        // the caller has left: no more re-sends; Cannot tell, with the change's id
        LEFT: { target: 'idle', actions: ['leave', settledHeldUnknown, 'close'] },
      },
    },
    notSaved: {
      description: 'A refusal that proves nothing was saved; Save again only when it may pass.',
      on: {
        CONFIRM: { guard: 'canRetry', target: 'applying', actions: ['applyPressed', applyEffect(() => true, false)] },
        PREVIEW_AGAIN: { target: 'proposing', actions: ['previewAgain', propose] },
        CANCEL: { target: 'idle', actions: 'close' },
      },
    },
    stale: {
      description: 'The plan no longer holds; nothing of it was saved.',
      on: {
        PREVIEW_AGAIN: { target: 'proposing', actions: ['previewAgain', propose] },
        CANCEL: { target: 'idle', actions: 'close' },
      },
    },
    unknown: {
      description: 'Cannot tell whether it was saved: no Save (a retry could save it twice); the plan is held.',
      on: {
        CANCEL: { target: 'idle', actions: 'close' },
      },
    },
  },
})

export type ProposalSnapshot = SnapshotFrom<typeof proposalMachine>
export type ProposalStateName =
  'idle' | 'proposing' | 'reviewing' | 'applying' | 'checking' | 'waiting' | 'notSaved' | 'stale' | 'unknown'

/** One step, pure: the next snapshot and the effects to perform, in order (an ignored event: the same snapshot, none). */
export function step(
  snapshot: ProposalSnapshot,
  event: ProposalEvent,
): { snapshot: ProposalSnapshot; effects: ProposalEffect[] } {
  const [next, actions] = xTransition(proposalMachine, snapshot, event)
  const effects = actions
    .filter((a) => ['propose', 'apply', 'saved', 'settled', 'wait'].includes(a.type))
    .map((a) => ({ kind: a.type, ...(a.params as object) }) as ProposalEffect)
  return { snapshot: next, effects }
}

/** What the dialog draws: one tagged union per state, with only that state's data. */
export type ProposalView =
  | { readonly tag: 'idle' }
  /** `shown`: the dialog stays open on the old plan (else null: no dialog yet); `unsure`: the held plan. */
  | { readonly tag: 'proposing'; readonly shown: Shown | null; readonly unsure: Held | null }
  | { readonly tag: 'reviewing'; readonly shown: Shown; readonly unsure: Held | null }
  | { readonly tag: 'applying'; readonly shown: Shown; readonly dialog: boolean }
  /** The held plan re-sent (`checking`), or waiting to be re-sent (`waiting`); `heard`: what the check last heard. */
  | { readonly tag: 'checking'; readonly shown: Shown; readonly heard: Heard | null }
  | { readonly tag: 'notSaved'; readonly shown: Shown; readonly error: AppError | null; readonly canRetry: boolean }
  | { readonly tag: 'stale'; readonly shown: Shown; readonly error: AppError }
  | { readonly tag: 'unknown'; readonly shown: Shown; readonly changeId: string | null }

export function viewOf(snapshot: ProposalSnapshot): ProposalView {
  const c = snapshot.context
  const unsure = c.unsure ? c.held : null
  switch (snapshot.value) {
    case 'idle':
      return { tag: 'idle' }
    case 'proposing':
      return { tag: 'proposing', shown: c.shown, unsure }
    case 'reviewing':
      return { tag: 'reviewing', shown: shownOf(c), unsure }
    case 'applying':
      return { tag: 'applying', shown: shownOf(c), dialog: c.dialog }
    case 'checking':
    case 'waiting':
      return { tag: 'checking', shown: shownOf(c), heard: c.held?.heard ?? null }
    case 'notSaved':
      return {
        tag: 'notSaved',
        shown: shownOf(c),
        error: c.last?.kind === 'not-saved' ? c.last.error : null,
        canRetry: c.canRetry,
      }
    case 'stale':
      if (c.last?.kind !== 'stale') throw new Error('proposalMachine: stale with no stale answer')
      return { tag: 'stale', shown: shownOf(c), error: c.last.error }
    case 'unknown':
      return { tag: 'unknown', shown: shownOf(c), changeId: c.changeId }
  }
}

/** Whether the dialog is open: in every state that shows a plan, except a direct save in flight. */
export function isOpen(view: ProposalView): boolean {
  switch (view.tag) {
    case 'idle':
      return false
    case 'proposing':
      return view.shown !== null
    case 'applying':
      return view.dialog
    default:
      return true
  }
}
