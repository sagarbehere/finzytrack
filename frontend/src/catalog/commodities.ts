// The commodities catalog (S1055, A-transactions TS15; B.2.2 `commodities.list`): every commodity of a workspace's
// ledger by code, for the commodity pickers (the grid's Currency cell; later the posting editor and Accounts' forms).
// As the accounts catalog (`accounts.ts`): one read of every page in one query function under the op's generated
// ledger-scoped key (ADR-0037), read again on a new ledger version; a stale page restarts the read from the first page
// (at most `MAX_RESTARTS` times), so the codes are always one version's; errors as state (the picker shows them with
// Try again; nothing goes to the toasts). The codes are the ledger's, exactly as written (INV-09: drawn as text).
import { useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { useApi, type Api } from '../api/client'
import { queryKey, type QueryKey } from '../api/keys'
import { restartCursorOf } from '../api/pages'

const PATH = '/api/w/{ws}/ops/commodities.list' as const
/** Codes per page: the contract's maximum, so a ledger's commodities are one request. */
const PAGE = 1000
const MAX_RESTARTS = 2

/** The commodities read as Vue Query options: the op's generated key and one query function that reads every page. */
function commoditiesQuery(
  api: Api,
  ws: string,
): {
  queryKey: QueryKey
  queryFn: (context: { signal: AbortSignal }) => Promise<readonly string[]>
  meta: { errors: 'state' }
} {
  const key = queryKey(PATH, { path: { ws }, query: { limit: PAGE } })
  async function readAll(signal: AbortSignal): Promise<readonly string[]> {
    const out: string[] = []
    let cursor: string | null = null
    do {
      const query: { limit: number; cursor?: string } = cursor === null ? { limit: PAGE } : { limit: PAGE, cursor }
      const answer = await api.get(PATH, { path: { ws }, query }, signal, key)
      out.push(...answer.data.items.map((c) => c.code))
      cursor = answer.data.next_cursor
    } while (cursor !== null)
    return out
  }
  return {
    queryKey: key,
    queryFn: async ({ signal }) => {
      for (let restarts = 0; ; restarts += 1) {
        try {
          return await readAll(signal)
        } catch (error) {
          if (restartCursorOf(error) === null || restarts >= MAX_RESTARTS) throw error
        }
      }
    },
    meta: { errors: 'state' },
  }
}

/** Every commodity code of workspace `ws`, read once per ledger version. */
export function useCommodities(ws: MaybeRefOrGetter<string>) {
  const api = useApi()
  return useQuery(computed(() => commoditiesQuery(api, toValue(ws))))
}
