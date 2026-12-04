// An invented server for the list reads (S0226; INV-23: every transaction, account and figure here is made up): a
// fetch function that answers `transactions.list` and `transactions.totals` as the sidecar does (shared-layer §5: the
// envelope, `Page = {items, next_cursor, prev_cursor, total}` by transaction, both directions, `CURSOR_STALE` with its
// `restart_cursor` when the ledger changed since a cursor was read, `CURSOR_MISMATCH` for a cursor that is not its own),
// so the gallery's paged page and the unit tests drive the real API layer and the real adapter with no backend.
// The cursor is `<generation>.<direction>.<sort>.<index>` (opaque to the client, as the sidecar's). The totals are fixed
// strings: this server computes nothing (EP-23), it answers what a test expects to see drawn digit for digit.
// Every read waits `delay` ms (0: the next task) and honours its request's abort signal, recording it.
import type { InjectionKey } from 'vue'

import { HARNESS_WORKSPACE } from './tableSpecimen'

export interface ListRead {
  readonly path: 'transactions.list' | 'transactions.totals'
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
/* eslint-enable no-restricted-syntax */

/** Transaction `i`'s amount in cents (the server's own sort key for `amount`; nothing is shown from it). */
const centsOf = (i: number) => 100 + ((i * 7919) % 99000)

/** Invented transaction `i` of the list (newest first by date). */
function transaction(i: number) {
  const cents = centsOf(i)
  const amount = `${String(Math.floor(cents / 100))}.${String(cents % 100).padStart(2, '0')}`
  const day = String(28 - (Math.floor(i / 40) % 28)).padStart(2, '0')
  const month = String(12 - (Math.floor(i / 1120) % 12)).padStart(2, '0')
  const posting = (account: { name: string; kind: string }, value: string) => ({
    account: account.name,
    account_kind: account.kind,
    amount: value,
    commodity: 'EUR',
    cost_amount: null,
    cost_commodity: null,
    cost_date: null,
    cost_label: null,
    memo: null,
    price_amount: null,
    price_commodity: null,
  })
  const postings = [posting(ACCOUNTS[i % ACCOUNTS.length] ?? CHECKING, amount), posting(CHECKING, `-${amount}`)]
  if (i % 7 === 3) postings.splice(1, 0, posting(RECEIVABLE, '0.00'))
  return {
    id: `t${String(i)}`,
    content_hash: `h${String(i)}`,
    key_digest: `k${String(i)}`,
    date: `2026-${month}-${day}`,
    flag: i % 9 === 4 ? '!' : '*',
    payee: PAYEES[i % PAYEES.length] ?? null,
    narration:
      i % 11 === 5
        ? 'A long narration that wraps onto a second line inside its fixed column, so its block is taller'
        : `Invented transaction ${String(i + 1)}`,
    tags: [],
    links: [],
    document_count: 0,
    postings,
    unbalanced: i === 17 ? [{ commodity: 'EUR', residual: '0.10', tolerance: '0.005' }] : null,
  }
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

function failure(code: 'CURSOR_STALE' | 'CURSOR_MISMATCH' | 'ENGINE_STOPPED', details: object | null) {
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
    },
  })
}

export function createListServer(options: ListServerOptions) {
  const pageSize = options.pageSize ?? 100
  const workspace = options.workspace ?? HARNESS_WORKSPACE
  let generation = 1
  let failNext = 0
  let failTotals = 0
  let staleEveryRead = false
  let totalsDelay: number | null = null
  const reads: ListRead[] = []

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
    const all = Array.from({ length: options.count }, (_, i) => i).sort(ascending)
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
    const items = rows.slice(start, end).map(transaction)
    const at = (direction: 'next' | 'prev', i: number) => `${String(generation)}.${direction}.${sort}.${String(i)}`
    return json(200, {
      data: {
        items,
        next_cursor: end < rows.length && items.length > 0 ? at('next', end - 1) : null,
        prev_cursor: start > 0 && items.length > 0 ? at('prev', start) : null,
        total: options.count,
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
    const op = url.pathname.endsWith('/transactions.totals') ? 'transactions.totals' : 'transactions.list'
    const read: ListRead = { path: op, cursor: query['cursor'] ?? null, query, aborted: false }
    reads.push(read)
    const ms = op === 'transactions.totals' && totalsDelay !== null ? totalsDelay : (options.delay ?? 0)
    await wait(ms, input.signal, read)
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
    get generation(): number {
      return generation
    },
  }
}

export type ListServer = ReturnType<typeof createListServer>

/** The gallery's paged harness provides its server to the paged page (its buttons drive it). */
export const PAGED_SERVER: InjectionKey<ListServer> = Symbol('ft-paged-server')
