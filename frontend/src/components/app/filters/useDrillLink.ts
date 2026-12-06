// Drill-down links (S0227; A-transactions.md Part B, B.1.7; shared-layer §6 "Drill-down (D6)"; CAP-TXN-DEEPLINK): a
// figure anywhere becomes a link to Transactions with the figure's filters and a "From: <label>" chip, built through
// the Transactions URL contract (`domain/transactionFilters.ts`), so the link and the page never disagree. The period
// is "All" unless the figure gives one, so the link selects exactly what the figure summed, never the page's default
// last 90 days. The workspace is the current route's (ADR-0018). A plain press records the figure's element id in the
// current history entry (S0224's `useRecordReturnFocus`), so Back returns focus to it, then pushes; a press with ⌘,
// Ctrl, Shift or ⌥, or another button, is the browser's (a new tab or window: nothing recorded, nothing pushed here).
import { useRoute, useRouter, type RouteLocationRaw } from 'vue-router'

import { writeFilters, type WrittenQuery } from '../../../domain/filters'
import { DEFAULT_SORT, TRANSACTION_FILTERS, type TxnFilters } from '../../../domain/transactionFilters'
import { useRecordReturnFocus } from '../returnFocus'

/** The Transactions page's route name (the shell's page id). */
const TRANSACTIONS_ROUTE = 'transactions'

/** The Transactions query for a figure's filters and its label. */
export function drillQuery(filters: Partial<TxnFilters>, from: string): WrittenQuery {
  const values: TxnFilters = { period: { preset: 'all' }, sort: DEFAULT_SORT, ...filters, from }
  return writeFilters(TRANSACTION_FILTERS, values, {})
}

export interface DrillLink {
  /** Where the figure leads. */
  to(filters: Partial<TxnFilters>, from: string): RouteLocationRaw
  /** The figure's press: records `id` and opens `to`, unless the press asks the browser for a new tab or window. */
  open(e: MouseEvent, id: string, to: RouteLocationRaw): void
}

export function useDrillLink(): DrillLink {
  const route = useRoute()
  const router = useRouter()
  const record = useRecordReturnFocus()
  return {
    to: (filters, from) => ({
      name: TRANSACTIONS_ROUTE,
      params: { ws: String(route.params['ws'] ?? '') },
      query: drillQuery(filters, from),
    }),
    open(e, id, to) {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return
      e.preventDefault()
      record(id)
      void router.push(to)
    },
  }
}
