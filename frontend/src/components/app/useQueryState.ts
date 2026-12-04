// What a page shows for one read (ADR-0035's QueryState; L9-14, BL-0092's read side; S0203, the owner's picks on the
// batch 5 mock-up, 2026-12-01). Decided from the query alone (INV-12), never from a component's own flags:
// - `loading` (E1a, E2a): no data and no error yet, after LOADING_DELAY_MS, for at least LOADING_MIN_MS; `idle` before
//   the delay (nothing shown: no flash for a fast read); `slow` after DISPLAY_DELAY_MS ("Still working…"; nothing
//   ends by a clock);
// - `error` (E5a): the first read failed, nothing to show: the error in place of the data;
// - `empty` (E4a) / `data`;
// - `updating` (E3 "E3a plus a bar"): data on screen while it is read again, with the same delay; also while the
//   open workspace's focus check waits (`ledgerChecking.ts`, BL-0323, S0206: the first half of ⌘R's re-read);
// - `stale` (E6a): data on screen whose last re-read failed: kept, with the time it was read, never shown as current.
// `retry()` reads again joining a read already running (`cancelRefetch: false`): one request, never two.
// The query is a Vue Query result (`useQuery(...)`), or anything with these fields; a page's query declares
// `meta: { errors: 'state' }`, so its error shows here once and never also as a toast (E7a).
import { computed, type ComputedRef, type Ref } from 'vue'

import { factsOf, type ErrorFacts } from './errorFacts'
import { useLedgerChecking } from './ledgerChecking'
import { useLoadingLook } from './useLoadingLook'

export interface QueryLike<T> {
  readonly data: Readonly<Ref<T | undefined>>
  readonly error: Readonly<Ref<unknown>>
  readonly isFetching: Readonly<Ref<boolean>>
  /** When the data on screen was read (ms since the epoch; Vue Query's record). */
  readonly dataUpdatedAt: Readonly<Ref<number>>
  /** When the last read failed (ms since the epoch; Vue Query's record). */
  readonly errorUpdatedAt: Readonly<Ref<number>>
  refetch(options?: { cancelRefetch?: boolean }): Promise<unknown>
}

export type QueryKind = 'idle' | 'loading' | 'error' | 'empty' | 'data'

export interface QueryStateView<T> {
  readonly kind: ComputedRef<QueryKind>
  readonly data: ComputedRef<T | undefined>
  /** The failed read's error (a first read's, or a re-read's while `stale`), with when it failed; else null. */
  readonly error: ComputedRef<{ facts: ErrorFacts; at: number | null } | null>
  readonly slow: Readonly<Ref<boolean>>
  readonly updating: Readonly<Ref<boolean>>
  /** The data on screen is old: its last re-read failed; `readAt` is when it was read. */
  readonly stale: ComputedRef<{ readAt: number } | null>
  /** A read is running (Try again shows busy; a press joins it). */
  readonly fetching: ComputedRef<boolean>
  retry(): void
}

export interface QueryStateOptions<T> {
  /** The data holds nothing to show (the empty state). */
  isEmpty?: (data: T) => boolean
}

export function useQueryState<T>(query: QueryLike<T>, options: QueryStateOptions<T> = {}): QueryStateView<T> {
  const hasData = () => query.data.value !== undefined
  const failed = () => query.error.value !== null && query.error.value !== undefined
  // A first read waits while it reads with no data yet (again while Try again re-reads after an error). A query that
  // does not read (`enabled: false`) and has nothing is idle: it shows nothing, never "Still working…" (S0203 V4).
  const first = useLoadingLook(() => !hasData() && query.isFetching.value)
  const checking = useLedgerChecking()
  const again = useLoadingLook(() => hasData() && (query.isFetching.value || checking.value))

  const kind = computed((): QueryKind => {
    if (first.shown.value) return 'loading'
    if (!hasData()) return failed() && !query.isFetching.value ? 'error' : 'idle'
    const data = query.data.value as T
    return options.isEmpty?.(data) === true ? 'empty' : 'data'
  })
  const error = computed(() =>
    failed() ? { facts: factsOf(query.error.value), at: query.errorUpdatedAt.value || null } : null,
  )
  return {
    kind,
    data: computed(() => query.data.value),
    error,
    slow: first.slow,
    updating: again.shown,
    stale: computed(() => (hasData() && failed() ? { readAt: query.dataUpdatedAt.value } : null)),
    fetching: computed(() => query.isFetching.value),
    retry() {
      void query.refetch({ cancelRefetch: false })
    },
  }
}
