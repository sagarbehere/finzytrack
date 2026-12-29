// The band's and the bell's reads (S0257; S-U2 B.4 `useActivityAlerts.ts`, Part A "The band and the bell"; B.5 row
// "Band and bell"): the open workspace's changes the server flags and no person reviewed, from one bounded
// `changes.list` read (`BAND_FILTER`: `flagged`, `reviewed: false`, the very filter the bell's Review opens Activity
// with; no `kind`, S1015 (C-16): a change not reviewed was not saved by the window, so this is every AI's, an agent's
// or the AI Assistant's; one page of at most 1,000 changes, counted by the server's `total_changes`, S1015 (C-15): the
// trail keeps flagged changes past its bound, S0317), and, when exactly one is told, its record's broken balances
// (`changes.get`). The window judges none of them (S1015, the broad review's R-1/C-1: `alerts.ts`).
// - **Never from a failed read:** while the list read has failed (even with an older answer held), the view is empty:
//   the band withdraws its line and the bell gets nothing (S-U2: "if the read that would show it fails, the band and
//   bell show nothing from an older read"). A failed record read only leaves the balances out of the one line.
// - **But the failure is said** (S1027, the UX red team's UX-2; owner, 2026-12-19: "Neutral line"): `failed` is true
//   while the list read has failed, until a read answers (a retry that still fails keeps it); the shell then shows one
//   neutral line, "Couldn’t check for AI changes that need a look.", with Retry (`retry`: the list read again), so a
//   failed check never reads as "nothing wrong" (INV-22).
// - **When it reads again:** the list is a ledger query that declares the first-page rule (`refresh: 'first-page'`), so
//   a new ledger version reads it after the version tracker's 1 s trailing pause, as the Activity list (T6: a burst of
//   agent saves gives one read); a mark invalidates it at once (`useMarkReviewed.ts`). Both reads report their errors as
//   state (`errors: 'state'`): the band says nothing rather than a toast.
// The shell turns the view into the notices (`app/shell/ActivityAlerts.vue`): `features` may not reach the shell.
import { useQuery } from '@tanstack/vue-query'
import { computed, type ComputedRef } from 'vue'

import { readQuery, useApi } from '../../api/client'
import { useTimeZone } from '../../components/app/timeZone'
import { alertView, flaggedChanges, type AlertView, type Flagged } from './alerts'

const LIST = '/api/w/{ws}/ops/changes.list' as const
const GET = '/api/w/{ws}/ops/changes.get' as const
/** The most changes one read lists (the operation's own limit): the bell gets an entry for each; the band counts the
 * server's total (S1015, C-15: flagged changes are kept past the trail's bound). */
const READ_LIMIT = 1000

/** The band's filter (S1015): the changes the server flags and no person reviewed. */
const BAND_FILTER = { flagged: true, reviewed: false } as const

/** Where the band's Review goes for several changes: Activity filtered by the band's own filter, so it lists exactly
 * the changes the band counts (for one change, its own page: S0263, BL-0448). */
export const REVIEW_QUERY = {
  flagged: String(BAND_FILTER.flagged),
  reviewed: String(BAND_FILTER.reviewed),
} as const

/** The band's and the bell's view, whether the read behind it has failed, and a way to read it again. */
export interface ActivityAlerts {
  readonly view: ComputedRef<AlertView>
  /** The list read has failed and no read has answered since (S1027, UX-2). */
  readonly failed: ComputedRef<boolean>
  /** Reads the list again (the failure line's Retry). */
  retry(): void
}

export function useActivityAlerts(ws: string): ActivityAlerts {
  const api = useApi()
  const zone = useTimeZone()()
  const list = useQuery({
    ...readQuery(api, LIST, {
      path: { ws },
      query: { ...BAND_FILTER, limit: READ_LIMIT },
    }),
    meta: { errors: 'state' as const, refresh: 'first-page' as const },
  })
  const flagged = computed((): Flagged => {
    if (list.error.value !== null || list.data.value === undefined) return { changes: [], total: 0 }
    return flaggedChanges(list.data.value)
  })
  const only = computed(() => {
    const { changes, total } = flagged.value
    return total === 1 ? (changes[0]?.change_id ?? null) : null
  })
  const record = useQuery(
    computed(() => ({
      ...readQuery(api, GET, { path: { ws }, query: { change_id: only.value ?? '' } }),
      enabled: only.value !== null,
      meta: { errors: 'state' as const },
    })),
  )
  const view = computed(() => {
    const id = only.value
    const answer = record.data.value
    const breaks =
      id !== null && record.error.value === null && answer?.change_id === id
        ? (answer.change?.breaks_reconciled ?? null)
        : null
    return alertView(flagged.value, zone, breaks)
  })
  return {
    view,
    failed: computed(() => list.error.value !== null),
    retry: () => {
      void list.refetch()
    },
  }
}
