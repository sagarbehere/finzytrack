// The accounts catalog (S0241, BL-0420; A-transactions.md Part B, B.1.9, B.1.17 Q3; shared-layer §5 SQ1): every
// account of a workspace's ledger, for the account fields (AccountCombobox) and the kinds "+ Filter" offers.
// - **One read, one cache entry**: `useAccounts(ws)` reads every page of `accounts.list` in one query function under
//   the op's generated ledger-scoped key (`['ws', ws, 'ledger', …]`, never built by hand, ADR-0037), so a new ledger
//   version reads it again through `app/ledgerVersions.ts`, like every ledger read. There is no cache of the catalog's
//   own; Vue Query's bound applies (INV-10).
// - **One generation**: a page answered `CURSOR_STALE` (the ledger changed since the first page) restarts the read from
//   the first page, at most `MAX_RESTARTS` times; a further stale page is the read's error. So the accounts shown are
//   always one version's, never two halves.
// - **Errors as state** (`meta.errors: 'state'`): the field that shows the accounts shows the error with Try again;
//   nothing goes to the toasts.
// - The declared accounts (an `open`) and, since S0243/S0245, the parents of declared accounts that no `open` names
//   (`declared: false`, no dates: every root, and e.g. `Expenses:Food` when only its children are opened), as the
//   server answers them; the frontend never builds a parent by splitting names (ADR-0024, EP-23). Only a filter offers
//   a parent (`components/app/accounts/choices.ts`, INV-15). The kinds are the server's canonical ones (ADR-0024): the
//   frontend never lists root names.
import { useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { useApi, type Api } from '../api/client'
import { queryKey, type QueryKey } from '../api/keys'
import { restartCursorOf } from '../api/pages'
import type { AccountItem } from '../api/schemas'

const PATH = '/api/w/{ws}/ops/accounts.list' as const
/** Accounts per page: the contract's maximum, so a ledger of hundreds of accounts is one request. */
export const ACCOUNTS_PAGE = 1000
/** How many times a read starts again from the first page when the ledger changed between pages. */
const MAX_RESTARTS = 2

/** One account: its name (ledger text, drawn as text), canonical kind or null, whether an `open` declares it, and its
 * open and close dates (both null for a parent). */
export type CatalogAccount = AccountItem

/** The accounts read as Vue Query options: the op's generated key and one query function that reads every page. */
export function accountsQuery(
  api: Api,
  ws: string,
): {
  queryKey: QueryKey
  queryFn: (context: { signal: AbortSignal }) => Promise<readonly CatalogAccount[]>
  meta: { errors: 'state' }
} {
  const key = queryKey(PATH, { path: { ws }, query: { limit: ACCOUNTS_PAGE } })
  async function readAll(signal: AbortSignal): Promise<readonly CatalogAccount[]> {
    const out: CatalogAccount[] = []
    let cursor: string | null = null
    do {
      const query: { limit: number; cursor?: string } =
        cursor === null ? { limit: ACCOUNTS_PAGE } : { limit: ACCOUNTS_PAGE, cursor }
      const answer = await api.get(PATH, { path: { ws }, query }, signal, key)
      out.push(...answer.data.items)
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
          // a stale page: the ledger changed between pages; start again from the first page (never a mixed list)
          if (restartCursorOf(error) === null || restarts >= MAX_RESTARTS) throw error
        }
      }
    },
    meta: { errors: 'state' },
  }
}

/** Every account of workspace `ws` (declared, and parents), read once per ledger version (see the module's comment). */
export function useAccounts(ws: MaybeRefOrGetter<string>) {
  const api = useApi()
  return useQuery(computed(() => accountsQuery(api, toValue(ws))))
}

/** The kinds the accounts have, each once, in the order the list first gives them; an account with no kind (a root the
 * mirror could not map) gives none. The choices of "Account type" (ADR-0024: never a root list of the frontend's). */
export function accountKinds(accounts: readonly CatalogAccount[]): string[] {
  const seen = new Set<string>()
  for (const a of accounts) if (a.account_kind !== null) seen.add(a.account_kind)
  return [...seen]
}
