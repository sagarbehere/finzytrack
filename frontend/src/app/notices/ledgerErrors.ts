// The load-errors notice (CAP-NOTIFY-SERVER; S0207, BL-0331; the owner's picks P1a and P2a and the scope answer S1
// "Count with load errors (Recommended)", 2026-12-02). While a workspace is open, its load errors are read from
// `GET /api/w/{ws}/ops/ledger.errors` (at most ERRORS_SHOWN): a ledger query, so the version tracker reads it again when
// the ledger moves (ADR-0037). A total above 0 is the band notice "Your ledger has N errors." with Show details (the
// dialog, `LedgerErrorsDialog.vue`); every error counts, a plugin that failed to load included (S1: no text is
// matched, ADR-0039). Its id is per workspace and its signature the total, so a dismissed notice comes back when the
// count changes (v0.3's "dismissed per session by signature") and A→B→A keeps A's dismissal. A total of 0 withdraws
// it and closes the dialog; the end of the open (the shell's `LoadErrorsNotice` is keyed by the workspace) withdraws
// it with the dialog (INV-28). A failed read shows nothing
// (`errors: 'state'`, nothing reads the state): the notice keeps what was last read, and a page's own read or a
// failed focus check tells the user.
import { useQuery } from '@tanstack/vue-query'
import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'

import { readQuery, useApi } from '../../api/client'
import type { LedgerErrorItem, LedgerErrorsData } from '../../api/schemas'
import { useNotices } from './index'

/** The most errors read and listed (INV-10; the dialog says "Showing the first 100 of N."). */
const ERRORS_SHOWN = 100

const plural = (n: number, one: string, many: string) => `${String(n)} ${n === 1 ? one : many}`

export function loadErrorsTitle(total: number): string {
  return `Your ledger has ${plural(total, 'error', 'errors')}.`
}

/** The dialog's description: what Beancount reported, and how many of them are listed. */
export function loadErrorsSummary(total: number, listed: number): string {
  const shown =
    listed >= total ? `Showing all ${String(total)}.` : `Showing the first ${String(listed)} of ${String(total)}.`
  return `Beancount reported ${plural(total, 'error', 'errors')} when it loaded your ledger. ${shown}`
}

/** Where an error is ("file:line", "file"), or null when Beancount gave no file. */
export function errorPlace(e: LedgerErrorItem): string | null {
  if (e.source_file === null) return null
  return e.line_number === null ? e.source_file : `${e.source_file}:${String(e.line_number)}`
}

/** The lines Copy puts on the clipboard: the place, two spaces, the message; one error per line. */
export function errorsText(errors: readonly LedgerErrorItem[]): string {
  return errors
    .map((e) => {
      const place = errorPlace(e)
      return place === null ? e.message : `${place}  ${e.message}`
    })
    .join('\n')
}

export interface LedgerErrors {
  /** The workspace's last answer, or null before the first. */
  readonly data: Readonly<Ref<LedgerErrorsData | null>>
  /** The details dialog is open. */
  readonly detailsOpen: Ref<boolean>
}

/** Keeps the band's load-errors notice of the open workspace `ws` (its registry key) while the caller lives; the
 * shell makes one per open (`LoadErrorsNotice.vue`, keyed by the workspace), and its end withdraws the notice. */
export function useLedgerErrors(ws: string): LedgerErrors {
  const api = useApi()
  const notices = useNotices()
  const detailsOpen = ref(false)
  const query = useQuery({
    ...readQuery(api, '/api/w/{ws}/ops/ledger.errors', { path: { ws }, query: { limit: ERRORS_SHOWN } }),
    meta: { errors: 'state' as const },
  })
  const data = computed(() => query.data.value ?? null)
  const id = `load-errors:${ws}`

  watch(
    data,
    (d) => {
      if (d === null) return
      if (d.total === 0) {
        notices.withdraw(id)
        detailsOpen.value = false
        return
      }
      notices.show({
        id,
        tone: 'warning',
        rank: 'data',
        title: loadErrorsTitle(d.total),
        body: 'Finzytrack shows what it could read.',
        signature: String(d.total),
        action: {
          label: 'Show details',
          run: () => {
            detailsOpen.value = true
          },
        },
      })
    },
    { immediate: true },
  )
  onScopeDispose(() => {
    notices.withdraw(id)
  })
  return { data, detailsOpen }
}
