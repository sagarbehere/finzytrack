// The Activity page's marks (S0257; S-U2 Part A "The Activity page" Actions, D1, D2; B.2 item 3; B.4 "A mark or a
// set-aside (no ledger change) invalidates the activity keys itself"): one change by id (⌥R, the menu), or Mark all by
// the list's filters (`review.ts` builds the body and says the outcome).
// - **One at a time.** A press while a mark runs, or while the list Mark all changed is being read again, sends nothing
//   (`busy`) and says so in the live line ("Still marking. Try again in a moment."; fix round 1, RT F1, F3): the rows
//   on screen then still show what was read before the mark, so a second Mark all would mark from stale rows.
// - **After one change is marked** (the server's `marked`), the page shows it reviewed from the answer's time
//   (`marks`: the pill goes, focus stays, ⌥N skips it) until a list read started after that time says otherwise; the
//   list on screen is not read again for it (a re-read would cut the person's scrolled pages). Every other
//   `changes.list` read of the workspace (the band's, other filters') is invalidated: those on screen read at once. The
//   list on screen reads its first page again when it is next shown after it leaves the screen (another filter, or
//   leaving the page; `leave`; fix round 1, verifier F1), never while it is shown.
// - **After Mark all**, the list on screen is cut to its first page and read again (`readFirstPageAgain`, the version
//   tracker's rule: never every held page), and the other reads invalidated.
// - **An answer after the page left** (another page, or a workspace switch: S0198's rule, no toast outlives the place
//   it was about; fix round 1, RT F2) says nothing: the server's marks stand, and the list shows them when next read.
// - **A refusal** (`CHANGE_NOT_FOUND`, `TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED`) goes to the app's error path with
//   the registry's words, and nothing is shown as marked. A mark is one-way and repeatable, so Try again is safe.
import { hashKey, useMutation, useQueryClient } from '@tanstack/vue-query'
import { computed, onScopeDispose, shallowRef, type ComputedRef, type Ref } from 'vue'

import { useApi } from '../../api/client'
import { operationKeys, type QueryKey } from '../../api/keys'
import { readFirstPageAgain } from '../../api/pages'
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
  /** The list `key` leaves the screen (another filter, or the page's end): if a mark here changed it, it reads its
   * first page again when next shown. */
  leave(key: QueryKey): void
}

type Request = { kind: 'one'; changeId: string } | { kind: 'all'; body: MarkAllBody }

/** The marks of workspace `ws`'s Activity page, whose list is the query `listKey`. */
export function useMarkReviewed(ws: string, listKey: Readonly<Ref<QueryKey>>): MarkReviewed {
  const api = useApi()
  const client = useQueryClient()
  const marks = shallowRef<ReadonlyMap<string, number>>(new Map())
  const live = shallowRef('')
  const rereading = shallowRef(false)
  let alive = true
  onScopeDispose(() => {
    alive = false
  })

  function readAgain(all: boolean): void {
    const own = hashKey(listKey.value)
    void client.invalidateQueries({
      queryKey: [...operationKeys(LIST, ws)],
      predicate: (q) => q.queryHash !== own,
    })
    if (!all) return
    const query = client.getQueryCache().find({ queryKey: listKey.value, exact: true })
    if (query === undefined) return
    rereading.value = true
    void readFirstPageAgain(client, query).finally(() => {
      rereading.value = false
    })
  }

  const op = useMutation({
    mutationFn: (r: Request) =>
      api.post(MARK, { path: { ws } }, r.kind === 'one' ? { change_ids: [r.changeId] } : { ...r.body }),
    onSuccess: (answer: { data: MarkedReviewed }, r: Request) => {
      if (!alive) return
      if (r.kind === 'one') {
        const said = markOneOutcome(answer.data)
        if (answer.data.marked > 0) marks.value = new Map([...marks.value, [r.changeId, nowMs()]])
        live.value = said.live ?? ''
        if (said.toast !== null) showToast(said.toast)
        readAgain(false)
        return
      }
      showToast(markAllOutcome(answer.data))
      readAgain(true)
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
      start({ kind: 'one', changeId })
    },
    markAll(body) {
      start({ kind: 'all', body })
    },
    leave(key) {
      if (marks.value.size === 0) return
      const query = client.getQueryCache().find({ queryKey: key, exact: true })
      if (query !== undefined) void readFirstPageAgain(client, query, { now: false })
    },
  }
}
