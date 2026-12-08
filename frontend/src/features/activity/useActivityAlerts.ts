// The band's and the bell's reads (S0257; S-U2 B.4 `useActivityAlerts.ts`, Part A "The band and the bell"; B.5 row
// "Band and bell"): the open workspace's agent changes that broke a reconciled balance and are not reviewed, from one
// bounded `changes.list` read (`kind: agent`, `flagged`, `reviewed: false`, one page of at most 1,000 changes: the
// trail keeps at most 1,000, INV-10), and, when exactly one is told, its record's broken balances (`changes.get`).
// - **Never from a failed read:** while the list read has failed (even with an older answer held), the view is empty:
//   the band withdraws its line and the bell gets nothing (S-U2: "if the read that would show it fails, the band and
//   bell show nothing from an older read"). A failed record read only leaves the balances out of the one line.
// - **When it reads again:** the list is a ledger query that declares the first-page rule (`refresh: 'first-page'`), so
//   a new ledger version reads it after the version tracker's 1 s trailing pause, as the Activity list (T6: a burst of
//   agent saves gives one read); a mark invalidates it at once (`useMarkReviewed.ts`). Both reads report their errors as
//   state (`errors: 'state'`): the band says nothing rather than a toast.
// The shell turns the view into the notices (`app/shell/ActivityAlerts.vue`): `features` may not reach the shell.
import { useQuery } from '@tanstack/vue-query'
import { computed, type ComputedRef } from 'vue'

import { readQuery, useApi } from '../../api/client'
import { systemTimeZone } from '../../platform/timeZone'
import { alertView, flaggedAgentChanges, type AlertView } from './alerts'

const LIST = '/api/w/{ws}/ops/changes.list' as const
const GET = '/api/w/{ws}/ops/changes.get' as const
/** The most changes one read lists (the trail keeps at most 1,000; the operation's own limit). */
const READ_LIMIT = 1000

/** Where the band's Review goes for several changes: Activity filtered to the changes that broke a reconciled balance
 * and are not reviewed (for one change, its own page: S0263, BL-0448). */
export const REVIEW_QUERY = { flagged: 'true', reviewed: 'false' } as const

export function useActivityAlerts(ws: string): ComputedRef<AlertView> {
  const api = useApi()
  const zone = systemTimeZone()
  const list = useQuery({
    ...readQuery(api, LIST, {
      path: { ws },
      query: { kind: 'agent', flagged: true, reviewed: false, limit: READ_LIMIT },
    }),
    meta: { errors: 'state' as const, refresh: 'first-page' as const },
  })
  const changes = computed(() => {
    if (list.error.value !== null || list.data.value === undefined) return []
    return flaggedAgentChanges(list.data.value.items)
  })
  const only = computed(() => (changes.value.length === 1 ? (changes.value[0]?.change_id ?? null) : null))
  const record = useQuery(
    computed(() => ({
      ...readQuery(api, GET, { path: { ws }, query: { change_id: only.value ?? '' } }),
      enabled: only.value !== null,
      meta: { errors: 'state' as const },
    })),
  )
  return computed(() => {
    const id = only.value
    const answer = record.data.value
    const breaks =
      id !== null && record.error.value === null && answer?.change_id === id
        ? (answer.change?.breaks_reconciled ?? null)
        : null
    return alertView(changes.value, zone, breaks)
  })
}
