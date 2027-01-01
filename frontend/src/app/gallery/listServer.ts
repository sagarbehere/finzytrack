// An invented server for the list reads (S0226; INV-23: every transaction, account and figure here is made up): a
// fetch function that answers `transactions.list`, `transactions.totals` and (S0241) `accounts.list` as the sidecar does (shared-layer §5: the
// envelope, `Page = {items, next_cursor, prev_cursor, total}` by transaction, both directions, `CURSOR_STALE` with its
// `restart_cursor` when the ledger changed since a cursor was read, `CURSOR_MISMATCH` for a cursor that is not its own),
// so the gallery's paged page and the unit tests drive the real API layer and the real adapter with no backend.
// The cursor is `<generation>.<direction>.<sort>.<index>` (opaque to the client, as the sidecar's). The totals are fixed
// strings: this server computes nothing (EP-23), it answers what a test expects to see drawn digit for digit.
// Every read waits `delay` ms (0: the next task) and honours its request's abort signal, recording it.
// S0241: `accounts.list` answers the invented accounts (`INVENTED_ACCOUNTS`: a closed one, a kind the mirror could not
// map, names with a combining accent, CJK and right-to-left letters, an emoji and a very long name) plus `accounts`
// generated ones, by name, `limit` at a time (or `accountsPageSize`), with the same cursor rules as the list.
// S1045: transactions carry tags, links and memos (the transaction's and a posting's) for the Transactions page;
// `deleteTransaction(i)` takes one out of the ledger (a new generation), as a save elsewhere would.
// S0245: each account carries `declared`, and the parents the mirror would answer (`INVENTED_PARENTS`, `declared:
// false`, no dates, among them `Expenses`, `Expenses:Food` and one with a very long name) are listed among them.
// S1055: `commodities.list` answers the invented codes (`INVENTED_COMMODITIES`) by code, one page, forward only;
// `failCommodities(n)` fails the next n reads.
import type { InjectionKey } from 'vue'

import { HARNESS_WORKSPACE } from './tableSpecimen'
import { outcomeOf } from './errorOutcome'

export interface ListRead {
  readonly path: 'transactions.list' | 'transactions.totals' | 'accounts.list' | 'commodities.list'
  readonly cursor: string | null
  readonly query: Readonly<Record<string, string>>
  /** Set when the read's signal aborted it before it answered. */
  aborted: boolean
}

export interface ListServerOptions {
  /** How many transactions match (the unfiltered list). */
  count: number
  /** Transactions per page (the op's `limit` default is 100). */
  pageSize?: number
  /** How long each read takes, in ms. */
  delay?: number
  /** The workspace the answers name (`meta.workspace_id`). */
  workspace?: string
  /** How many generated accounts follow the invented ones (`Expenses:Invented:Item 0001` …; S0241). */
  accounts?: number
  /** Accounts per page, whatever the read's `limit` asks (to test paging with few accounts). */
  accountsPageSize?: number | undefined
  /** S1046: the transactions (by index, 0 the newest) Beancount reports as not balancing, off by 0.10 EUR (default:
   * transaction 17 only). */
  unbalanced?: readonly number[]
  /** S1046: how many documents transaction `i` names (default: none). */
  documents?: Readonly<Record<number, number>>
  /** S1046: the transactions no parsed entry stands at (a pad's): their `key_digest` is null. */
  noKey?: readonly number[]
}

// The answers below carry the backend's canonical root names (ADR-0024) as the sidecar sends them, so EP-23's lint on
// root literals is off for these lines only: this file stands in for the server, and no code here classifies,
// compares or sums by them (the frontend's own code never does).
/* eslint-disable no-restricted-syntax -- invented server answers (INV-23): the server's root names, as it sends them */
/** The invented totals, as the server would send them: 30 significant digits and 8 decimals among them. */
export const INVENTED_TOTALS = {
  by_root: [
    { root: 'Assets', commodity: 'EUR', total: '-8214.20' },
    { root: 'Assets', commodity: 'VTI', total: '12.50000000' },
    { root: 'Liabilities', commodity: 'EUR', total: '-1050.40' },
    { root: 'Liabilities', commodity: 'USD', total: '-12.00' },
    { root: 'Expenses', commodity: 'EUR', total: '9264.60' },
    { root: 'Expenses', commodity: 'INR', total: '123456789012345678901234.567891' },
    { root: 'Expenses', commodity: 'USD', total: '12.00' },
    { root: 'Income', commodity: 'EUR', total: '0.00' },
  ],
  account: [
    { commodity: 'EUR', total: '38912.45' },
    { commodity: 'USD', total: '1204.10' },
  ],
  unbalanced: 1,
} as const

/** The account the paged page's "Account filter" button filters by (its totals are `INVENTED_TOTALS.account`). */
export const FOOTER_ACCOUNT = 'Expenses'

const DIGEST = 'a'.repeat(64)
const version = (n: number) => `${String(n)}/sha256:${DIGEST}`
const PAYEES = ['Market Hall', 'City Power', 'Corner Bakery', 'Metro Transit', 'Northwind Telecom', 'Hardware Store']
/** Invented accounts with the kind the mirror would give each (`account_kind`). */
const ACCOUNTS = [
  { name: 'Expenses:Food:Groceries', kind: 'Expenses' },
  { name: 'Expenses:Utilities', kind: 'Expenses' },
  { name: 'Expenses:Food:Bakery', kind: 'Expenses' },
  { name: 'Expenses:Transport', kind: 'Expenses' },
]
const CHECKING = { name: 'Assets:Bank:Checking', kind: 'Assets' }
const RECEIVABLE = { name: 'Assets:Receivable', kind: 'Assets' }
/** The invented commodities (`commodities.list`, S1055), by code as the mirror orders them (byte order). */
const INVENTED_COMMODITIES: readonly string[] = ['EUR', 'GBP', 'INR', 'JPY', 'USD', 'VTI', 'ZEN-MULTIASSET-G']
/** The invented declared accounts (`accounts.list`, S0241), as the mirror would give them: `kind` null for a root it
 * could not map; `close` set for a closed one. Sorted by name when answered. */
const INVENTED_ACCOUNTS: readonly {
  readonly name: string
  readonly kind: string | null
  readonly open: string
  readonly close: string | null
}[] = [
  { name: 'Assets:Bank:Checking', kind: 'Assets', open: '2020-01-01', close: null },
  { name: 'Assets:Old Savings', kind: 'Assets', open: '2019-03-01', close: '2024-06-30' },
  { name: 'Assets:Receivable', kind: 'Assets', open: '2020-01-01', close: null },
  { name: 'Equity:Opening-Balances', kind: 'Equity', open: '2020-01-01', close: null },
  { name: 'Expenses:Cafe\u0301', kind: 'Expenses', open: '2020-01-01', close: null },
  { name: 'Expenses:Food:Bakery', kind: 'Expenses', open: '2020-01-01', close: null },
  { name: 'Expenses:Food:Groceries', kind: 'Expenses', open: '2020-01-01', close: null },
  { name: 'Expenses:Gifts:\u0647\u062f\u064a\u0629', kind: 'Expenses', open: '2020-01-01', close: null },
  { name: 'Expenses:Transport', kind: 'Expenses', open: '2020-01-01', close: null },
  { name: 'Expenses:Travel:\u6771\u4eac', kind: 'Expenses', open: '2020-01-01', close: null },
  { name: 'Expenses:Travel:\u{1F334}Beach', kind: 'Expenses', open: '2020-01-01', close: null },
  { name: 'Expenses:Utilities', kind: 'Expenses', open: '2020-01-01', close: null },
  {
    name: `Expenses:Projects:${'Long-Name-'.repeat(30)}End`,
    kind: 'Expenses',
    open: '2020-01-01',
    close: null,
  },
  { name: 'Income:Salary', kind: 'Income', open: '2020-01-01', close: null },
  { name: 'Liabilities:Card', kind: 'Liabilities', open: '2020-01-01', close: null },
  { name: 'Vermoegen:Depot', kind: null, open: '2020-01-01', close: null },
  // S0245: a declared account under a parent with a very long name
  {
    name: `Expenses:Archive:Very-Long-Parent-${'Segment-'.repeat(24)}End:Item`,
    kind: 'Expenses',
    open: '2020-01-01',
    close: null,
  },
]
/** The parents the mirror would answer for `INVENTED_ACCOUNTS` (S0245, BL-0421: each prefix of a declared account,
 * up to a `:`, that no `open` names, with its root's kind and no dates), written out: the frontend never splits names
 * (EP-23), and this stands in for the server. `Expenses:Invented` joins them when generated accounts are asked for. */
const INVENTED_PARENTS: readonly { readonly name: string; readonly kind: string | null }[] = [
  { name: 'Assets', kind: 'Assets' },
  { name: 'Assets:Bank', kind: 'Assets' },
  { name: 'Equity', kind: 'Equity' },
  { name: 'Expenses', kind: 'Expenses' },
  { name: 'Expenses:Archive', kind: 'Expenses' },
  { name: `Expenses:Archive:Very-Long-Parent-${'Segment-'.repeat(24)}End`, kind: 'Expenses' },
  { name: 'Expenses:Food', kind: 'Expenses' },
  { name: 'Expenses:Gifts', kind: 'Expenses' },
  { name: 'Expenses:Projects', kind: 'Expenses' },
  { name: 'Expenses:Travel', kind: 'Expenses' },
  { name: 'Income', kind: 'Income' },
  { name: 'Liabilities', kind: 'Liabilities' },
  { name: 'Vermoegen', kind: null },
]
const GENERATED_PARENT = 'Expenses:Invented'
/** The kind of the generated accounts (`accounts`), as the server would give it. */
const GENERATED_KIND: string = 'Expenses'
/* eslint-enable no-restricted-syntax */

/** Transaction `i`'s amount in cents (the server's own sort key for `amount`; nothing is shown from it). */
const centsOf = (i: number) => 100 + ((i * 7919) % 99000)

/** Transaction `i`'s key digest: 64 hex digits, as the mirror's (S1046: Show Activity's `entry` filter takes it). */
export const inventedKeyDigest = (i: number) => i.toString(16).padStart(64, '0')

/** Invented transaction `i` of the list (newest first by date). */
function transaction(i: number, options: ListServerOptions) {
  const cents = centsOf(i)
  const amount = `${String(Math.floor(cents / 100))}.${String(cents % 100).padStart(2, '0')}`
  const day = String(28 - (Math.floor(i / 40) % 28)).padStart(2, '0')
  const month = String(12 - (Math.floor(i / 1120) % 12)).padStart(2, '0')
  const posting = (account: { name: string; kind: string }, value: string, index: number) => ({
    account: account.name,
    account_kind: account.kind,
    amount: value,
    commodity: 'EUR',
    cost_amount: null,
    cost_commodity: null,
    cost_date: null,
    cost_label: null,
    // S1045: every tenth transaction's first posting has its own memo (B-J18's fallback is told apart by it)
    memo: index === 0 && i % 10 === 2 ? 'Posting memo' : null,
    price_amount: null,
    price_commodity: null,
    source_index: index,
    price_written: null,
    cost_written: null,
    auto: false,
    balance_after: null,
  })
  const postings = [posting(ACCOUNTS[i % ACCOUNTS.length] ?? CHECKING, amount, 0), posting(CHECKING, `-${amount}`, 1)]
  if (i % 7 === 3) postings.splice(1, 0, posting(RECEIVABLE, '0.00', 2))
  return {
    id: `t${String(i)}`,
    content_hash: `h${String(i)}`,
    key_digest: (options.noKey ?? []).includes(i) ? null : inventedKeyDigest(i),
    date: `2026-${month}-${day}`,
    flag: i % 9 === 4 ? '!' : '*',
    payee: PAYEES[i % PAYEES.length] ?? null,
    narration:
      i % 11 === 5
        ? 'A long narration that wraps onto a second line inside its fixed column, so its block is taller'
        : `Invented transaction ${String(i + 1)}`,
    // S1045: tags and links on every thirteenth, the transaction's own memo on every fifth (A-transactions B-J18)
    tags: i % 13 === 4 ? ['trip', 'summer'] : [],
    links: i % 13 === 4 ? ['lease-2026'] : [],
    memo: i % 5 === 2 ? 'Paid by card' : null,
    document_count: options.documents?.[i] ?? 0,
    postings,
    unbalanced: (options.unbalanced ?? [17]).includes(i)
      ? [{ commodity: 'EUR', residual: '0.10', tolerance: '0.005' }]
      : null,
  }
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

function failure(code: 'CURSOR_STALE' | 'CURSOR_MISMATCH' | 'ENGINE_STOPPED', details: object | null): Response {
  const status = code === 'ENGINE_STOPPED' ? 503 : 409
  return json(status, {
    error: {
      code,
      class: code === 'ENGINE_STOPPED' ? 'unavailable' : code === 'CURSOR_STALE' ? 'conflict' : 'contract_refused',
      message:
        code === 'ENGINE_STOPPED'
          ? 'The ledger engine stopped while working on this.'
          : code === 'CURSOR_STALE'
            ? 'The ledger changed since this page was read.'
            : 'This page cannot be read with these filters.',
      data_safe: true,
      next_step: 'Try again.',
      issues: [],
      retryable: code !== 'CURSOR_MISMATCH',
      retry_after_ms: null,
      details,
      correlation_id: 'invented-correlation-id',
      outcome: outcomeOf(code), // S1052: the server's outcome for the code
    },
  })
}

export function createListServer(options: ListServerOptions) {
  const pageSize = options.pageSize ?? 100
  const workspace = options.workspace ?? HARNESS_WORKSPACE
  let generation = 1
  const deleted = new Set<number>()
  let failNext = 0
  let failTotals = 0
  let staleEveryRead = false
  let totalsDelay: number | null = null
  let failAccounts = 0
  let failCommodities = 0
  let commodities = [...INVENTED_COMMODITIES]
  let staleAccounts = 0
  let accountsDelay: number | null = null
  const reads: ListRead[] = []
  const generated = Math.max(0, options.accounts ?? 0)
  const parent = (p: { name: string; kind: string | null }) => ({ ...p, open: null, close: null, declared: false })
  const accounts: {
    name: string
    kind: string | null
    open: string | null
    close: string | null
    declared: boolean
  }[] = [
    ...INVENTED_ACCOUNTS.map((a) => ({ ...a, declared: true })),
    ...INVENTED_PARENTS.map(parent),
    ...(generated > 0 ? [parent({ name: GENERATED_PARENT, kind: GENERATED_KIND })] : []),
    ...Array.from({ length: generated }, (_, i) => ({
      name: `Expenses:Invented:Item ${String(i + 1).padStart(4, '0')}`,
      kind: GENERATED_KIND,
      open: '2020-01-01',
      close: null,
      declared: true,
    })),
  ].sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0))

  /** The sidecar's `parent` and `segment` (S0329): the longest other answered name this one sits under, the rest
   * after it; a root is its whole name. The invented sidecar stands in for the server's reading here. */
  function placeOf(name: string): { parent: string | null; segment: string } {
    let parent: string | null = null
    for (const a of accounts)
      if (a.name !== name && name.startsWith(`${a.name}:`) && (parent === null || a.name.length > parent.length))
        parent = a.name
    return { parent, segment: parent === null ? name : name.slice(parent.length + 1) }
  }

  const meta = () => ({
    request_id: 'invented-request',
    workspace_id: workspace,
    ledger_version: version(generation),
    config_version: null,
  })

  /** The rows in the requested order (shared-layer §5 SQ5, with the row's index as the tie-break): `date` by index
   * (index 0 is the newest), `payee` by the payee, `amount` by the largest amount (the first posting's, in cents);
   * `desc` is the default, `asc` the reverse. */
  function order(query: Readonly<Record<string, string>>): number[] {
    const sort = query['sort'] ?? 'date'
    const keyOf = (i: number): number | string =>
      sort === 'payee' ? (PAYEES[i % PAYEES.length] ?? '').toLowerCase() : sort === 'amount' ? centsOf(i) : -i
    const ascending = (a: number, b: number) => {
      const ka = keyOf(a)
      const kb = keyOf(b)
      return ka === kb ? a - b : ka < kb ? -1 : 1
    }
    const all = Array.from({ length: options.count }, (_, i) => i)
      .filter((i) => !deleted.has(i))
      .sort(ascending)
    return query['direction'] === 'asc' ? all : all.reverse()
  }

  function listAnswer(query: Readonly<Record<string, string>>): Response {
    const rows = order(query)
    const cursor = query['cursor'] ?? null
    const sort = `${query['sort'] ?? 'date'}-${query['direction'] ?? 'desc'}`
    let start = 0
    let end = Math.min(rows.length, pageSize)
    if (cursor !== null) {
      const parts = cursor.split('.')
      const [g, direction, s, at] = parts
      const index = Number(at)
      if (parts.length !== 4 || s !== sort || (direction !== 'next' && direction !== 'prev') || !(index >= 0))
        return failure('CURSOR_MISMATCH', null)
      if (Number(g) !== generation || staleEveryRead)
        return failure('CURSOR_STALE', { restart_cursor: `${String(generation)}.${direction}.${sort}.${at ?? ''}` })
      if (direction === 'next') {
        start = index + 1
        end = Math.min(rows.length, start + pageSize)
      } else {
        end = index
        start = Math.max(0, end - pageSize)
      }
    }
    const items = rows.slice(start, end).map((i) => transaction(i, options))
    const at = (direction: 'next' | 'prev', i: number) => `${String(generation)}.${direction}.${sort}.${String(i)}`
    return json(200, {
      data: {
        items,
        next_cursor: end < rows.length && items.length > 0 ? at('next', end - 1) : null,
        prev_cursor: start > 0 && items.length > 0 ? at('prev', start) : null,
        total: rows.length,
      },
      meta: meta(),
    })
  }

  /** `accounts.list`: the accounts by name, a page of `limit` (or `accountsPageSize`) at a time, forward only (the
   * catalog reads on from the first page); the cursor is `<generation>.accounts.<index of the page's last row>`. */
  function accountsAnswer(query: Readonly<Record<string, string>>): Response {
    const size = options.accountsPageSize ?? Math.max(1, Math.min(1000, Number(query['limit'] ?? '100') || 100))
    const cursor = query['cursor'] ?? null
    let start = 0
    if (cursor !== null) {
      const parts = cursor.split('.')
      const [g, kind, at] = parts
      const index = Number(at)
      if (parts.length !== 3 || kind !== 'accounts' || !(index >= 0)) return failure('CURSOR_MISMATCH', null)
      if (staleAccounts > 0) {
        // the ledger changes between two page reads
        staleAccounts -= 1
        generation += 1
      }
      if (Number(g) !== generation || staleEveryRead)
        return failure('CURSOR_STALE', { restart_cursor: `${String(generation)}.accounts.${at ?? ''}` })
      start = index + 1
    }
    const end = Math.min(accounts.length, start + size)
    const items = accounts.slice(start, end).map((a) => ({
      name: a.name,
      account_kind: a.kind,
      declared: a.declared,
      open_date: a.open,
      close_date: a.close,
      // S0325 (A-accounts T20): the tree's columns; the invented ledger holds no currency list, line or bank id
      currencies: null,
      last_line: null,
      bank_ids: [],
      // S0329: where it sits, as the sidecar finds it among the names it answers
      ...placeOf(a.name),
    }))
    return json(200, {
      data: {
        items,
        next_cursor: end < accounts.length ? `${String(generation)}.accounts.${String(end - 1)}` : null,
        prev_cursor: null,
        total: null,
      },
      meta: meta(),
    })
  }

  /** `commodities.list` (S1055): every invented code on one page. */
  function commoditiesAnswer(): Response {
    return json(200, {
      data: {
        items: commodities.map((code) => ({ code })),
        next_cursor: null,
        prev_cursor: null,
        total: null,
      },
      meta: meta(),
    })
  }

  function totalsAnswer(query: Readonly<Record<string, string>>): Response {
    const account = query['account'] === undefined ? null : INVENTED_TOTALS.account
    return json(200, {
      data: {
        by_root: options.count === 0 ? [] : INVENTED_TOTALS.by_root,
        account: options.count === 0 && account !== null ? [] : account,
        transactions: options.count,
        unbalanced: options.count === 0 ? 0 : INVENTED_TOTALS.unbalanced,
      },
      meta: meta(),
    })
  }

  function wait(ms: number, signal: AbortSignal, read: ListRead): Promise<void> {
    return new Promise((resolve, reject) => {
      const aborted = () => {
        read.aborted = true
        clearTimeout(timer)
        reject(new DOMException('The read was aborted.', 'AbortError'))
      }
      if (signal.aborted) {
        aborted()
        return
      }
      const timer = setTimeout(() => {
        signal.removeEventListener('abort', aborted)
        resolve()
      }, ms)
      signal.addEventListener('abort', aborted, { once: true })
    })
  }

  async function respond(input: Request): Promise<Response> {
    const url = new URL(input.url)
    const query = Object.fromEntries(url.searchParams.entries())
    // S1066: the page reads its kept draft back on open; this server keeps none
    if (url.pathname.endsWith('/transactions.drafts.get'))
      return json(200, { data: { draft: null, damaged: [] }, meta: meta() })
    // S1073: the save guard's facts of a real ledger (no test-copy mark; `txn.batch` not promoted, ADR-0014)
    if (url.pathname.endsWith('/changes.save_guard'))
      return json(200, { data: { test_copy: false, promoted: ['balance.add', 'data.undo', 'txn.add'] }, meta: meta() })
    const op = url.pathname.endsWith('/transactions.totals')
      ? 'transactions.totals'
      : url.pathname.endsWith('/accounts.list')
        ? 'accounts.list'
        : url.pathname.endsWith('/commodities.list')
          ? 'commodities.list'
          : 'transactions.list'
    const read: ListRead = { path: op, cursor: query['cursor'] ?? null, query, aborted: false }
    reads.push(read)
    const ms =
      op === 'transactions.totals' && totalsDelay !== null
        ? totalsDelay
        : op === 'accounts.list' && accountsDelay !== null
          ? accountsDelay
          : (options.delay ?? 0)
    await wait(ms, input.signal, read)
    if (op === 'accounts.list') {
      if (failAccounts > 0) {
        failAccounts -= 1
        return failure('ENGINE_STOPPED', null)
      }
      return accountsAnswer(query)
    }
    if (op === 'commodities.list') {
      if (failCommodities > 0) {
        failCommodities -= 1
        return failure('ENGINE_STOPPED', null)
      }
      return commoditiesAnswer()
    }
    if (op === 'transactions.totals') {
      if (failTotals > 0) {
        failTotals -= 1
        return failure('ENGINE_STOPPED', null)
      }
      return totalsAnswer(query)
    }
    if (failNext > 0 && read.cursor !== null) {
      failNext -= 1
      return failure('ENGINE_STOPPED', null)
    }
    return listAnswer(query)
  }

  return {
    /** The server as a `fetch` (the API layer's `ApiOptions.fetch`). */
    respond: respond as unknown as typeof globalThis.fetch,
    reads,
    /** The ledger changes: a cursor read before is stale from now on. */
    changeLedger(): void {
      generation += 1
    },
    /** Transaction `i` (0: the newest) leaves the ledger: a new generation, and the list no longer has it. */
    deleteTransaction(i: number): void {
      deleted.add(i)
      generation += 1
    },
    /** The next `n` reads of a next or previous page fail (`ENGINE_STOPPED`). */
    failPages(n = 1): void {
      failNext = n
    },
    /** The next `n` totals reads fail. */
    failTotals(n = 1): void {
      failTotals = n
    },
    /** Every cursor answers `CURSOR_STALE`, even a restart cursor (a ledger changing faster than it is read). */
    alwaysStale(on: boolean): void {
      staleEveryRead = on
    },
    /** The totals take `ms` (null: the same as every read). */
    totalsTake(ms: number | null): void {
      totalsDelay = ms
    },
    /** The ledger gains commodity `code` (by code; S1055 round 1: a list read again while a picker is open). */
    addCommodity(code: string): void {
      commodities = [...commodities, code].sort()
    },
    /** The next `n` reads of `commodities.list` fail (`ENGINE_STOPPED`; S1055). */
    failCommodities(n = 1): void {
      failCommodities = n
    },
    /** The next `n` reads of `accounts.list` fail (`ENGINE_STOPPED`). */
    failAccounts(n = 1): void {
      failAccounts = n
    },
    /** The next `n` reads of a further accounts page find the ledger changed since the first (`CURSOR_STALE`). */
    staleAccountPages(n = 1): void {
      staleAccounts = n
    },
    /** Each accounts read takes `ms` (null: the same as every read). */
    accountsTake(ms: number | null): void {
      accountsDelay = ms
    },
    /** Every account's name, in the order the server answers them. */
    accountNames(): string[] {
      return accounts.map((a) => a.name)
    },
    get generation(): number {
      return generation
    },
  }
}

export type ListServer = ReturnType<typeof createListServer>

/** The gallery's paged harness provides its server to the paged page (its buttons drive it). */
export const PAGED_SERVER: InjectionKey<ListServer> = Symbol('ft-paged-server')
