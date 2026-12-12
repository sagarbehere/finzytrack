// The Activity page's marks (S0257; S-U2 Part A "The Activity page" Actions, D1, D2; B.2 item 3; B.4 "A mark or a
// set-aside (no ledger change) invalidates the activity keys itself"): one change by id (⌥R, the menu), or Mark all by
// the list's filters (`review.ts` builds the body and says the outcome).
// - **One at a time.** A press while a mark runs, or while the list Mark all changed is being read again, sends nothing
//   (`busy`) and says so in the live line ("Still marking. Try again in a moment."; fix round 1, RT F1, F3): the rows
//   on screen then still show what was read before the mark, so a second Mark all would mark from stale rows.
// - **After any mark answer** (fix rounds 2 and 3; owner, 2026-12-07: "Small fix round (Recommended)", then "One last
//   small fix (Recommended)"), whether or not the page is still there: every `changes.list` read of the workspace
//   still running is cancelled first (it may have seen the trail before the mark), then every one is out of date. A
//   list cancelled while on screen, and the band's read, read again at once; after Mark all every list on screen does;
//   after one change the paged list on screen does not (the pill goes, the row and focus stay); the rest read when
//   next shown.
// - **After one change is marked** (the server's `marked`), the page also shows it reviewed from the answer's time
//   (`marks`: the pill goes at once, focus stays, ⌥N skips it) until a list read started after that time says so too.
// - **An answer after the page left** (another page, or a workspace switch: S0198's rule, no toast outlives the place
//   it was about; fix round 1, RT F2) says nothing: no toast, no live line. Its reads are still marked out of date.
// - **A refusal** (`CHANGE_NOT_FOUND`, `TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED`) goes to the app's error path with
//   the registry's words, and nothing is shown as marked. A mark is one-way and repeatable, so Try again is safe.
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { computed, onScopeDispose, shallowRef, type ComputedRef, type Ref } from 'vue'

import { useApi } from '../../api/client'
import { operationKeys } from '../../api/keys'
import { newRequestId } from '../../api/requestId'
import type { MarkedReviewed } from '../../api/schemas'
import { showToast } from '../../components/app/useToasts'
import { nowMs } from '../../platform/clock'
import { markAllOutcome, markOneOutcome, type MarkAllBody } from './review'

const MARK = '/api/w/{ws}/ops/changes.mark_reviewed' as const
const LIST = '/api/w/{ws}/ops/changes.list' as const
/** What a press says while a mark runs (RT F3). */
const STILL_MARKING = 'Still marking. Try again in a moment.'

export interface MarkReviewed {
  /** A mark is running, or the list Mark all changed is being read again. */
  readonly busy: ComputedRef<boolean>
  /** Change id → when its mark was answered (`nowMs`), for the changes this page marked. */
  readonly marks: Readonly<Ref<ReadonlyMap<string, number>>>
  /** The live line ("Marked as reviewed."), read by screen readers. */
  readonly live: Readonly<Ref<string>>
  /** Whether a mark runs now; if so the live line says so (a press then sends nothing). */
  refusedBusy(): boolean
  markOne(changeId: string): void
  markAll(body: MarkAllBody): void
}

/** One press: what it marks, and its `request_id` (made once per press, so a repeat is answered alike). */
type Request = ({ kind: 'one'; changeId: string } | { kind: 'all'; body: MarkAllBody }) & { requestId: string }

/** The marks of workspace `ws`'s Activity page. */
export function useMarkReviewed(ws: string): MarkReviewed {
  const api = useApi()
  const client = useQueryClient()
  const marks = shallowRef<ReadonlyMap<string, number>>(new Map())
  const live = shallowRef('')
  const rereading = shallowRef(false)
  let alive = true
  onScopeDispose(() => {
    alive = false
  })

  /** After a mark: every `changes.list` read of the workspace is out of date. A read still running is cancelled first
   * (it may have seen the trail before the mark; joining it would keep its rows as fresh: fix round 3, verifier R3 F1),
   * and read again if it is on screen; the band's read (one page, not a paged list) is read again at once. After one
   * change (`all` false) the paged list on screen is not read again: its pill goes from the page's own record and
   * focus stays (fix round 3, F2; owner, 2026-12-07: "One last small fix (Recommended)"); it reads when next shown.
   * After Mark all every read on screen reads again, and `busy` lasts until they have answered. */
  function readAgain(all: boolean): void {
    const lists = { queryKey: [...operationKeys(LIST, ws)] }
    const running = new Set(
      client
        .getQueryCache()
        .findAll({ ...lists, fetchStatus: 'fetching' })
        .map((q) => q.queryHash),
    )
    const done = (async () => {
      await client.cancelQueries(lists)
      if (all) {
        await client.invalidateQueries(lists)
        return
      }
      await client.invalidateQueries({ ...lists, refetchType: 'none' })
      await client.refetchQueries({
        ...lists,
        type: 'active',
        // a paged list's key ends with 'pages' (`api/pages.ts`); the band's read is one answer
        predicate: (q) => running.has(q.queryHash) || q.queryKey.at(-1) !== 'pages',
      })
    })()
    if (!all) {
      void done
      return
    }
    rereading.value = true
    void done.finally(() => {
      rereading.value = false
    })
  }

  const op = useMutation({
    mutationFn: (r: Request) =>
      api.post(
        MARK,
        { path: { ws } },
        r.kind === 'one'
          ? { request_id: r.requestId, change_ids: [r.changeId] }
          : { request_id: r.requestId, ...r.body },
      ),
    onSuccess: (answer: { data: MarkedReviewed }, r: Request) => {
      readAgain(r.kind === 'all')
      if (!alive) return
      if (r.kind === 'one') {
        const said = markOneOutcome(answer.data)
        if (answer.data.marked > 0) marks.value = new Map([...marks.value, [r.changeId, nowMs()]])
        live.value = said.live ?? ''
        if (said.toast !== null) showToast(said.toast)
        return
      }
      showToast(markAllOutcome(answer.data))
    },
  })
  const busy = computed(() => op.isPending.value || rereading.value)

  function refusedBusy(): boolean {
    if (!busy.value) return false
    live.value = STILL_MARKING
    return true
  }
  function start(r: Request): void {
    if (refusedBusy()) return
    live.value = ''
    op.mutate(r)
  }

  return {
    busy,
    marks,
    live,
    refusedBusy,
    markOne(changeId) {
      start({ kind: 'one', changeId, requestId: newRequestId() })
    },
    markAll(body) {
      start({ kind: 'all', body, requestId: newRequestId() })
    },
  }
}
