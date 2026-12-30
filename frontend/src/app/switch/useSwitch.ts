// The switch's state for the shell (CAP-WS-SWITCH; S0195): `GET /api/switch` through Vue Query (ADR-0037), read at
// start and asked again every SWITCH_POLL_MS while a switch is under way, and the presses (`POST
// /api/workspaces/{key}/open` as Retry, Back or a blocked screen's action; Stay; Cancel), whose answers are the state
// after them. A press is sent once: while one is in flight another is not sent, and nothing re-sends a press by itself
// (S0191: a changed confirmation is shown again, never re-sent). A refused press is shown in the error's own words
// (`refusal`); `CONFIRMATION_CHANGED` also reads the screens again, so they show the new offers.
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, ref, shallowRef, watch, type ComputedRef, type Ref } from 'vue'

import { useAfterWrite } from '../../api/afterWrite'
import { readQuery, useApi } from '../../api/client'
import { AppError, clientError } from '../../api/errors'
import { queryKey } from '../../api/keys'
import type { OpenRequest, SwitchData } from '../../api/schemas'
import { fencedRead } from '../fencedRead'
import { useNotices } from '../notices'
import { switchPollMs, switchShell, type Strip, type SwitchShell } from './view'

const OPEN = '/api/workspaces/{key}/open' as const

export interface UseSwitch {
  readonly shell: ComputedRef<SwitchShell>
  /** The switch has answered once (until then the shell does not know whether a switch runs; V2). */
  readonly known: ComputedRef<boolean>
  /** The read failed before any answer, in the error's words. */
  readonly failure: ComputedRef<string | null>
  /** Read the switch again (after a failed first read). */
  refetch(): void
  /** The last refused press, in the error's words; cleared by the next press or a new switch. */
  readonly refusal: Readonly<Ref<Strip | null>>
  /** Start a switch to `key` (Retry, Back, a blocked screen's offer, a row of the switcher list). `refused`: where a
   * refused press is shown instead of `refusal` (S0196: the switcher list shows its own, in the list). */
  open(key: string, body: OpenRequest, refused?: (strip: Strip) => void): void
  stay(): void
  cancel(): void
  /** Stay on a "needs the user" end: nothing changes on the server; the open workspace shows again. */
  acknowledge(): void
}

export function useSwitch(): UseSwitch {
  const api = useApi()
  const afterWrite = useAfterWrite()
  const client = useQueryClient()
  const notices = useNotices()
  const read = fencedRead(client, readQuery(api, '/api/switch', {}))
  const key = read.queryKey
  const query = useQuery({
    queryKey: key,
    queryFn: read.queryFn,
    refetchInterval: (q) => switchPollMs(q.state.data),
    meta: { errors: 'state' }, // a failed read keeps the last answer; the boot's screen tells an unreachable server
  })
  const acknowledged = ref(false)
  const refusal = shallowRef<Strip | null>(null)
  let pressing = false

  // The switch's notices go to the notice band as soon as it reports them, each once (a dismissed one stays dismissed
  // while the shell polls): the undone notices (`msg:recovery.undone`) and, beside an opened workspace, what a blocked
  // screen's action did (its outcome in the server's words). A new switch under way starts the count again, and
  // clears what the user acknowledged or was refused on the screen before it.
  let shown = 0
  let actedShown = false
  let underWay = false
  watch(
    () => query.data.value,
    (data) => {
      if (data === undefined) return
      const now = data.phase !== 'IDLE' && data.phase !== 'BROKEN'
      if (now && !underWay) {
        shown = 0
        actedShown = false
        acknowledged.value = false
        refusal.value = null
      }
      underWay = now
      for (; shown < data.notices.length; shown += 1) {
        const title = data.notices[shown]?.text ?? ''
        notices.show({ id: `switch-notice-${String(shown)}`, tone: 'info', rank: 'data', title, body: '' })
      }
      const acted = data.end?.outcome === 'OPENED' ? data.end.acted : null
      if (acted !== null && !actedShown) {
        actedShown = true
        notices.show({ id: 'switch-acted', tone: 'info', rank: 'data', title: acted.text, body: acted.cause ?? '' })
      }
    },
    { immediate: true },
  )

  function press(call: () => Promise<{ data: SwitchData }>, refused?: (strip: Strip) => void): void {
    if (pressing) return
    pressing = true
    refusal.value = null
    acknowledged.value = false
    call()
      .then(({ data }) => {
        read.write(data) // a poll sent before this answer does not overwrite it (round 1, V1)
      })
      .catch((e: unknown) => {
        const error = e instanceof AppError ? e : clientError('CLIENT_UNEXPECTED') // the API layer throws only AppError
        const strip: Strip = { tone: 'error', title: error.message, body: error.nextStep }
        if (refused === undefined) refusal.value = strip
        else refused(strip)
        if (error.code === 'CONFIRMATION_CHANGED') {
          void client.invalidateQueries({ queryKey: key })
          void client.invalidateQueries({ queryKey: queryKey('/api/boot', {}) })
        }
      })
      .finally(() => {
        pressing = false
      })
  }

  return {
    shell: computed(() => switchShell(query.data.value, acknowledged.value)),
    known: computed(() => query.data.value !== undefined),
    failure: computed(() => (query.data.value === undefined ? (query.error.value?.message ?? null) : null)),
    refetch() {
      void query.refetch()
    },
    refusal,
    open(target, body, refused) {
      press(async () => {
        const answer = await api.post(OPEN, { path: { key: target } }, body)
        await afterWrite(OPEN, null) // a config write: the answer is the switch's state after it (S1057)
        return answer
      }, refused)
    },
    stay() {
      press(() => api.post('/api/switch/stay', {}, undefined))
    },
    cancel() {
      press(() => api.post('/api/switch/cancel', {}, undefined))
    },
    acknowledge() {
      acknowledged.value = true
    },
  }
}
