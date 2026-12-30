// The Accounts page's reads (S0329; A-accounts.md B.5 row "The tree and its reads"; ADR-0037): besides the accounts
// catalog (`catalog/accounts.ts`' `useAccounts`: every page of `accounts.list`, one cache entry the pickers share),
// - **the figures**: every page of `accounts.balances` for the period, under the op's generated ledger-scoped key, so
//   a newer ledger version reads them again (`app/ledgerVersions.ts`) and a newer period is a new key (Vue Query
//   aborts the older read). The page's answers are joined into one: the items by name, the roots and the operating
//   currencies as every page gives them, the precision of every page;
// - **the search**: every page of `accounts.list` with `text` (the server's matching, S0325: the name or a bank id),
//   read only while the search field holds text: the names found;
// - **the marks** (S0337, A-accounts UI1b): every page of `reconcile.status` at the period's end (`as_of`), the
//   accounts with a balance check and their reconciliation state, by name (the marker reads them; nothing of the
//   subtree rule is worked out in the window).
// A page answered `CURSOR_STALE` (the ledger changed between pages) starts the read again from the first page, at
// most twice, so the figures are always one generation's (as the catalog). Errors are state (`meta.errors: 'state'`):
// the page shows them in place, never as a toast. While a newer input reads, the last answer stays (`placeholderData`).
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { computed, type MaybeRefOrGetter, toValue } from 'vue'

import { readQuery, useApi, type Api } from '../../api/client'
import { queryKey, type ReadParams } from '../../api/keys'
import { restartCursorOf } from '../../api/pages'
import type { AccountBalance, AccountItem, AccountMark } from '../../api/schemas'
import type { CivilDate } from '../../domain/brands'
import type { Span } from './details'

const BALANCES = '/api/w/{ws}/ops/accounts.balances' as const
const LIST = '/api/w/{ws}/ops/accounts.list' as const
const MARKS = '/api/w/{ws}/ops/reconcile.status' as const
/** The contract's largest page: a ledger of hundreds of accounts is one request. */
const PAGE = 1000
const MAX_RESTARTS = 2

/** The figures of one period, every page joined. */
interface Figures {
  readonly items: ReadonlyMap<string, AccountBalance>
  /** The roots' names in the server's order (the kinds' order, ADR-0024). */
  readonly rootOrder: readonly string[]
  readonly precision: ReadonlyMap<string, number>
  readonly operating: readonly string[]
}

async function restarting<T>(read: () => Promise<T>): Promise<T> {
  for (let restarts = 0; ; restarts += 1) {
    try {
      return await read()
    } catch (error) {
      if (restartCursorOf(error) === null || restarts >= MAX_RESTARTS) throw error
    }
  }
}

function figuresQuery(api: Api, ws: string, input: { as_of: CivilDate; period_from?: CivilDate }) {
  const base = { path: { ws }, query: { ...input, limit: PAGE } }
  const key = queryKey(BALANCES, base)
  async function readAll(signal: AbortSignal): Promise<Figures> {
    const items = new Map<string, AccountBalance>()
    const precision = new Map<string, number>()
    let rootOrder: readonly string[] = []
    let operating: readonly string[] = []
    let cursor: string | null = null
    do {
      const query: typeof base.query & { cursor?: string } = cursor === null ? base.query : { ...base.query, cursor }
      const answer = await api.get(BALANCES, { path: { ws }, query }, signal, key)
      const data = answer.data
      for (const item of data.items) items.set(item.name, item)
      // a root is a listed name too: its item is its figure (the same as `roots`' entry)
      for (const root of data.roots) if (!items.has(root.name)) items.set(root.name, root)
      for (const p of data.precision) precision.set(p.commodity, p.digits)
      rootOrder = data.roots.map((r) => r.name)
      operating = data.operating_currencies
      cursor = data.next_cursor
    } while (cursor !== null)
    return { items, rootOrder, precision, operating }
  }
  return {
    queryKey: key,
    queryFn: ({ signal }: { signal: AbortSignal }) => restarting(() => readAll(signal)),
    meta: { errors: 'state' as const },
    placeholderData: keepPreviousData,
  }
}

/** The figures of the period `input` gives. */
export function useFigures(ws: string, input: MaybeRefOrGetter<{ as_of: CivilDate; period_from?: CivilDate }>) {
  const api = useApi()
  return useQuery(computed(() => figuresQuery(api, ws, toValue(input))))
}

function searchQuery(api: Api, ws: string, text: string) {
  const base = { path: { ws }, query: { limit: PAGE, text } }
  const key = queryKey(LIST, base)
  async function readAll(signal: AbortSignal): Promise<ReadonlySet<string>> {
    const found = new Set<string>()
    let cursor: string | null = null
    do {
      const query: typeof base.query & { cursor?: string } = cursor === null ? base.query : { ...base.query, cursor }
      const answer = await api.get(LIST, { path: { ws }, query }, signal, key)
      for (const a of answer.data.items as readonly AccountItem[]) found.add(a.name)
      cursor = answer.data.next_cursor
    } while (cursor !== null)
    return found
  }
  return {
    queryKey: key,
    queryFn: ({ signal }: { signal: AbortSignal }) => restarting(() => readAll(signal)),
    meta: { errors: 'state' as const },
    placeholderData: keepPreviousData,
  }
}

/** The names the search `text` finds (no read, and no answer, while it is empty). */
export function useSearch(ws: string, text: MaybeRefOrGetter<string | undefined>) {
  const api = useApi()
  return useQuery(
    computed(() => ({
      ...searchQuery(api, ws, toValue(text) ?? ''),
      enabled: (toValue(text) ?? '') !== '',
    })),
  )
}

function marksQuery(api: Api, ws: string, asOf: CivilDate) {
  const base = { path: { ws }, query: { as_of: asOf, limit: PAGE } }
  const key = queryKey(MARKS, base)
  async function readAll(signal: AbortSignal): Promise<ReadonlyMap<string, AccountMark>> {
    const marks = new Map<string, AccountMark>()
    let cursor: string | null = null
    do {
      const query: typeof base.query & { cursor?: string } = cursor === null ? base.query : { ...base.query, cursor }
      const answer = await api.get(MARKS, { path: { ws }, query }, signal, key)
      for (const m of answer.data.items) marks.set(m.account, m)
      cursor = answer.data.next_cursor
    } while (cursor !== null)
    return marks
  }
  return {
    queryKey: key,
    queryFn: ({ signal }: { signal: AbortSignal }) => restarting(() => readAll(signal)),
    meta: { errors: 'state' as const },
    placeholderData: keepPreviousData,
  }
}

/** The reconciliation marks at the end of `asOf`, by account (S0337). */
export function useMarks(ws: string, asOf: MaybeRefOrGetter<CivilDate>) {
  const api = useApi()
  return useQuery(computed(() => marksQuery(api, ws, toValue(asOf))))
}

// --- The details panel's reads (S2007, A-accounts UI1c) --------------------------------------------------------------
// - **the account** (`accounts.get`): one account's open, close, checks, notes and documents (each list's first page of
//   `DETAIL_PAGE`, newest first; S2007 shows five, then the rest of that page in place);
// - **the vocabulary** (`metadata.vocabulary`): the labels of the recognised keys and the booking methods, one read;
// - **the span** (`transactions.list`, `limit 1`, newest and oldest first): with Show Transactions' own filters (the
//   row's drill, `words.ts` `drillOf`), so the count and the dates are what Enter lists (S2007 I1).
// Each is ledger-scoped under its generated key (a newer ledger version reads it again); errors are state.

const GET = '/api/w/{ws}/ops/accounts.get' as const
const VOCABULARY = '/api/w/{ws}/ops/metadata.vocabulary' as const
const TRANSACTIONS = '/api/w/{ws}/ops/transactions.list' as const
/** Each list's page of `accounts.get`: the panel shows five and "Show all" the rest of this page. */
export const DETAIL_PAGE = 100

/** One account's details (no read while `name` is null). */
export function useAccountDetail(ws: string, name: MaybeRefOrGetter<string | null>) {
  const api = useApi()
  return useQuery(
    computed(() => {
      const account = toValue(name)
      return {
        ...readQuery(api, GET, { path: { ws }, query: { account: account ?? '', limit: DETAIL_PAGE } }),
        enabled: account !== null,
        meta: { errors: 'state' as const },
      }
    }),
  )
}

/** The metadata vocabulary (no read while `enabled` is false). */
export function useVocabulary(ws: string, enabled: MaybeRefOrGetter<boolean>) {
  const api = useApi()
  return useQuery(
    computed(() => ({
      ...readQuery(api, VOCABULARY, { path: { ws } }),
      enabled: toValue(enabled),
      meta: { errors: 'state' as const },
    })),
  )
}

type ListQuery = NonNullable<ReadParams<typeof TRANSACTIONS>['query']>

/** The count and the first and last dates of the transactions `filters` selects (null: no read). */
export function useSpan(ws: string, filters: MaybeRefOrGetter<Record<string, unknown> | null>) {
  const api = useApi()
  const end = (direction: 'asc' | 'desc') =>
    useQuery(
      computed(() => {
        const f = toValue(filters)
        const query = { ...(f ?? {}), limit: 1, sort: 'date', direction } as ListQuery
        return {
          ...readQuery(api, TRANSACTIONS, { path: { ws }, query }),
          enabled: f !== null,
          meta: { errors: 'state' as const },
        }
      }),
    )
  const newest = end('desc')
  const oldest = end('asc')
  const span = computed((): Span | null => {
    const n = newest.data.value
    const o = oldest.data.value
    if (n === undefined || o === undefined) return null
    return { total: n.total, last: n.items[0]?.date ?? null, first: o.items[0]?.date ?? null }
  })
  const error = computed(() => newest.error.value ?? oldest.error.value)
  return { span, error, newest, oldest }
}
