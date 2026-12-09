// Undo in the window (S0280, S-U2 U2-10; B.4 `features/changes/useUndo.ts`; Part A "Undo"): the one undo flow of a
// workspace, run by the shell's `UndoHost` (one per open workspace). Every way in reaches it through `undoRequests.ts`.
// - **One change** (`undo`): `changes.propose_undo {change_id}` first, here, so a refusal before any dialog is told in
//   Undo's words: "Not undone." with the registry's reason, the later changes by name, newest first, for
//   `CHANGE_TOUCHED_LATER` (D4). A propose writes nothing, so every refusal there is "Not undone". The plan then goes to
//   the flow (`useProposal`'s undo kind: the machine unchanged): at once when it adds no warning (`decideUndo`), else
//   the Undo preview; "Undone." with the plan's counts, "Not undone." only when proven, else Cannot tell (INV-22).
//   Preview again proposes anew for the same change.
// - **In flight** (T9; S0276 Q1): one undo at a time; `running` is true from the press until the flow is idle again,
//   and every Undo is disabled meanwhile, so a second press never proposes a second undo. An agent's undo in flight is
//   learnt only from the server (`CHANGE_NOT_SETTLED`, agents cannot apply before U2-11).
// - **The chain** (`chain`; D8): one `changes.list` read by the agent's name (`kind: agent`, every page down to the
//   picked change); `chainOf` picks the changes, newest first; a question first (INV-16: Cancel focused, "Undo 4
//   changes"); then one undo at a time, each its own change in Activity, with no toast per step; it stops at the first
//   that opens the preview (the person decides that one there), is refused, or ends otherwise; one summary toast.
// - **The workspace**: the host is keyed by the open workspace, so a switch disposes this scope: a chain stops after
//   the step in flight, and an apply in flight is told as a toast (useProposal's caller-gone path).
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
import { systemTimeZone } from '../../platform/timeZone'
import type { ApplyOutcome } from './applyOutcome'
import { chainOf } from './undoChain'
import type { ChainStart, UndoPort } from './undoRequests'
import { useProposal, type ProposalFlow } from './useProposal'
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
/** The most pages the chain reads to find the picked change (the trail keeps at most 1,000 changes, S0244: one page
 * of 1,000 holds them all). */
const CHAIN_PAGES = 5

/** How one undo ended. */
type StepEnd =
  | { readonly kind: 'undone' }
  | { readonly kind: 'refused'; readonly error: AppError | null }
  /** The preview opened; `undone`: the person undid it there. */
  | { readonly kind: 'looked'; readonly undone: boolean }
  | { readonly kind: 'other' }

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
  const zone = systemTimeZone()
  const running = shallowRef(false)
  const undoing = shallowRef<UndoProposal['undoing'] | null>(null)
  /** The change asked for, and its plan before the flow takes it (handed over once). */
  let target: string | null = null
  let first: UndoProposal | null = null
  /** Inside a chain: no toast per step. */
  let quiet = false
  /** What the flow told of the step in flight: its outcome, and whether the preview opened. */
  const heard: { last: ApplyOutcome | null; looked: boolean } = { last: null, looked: false }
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
    undoneToast: (p) => (quiet ? null : undoneToast(p, undoing.value?.summary ?? p.summary)),
    settled: (o) => {
      heard.last = o
    },
  })
  watch(
    () => flow.state.value.tag,
    (tag) => {
      if (tag === 'reviewing') heard.looked = true
    },
  )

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

  async function step(changeId: string): Promise<StepEnd> {
    target = changeId
    heard.last = null
    heard.looked = false
    let plan: UndoProposal
    try {
      plan = await proposeUndo(changeId)
    } catch (e: unknown) {
      return { kind: 'refused', error: e instanceof AppError ? e : null }
    }
    if (gone()) return { kind: 'other' }
    undoing.value = plan.undoing
    first = plan
    flow.save()
    await ended()
    const told = (): typeof heard => heard // read after the wait (the flow wrote it meanwhile)
    const undone = told().last?.kind === 'saved'
    if (told().looked) return { kind: 'looked', undone }
    return undone ? { kind: 'undone' } : { kind: 'other' }
  }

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
    running.value = true
    try {
      const end = await step(changeId)
      if (end.kind === 'refused') await tellRefusal(end.error)
    } finally {
      running.value = false
    }
  }

  /** Every change of the agent's, newest first, down to the picked one (or every page, at most `CHAIN_PAGES`). */
  async function agentRows(start: ChainStart): Promise<ActivityRow[]> {
    const rows: ActivityRow[] = []
    let cursor: string | null = null
    for (let page = 0; page < CHAIN_PAGES; page += 1) {
      const params: ReadParams<typeof LIST> = {
        path: { ws },
        query: { client: start.client, kind: 'agent', limit: 1000, ...(cursor === null ? {} : { cursor }) },
      }
      const answer = (await api.get(LIST, params)).data
      rows.push(...answer.items)
      cursor = answer.next_cursor
      if (cursor === null || answer.items.some((r) => r.change?.change_id === start.changeId)) break
    }
    return rows
  }

  async function chain(start: ChainStart): Promise<void> {
    running.value = true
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
      const plan = chainOf(rows, start.changeId, start.client)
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
        plan.blocked === null ? null : { summary: plan.blocked.summary, reason: undoReason(plan.blocked.refused) }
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
      quiet = true
      let done = 0
      let stop: ChainStop = blocked === null ? { kind: 'done' } : { kind: 'blocked', ...blocked }
      for (const [i, item] of plan.steps.entries()) {
        if (gone()) {
          stop = { kind: 'left' }
          break
        }
        const end = await step(item.changeId)
        if (end.kind === 'undone' || (end.kind === 'looked' && end.undone)) done += 1
        // F1: the workspace was closed meanwhile: the step in flight is counted once settled, then nothing more
        if (gone()) {
          stop = { kind: 'left' }
          break
        }
        if (end.kind === 'undone') continue
        if (end.kind === 'refused') stop = { kind: 'refused', summary: item.summary, error: end.error }
        else if (end.kind === 'looked') {
          // the last one, undone after its look: the chain is whole (or it ends at the change it could not undo)
          if (!(end.undone && i === total - 1)) stop = { kind: 'looked', summary: item.summary, undone: end.undone }
        } else stop = { kind: 'stopped', summary: item.summary }
        break
      }
      // told even after the workspace was closed (F1), as a single undo's outcome is (useProposal's caller-gone toast)
      showToast(chainToast(done, total, start.label, stop))
    } finally {
      quiet = false
      running.value = false
    }
  }

  return {
    flow,
    undoing,
    port: {
      ws,
      running,
      undo: (id) => {
        void undo(id)
      },
      chain: (start) => {
        void chain(start)
      },
    },
  }
}
