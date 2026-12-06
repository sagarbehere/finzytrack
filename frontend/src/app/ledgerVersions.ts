// The ledger version tracker over the one QueryClient (BL-0323, S0206; ADR-0037: "Invalidation is driven by events").
// When an answer names a newer version, every `['ws', ws, 'ledger']` query of that workspace is invalidated once:
// those on screen are read again, joining a read already running (`cancelRefetch: false`: a running read is never
// cancelled; if it was pinned before the change, its own answer is late and the API layer asks once more), the others
// are read when next shown; the query that brought the news is left out (its data is already the new version's).
// App queries, config queries and another workspace's queries are not touched (INV-28).
// **First-page lists** (S0252; S-U2 B.4, technical review T6): a paged query that declares `meta: { refresh: 'first-page'
// }` (the Activity list: each of its reads scans the whole trail, 1-3 s at the bound) is not read at each new version.
// After `FIRST_PAGE_PAUSE_MS` with no newer version (a trailing pause: an agent saving 20 changes in a row causes one
// read, after the last), it is cut to its first held page, so its later pages are dropped (read again on scroll), and
// that page is read again (or, off screen, when next shown). The query that brought the news is left out only when it
// brought every news of the pause. A new open of the workspace cuts and reads it at once (nothing of an earlier open is
// shown as current). Stated limit: a list scrolled past its bound of held pages keeps its first *held* page, which then
// reads from its cursor (restarted by the adapter when stale), not the list's first page.
import { hashKey, type InfiniteData, type Query, type QueryClient } from '@tanstack/vue-query'

import { createVersionTracker, type VersionTracker } from '../api/versions'

/** The trailing pause before a first-page list is read again (S-U2 B.4: "a trailing pause of 1 s"). */
const FIRST_PAGE_PAUSE_MS = 1000

const firstPage = (query: Query): boolean => query.meta?.refresh === 'first-page'

function isPaged(data: unknown): data is InfiniteData<unknown> {
  return (
    typeof data === 'object' &&
    data !== null &&
    Array.isArray((data as { pages?: unknown }).pages) &&
    Array.isArray((data as { pageParams?: unknown }).pageParams)
  )
}

export function createLedgerVersions(client: QueryClient): VersionTracker {
  const pending = new Map<string, { timer: ReturnType<typeof setTimeout>; skip: string | null }>()

  /** Cuts each first-page list of `ws` (but `skip`) to its first held page and reads it again. */
  function readFirstPages(ws: string, skip: string | null): void {
    for (const query of client.getQueryCache().findAll({ queryKey: ['ws', ws, 'ledger'] })) {
      if (!firstPage(query) || query.queryHash === skip) continue
      const data = query.state.data
      if (isPaged(data) && data.pages.length > 1)
        client.setQueryData(query.queryKey, { pages: data.pages.slice(0, 1), pageParams: data.pageParams.slice(0, 1) })
      void client.invalidateQueries({ queryKey: query.queryKey, exact: true }, { cancelRefetch: false })
    }
  }

  return createVersionTracker((ws, except, cause) => {
    const skip = except === null ? null : hashKey(except)
    void client.invalidateQueries(
      { queryKey: ['ws', ws, 'ledger'], predicate: (query) => query.queryHash !== skip && !firstPage(query) },
      { cancelRefetch: false },
    )
    const was = pending.get(ws)
    if (was !== undefined) clearTimeout(was.timer)
    if (cause === 'open') {
      pending.delete(ws)
      readFirstPages(ws, null)
      return
    }
    // the bringer is left out only when it brought every news of this pause
    const keep = was === undefined || was.skip === skip ? skip : null
    const timer = setTimeout(() => {
      pending.delete(ws)
      readFirstPages(ws, keep)
    }, FIRST_PAGE_PAUSE_MS)
    pending.set(ws, { timer, skip: keep })
  })
}
