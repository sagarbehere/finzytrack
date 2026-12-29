// The ledger version tracker over the one QueryClient (BL-0323, S0206; ADR-0037: "Invalidation is driven by events").
// When an answer names a newer version, every `['ws', ws, 'ledger']` and `['ws', ws, 'trail']` query of that
// workspace is invalidated once (`trail`: the change log's reads, S1057, BL-1043: a save writes the ledger and its
// record in the log, and an AI app's save is seen only by the version):
// those on screen are read again, joining a read already running (`cancelRefetch: false`: a running read is never
// cancelled; if it was pinned before the change, its own answer is late and the API layer asks once more), the others
// are read when next shown; the query that brought the news is left out (its data is already the new version's).
// App queries, config queries and another workspace's queries are not touched (INV-28). A write's own refresh is
// `api/afterWrite.ts` (S1057): a save asks the version, which brings its news here.
// **First-page lists** (S0252; S-U2 B.4, technical review T6): a paged query that declares `meta: { refresh: 'first-page'
// }` (the Activity list: each of its reads scans the whole trail, 1-3 s at the bound) is not read at each new version.
// After `FIRST_PAGE_PAUSE_MS` with no newer version (a trailing pause: an agent saving 20 changes in a row causes one
// read, after the last), each such list is judged by its own pages (S0255, BL-0440): one whose every held page was read
// in the newest generation is current and left alone (it may be the very read that brought the news); any other is cut
// to its first held page, so its later pages are dropped (read again on scroll), and that page is read again (or, off
// screen, when next shown). The cut keeps the kept first page's own read time (`HeldPage.readAt`, S0257, BL-0443),
// never the cut's or the last page's, so a failed re-read's stale strip names when that page was read
// (`api/pages.ts` `readFirstPageAgain`). A list that is reading when the pause ends (the person
// scrolled) is judged once that read ends, unless a newer pause has begun meanwhile (that pause judges it); its read
// is never joined, since a next page's answer would put the cut pages back. The paging adapter leaves such a list's pages of two generations to this rule (`api/pages.ts`). A new open of
// the workspace cuts and reads it at once (nothing of an earlier open is shown as current). Stated limit: a list
// scrolled past its bound of held pages keeps its first *held* page, which then reads from its cursor (restarted by
// the adapter when stale), not the list's first page.
import { hashKey, type Query, type QueryClient } from '@tanstack/vue-query'

import { pagesCurrentAt, readFirstPageAgain } from '../api/pages'
import { createVersionTracker, type VersionTracker } from '../api/versions'

/** The trailing pause before a first-page list is read again (S-U2 B.4: "a trailing pause of 1 s"). */
const FIRST_PAGE_PAUSE_MS = 1000

const firstPage = (query: Query): boolean => query.meta?.refresh === 'first-page'
/** The scopes a new ledger version makes stale: the ledger's reads and the change log's (S1057). */
const VERSIONED = new Set<unknown>(['ledger', 'trail'])
const versioned = (query: Query): boolean => VERSIONED.has(query.queryKey[2])

export function createLedgerVersions(client: QueryClient): VersionTracker {
  /** Per workspace: the pause's timer, and the turn it belongs to (a newer pause or open starts a new turn). */
  const pending = new Map<string, ReturnType<typeof setTimeout>>()
  const turns = new Map<string, number>()
  const turnOf = (ws: string) => turns.get(ws) ?? 0
  const nextTurn = (ws: string) => {
    turns.set(ws, turnOf(ws) + 1)
    return turnOf(ws)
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
    if (newest !== null && pagesCurrentAt(query.state.data, newest)) return
    readFirstPageAgain(client, query)
  }

  function readFirstPages(ws: string, newest: number | null, turn: number): void {
    for (const query of client.getQueryCache().findAll({ queryKey: ['ws', ws], predicate: versioned }))
      if (firstPage(query)) judge(ws, query, newest, turn)
  }

  return createVersionTracker((ws, except, cause, generation) => {
    const skip = except === null ? null : hashKey(except)
    void client.invalidateQueries(
      {
        queryKey: ['ws', ws],
        predicate: (query) => versioned(query) && query.queryHash !== skip && !firstPage(query),
      },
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
