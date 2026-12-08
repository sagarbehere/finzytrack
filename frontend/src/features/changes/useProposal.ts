// The one window path for every write (S0264, S-U2 U2-8; B.4 `features/changes/useProposal.ts`; shared-layer §2.4 item
// 5, §6; ADR-0038 amendment of 2026-12-03; A-transactions B.1.10 fact 2): `propose → decide(direct | review) → apply`,
// two calls and no new server mode. It runs the statechart (`proposalMachine.ts`) and performs its effects:
// - **propose**: the caller's propose operation (one plan); the direct-save rule (`decideSave`) reads the caller's
//   screen facts when the plan arrives. A propose that fails before any dialog is open goes to the app's error path
//   (it is a mutation, so the mutation cache presents it: it saved nothing); one that fails in the dialog (Preview
//   again) is told there.
// - **apply**: `changes.apply {plan_id, preview_hash, acknowledged_error_keys}`: every new error's key after a press
//   in the dialog ("Save with N warnings"); none on a direct save, which the rule allows only with none, so a rule that
//   let one through would be refused by the server (`ACK_REQUIRED`), never saved unseen. Its answer becomes an outcome
//   by `applyOutcome` (Saved, Not saved only when proven, else Cannot tell; INV-22).
// - **saved**: the toast "Saved 3 transactions." (no Undo until U2-10). The dialog closes; Reka gives focus back to
//   what opened it.
// - **settled** (not saved, stale, Cannot tell): the dialog shows it (a direct save's dialog opens on it). When the
//   caller has left meanwhile (its scope disposed: a route change, a closed panel), the outcome is still told, as a
//   toast: "Not saved." with the reason, or "Finzytrack cannot tell whether this change was saved." with Open in
//   Activity. A workspace switch waits for the save (ADR-0063), so its outcome is told the same way.
// The caller's `settled` hears every attempt's end (its draft keeps or clears its edits). Refreshing the screens after a
// save is the version tracker's and the caller's (frontend/CLAUDE.md: a page never invalidates ledger data itself).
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
import { routerKey, type RouteLocationRaw } from 'vue-router'

import { useApi } from '../../api/client'
import type { Proposal } from '../../api/schemas'
import { activityRoute, changeRoute } from '../../components/app/change/changeLink'
import { useTablePort } from '../../components/app/table/tablePort'
import { showToast } from '../../components/app/useToasts'
import { outcomeOfAnswer, outcomeOfError, type ApplyOutcome } from './applyOutcome'
import { decideSave, type ScreenFacts } from './decideSave'
import {
  IDLE,
  isOpen,
  transition,
  type ProposalEffect,
  type ProposalEvent,
  type ProposalState,
} from './proposalMachine'
import { CANNOT_TELL, notSavedReason, savedToast, staleLine } from './reviewWords'

/** What the caller gives: its propose operation and what its screen shows. */
export interface SaveSource {
  /** Runs the caller's propose operation (one plan, shared-layer §2.5); throws the call's AppError. */
  propose(): Promise<Proposal>
  /** What the window shows, read when the plan arrives (the caller's draft; A-transactions B.1.10). */
  screen(): ScreenFacts
  /** Each attempt's end: saved, not saved, stale or Cannot tell. */
  settled?(outcome: ApplyOutcome): void
}

export interface ProposalFlow {
  readonly state: Readonly<ShallowRef<ProposalState>>
  /** The dialog is open. */
  readonly open: ComputedRef<boolean>
  /** ⌘ is the command key (the dialog's key hints and ⌘↵). */
  readonly apple: boolean
  /** Where "Open in Activity" goes for a change (its page, or the list when its id is not known). */
  activityLink(changeId: string | null): RouteLocationRaw
  /** ⌘S, Save, Register: save at once when nothing needs a look, else open the review. */
  save(): void
  /** "Review…": open the review whatever the plan. */
  review(): void
  /** The dialog's Save (⌘↵). */
  confirm(): void
  /** Cancel, Esc, Close. */
  cancel(): void
  /** Preview again (stale, or after a refusal). */
  previewAgain(): void
}

export function useProposal(ws: MaybeRefOrGetter<string>, source: SaveSource): ProposalFlow {
  const api = useApi()
  const router = inject(routerKey, null)
  const apple = useTablePort().apple
  const state = shallowRef<ProposalState>(IDLE)
  let gone = false
  onScopeDispose(() => {
    gone = true
  })

  // Before any dialog: a failure goes to the app's error path (the mutation cache presents it).
  const proposeOp = useMutation({ mutationFn: () => source.propose() })
  // In the dialog (Preview again): the dialog tells it.
  const proposeAgainOp = useMutation({ mutationFn: () => source.propose(), meta: { errors: 'state' } })
  const applyOp = useMutation({
    mutationFn: (v: { ws: string; plan: Proposal; keys: string[] }) =>
      api.post(
        '/api/w/{ws}/ops/changes.apply',
        { path: { ws: v.ws } },
        { plan_id: v.plan.plan_id, preview_hash: v.plan.preview_hash, acknowledged_error_keys: v.keys },
      ),
    meta: { errors: 'state' },
  })

  const activityLink = (changeId: string | null): RouteLocationRaw =>
    changeId === null ? activityRoute(toValue(ws)) : changeRoute(toValue(ws), changeId)

  function send(event: ProposalEvent): void {
    const step = transition(state.value, event)
    state.value = step.state
    for (const effect of step.effects) run(effect)
  }

  /** The outcome told as a toast, for a caller that has left (no dialog to show it). */
  function toastOutcome(outcome: ApplyOutcome): void {
    switch (outcome.kind) {
      case 'not-saved':
        showToast({ tone: 'error', title: 'Not saved.', body: notSavedReason(outcome.error) })
        return
      case 'stale':
        showToast({ tone: 'error', title: 'Not saved.', body: staleLine(outcome.error) })
        return
      case 'unknown': {
        const to = activityLink(outcome.changeId)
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

  function run(effect: ProposalEffect): void {
    switch (effect.kind) {
      case 'propose': {
        const now = state.value
        const op = now.tag === 'proposing' && now.shown !== null ? proposeAgainOp : proposeOp
        op.mutateAsync().then(
          (proposal) => {
            send({
              type: 'PROPOSED',
              attempt: effect.attempt,
              proposal,
              decision: decideSave(proposal, source.screen()),
            })
          },
          (error: unknown) => {
            send({ type: 'PROPOSE_FAILED', attempt: effect.attempt, error })
          },
        )
        return
      }
      case 'apply': {
        const keys = effect.acknowledge ? effect.proposal.new_errors.map((e) => e.key) : []
        applyOp.mutateAsync({ ws: toValue(ws), plan: effect.proposal, keys }).then(
          (answer) => {
            send({ type: 'ANSWERED', attempt: effect.attempt, outcome: outcomeOfAnswer(answer.data) })
          },
          (error: unknown) => {
            send({ type: 'ANSWERED', attempt: effect.attempt, outcome: outcomeOfError(error) })
          },
        )
        return
      }
      case 'saved':
        showToast({ tone: 'success', ...savedToast(effect.proposal) })
        source.settled?.({ kind: 'saved', changeId: effect.changeId })
        return
      case 'settled':
        if (gone) toastOutcome(effect.outcome)
        source.settled?.(effect.outcome)
        return
      case 'proposeFailed':
      case 'closed':
        return
    }
  }

  return {
    state,
    open: computed(() => isOpen(state.value)),
    apple,
    activityLink,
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
  }
}
