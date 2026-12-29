// The one refresh after a write (S1057, BL-1043; owner, 2026-12-29: "Declared scope + afterWrite (Rec.)"; ADR-0037
// amendment of 2026-12-29; ARCHITECTURE.md §3.2). Each write declares in the contract what it changes (`x-ft-writes`,
// generated into keys.gen.ts), and `afterWrite(path, ws)` refreshes exactly that, read from there, never guessed from
// a route's name. The caller calls it once it knows the write's outcome may have changed something (a save: Saved or
// Cannot tell, `applyOutcome`; a held save's re-sends are not new writes), and keeps only what is its screen's own.
// - `ledger` (a save: the ledger and its record in the change log): the ledger's version is asked once
//   (`workspace.version`, the focus check's read). A save's answer names the version its run pinned before it saved,
//   and the save publishes nothing itself (the rebuild after it does, ADR-0068 D1), so the ledger reads are never
//   invalidated here: they would read the generation before the save. The API layer hands the version's answer to
//   the version tracker (`app/ledgerVersions.ts`), which reads the workspace's ledger and change-log screens again by
//   its rules once it moved (the Activity list after its 1 s pause). A failed ask shows nothing; the next focus or ⌘R
//   asks again.
// - `trail` (Mark as reviewed, Set aside damaged records: the change log alone, the ledger's version does not move):
//   every read of the workspace's change log (`['ws', ws, 'trail']`) is out of date. A read still running is
//   cancelled first (it may have seen the log before the write: joining it would keep its rows as fresh; S0257 fix
//   round 3), and read again if it is on screen; the others read when next shown. `keepPagedLists` (Mark one change,
//   S0257 fix round 3, owner 2026-12-07: "One last small fix (Recommended)"): a paged list on screen that was not
//   reading is only marked stale, so its rows and focus stay; it reads when next shown. The returned promise ends
//   once the reads on screen have answered (Mark all's "busy").
// - `config`: a workspace's config reads (`['ws', ws, 'config']`) read again; an app write's answer is the new state,
//   and its caller shows it (the AI apps' switch, a new key, the switch's open), so nothing is read.
// - `none`: nothing (a propose, a stage of working state).
// The assistant chat's "change" messages (BL-1139, D9) call it too, with the operation the change names.
// Built over `useApi()` and the app's QueryClient, so a caller needs nothing installed beyond them.
import { useQueryClient, type QueryClient } from '@tanstack/vue-query'

import { useApi, type Api, type WritePath } from './client'
import { operations } from './generated/keys.gen'

type Writes = 'ledger' | 'config' | 'trail' | 'none'
type Table = Readonly<Record<string, Readonly<Partial<Record<string, { scope: string; writes: Writes }>>>>>

const WORKSPACE_PREFIX = '/api/w/{ws}/'
const VERSION = '/api/w/{ws}/ops/workspace.version' as const

interface AfterWriteOptions {
  /** `trail` only: a paged list on screen that is not reading is marked stale, not read again (Mark one change). */
  readonly keepPagedLists?: boolean
}

/** Refreshes what the write of `path` declares it changes, in workspace `ws` (null for an app write). */
export type AfterWrite = (path: WritePath, ws: string | null, options?: AfterWriteOptions) => Promise<void>

/** What a POST of `path` declares it changes (`x-ft-writes`). Fails closed on a path the contract does not declare. */
export function writesOf(path: WritePath, table: Table = operations): Writes {
  const writes = Object.hasOwn(table, path) ? table[path]?.['post']?.writes : undefined
  if (writes === undefined) throw new Error(`the contract declares no POST ${path}`)
  return writes
}

export function createAfterWrite(api: Api, client: QueryClient): AfterWrite {
  async function trail(ws: string, keepPagedLists: boolean): Promise<void> {
    const log = { queryKey: ['ws', ws, 'trail'] }
    const running = new Set(
      client
        .getQueryCache()
        .findAll({ ...log, fetchStatus: 'fetching' })
        .map((q) => q.queryHash),
    )
    await client.cancelQueries(log)
    if (!keepPagedLists) {
      await client.invalidateQueries(log)
      return
    }
    await client.invalidateQueries({ ...log, refetchType: 'none' })
    await client.refetchQueries({
      ...log,
      type: 'active',
      // a paged list's key ends with 'pages' (`api/pages.ts`); one that was reading was cancelled, so it reads again
      predicate: (q) => running.has(q.queryHash) || q.queryKey.at(-1) !== 'pages',
    })
  }

  return async (path, ws, options = {}) => {
    const writes = writesOf(path)
    if (writes === 'none') return
    // a ledger or change-log write is a workspace's (the generator refuses one outside /api/w/{ws}/)
    if (ws === null) {
      if (writes !== 'config' || path.startsWith(WORKSPACE_PREFIX))
        throw new Error(`afterWrite: ${path} needs its workspace`)
      return // an app config write: its answer is the new state, which the caller shows
    }
    switch (writes) {
      case 'ledger':
        await api.get(VERSION, { path: { ws } }).then(
          () => undefined,
          () => undefined,
        )
        return
      case 'trail':
        await trail(ws, options.keepPagedLists ?? false)
        return
      case 'config':
        await client.invalidateQueries({ queryKey: ['ws', ws, 'config'] })
        return
    }
  }
}

/** The one refresh, inside a component or composable of an app with an API and a QueryClient installed. */
export function useAfterWrite(): AfterWrite {
  return createAfterWrite(useApi(), useQueryClient())
}
