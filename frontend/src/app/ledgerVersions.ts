// The ledger version tracker over the one QueryClient (BL-0323, S0206; ADR-0037: "Invalidation is driven by events").
// When an answer names a newer version, every `['ws', ws, 'ledger']` query of that workspace is invalidated once:
// those on screen are read again, joining a read already running (`cancelRefetch: false`: a running read is never
// cancelled; if it was pinned before the change, its own answer is late and the API layer asks once more), the others
// are read when next shown; the query that brought the news is left out (its data is already the new version's).
// App queries, config queries and another workspace's queries are not touched (INV-28).
import { hashKey, type QueryClient } from '@tanstack/vue-query'

import { createVersionTracker, type VersionTracker } from '../api/versions'

export function createLedgerVersions(client: QueryClient): VersionTracker {
  return createVersionTracker((ws, except) => {
    const skip = except === null ? null : hashKey(except)
    void client.invalidateQueries(
      { queryKey: ['ws', ws, 'ledger'], predicate: (query) => query.queryHash !== skip },
      { cancelRefetch: false },
    )
  })
}
