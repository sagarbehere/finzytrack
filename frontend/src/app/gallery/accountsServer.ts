// An invented server for the Accounts page (S0329; INV-23: every account, figure and id here is made up): a fetch
// function that answers `accounts.list` (all pages, `text` matched as the sidecar does: the name or a bank id
// contains it, ASCII case ignored) and `accounts.balances` as the sidecar does (the envelope; `limit`-sized pages with
// cursors; the registry's own words for `MIRROR_UNAVAILABLE`), so the gallery's Accounts page and the unit tests drive
// the real API layer and the page with no backend. Its ledger is board 1's household (A-accounts.md, board 1): a bank
// with its own 5.00 and a closed OldSavings holding 12.40 EUR, a pending gym payment, a brokerage with four
// commodities, Indian accounts in lakh, a card, Equity, Income and Expenses; `case: 'zero'` adds two closed accounts
// under the card whose money cancels out ("2 closed accounts still holding money"); `case: 'empty'` has no account.
// It computes no amount (EP-23): every figure is written out as the sidecar would send it, the same at any period
// (the last `as_of` and `period_from` asked are recorded, so a test checks what the page sent). `failBalances(n)` and
// `failList(n)` fail the next n reads of each with `MIRROR_UNAVAILABLE`; `changeLedger()` moves the version on.
import { HARNESS_WORKSPACE } from './tableSpecimen'

interface Fig {
  readonly commodity: string
  readonly units: string
  /** Written out where something is pending (the gym's −45.00 and its parents): never computed here. */
  readonly cleared?: string
  readonly pending?: string
  readonly own?: string
}
interface Closed {
  readonly account: string
  readonly close_date: string
  readonly units: readonly { commodity: string; units: string }[]
}
interface Spec {
  readonly leaf: string
  readonly declared?: boolean
  readonly closed?: string
  readonly docs?: number
  readonly bank?: readonly string[]
  readonly figs: readonly Fig[]
  readonly inClosed?: { readonly accounts: number; readonly units: readonly { commodity: string; units: string }[] }
  readonly closedItems?: readonly Closed[]
  readonly children?: readonly Spec[]
}

const OLD_SAVINGS: Closed = {
  account: 'Assets:Bank:OldSavings',
  close_date: '2025-06-30',
  units: [{ commodity: 'EUR', units: '12.40' }],
}
const IN_OLD = { accounts: 1, units: [{ commodity: 'EUR', units: '12.40' }] }
const ZERO_ONE: Closed = {
  account: 'Liabilities:Card:OldOne',
  close_date: '2024-02-29',
  units: [{ commodity: 'EUR', units: '5.00' }],
}
const ZERO_TWO: Closed = {
  account: 'Liabilities:Card:OldTwo',
  close_date: '2024-03-01',
  units: [{ commodity: 'EUR', units: '-5.00' }],
}
const IN_ZERO = { accounts: 2, units: [{ commodity: 'EUR', units: '0.00' }] }

/* eslint-disable no-restricted-syntax -- invented accounts (INV-23): the sidecar's answers, root names and kinds as it sends them */
function household(zero: boolean): Spec[] {
  const brokerage: Fig[] = [
    { commodity: 'USD', units: '40.00' },
    { commodity: 'VOO', units: '25' },
    { commodity: 'VTI', units: '10' },
    { commodity: 'ZEN-MULTIASSET-G', units: '12.345' },
  ]
  return [
    {
      leaf: 'Assets',
      declared: false,
      figs: [
        { commodity: 'EUR', units: '16902.40', cleared: '16947.40', pending: '-45.00', own: '0.00' },
        { commodity: 'INR', units: '2293687.30', own: '0.00' },
        ...brokerage.map((f) => ({ ...f, own: zeroAt(f.units) })),
      ],
      inClosed: IN_OLD,
      closedItems: [OLD_SAVINGS],
      children: [
        {
          leaf: 'Bank',
          figs: [{ commodity: 'EUR', units: '16852.40', cleared: '16897.40', pending: '-45.00', own: '5.00' }],
          inClosed: IN_OLD,
          closedItems: [OLD_SAVINGS],
          children: [
            {
              leaf: 'Checking',
              docs: 2,
              bank: ['DE12 3456 7890'],
              figs: [{ commodity: 'EUR', units: '6835.00', cleared: '6880.00', pending: '-45.00' }],
            },
            { leaf: 'OldSavings', closed: '2025-06-30', figs: [{ commodity: 'EUR', units: '12.40' }] },
            { leaf: 'Savings', bank: ['DE99 0000 1111'], figs: [{ commodity: 'EUR', units: '10000.00' }] },
          ],
        },
        { leaf: 'Brokerage', figs: brokerage },
        { leaf: 'Cash', figs: [{ commodity: 'EUR', units: '50.00' }] },
        {
          leaf: 'India',
          declared: false,
          figs: [{ commodity: 'INR', units: '2293687.30', own: '0.00' }],
          children: [
            { leaf: 'FD', figs: [{ commodity: 'INR', units: '150000.00' }] },
            { leaf: 'Savings', figs: [{ commodity: 'INR', units: '2143687.30' }] },
          ],
        },
      ],
    },
    {
      leaf: 'Liabilities',
      declared: false,
      figs: [{ commodity: 'EUR', units: '-1212.65', own: '0.00' }],
      ...(zero ? { inClosed: IN_ZERO, closedItems: [ZERO_ONE, ZERO_TWO] } : {}),
      children: [
        {
          leaf: 'Card',
          figs: [{ commodity: 'EUR', units: '-1212.65', ...(zero ? { own: '-1212.65' } : {}) }],
          ...(zero ? { inClosed: IN_ZERO, closedItems: [ZERO_ONE, ZERO_TWO] } : {}),
          children: zero
            ? [
                { leaf: 'OldOne', closed: '2024-02-29', figs: [{ commodity: 'EUR', units: '5.00' }] },
                { leaf: 'OldTwo', closed: '2024-03-01', figs: [{ commodity: 'EUR', units: '-5.00' }] },
              ]
            : [],
        },
      ],
    },
    {
      leaf: 'Equity',
      declared: false,
      figs: [{ commodity: 'EUR', units: '-2012.00', own: '0.00' }],
      children: [
        { leaf: 'Adjustments', figs: [{ commodity: 'EUR', units: '-12.00' }] },
        { leaf: 'Opening-Balances', figs: [{ commodity: 'EUR', units: '-2000.00' }] },
      ],
    },
    {
      leaf: 'Income',
      declared: false,
      figs: [
        { commodity: 'EUR', units: '-38400.00', own: '0.00' },
        { commodity: 'INR', units: '-7987.50', own: '0.00' },
      ],
      children: [
        {
          leaf: 'Interest',
          declared: false,
          figs: [{ commodity: 'INR', units: '-7987.50', own: '0.00' }],
          children: [{ leaf: 'FD', figs: [{ commodity: 'INR', units: '-7987.50' }] }],
        },
        { leaf: 'Salary', figs: [{ commodity: 'EUR', units: '-38400.00' }] },
      ],
    },
    {
      leaf: 'Expenses',
      declared: false,
      figs: [{ commodity: 'EUR', units: '22662.35', cleared: '22617.35', pending: '45.00', own: '0.00' }],
      children: [
        { leaf: 'Bank-Fees', figs: [{ commodity: 'EUR', units: '12.00' }] },
        {
          leaf: 'Food',
          declared: false,
          figs: [{ commodity: 'EUR', units: '6450.35', own: '0.00' }],
          children: [
            { leaf: 'Groceries', figs: [{ commodity: 'EUR', units: '5210.35' }] },
            { leaf: 'Restaurants', figs: [{ commodity: 'EUR', units: '1240.00' }] },
          ],
        },
        { leaf: 'Health', figs: [{ commodity: 'EUR', units: '540.00', cleared: '495.00', pending: '45.00' }] },
        { leaf: 'Housing', figs: [{ commodity: 'EUR', units: '14400.00' }] },
        { leaf: 'Shopping', figs: [{ commodity: 'EUR', units: '1260.00' }] },
      ],
    },
  ]
}

const KINDS = ['Assets', 'Liabilities', 'Equity', 'Income', 'Expenses']
const PRECISION = { EUR: 2, INR: 2, USD: 2, VOO: 0, VTI: 0, 'ZEN-MULTIASSET-G': 3 } as const

/* eslint-enable no-restricted-syntax */

interface Flat {
  readonly name: string
  readonly parent: string | null
  readonly spec: Spec
  readonly kind: string
}

function flatten(specs: readonly Spec[]): Flat[] {
  const out: Flat[] = []
  const visit = (s: Spec, parent: string | null, kind: string) => {
    const name = parent === null ? s.leaf : `${parent}:${s.leaf}`
    out.push({ name, parent, spec: s, kind })
    for (const c of s.children ?? []) visit(c, name, kind)
  }
  specs.forEach((s, i) => {
    visit(s, null, KINDS[i] ?? s.leaf)
  })
  // `accounts.list`'s order: by name
  return out.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0))
}

/** A zero at the figure's scale ("0.00", "0"), the pending part of a figure with nothing pending. */
function zeroAt(units: string): string {
  // eslint-disable-next-line no-restricted-syntax -- an invented answer's own written figure, never parsed as a number
  const scale = /\.(\d+)$/.exec(units)?.[1]?.length ?? 0
  return scale === 0 ? '0' : `0.${'0'.repeat(scale)}`
}

interface AccountsRead {
  readonly path: 'accounts.list' | 'accounts.balances' | 'workspace.version'
  readonly query: Readonly<Record<string, string>>
}

export interface AccountsServerOptions {
  readonly delay?: number
  readonly case?: 'board' | 'zero' | 'empty'
}

const json = (status: number, body: unknown): Response =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

export function createAccountsServer(options: AccountsServerOptions = {}) {
  const kase = options.case ?? 'board'
  const all = kase === 'empty' ? [] : flatten(household(kase === 'zero'))
  const reads: AccountsRead[] = []
  let generation = 1
  let failBalances = 0
  let failList = 0
  const meta = () => ({
    request_id: 'invented-request',
    workspace_id: HARNESS_WORKSPACE,
    ledger_version: `${String(generation)}/sha256:${'b'.repeat(64)}`,
    config_version: null,
  })
  const unavailable = () =>
    json(503, {
      error: {
        code: 'MIRROR_UNAVAILABLE',
        class: 'unavailable',
        message: "Finzytrack could not read this workspace's data just now.",
        data_safe: true,
        next_step: 'Try again. If it keeps happening, open the workspace again.',
        issues: [],
        retryable: true,
        retry_after_ms: null,
        details: { reason: 'missing' },
        correlation_id: 'invented-correlation-id',
      },
    })

  function page<T>(items: readonly T[], query: Readonly<Record<string, string>>) {
    const limit = Math.max(1, Math.min(1000, Number.parseInt(query['limit'] ?? '100', 10) || 100))
    const start = Number.parseInt(query['cursor'] ?? '0', 10) || 0
    const slice = items.slice(start, start + limit)
    const next = start + limit < items.length ? String(start + limit) : null
    const prev = start > 0 ? String(Math.max(0, start - limit)) : null
    return { items: slice, next_cursor: next, prev_cursor: prev, total: null }
  }

  const listItem = (f: Flat) => ({
    name: f.name,
    account_kind: f.kind,
    declared: f.spec.declared ?? true,
    open_date: (f.spec.declared ?? true) ? '2019-01-01' : null,
    close_date: f.spec.closed ?? null,
    currencies: null,
    last_line: '2026-12-10',
    bank_ids: (f.spec.bank ?? []).map((value) => ({ key: 'account_number', value })),
    parent: f.parent,
    segment: f.spec.leaf,
  })
  const balanceItem = (f: Flat) => ({
    name: f.name,
    account_kind: f.kind,
    // eslint-disable-next-line no-restricted-syntax -- the invented sidecar answers the basis, as the real one does
    basis: f.kind === 'Income' || f.kind === 'Expenses' ? 'period' : 'balance',
    commodities: f.spec.figs.map((x) => ({
      commodity: x.commodity,
      units: x.units,
      cleared_units: x.cleared ?? x.units,
      pending_units: x.pending ?? zeroAt(x.units),
      own_units: x.own ?? null,
    })),
    in_closed: f.spec.inClosed === undefined ? null : { ...f.spec.inClosed, items: f.spec.closedItems ?? [] },
    document_count: f.spec.docs ?? 0,
  })
  // the sidecar's `text`: ASCII case ignored (S0325)
  // eslint-disable-next-line no-restricted-syntax -- ASCII letters, not a currency code
  const ascii = (s: string) => s.replace(/[A-Z]/g, (c) => c.toLowerCase())

  async function respond(input: Request): Promise<Response> {
    const url = new URL(input.url)
    const query = Object.fromEntries(url.searchParams.entries())
    const path = url.pathname.endsWith('/accounts.balances')
      ? 'accounts.balances'
      : url.pathname.endsWith('/workspace.version')
        ? 'workspace.version'
        : 'accounts.list'
    reads.push({ path, query })
    await wait(options.delay ?? 0, input.signal)
    if (path === 'workspace.version')
      return json(200, { data: { ledger_version: meta().ledger_version }, meta: meta() })
    if (path === 'accounts.list') {
      if (failList > 0) {
        failList -= 1
        return unavailable()
      }
      const text = query['text']
      const found =
        text === undefined
          ? all
          : all.filter(
              (f) =>
                ascii(f.name).includes(ascii(text)) || (f.spec.bank ?? []).some((b) => ascii(b).includes(ascii(text))),
            )
      return json(200, { data: page(found.map(listItem), query), meta: meta() })
    }
    if (failBalances > 0) {
      failBalances -= 1
      return unavailable()
    }
    const roots = all.filter((f) => f.parent === null)
    roots.sort((a, b) => KINDS.indexOf(a.kind) - KINDS.indexOf(b.kind))
    return json(200, {
      data: {
        ...page(all.map(balanceItem), query),
        roots: roots.map(balanceItem),
        precision: Object.entries(PRECISION).map(([commodity, digits]) => ({ commodity, digits })),
        operating_currencies: ['EUR'],
      },
      meta: meta(),
    })
  }

  return {
    /** The server as a `fetch` (the API layer's `ApiOptions.fetch`). */
    respond: respond as unknown as typeof globalThis.fetch,
    reads,
    /** The last `accounts.balances` input the page sent. */
    lastBalances(): Readonly<Record<string, string>> | null {
      const r = [...reads].reverse().find((x) => x.path === 'accounts.balances')
      return r === undefined ? null : r.query
    },
    failBalances(n: number): void {
      failBalances = n
    },
    failList(n: number): void {
      failList = n
    },
    changeLedger(): void {
      generation += 1
    },
  }
}

export type AccountsServer = ReturnType<typeof createAccountsServer>

function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException('The read was aborted.', 'AbortError'))
      return
    }
    const timer = setTimeout(() => {
      resolve()
    }, ms)
    signal.addEventListener(
      'abort',
      () => {
        clearTimeout(timer)
        reject(new DOMException('The read was aborted.', 'AbortError'))
      },
      { once: true },
    )
  })
}
