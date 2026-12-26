// The one window path for every write (S0264, S-U2 U2-8; B.4 `features/changes/useProposal.ts`; shared-layer §2.4 item
// 5, §6; ADR-0038 amendment of 2026-12-03; A-transactions B.1.10 fact 2): `propose → decide(direct | review) → apply`,
// two calls and no new server mode. It runs the statechart (`proposalMachine.ts`, an XState actor it owns) and performs
// its effects:
// - **propose**: the caller's propose operation (one plan); the direct-save rule (`decideSave`) reads the caller's
//   screen facts when the plan arrives. A propose that fails before any dialog is open goes to the app's error path
//   (it is a mutation, so the mutation cache presents it: it saved nothing); one that fails in the dialog (Preview
//   again) is told there. The workspace is read when the propose starts: the plan's apply and its links go there
//   (fix round 1, red team RT-2, verifier V7), whatever the window shows by then.
// - **apply**: `changes.apply {plan_id, preview_hash, acknowledged_error_keys}`: every new error's key after a press
//   in the dialog ("Save with N warnings"); none on a direct save, which the rule allows only with none, so a rule that
//   let one through would be refused by the server (`ACK_REQUIRED`), never saved unseen. Its answer becomes an outcome
//   by `applyOutcome` (Saved, Not saved only when proven, else Cannot tell; INV-22); an answer that cannot be read, or
//   a handler that throws, is Cannot tell, never a machine stuck in Saving… (fix round 1, red team RT-3).
// - **the hold**: an apply that ends in Cannot tell keeps its plan; the next Save re-sends it first ("Checking the last
//   save…") and tells its outcome (`recheckOfAnswer`, `recheckOfError`); the machine's comment says what clears it.
//   While the server answers that the first save still runs, the same plan is re-sent about every second (`wait`,
//   `RECHECK_EVERY_MS`); no time limit, since Close keeps the hold and a caller that leaves stops it (fix round 2, owner
//   2026-12-08). Only a server answer ends that wait: a re-send whose answer says nothing about the plan (lost, a
//   client failure, unreadable, a refusal that may pass) is `CHECK_LOST`, and the machine asks again (fix round 3,
//   owner 2026-12-08: "Keep waiting"; fix round 4: on a first check too), with the refusal's or failure's words for
//   the dialog. While a plan is held, `held` is true: the caller disables Review… (only Save checks it).
// - **saved**: the toast "Saved 3 transactions." with Undo (S0280, U2-10: `requestUndo`, the shell's one undo flow, for
//   the change the apply answered, in the workspace the plan was made in). The dialog closes; Reka gives focus back to
//   what opened it.
// - **An undo's flow** (S0280, S-U2 U2-10; `source.kind: 'undo'`, run by `useUndo`): the same machine, unchanged; the
//   rule is `decideUndo` (at once unless the undo adds a warning), the words are Undo's (`flowWords`), the saved toast is
//   the caller's (`undoneToast`: "Undone. 3 transactions removed.", or none inside a chain), and **no plan is held**:
//   when its Cannot tell is closed the plan is let go (the machine's `DISCARD`), since the next press is of another
//   change and a second undo of this one is refused by the server's undone rule (`CHANGE_NOT_SETTLED`, T9,
//   `CHANGE_ALREADY_UNDONE`), so re-sending it would tell an outcome nobody asked for.
// - **settled** (not saved, stale, Cannot tell): the dialog shows it (a direct save's dialog opens on it). When the
//   caller has left meanwhile (its scope disposed: a route change, a closed panel), the outcome is still told, as a
//   toast: "Not saved." with the reason, or "Finzytrack cannot tell whether this change was saved." with Open in
//   Activity. A workspace switch waits for the save (ADR-0063), so its outcome is told the same way. A check of a held
//   plan in flight when the caller leaves is told the same way, and the caller is never asked to propose again (`LEFT`).
// - **The screens after a write** (S0280): an apply's answer names the version its run pinned at its start, so it tells
//   the version tracker nothing new. After an outcome that may have written (Saved, Cannot tell) the flow asks the
//   server the ledger's version now (`workspace.version`, the focus check's read): the API layer hands it to the
//   tracker, which reads the workspace's screens again by its own rules (the Activity list after its pause). Nothing is
//   invalidated here; a failed ask shows nothing (the next focus or ⌘R asks again).
// The caller's `settled` hears every attempt's end with the plan it is about (its draft keeps or clears its edits).
// Refreshing the screens after a save is the version tracker's and the caller's (frontend/CLAUDE.md: a page never
// invalidates ledger data itself).
// The actor is XState's own (`createActor`; EP-17 and ADR-0053 as amended by the owner, 2026-12-08), not `@xstate/vue`'s
// `useMachine`: that one stops the actor when the caller unmounts, and a save in flight must still be told. This one
// stops when the caller has left and no call is in flight.
import { useMutation } from '@tanstack/vue-query'
import {
  computed,
  inject,
  onScopeDispose,
  shallowRef,
  toValue,
  type ComputedRef,
  type MaybeRefOrGetter,
  type ShallowRef,
} from 'vue'
import { routerKey } from 'vue-router'
import { createActor } from 'xstate'

import { useApi } from '../../api/client'
import { AppError } from '../../api/errors'
import type { Proposal } from '../../api/schemas'
import { activityRoute, changeRoute } from '../../components/app/change/changeLink'
import { useTablePort } from '../../components/app/table/tablePort'
import { showToast } from '../../components/app/useToasts'
import { outcomeOfAnswer, outcomeOfError, recheckOfAnswer, recheckOfError, type ApplyOutcome } from './applyOutcome'
import { decideSave, decideUndo, type Decision, type ScreenFacts } from './decideSave'
import {
  isOpen,
  proposalMachine,
  viewOf,
  type ApplyParams,
  type ProposalEvent,
  type ProposalView,
  type ProposeParams,
  type SavedParams,
  type SettledParams,
  type Shown,
  type WaitParams,
} from './proposalMachine'
import { flowWords, savedToast, type FlowKind } from './reviewWords'
import { requestUndo } from './undoRequests'

/** What the caller gives: its propose operation and what its screen shows.
 *
 * **The draft and the plan.** `propose()` is called once per save (and per Preview again); the caller takes what it
 * proposes from its draft at that call (its snapshot), and may go on editing meanwhile. Every outcome names the plan it
 * is about (`settled`'s second argument): a caller that clears its draft on "saved" clears only what that plan held
 * (fix round 1, red team RT-6). A Save pressed while a save runs is ignored; the caller saves again for later edits.
 *
 * **The hold.** An apply that ends in Cannot tell is held: the next `save()` re-sends that plan before anything else
 * (the server answers what it already did, and never saves it twice), and tells its outcome; only a further press
 * starts a new save. While a plan is held, `review()` does nothing (`held`: the caller disables Review…; owner,
 * 2026-12-08: "Review… disabled while held"). The hold is cleared by a proven outcome of that plan (saved, not saved, stale), by a
 * press of Save in the review that said "Check Activity before saving again.", and by the caller's `discard()` (its draft
 * discarded). It lives as long as this flow (the caller's scope). */
export interface SaveSource {
  readonly kind?: 'save'
  /** Runs the caller's propose operation (one plan, shared-layer §2.5); throws the call's AppError. */
  propose(): Promise<Proposal>
  /** What the window shows, read when the plan arrives (the caller's draft; A-transactions B.1.10). A throw is the
   * propose's failure (the app's error path). */
  screen(): ScreenFacts
  /** Each attempt's end: saved, not saved, stale or Cannot tell, and the plan it is about. */
  settled?(outcome: ApplyOutcome, proposal: Proposal): void
}

/** An undo's flow (S0280; `useUndo` is its one caller): its propose is `changes.propose_undo`, its rule `decideUndo`,
 * and the toast after a saved undo is the caller's (null: none, a chain tells one summary). */
export interface UndoSource {
  readonly kind: 'undo'
  propose(): Promise<Proposal>
  undoneToast(proposal: Proposal): { title: string; body: string } | null
  settled?(outcome: ApplyOutcome, proposal: Proposal): void
}

export interface ProposalFlow {
  /** A save or an undo (S0280): the dialog's words. */
  readonly kind: FlowKind
  readonly state: Readonly<ShallowRef<ProposalView>>
  /** The dialog is open. */
  readonly open: ComputedRef<boolean>
  /** A plan whose save cannot be told is held: Review… is disabled (only Save, which checks it, is offered). */
  readonly held: Readonly<ShallowRef<boolean>>
  /** A call whose answer is still to be told is in flight (S0280 fix round 2, V1: the one definition, which also
   * decides when a caller that left lets the actor stop; a propose with the dialog open is not one: its answer is
   * dropped once the caller has left). */
  readonly calling: ComputedRef<boolean>
  /** ⌘ is the command key (the dialog's key hints and ⌘↵). */
  readonly apple: boolean
  /** ⌘S, Save, Register: save at once when nothing needs a look, else open the review (a held plan is checked first). */
  save(): void
  /** "Review…": open the review whatever the plan (nothing while a plan is held: `held`). */
  review(): void
  /** The dialog's Save (⌘↵). */
  confirm(): void
  /** Cancel, Esc, Close. */
  cancel(): void
  /** Preview again (stale, or after a refusal). */
  previewAgain(): void
  /** The caller's draft was discarded: a held plan is let go. */
  discard(): void
}

/** Where "Open in Activity" goes: the change's page in the workspace the plan was made in, or that workspace's list. */
export function activityLink(ws: string, changeId: string | null) {
  return changeId === null ? activityRoute(ws) : changeRoute(ws, changeId)
}

type Proposed = { readonly proposal: Proposal; readonly decision: Decision }

/** How long the check waits before it re-sends a held plan whose first save still runs (about a second). */
const RECHECK_EVERY_MS = 1000

export function useProposal(ws: MaybeRefOrGetter<string>, source: SaveSource | UndoSource): ProposalFlow {
  const kind: FlowKind = source.kind === 'undo' ? 'undo' : 'save'
  const words = flowWords(kind)
  const api = useApi()
  const router = inject(routerKey, null)
  const apple = useTablePort().apple
  let gone = false
  let waiting: ReturnType<typeof setTimeout> | undefined

  // The propose and the rule run in one call: a propose answer the rule cannot read, or a screen that throws, is the
  // propose's failure (fix round 1, red team RT-3).
  const proposeFn = async (): Promise<Proposed> => {
    const proposal = await source.propose()
    return {
      proposal,
      decision: source.kind === 'undo' ? decideUndo(proposal) : decideSave(proposal, source.screen()),
    }
  }
  // Before any dialog: a failure goes to the app's error path (the mutation cache presents it).
  const proposeOp = useMutation({ mutationFn: proposeFn })
  // In the dialog (Preview again, after a check): the dialog tells it.
  const proposeAgainOp = useMutation({ mutationFn: proposeFn, meta: { errors: 'state' } })
  const applyOp = useMutation({
    mutationFn: (v: { ws: string; plan: Proposal; keys: string[] }) =>
      api.post(
        '/api/w/{ws}/ops/changes.apply',
        { path: { ws: v.ws } },
        { plan_id: v.plan.plan_id, preview_hash: v.plan.preview_hash, acknowledged_error_keys: v.keys },
      ),
    meta: { errors: 'state' },
  })

  /** Asks the ledger's version now (the module's comment): the tracker reads the screens again when it moved. */
  function checkVersion(at: string): void {
    api.get('/api/w/{ws}/ops/workspace.version', { path: { ws: at } }).catch(() => undefined)
  }

  /** The outcome told as a toast, for a caller that has left (no dialog to show it). */
  function toastOutcome(outcome: ApplyOutcome, shown: Shown): void {
    switch (outcome.kind) {
      case 'not-saved':
        showToast({ tone: 'error', title: words.notDone, body: words.notDoneReason(outcome.error) })
        return
      case 'stale':
        showToast({ tone: 'error', title: words.stale(outcome.error), body: outcome.error.nextStep })
        return
      case 'unknown': {
        const to = activityLink(shown.ws, outcome.changeId)
        showToast({
          tone: 'warning',
          title: words.cannotTell,
          body: 'Open Activity to check it.',
          ...(router === null
            ? {}
            : {
                action: {
                  // the change's own page when the answer named it (S1027, UX-4), else the list
                  label: outcome.changeId === null ? 'Open in Activity' : 'Open the change',
                  run: () => {
                    void router.push(to)
                  },
                },
              }),
        })
        return
      }
      case 'saved':
        return
    }
  }

  const machine = proposalMachine.provide({
    actions: {
      propose: (_: unknown, p: ProposeParams) => {
        const op = p.dialog ? proposeAgainOp : proposeOp
        const at = toValue(ws)
        op.mutateAsync().then(
          ({ proposal, decision }) => {
            send({ type: 'PROPOSED', attempt: p.attempt, proposal, decision, ws: at })
          },
          (error: unknown) => {
            send({ type: 'PROPOSE_FAILED', attempt: p.attempt, error: error instanceof AppError ? error : null })
          },
        )
      },
      apply: (_: unknown, p: ApplyParams) => {
        const plan = p.shown.proposal
        const keys = p.acknowledge ? plan.new_errors.map((e) => e.key) : []
        const answered = (outcome: () => ApplyOutcome) => {
          let o: ApplyOutcome
          try {
            o = outcome()
          } catch {
            o = { kind: 'unknown', changeId: null }
          }
          send({ type: 'ANSWERED', attempt: p.attempt, outcome: o })
        }
        applyOp.mutateAsync({ ws: p.shown.ws, plan, keys }).then(
          (answer) => {
            const data = (answer as { data?: unknown } | null)?.data
            if (!p.recheck) {
              answered(() => outcomeOfAnswer(data))
              return
            }
            const read = recheckOfAnswer(data)
            if (read.kind === 'running') send({ type: 'STILL_SAVING', attempt: p.attempt, changeId: read.changeId })
            else if (read.kind === 'lost') send({ type: 'CHECK_LOST', attempt: p.attempt, error: read.error })
            else answered(() => read)
          },
          (error: unknown) => {
            if (!p.recheck) {
              answered(() => outcomeOfError(error))
              return
            }
            const read = recheckOfError(error)
            if (read.kind === 'lost') send({ type: 'CHECK_LOST', attempt: p.attempt, error: read.error })
            else answered(() => read)
          },
        )
      },
      saved: (_: unknown, p: SavedParams) => {
        if (source.kind === 'undo') {
          const undone = source.undoneToast(p.shown.proposal)
          if (undone !== null) showToast({ tone: 'success', ...undone })
        } else {
          const toast = savedToast(p.shown.proposal)
          const at = p.shown.ws
          showToast({
            tone: 'success',
            ...toast,
            ...(p.recheck ? { body: 'This was your last save. Save again for any newer edits.' } : {}),
            // S0280 (U2-10): the toast's Undo, bound to the workspace the plan was made in; it still closes after the
            // usual time (owner, 2026-12-09, S0280 Q2: "Close after 5 s"; the exception to D4b)
            timed: true,
            ...(p.changeId === ''
              ? {}
              : {
                  // its Undo is about this change: two saves with the same words never merge into one "×2" whose
                  // Undo undoes only the newer (S0280 fix round 3, X1; round 2's V3 narrowed to this toast)
                  key: `undo:${p.changeId}`,
                  action: {
                    label: 'Undo',
                    run: () => {
                      requestUndo(at, p.changeId)
                    },
                  },
                }),
          })
        }
        source.settled?.({ kind: 'saved', changeId: p.changeId }, p.shown.proposal)
        checkVersion(p.shown.ws)
      },
      settled: (_: unknown, p: SettledParams) => {
        if (gone) toastOutcome(p.outcome, p.shown)
        source.settled?.(p.outcome, p.shown.proposal)
        if (p.outcome.kind === 'unknown') checkVersion(p.shown.ws)
      },
      wait: (_: unknown, p: WaitParams) => {
        clearTimeout(waiting)
        waiting = setTimeout(() => {
          send({ type: 'WAITED', attempt: p.attempt })
        }, RECHECK_EVERY_MS)
      },
    },
  })
  const actor = createActor(machine)
  const state = shallowRef<ProposalView>(viewOf(actor.getSnapshot()))
  const held = shallowRef(false)
  /** Whether a call is in flight (its answer still to be told). */
  const inFlight = (v: ProposalView) =>
    v.tag === 'applying' || v.tag === 'checking' || (v.tag === 'proposing' && v.shown === null)
  const stop = () => {
    clearTimeout(waiting)
    actor.stop()
  }
  actor.subscribe((snapshot) => {
    state.value = viewOf(snapshot)
    held.value = snapshot.context.held !== null
    if (gone && !inFlight(state.value)) stop()
  })
  actor.start()

  /** An event for a stopped actor (a late answer after the caller left and nothing was in flight) is dropped. */
  function send(event: ProposalEvent): void {
    if (actor.getSnapshot().status === 'active') actor.send(event)
  }

  onScopeDispose(() => {
    gone = true
    // a check waiting to re-send ends here (told as Cannot tell); one in flight is still told
    send({ type: 'LEFT' })
    if (actor.getSnapshot().status === 'active' && !inFlight(state.value)) stop()
  })

  return {
    kind,
    calling: computed(() => inFlight(state.value)),
    state,
    open: computed(() => isOpen(state.value)),
    held,
    apple,
    save: () => {
      send({ type: 'SAVE' })
    },
    review: () => {
      send({ type: 'REVIEW' })
    },
    confirm: () => {
      send({ type: 'CONFIRM' })
    },
    cancel: () => {
      send({ type: 'CANCEL' })
      // an undo holds no plan (the module's comment): its Cannot tell, once closed, lets the plan go
      if (kind === 'undo' && actor.getSnapshot().value === 'idle') send({ type: 'DISCARD' })
    },
    previewAgain: () => {
      send({ type: 'PREVIEW_AGAIN' })
    },
    discard: () => {
      send({ type: 'DISCARD' })
    },
  }
}
