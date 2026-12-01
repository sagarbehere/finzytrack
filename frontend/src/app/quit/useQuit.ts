// The quit's state for the shell (S0195; C2; engine-jobs §9.3, failure-modes S7): `GET /api/app/quiesce` through Vue
// Query, read at start and asked again every QUIT_POLL_MS while the quit is finishing (`known` once it has answered,
// `failure` when the first read failed: the shell is not active until the quit is known); Quit anyway appears after the
// display delay (DISPLAY_DELAY_MS) and its confirmation shows the answer it was opened on, never a later one (`shown`),
// so the press carries the facts the user read. Its answer: DONE closes the dialog (the closing card shows; the
// shell's stop on DONE is BL-0095); FINISHING means those facts no longer hold: the dialog shows the server's new
// confirmation and waits for a new press, never re-sending; IDLE closes it. The quit is begun by the shell's close
// request (BL-0095), not from this page: the page shows a quit it finds.
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, onScopeDispose, ref, shallowRef, watch, type ComputedRef, type Ref } from 'vue'

import { readQuery, useApi } from '../../api/client'
import { AppError, clientError } from '../../api/errors'
import type { QuitData } from '../../api/schemas'
import { fencedRead } from '../fencedRead'
import type { Strip } from '../switch/view'
import { afterMessage } from '../../components/app/errorFacts'
import { DISPLAY_DELAY_MS } from '../../components/app/timing'
import { confirmedFacts, pressResult, quitPollMs, quitScreen, type QuitScreen } from './view'

export interface QuitDialog {
  /** The answer the confirmation shows (and the press confirms). */
  readonly shown: QuitData
  /** How many times the press was answered FINISHING (the confirmation shown before was no longer true): each new
   * value asks again, so the dialog moves focus back to Keep waiting even when the words are the same (V3). */
  readonly asked: number
  /** The press failed (no answer, or a refusal), in the error's words: it may or may not have run. */
  readonly refusal: Strip | null
}

export interface UseQuit {
  readonly screen: ComputedRef<QuitScreen>
  /** The quit has answered once (until then the shell does not know whether a quit runs). */
  readonly known: ComputedRef<boolean>
  /** The read failed before any answer, in the error's words. */
  readonly failure: ComputedRef<string | null>
  /** Read the quit again (after a failed first read). */
  refetch(): void
  /** Quit anyway is offered and the display delay has passed (C2). */
  readonly anyway: Readonly<Ref<boolean>>
  readonly dialog: Readonly<Ref<QuitDialog | null>>
  openDialog(): void
  keepWaiting(): void
  confirm(): void
}

export function useQuit(): UseQuit {
  const api = useApi()
  const client = useQueryClient()
  const read = fencedRead(client, readQuery(api, '/api/app/quiesce', {}))
  const key = read.queryKey
  const query = useQuery({
    queryKey: key,
    queryFn: read.queryFn,
    refetchInterval: (q) => quitPollMs(q.state.data),
    meta: { errors: 'state' }, // a failed read keeps the last answer
  })
  const screen = computed(() => quitScreen(query.data.value))
  const delayed = ref(false)
  const dialog = shallowRef<QuitDialog | null>(null)
  let timer: ReturnType<typeof setTimeout> | null = null
  let pressing = false

  const finishing = computed(() => screen.value.kind === 'finishing')
  watch(
    finishing,
    (now) => {
      if (timer !== null) clearTimeout(timer)
      timer = null
      delayed.value = false
      if (now)
        timer = setTimeout(() => {
          delayed.value = true
        }, DISPLAY_DELAY_MS)
      else dialog.value = null
    },
    { immediate: true },
  )
  onScopeDispose(() => {
    if (timer !== null) clearTimeout(timer)
  })

  return {
    screen,
    known: computed(() => query.data.value !== undefined),
    failure: computed(() => (query.data.value === undefined ? (query.error.value?.message ?? null) : null)),
    refetch() {
      void query.refetch()
    },
    anyway: computed(() => delayed.value && query.data.value?.quit_anyway === true),
    dialog,
    openDialog() {
      const data = query.data.value
      if (data?.phase === 'FINISHING' && data.quit_anyway) dialog.value = { shown: data, asked: 0, refusal: null }
    },
    keepWaiting() {
      dialog.value = null
    },
    confirm() {
      const open = dialog.value
      if (open === null || pressing) return
      pressing = true
      api
        .post('/api/app/quiesce/anyway', {}, confirmedFacts(open.shown))
        .then(({ data }) => {
          read.write(data) // a poll sent before this answer does not overwrite it (round 1, V1)
          dialog.value = pressResult(data) === 'again' ? { shown: data, asked: open.asked + 1, refusal: null } : null
        })
        .catch((e: unknown) => {
          // the press may or may not have run: say so in the error's words and read the quit again, never re-send
          const error = e instanceof AppError ? e : clientError('CLIENT_UNEXPECTED')
          if (dialog.value === open)
            dialog.value = {
              ...open,
              refusal: { tone: 'error', title: error.message, body: afterMessage(error.dataSafe, error.nextStep) },
            }
          void client.invalidateQueries({ queryKey: key })
        })
        .finally(() => {
          pressing = false
        })
    },
  }
}
