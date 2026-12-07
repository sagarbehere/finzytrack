// The ledger version tracker over the one QueryClient (BL-0323, S0206; ADR-0037: "Invalidation is driven by events").
// When an answer names a newer version, every `['ws', ws, 'ledger']` query of that workspace is invalidated once:
// those on screen are read again, joining a read already running (`cancelRefetch: false`: a running read is never
// cancelled; if it was pinned before the change, its own answer is late and the API layer asks once more), the others
// are read when next shown; the query that brought the news is left out (its data is already the new version's).
// App queries, config queries and another workspace's queries are not touched (INV-28).
// **First-page lists** (S0252; S-U2 B.4, technical review T6): a paged query that declares `meta: { refresh: 'first-page'
// }` (the Activity list: each of its reads scans the whole trail, 1-3 s at the bound) is not read at each new version.
// After `FIRST_PAGE_PAUSE_MS` with no newer version (a trailing pause: an agent saving 20 changes in a row causes one
// read, after the last), each such list is judged by its own pages (S0255, BL-0440): one whose every held page was read
// in the newest generation is current and left alone (it may be the very read that brought the news); any other is cut
// to its first held page, so its later pages are dropped (read again on scroll), and that page is read again (or, off
// screen, when next shown). The cut keeps the query's read time, never the cut's own; that is the time of its last page
// read, not always the kept first page's, so a failed re-read's stale strip can name a later time than that page's
// (BL-0443: each held page to keep its own read time). A list that is reading when the pause ends (the person
// scrolled) is judged once that read ends, unless a newer pause has begun meanwhile (that pause judges it); its read
// is never joined, since a next page's answer would put the cut pages back. The paging adapter leaves such a list's pages of two generations to this rule (`api/pages.ts`). A new open of
// the workspace cuts and reads it at once (nothing of an earlier open is shown as current). Stated limit: a list
// scrolled past its bound of held pages keeps its first *held* page, which then reads from its cursor (restarted by
// the adapter when stale), not the list's first page.
import { hashKey, type InfiniteData, type Query, type QueryClient } from '@tanstack/vue-query'

import { createVersionTracker, type VersionTracker } from '../api/versions'
import { generationOf, type LedgerVersion } from '../domain/brands'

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

/** Whether every held page was read in generation `newest` (or later): the paging adapter's `HeldPage.ledgerVersion`.
 * A page that names no version, or data that is not pages, is not known to be current. */
function currentAt(data: unknown, newest: number): boolean {
  if (!isPaged(data) || data.pages.length === 0) return false
  return data.pages.every((page) => {
    const version: unknown = (page as { ledgerVersion?: unknown } | null)?.ledgerVersion
    return typeof version === 'string' && generationOf(version as LedgerVersion) >= newest
  })
}

export function createLedgerVersions(client: QueryClient): VersionTracker {
  /** Per workspace: the pause's timer, and the turn it belongs to (a newer pause or open starts a new turn). */
  const pending = new Map<string, ReturnType<typeof setTimeout>>()
  const turns = new Map<string, number>()
  const turnOf = (ws: string) => turns.get(ws) ?? 0
  const nextTurn = (ws: string) => {
    turns.set(ws, turnOf(ws) + 1)
    return turnOf(ws)
  }

  /** Cuts `query` to its first held page (keeping the query's read time; BL-0443) and reads it again. */
  function cutAndRead(query: Query): void {
    const data = query.state.data
    if (isPaged(data) && data.pages.length > 1)
      client.setQueryData(
        query.queryKey,
        { pages: data.pages.slice(0, 1), pageParams: data.pageParams.slice(0, 1) },
        { updatedAt: query.state.dataUpdatedAt },
      )
    void client.invalidateQueries({ queryKey: query.queryKey, exact: true }, { cancelRefetch: false })
  }

  /** Judges `query` (current at `newest`, or cut and read); null `newest`: a new open, always cut and read. A query
   * that is reading is judged when its read ends, if `turn` is still this workspace's turn. */
  function judge(ws: string, query: Query, newest: number | null, turn: number): void {
    if (query.state.fetchStatus === 'fetching') {
      const cache = client.getQueryCache()
      const stop = cache.subscribe((event) => {
        if (event.query !== query) return
        if (event.type === 'removed') {
          stop()
          return
        }
        if (query.state.fetchStatus === 'fetching') return
        stop()
        if (turnOf(ws) === turn) judge(ws, query, newest, turn)
      })
      return
    }
    if (newest !== null && currentAt(query.state.data, newest)) return
    cutAndRead(query)
  }

  function readFirstPages(ws: string, newest: number | null, turn: number): void {
    for (const query of client.getQueryCache().findAll({ queryKey: ['ws', ws, 'ledger'] }))
      if (firstPage(query)) judge(ws, query, newest, turn)
  }

  return createVersionTracker((ws, except, cause, generation) => {
    const skip = except === null ? null : hashKey(except)
    void client.invalidateQueries(
      { queryKey: ['ws', ws, 'ledger'], predicate: (query) => query.queryHash !== skip && !firstPage(query) },
      { cancelRefetch: false },
    )
    const was = pending.get(ws)
    if (was !== undefined) clearTimeout(was)
    pending.delete(ws)
    const turn = nextTurn(ws)
    if (cause === 'open' || generation === null) {
      readFirstPages(ws, null, turn)
      return
    }
    pending.set(
      ws,
      setTimeout(() => {
        pending.delete(ws)
        readFirstPages(ws, generation, turn)
      }, FIRST_PAGE_PAUSE_MS),
    )
  })
}
