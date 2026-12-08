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
//   save…") and tells its outcome (`outcomeOfRecheck`); the machine's comment says what clears it.
// - **saved**: the toast "Saved 3 transactions." (no Undo until U2-10). The dialog closes; Reka gives focus back to
//   what opened it.
// - **settled** (not saved, stale, Cannot tell): the dialog shows it (a direct save's dialog opens on it). When the
//   caller has left meanwhile (its scope disposed: a route change, a closed panel), the outcome is still told, as a
//   toast: "Not saved." with the reason, or "Finzytrack cannot tell whether this change was saved." with Open in
//   Activity. A workspace switch waits for the save (ADR-0063), so its outcome is told the same way.
// The caller's `settled` hears every attempt's end with the plan it is about (its draft keeps or clears its edits).
// Refreshing the screens after a save is the version tracker's and the caller's (frontend/CLAUDE.md: a page never
// invalidates ledger data itself).
// The actor is XState's own (`createActor`), not `@xstate/vue`'s `useMachine` (EP-17's default): that one stops the
// actor when the caller unmounts, and a save in flight must still be told (S0264 fix round 1, journal Decisions). This
// one stops when the caller has left and no call is in flight.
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
import { outcomeOfAnswer, outcomeOfError, outcomeOfRecheck, type ApplyOutcome } from './applyOutcome'
import { decideSave, type Decision, type ScreenFacts } from './decideSave'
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
} from './proposalMachine'
import { CANNOT_TELL, notSavedReason, savedToast, staleLine } from './reviewWords'

/** What the caller gives: its propose operation and what its screen shows.
 *
 * **The draft and the plan.** `propose()` is called once per save (and per Preview again); the caller takes what it
 * proposes from its draft at that call (its snapshot), and may go on editing meanwhile. Every outcome names the plan it
 * is about (`settled`'s second argument): a caller that clears its draft on "saved" clears only what that plan held
 * (fix round 1, red team RT-6). A Save pressed while a save runs is ignored; the caller saves again for later edits.
 *
 * **The hold.** An apply that ends in Cannot tell is held: the next `save()` or `review()` re-sends that plan before
 * anything else (the server answers what it already did, and never saves it twice), and tells its outcome; only a
 * further press starts a new save. The hold is cleared by a proven outcome of that plan (saved, not saved, stale), by a
 * press of Save in the review that said "Check Activity before saving again.", and by the caller's `discard()` (its draft
 * discarded). It lives as long as this flow (the caller's scope). */
export interface SaveSource {
  /** Runs the caller's propose operation (one plan, shared-layer §2.5); throws the call's AppError. */
  propose(): Promise<Proposal>
  /** What the window shows, read when the plan arrives (the caller's draft; A-transactions B.1.10). A throw is the
   * propose's failure (the app's error path). */
  screen(): ScreenFacts
  /** Each attempt's end: saved, not saved, stale or Cannot tell, and the plan it is about. */
  settled?(outcome: ApplyOutcome, proposal: Proposal): void
}

export interface ProposalFlow {
  readonly state: Readonly<ShallowRef<ProposalView>>
  /** The dialog is open. */
  readonly open: ComputedRef<boolean>
  /** ⌘ is the command key (the dialog's key hints and ⌘↵). */
  readonly apple: boolean
  /** ⌘S, Save, Register: save at once when nothing needs a look, else open the review (a held plan is checked first). */
  save(): void
  /** "Review…": open the review whatever the plan (a held plan is checked first). */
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

export function useProposal(ws: MaybeRefOrGetter<string>, source: SaveSource): ProposalFlow {
  const api = useApi()
  const router = inject(routerKey, null)
  const apple = useTablePort().apple
  let gone = false

  // The propose and the rule run in one call: a propose answer the rule cannot read, or a screen that throws, is the
  // propose's failure (fix round 1, red team RT-3).
  const proposeFn = async (): Promise<Proposed> => {
    const proposal = await source.propose()
    return { proposal, decision: decideSave(proposal, source.screen()) }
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

  /** The outcome told as a toast, for a caller that has left (no dialog to show it). */
  function toastOutcome(outcome: ApplyOutcome, shown: Shown): void {
    switch (outcome.kind) {
      case 'not-saved':
        showToast({ tone: 'error', title: 'Not saved.', body: notSavedReason(outcome.error) })
        return
      case 'stale':
        showToast({ tone: 'error', title: staleLine(outcome.error), body: outcome.error.nextStep })
        return
      case 'unknown': {
        const to = activityLink(shown.ws, outcome.changeId)
        showToast({
          tone: 'warning',
          title: CANNOT_TELL,
          body: 'Open Activity to check it.',
          ...(router === null
            ? {}
            : {
                action: {
                  label: 'Open in Activity',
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
            answered(() => outcomeOfAnswer((answer as { data?: unknown } | null)?.data))
          },
          (error: unknown) => {
            answered(() => (p.recheck ? outcomeOfRecheck(error) : outcomeOfError(error)))
          },
        )
      },
      saved: (_: unknown, p: SavedParams) => {
        const toast = savedToast(p.shown.proposal)
        showToast({
          tone: 'success',
          ...toast,
          ...(p.recheck ? { body: 'This was your last save. Save again for any newer edits.' } : {}),
        })
        source.settled?.({ kind: 'saved', changeId: p.changeId }, p.shown.proposal)
      },
      settled: (_: unknown, p: SettledParams) => {
        if (gone) toastOutcome(p.outcome, p.shown)
        source.settled?.(p.outcome, p.shown.proposal)
      },
    },
  })
  const actor = createActor(machine)
  const state = shallowRef<ProposalView>(viewOf(actor.getSnapshot()))
  /** Whether a call is in flight (its answer still to be told). */
  const inFlight = (v: ProposalView) =>
    v.tag === 'applying' || v.tag === 'checking' || (v.tag === 'proposing' && v.shown === null)
  actor.subscribe((snapshot) => {
    state.value = viewOf(snapshot)
    if (gone && !inFlight(state.value)) actor.stop()
  })
  actor.start()

  /** An event for a stopped actor (a late answer after the caller left and nothing was in flight) is dropped. */
  function send(event: ProposalEvent): void {
    if (actor.getSnapshot().status === 'active') actor.send(event)
  }

  onScopeDispose(() => {
    gone = true
    if (!inFlight(state.value)) actor.stop()
  })

  return {
    state,
    open: computed(() => isOpen(state.value)),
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
    },
    previewAgain: () => {
      send({ type: 'PREVIEW_AGAIN' })
    },
    discard: () => {
      send({ type: 'DISCARD' })
    },
  }
}
