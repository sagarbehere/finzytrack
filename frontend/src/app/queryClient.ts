// The one QueryClient (L2-03; ADR-0037; ARCHITECTURE.md §3.2, §6.4; S0166). It declares its bound (INV-10): queries
// nobody watches are dropped after `gcTimeMs`, and above `maxQueries` the oldest unobserved ones go first; an
// observed query (on screen) is never dropped. The bound is a setting with desktop defaults, injected by main.ts
// (read from the deployment's configuration later, like the backend's, BL-0229). The lint refuses a QueryClient made
// elsewhere and a `gcTime: Infinity` anywhere (eslint.config.js, tests/unit/gates.test.ts).
// Ledger-derived data stays fresh until an event invalidates it (`staleTime: Infinity`; the event invalidation is
// `app/ledgerVersions.ts`, BL-0323, S0206), and Retry is the user's (§6.4), so nothing retries by itself. Every query or mutation error goes to the
// one error path (src/app/errors), except a cancelled one and one whose query asks for its error as state. A query's
// error goes with its workspace (the key's `ws`: the sink drops another workspace's), when it failed, and its Retry:
// the query read again, joining a read already running (S0203, BL-0352).
// Reads and writes never pause for the OS's network state (`networkMode: 'always'`; BL-0364, S0204): the sidecar is
// on localhost, so "offline" says nothing about whether it answers, and Vue Query's default would leave a page read
// paused with no data and no error and stop the boot's poll. A hosted mode decides its own (BL-0359).
// Stated limit: eviction can remove an unobserved query while `fetchQuery`/`ensureQueryData` is fetching it, which
// cancels that fetch (the caller gets a CancelledError); a screen reads through `useQuery`, whose query is observed.
import {
  CancelledError,
  MutationCache,
  QueryCache,
  QueryClient,
  VueQueryPlugin,
  type QueryCacheNotifyEvent,
} from '@tanstack/vue-query'
import type { App } from 'vue'

import type { ErrorSink } from './errors'

declare module '@tanstack/vue-query' {
  interface Register {
    /** `errors: 'state'`: the query's error is shown by its page, never as a toast. `refresh: 'first-page'` (S0252; S-U2
     * T6): a paged list read again only after a pause, and only its first page (`app/ledgerVersions.ts`). */
    queryMeta: { errors?: 'state'; refresh?: 'first-page' }
    mutationMeta: { errors?: 'state' }
  }
}

export interface CacheBounds {
  /** How long a query nobody watches is kept, in milliseconds. */
  gcTimeMs: number
  /** The most queries kept; above it the oldest unobserved ones are dropped. */
  maxQueries: number
  /** The most pages one paged list holds (S0226; `api/pages.ts`): reading on drops the pages at the other end. */
  maxListPages: number
}

/** 10 pages of 100 transactions: 1,000 transactions held per list (A-transactions.md B.1.3, T5). */
export const DESKTOP_CACHE_BOUNDS: CacheBounds = { gcTimeMs: 5 * 60_000, maxQueries: 500, maxListPages: 10 }

export function createAppQueryClient(bounds: CacheBounds, sink: ErrorSink): QueryClient {
  const { gcTimeMs, maxQueries, maxListPages } = bounds
  if (!Number.isSafeInteger(gcTimeMs) || gcTimeMs < 0)
    throw new Error(`gcTimeMs must be a finite time, not ${String(gcTimeMs)}`)
  if (!Number.isSafeInteger(maxQueries) || maxQueries < 1)
    throw new Error(`maxQueries must be a positive whole number, not ${String(maxQueries)}`)
  if (!Number.isSafeInteger(maxListPages) || maxListPages < 1)
    throw new Error(`maxListPages must be a positive whole number, not ${String(maxListPages)}`)

  const shown = (error: unknown, meta: { errors?: 'state' } | undefined) =>
    !(error instanceof CancelledError) && meta?.errors !== 'state'
  let client: QueryClient | null = null
  const queryCache = new QueryCache({
    onError: (error, query) => {
      if (!shown(error, query.meta)) return
      const key = query.queryKey
      const ws = key[0] === 'ws' && typeof key[1] === 'string' ? key[1] : undefined
      sink.present(error, {
        ...(ws === undefined ? {} : { workspace: ws }),
        at: query.state.errorUpdatedAt,
        retry: () => {
          void client?.refetchQueries({ queryKey: key, exact: true }, { cancelRefetch: false })
        },
      })
    },
  })
  const mutationCache = new MutationCache({
    onError: (error, _variables, _context, mutation) => {
      if (shown(error, mutation.meta)) sink.present(error)
    },
  })

  // Above the cap, drop the oldest queries nobody watches (the cache keeps them in the order they were added),
  // never the one just added.
  queryCache.subscribe((event: QueryCacheNotifyEvent) => {
    if (event.type !== 'added') return
    const all = queryCache.getAll()
    let excess = all.length - maxQueries
    for (const query of all) {
      if (excess <= 0) break
      if (query === event.query || query.getObserversCount() > 0) continue
      queryCache.remove(query)
      excess--
    }
  })

  client = new QueryClient({
    queryCache,
    mutationCache,
    defaultOptions: {
      queries: {
        gcTime: gcTimeMs,
        staleTime: Infinity,
        retry: false,
        networkMode: 'always',
        // S0263 (BL-0460): a list read again only by its first page (`refresh: 'first-page'`) is not read again on a
        // window refocus: the version tracker and the marks own its re-reads, and a refocus would read every held page
        // (each a whole-trail scan) and move the rows under the person's focus. S0302 (BL-0466): except while the read
        // of what it shows has failed (its error card or stale strip): a refocus then reads it, as Try again would. A
        // failed next or previous page (`fetchMore` names its direction) is that end's, with its own Try again.
        refetchOnWindowFocus: (query) =>
          query.meta?.refresh !== 'first-page' ||
          (query.state.status === 'error' && query.state.fetchMeta?.fetchMore === undefined),
      },
      mutations: { gcTime: gcTimeMs, retry: false, networkMode: 'always' },
    },
  })
  return client
}

export function installQueryClient(app: App, client: QueryClient): void {
  app.use(VueQueryPlugin, { queryClient: client })
}
