// Undo in the window (S0280, S-U2 U2-10; B.4 `features/changes/useUndo.ts`; Part A "Undo"): the one undo flow of a
// workspace, run by the shell's `UndoHost` (one per open workspace). Every way in reaches it through `undoRequests.ts`.
// - **One change** (`undo`): `changes.propose_undo {change_id}` first, here, so a refusal before any dialog is told in
//   Undo's words: "Not undone." with the registry's reason, the later changes by name, newest first, for
//   `CHANGE_TOUCHED_LATER` (D4). A propose writes nothing, so every refusal there is "Not undone". The plan then goes to
//   the flow (`useProposal`'s undo kind: the machine unchanged): at once when it adds no warning (`decideUndo`), else
//   the Undo preview; "Undone." with the plan's counts, "Not undone." only when proven, else Cannot tell (INV-22).
//   Preview again proposes anew for the same change.
// - **In flight** (T9; S0276 Q1): one undo at a time per workspace, kept in `undoRequests.ts` (not in this host, which
//   is made anew when the workspace is opened again: S0280 fix round 3, red team F3). It is raised at the press and
//   lowered only when the flow is idle and no call is in flight (`useProposal.calling`), never when the host leaves.
//   Every Undo is disabled meanwhile, so a second press never proposes a second undo. An agent's undo in flight (agents
//   apply since S0317, U2-11) is learnt only from the server: the press is refused `CHANGE_NOT_SETTLED`, nothing
//   written.
// - **The chain** (`chain`; D8, as simplified by the owner, 2026-12-09, S0280 fix round 3: "B: Simplify chain"): one
//   `changes.list` read by the app's key id (`kind: agent`, every page down to the picked change; S1006); `chainOf` picks the
//   changes, newest first; a question first (INV-16: Cancel focused, "Undo 4 changes"); then one undo at a time, each
//   its own change in Activity. **It never opens a preview, and never uses the flow**: for each change it proposes the
//   undo; when `decideUndo` says the undo needs a look (a warning, a break, `ack_required`), it sends nothing for it and
//   stops before it, naming it ("Open it": the person undoes it there, with its preview); else it applies the plan
//   itself (`changes.apply`, no warning accepted) and reads the answer by `applyOutcome`. It stops at the first change
//   not undone: refused (proven, "not undone"), stale, or Cannot tell ("Cannot tell whether "X" was undone."). One
//   summary toast; its count is of saved undos only.
// - **The workspace**: the host is keyed by the open workspace, so a switch disposes this scope: a chain stops after
//   the step in flight (that step's own outcome is told first), and an apply in flight is told as a toast
//   (useProposal's caller-gone path).
// - **Stated limits** (S0280, data-safety red team, two Lows; safe, nothing written): a click on the saved toast's Undo
//   while the toast plays its leave animation does nothing and says nothing (no undo is sent; hover and focus pause the
//   toast's timer, so a press made while pointing at it lands). After an undo, the Activity row and the change's page
//   may still offer Undo until their next read; a press then is refused by the server, told "Not undone. Already
//   undone." (true), and nothing is written.
import { useQueryClient } from '@tanstack/vue-query'
import { inject, onScopeDispose, shallowRef, watch, type ShallowRef } from 'vue'
import { routerKey } from 'vue-router'

import { readQuery, useApi } from '../../api/client'
import type { ReadParams } from '../../api/keys'
import { AppError } from '../../api/errors'
import type { ActivityRow, UndoProposal } from '../../api/schemas'
import { changeRoute } from '../../components/app/change/changeLink'
import { partyName } from '../../components/app/party'
import { useConfirm } from '../../components/app/useConfirm'
import { showToast } from '../../components/app/useToasts'
import { localMinute } from '../../domain/dates'
import { useTimeZone } from '../../components/app/timeZone'
import { outcomeOfAnswer, outcomeOfError, type ApplyOutcome } from './applyOutcome'
import { decideUndo } from './decideSave'
import { chainOf, type ChainItem } from './undoChain'
import { raiseUndoRunning, type ChainStart, type UndoPort } from './undoRequests'
import { activityLink, useProposal, type ProposalFlow } from './useProposal'
import {
  chainQuestion,
  chainToast,
  LATER_NAMED,
  laterIds,
  NOT_UNDONE,
  refusalToast,
  undoneToast,
  undoReason,
  type ChainStop,
  type LaterChange,
} from './undoWords'

const PROPOSE = '/api/w/{ws}/ops/changes.propose_undo' as const
const LIST = '/api/w/{ws}/ops/changes.list' as const
const GET = '/api/w/{ws}/ops/changes.get' as const
const APPLY = '/api/w/{ws}/ops/changes.apply' as const
const VERSION = '/api/w/{ws}/ops/workspace.version' as const
/** The most pages the chain reads to find the picked change (the trail keeps at most 1,000 changes, S0244: one page
 * of 1,000 holds them all). */
const CHAIN_PAGES = 5

/** How one step of the chain ended: undone; stopped (and why); or the workspace was closed before its apply was sent
 * (`left`: nothing was sent for it). */
type StepEnd =
  { readonly kind: 'undone' } | { readonly kind: 'stop'; readonly stop: ChainStop } | { readonly kind: 'left' }

export interface UndoFlow {
  readonly flow: ProposalFlow
  /** The change the plan on screen undoes (the preview's line). */
  readonly undoing: Readonly<ShallowRef<UndoProposal['undoing'] | null>>
  readonly port: UndoPort
}

export function useUndo(ws: string): UndoFlow {
  const api = useApi()
  const client = useQueryClient()
  const confirm = useConfirm()
  const zone = useTimeZone()()
  const undoing = shallowRef<UndoProposal['undoing'] | null>(null)
  /** The change asked for, and its plan before the flow takes it (handed over once). */
  let target: string | null = null
  let first: UndoProposal | null = null
  const router = inject(routerKey, null)
  /** The host left (a switch or a quit closed the workspace): a chain stops after the step in flight and still tells
   * what it did (S0280 fix round 1, F1); a single undo's apply in flight is told by `useProposal`'s caller-gone path. */
  const left = shallowRef(false)
  const gone = () => left.value
  onScopeDispose(() => {
    left.value = true
  })

  const proposeUndo = async (changeId: string): Promise<UndoProposal> =>
    (await api.post(PROPOSE, { path: { ws } }, { change_id: changeId })).data

  const flow = useProposal(ws, {
    kind: 'undo',
    propose: async () => {
      const plan = first
      if (plan !== null) {
        first = null
        return plan
      }
      if (target === null) throw new Error('useUndo: no change to undo')
      const again = await proposeUndo(target)
      undoing.value = again.undoing
      return again
    },
    undoneToast: (p) => undoneToast(p, undoing.value?.summary ?? p.summary),
  })

  /** The flow is idle again (its dialog closed, or a direct undo told), or the host left and no call is in flight (the
   * flow's actor then stops where it is: its outcome, if any, was told). */
  const ended = () =>
    new Promise<void>((resolve) => {
      const stop = watch(
        () => [flow.state.value.tag, left.value, flow.calling.value] as const,
        ([tag, out, calling]) => {
          // `calling` is useProposal's own (V1: one definition of a call in flight, never a second one here)
          if (tag !== 'idle' && !(out && !calling)) return
          queueMicrotask(() => {
            stop()
          })
          resolve()
        },
        { immediate: true },
      )
    })

  /** The later changes a refusal names (D4), newest first; those past `LATER_NAMED` are only counted. */
  async function laterOf(error: AppError): Promise<LaterChange[]> {
    const ids = laterIds(error)
    return Promise.all(
      ids.map(async (id, i): Promise<LaterChange> => {
        if (i >= LATER_NAMED) return { id, named: null }
        try {
          const answer = await client.query({
            ...readQuery(api, GET, { path: { ws }, query: { change_id: id } }),
            meta: { errors: 'state' as const },
          })
          const c = answer.change
          if (c === null) return { id, named: null }
          return {
            id,
            named: { summary: c.summary, who: partyName(c.proposer), when: localMinute(c.at, zone) ?? c.at },
          }
        } catch {
          return { id, named: null }
        }
      }),
    )
  }

  async function tellRefusal(error: AppError | null): Promise<void> {
    const later = error === null ? [] : await laterOf(error)
    if (gone()) return
    const newest = later[0]?.id
    showToast({
      tone: 'error',
      ...refusalToast(error, later),
      ...(error === null ? {} : { facts: { code: error.code, reference: error.correlationId } }),
      ...(newest === undefined || router === null
        ? {}
        : {
            action: {
              label: 'Open the later change',
              run: () => {
                void router.push(changeRoute(ws, newest))
              },
            },
          }),
    })
  }

  async function undo(changeId: string): Promise<void> {
    const lower = raiseUndoRunning(ws)
    try {
      target = changeId
      let plan: UndoProposal
      try {
        plan = await proposeUndo(changeId)
      } catch (e: unknown) {
        await tellRefusal(e instanceof AppError ? e : null)
        return
      }
      if (gone()) return // nothing was sent but the propose, which writes nothing
      undoing.value = plan.undoing
      first = plan
      flow.save()
      await ended()
    } finally {
      lower()
    }
  }

  /** One step of the chain (S0280 fix round 3, "B: Simplify chain"): propose; a plan that needs a look is let go
   * (nothing sent: it stops before it); else the chain applies it itself, with no warning accepted, and reads the
   * answer by `applyOutcome`. Never the flow, never a dialog. */
  async function chainStep(item: ChainItem): Promise<StepEnd> {
    let plan: UndoProposal
    try {
      plan = await proposeUndo(item.changeId)
    } catch (e: unknown) {
      return { kind: 'stop', stop: { kind: 'refused', summary: item.summary, error: e instanceof AppError ? e : null } }
    }
    if (decideUndo(plan).kind !== 'direct')
      return { kind: 'stop', stop: { kind: 'look', changeId: item.changeId, summary: item.summary } }
    if (gone()) return { kind: 'left' }
    let outcome: ApplyOutcome
    try {
      const answer = await api.post(
        APPLY,
        { path: { ws } },
        { plan_id: plan.plan_id, preview_hash: plan.preview_hash, acknowledged_error_keys: [] },
      )
      outcome = outcomeOfAnswer((answer as { data?: unknown } | null)?.data)
    } catch (e: unknown) {
      outcome = outcomeOfError(e)
    }
    switch (outcome.kind) {
      case 'saved':
        return { kind: 'undone' }
      case 'not-saved':
        return { kind: 'stop', stop: { kind: 'refused', summary: item.summary, error: outcome.error } }
      case 'stale':
        return { kind: 'stop', stop: { kind: 'stale', summary: item.summary, error: outcome.error } }
      case 'unknown':
        return { kind: 'stop', stop: { kind: 'unknown', summary: item.summary, undoId: outcome.changeId } }
    }
  }

  /** Every change of the app's key, newest first, down to the picked one (or every page, at most `CHAIN_PAGES`). */
  async function agentRows(start: ChainStart): Promise<ActivityRow[]> {
    const rows: ActivityRow[] = []
    let cursor: string | null = null
    for (let page = 0; page < CHAIN_PAGES; page += 1) {
      const params: ReadParams<typeof LIST> = {
        path: { ws },
        query: { key: start.key, kind: 'agent', limit: 1000, ...(cursor === null ? {} : { cursor }) },
      }
      const answer = (await api.get(LIST, params)).data
      rows.push(...answer.items)
      cursor = answer.next_cursor
      if (cursor === null || answer.items.some((r) => r.change?.change_id === start.changeId)) break
    }
    return rows
  }

  async function chain(start: ChainStart): Promise<void> {
    const lower = raiseUndoRunning(ws)
    try {
      let rows: ActivityRow[]
      try {
        rows = await agentRows(start)
      } catch (e: unknown) {
        await tellRefusal(e instanceof AppError ? e : null)
        return
      }
      // the workspace was closed while the list was read: nothing was done, and no question is asked for it
      if (gone()) return
      const plan = chainOf(rows, start.changeId, start.key)
      if (!plan.found) {
        showToast({
          tone: 'error',
          title: NOT_UNDONE,
          body: 'Finzytrack could not find this change in its activity list. Open Activity again, then try again.',
        })
        return
      }
      const total = plan.steps.length
      const blocked =
        plan.blocked === null
          ? null
          : { summary: plan.blocked.summary, reason: undoReason(plan.blocked.refused, plan.blocked.undoneBy) }
      if (total === 0) {
        showToast(
          blocked === null
            ? {
                tone: 'info',
                title: `Nothing to undo: every change by ${start.label} from this one on is undone or was not saved.`,
              }
            : {
                tone: 'error',
                title: NOT_UNDONE,
                body:
                  plan.blocked?.changeId === start.changeId
                    ? `This change cannot be undone now. ${blocked.reason}`
                    : `“${blocked.summary}”, a later change by ${start.label}, cannot be undone now, so the ` +
                      `chain stops before it and nothing was undone. ${blocked.reason}`,
              },
        )
        return
      }
      const yes = await confirm(chainQuestion(total, start.label, blocked))
      if (!yes || gone()) return
      let done = 0
      let sent = false
      let stop: ChainStop = blocked === null ? { kind: 'done' } : { kind: 'blocked', ...blocked }
      for (const item of plan.steps) {
        if (gone()) {
          stop = { kind: 'left' }
          break
        }
        const end = await chainStep(item)
        if (end.kind === 'left') {
          stop = { kind: 'left' }
          break
        }
        if (end.kind === 'stop') {
          if (end.stop.kind === 'unknown') sent = true
          // the step's own outcome is told before a close (a Cannot tell is never hidden behind "closed")
          stop = end.stop
          break
        }
        done += 1
        sent = true
        // F1: the workspace was closed meanwhile: the step in flight is counted once settled, then nothing more
        if (gone()) {
          stop = { kind: 'left' }
          break
        }
      }
      // the screens read again when an undo may have written (the apply's answer tells the tracker nothing new)
      if (sent) api.get(VERSION, { path: { ws } }).catch(() => undefined)
      // told even after the workspace was closed (F1), as a single undo's outcome is (useProposal's caller-gone toast)
      const { link, ...toast } = chainToast(done, total, start.label, stop)
      showToast({
        ...toast,
        ...(link === undefined || router === null
          ? {}
          : {
              action: {
                label: link.label,
                run: () => {
                  void router.push(activityLink(ws, link.changeId))
                },
              },
            }),
      })
    } finally {
      lower()
    }
  }

  return {
    flow,
    undoing,
    port: {
      ws,
      undo: (id) => {
        void undo(id)
      },
      chain: (start) => {
        void chain(start)
      },
    },
  }
}
