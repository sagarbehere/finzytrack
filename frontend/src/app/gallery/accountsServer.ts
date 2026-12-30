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
// S0337 (A-accounts UI1b): `reconcile.status` answers board 1's marks, written out as the sidecar would send them:
// Checking's check of 2026-11-30 fails (the ledger needs +157.00 EUR; last agreed at the end of 2026-10-31), Savings,
// India:Savings and the card are reconciled through 2026-11-30, Brokerage's USD and VOO agree and VTI and
// ZEN-MULTIASSET-G have no check; FD has bank ids and no check (no mark: the page's ○). Board 1's ◐ Reconciling on
// Savings waits for the reconcile sessions (BL-0601), so Savings reads ✓ here. `failMarks(n)` fails the next n reads.
// S2007 (A-accounts UI1c): the details panel's reads, `accounts.get`, `metadata.vocabulary` and `transactions.list`'s
// `limit 1` count (`accountsDetails.ts`); `failDetail(n)` fails the next n `accounts.get` reads, `failSpan(n)` the next n `transactions.list` reads.
import { detailAnswer, spanAnswer, VOCABULARY } from './accountsDetails'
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
            { leaf: 'FD', bank: ['IN 0042 7788'], figs: [{ commodity: 'INR', units: '150000.00' }] },
            { leaf: 'Savings', bank: ['IN 0042 9911'], figs: [{ commodity: 'INR', units: '2143687.30' }] },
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
/** The kinds a statement reconciles, as the sidecar says (`reconciled_kind`, S0337). */
const RECONCILED = new Set(['Assets', 'Liabilities'])

/** One commodity's mark as `reconcile.status` writes it (S0328, S0334). */
function agrees(account: string, commodity: string, amount: string, since: number) {
  return {
    commodity,
    state: 'reconciled',
    reconciled_through: '2026-11-30',
    through_account: account,
    through_check: { target: null, amount, pad: null },
    newest_failing: null,
    older_failing: 0,
    transactions_since: since,
    pending_after_through: 0,
    failing_below: 0,
    unchecked_holders: 0,
  }
}
function unchecked(commodity: string) {
  return {
    commodity,
    state: 'never_checked',
    reconciled_through: null,
    through_account: null,
    through_check: null,
    newest_failing: null,
    older_failing: 0,
    transactions_since: null,
    pending_after_through: null,
    failing_below: 0,
    unchecked_holders: 1,
  }
}
/** Board 1's marks, in `reconcile.status`'s name order. */
const MARKS = [
  {
    account: 'Assets:Bank:Checking',
    state: 'fails',
    commodities: [
      {
        ...agrees('Assets:Bank:Checking', 'EUR', '6992.00', 23),
        state: 'fails',
        reconciled_through: '2026-10-31',
        // the check of 2026-10-31 agrees through its pad, as `accounts.get`'s checks say (S2007 fix round 1, V6)
        through_check: {
          target: null,
          amount: '5000.00',
          pad: { date: '2026-10-01', source: 'Equity:Adjustments', units: '12.00' },
        },
        newest_failing: { target: null, day_end: '2026-11-30', expected: '6992.00', off_by: '-157.00' },
      },
    ],
  },
  {
    account: 'Assets:Bank:Savings',
    state: 'reconciled',
    commodities: [agrees('Assets:Bank:Savings', 'EUR', '10000.00', 0)],
  },
  {
    account: 'Assets:Brokerage',
    state: 'not_reconciled',
    commodities: [
      agrees('Assets:Brokerage', 'USD', '40.00', 0),
      agrees('Assets:Brokerage', 'VOO', '25', 0),
      unchecked('VTI'),
      unchecked('ZEN-MULTIASSET-G'),
    ],
  },
  {
    account: 'Assets:India:Savings',
    state: 'reconciled',
    commodities: [agrees('Assets:India:Savings', 'INR', '2143687.30', 2)],
  },
  { account: 'Liabilities:Card', state: 'reconciled', commodities: [agrees('Liabilities:Card', 'EUR', '-1212.65', 4)] },
]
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
  readonly path:
    | 'accounts.list'
    | 'accounts.balances'
    | 'workspace.version'
    | 'reconcile.status'
    | 'accounts.get'
    | 'metadata.vocabulary'
    | 'transactions.list'
  readonly query: Readonly<Record<string, string>>
}

export interface AccountsServerOptions {
  readonly delay?: number
  /** `reconcile.status` answers this much later than the rest (the marks still being read; S0337 fix round 1, V3). */
  readonly marksDelay?: number
  /** `accounts.balances` answers this much later than the rest (the figures still being read; S2007 fix round 1). */
  readonly balancesDelay?: number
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
  let failMarks = 0
  let failDetail = 0
  let failSpan = 0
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
        outcome: 'not_saved', // S1052: the server's outcome for the code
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
    reconciled_kind: RECONCILED.has(f.kind),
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
    const named = (['accounts.get', 'metadata.vocabulary', 'transactions.list'] as const).find((n) =>
      url.pathname.endsWith(`/${n}`),
    )
    const path =
      named !== undefined
        ? named
        : url.pathname.endsWith('/accounts.balances')
          ? 'accounts.balances'
          : url.pathname.endsWith('/workspace.version')
            ? 'workspace.version'
            : url.pathname.endsWith('/reconcile.status')
              ? 'reconcile.status'
              : 'accounts.list'
    reads.push({ path, query })
    await wait(options.delay ?? 0, input.signal)
    if (path === 'workspace.version')
      return json(200, { data: { ledger_version: meta().ledger_version }, meta: meta() })
    if (path === 'metadata.vocabulary') return json(200, { data: VOCABULARY, meta: meta() })
    if (path === 'transactions.list') {
      if (failSpan > 0) {
        failSpan -= 1
        return unavailable()
      }
      return json(200, { data: spanAnswer(query), meta: meta() })
    }
    if (path === 'accounts.get') {
      if (failDetail > 0) {
        failDetail -= 1
        return unavailable()
      }
      const f = all.find((x) => x.name === query['account'])
      if (f === undefined) return unavailable()
      return json(200, {
        data: detailAnswer(f.name, f.kind, f.spec.declared ?? true, f.spec.closed ?? null),
        meta: meta(),
      })
    }
    if (path === 'reconcile.status') {
      await wait(options.marksDelay ?? 0, input.signal)
      if (failMarks > 0) {
        failMarks -= 1
        return unavailable()
      }
      return json(200, { data: page(kase === 'empty' ? [] : MARKS, query), meta: meta() })
    }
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
    await wait(options.balancesDelay ?? 0, input.signal)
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
    failMarks(n: number): void {
      failMarks = n
    },
    failDetail(n: number): void {
      failDetail = n
    },
    /** S2007 fix round 1 (V5): fail the next n `transactions.list` reads (the panel's count). */
    failSpan(n: number): void {
      failSpan = n
    },
    /** The last `reconcile.status` input the page sent. */
    lastMarks(): Readonly<Record<string, string>> | null {
      const r = [...reads].reverse().find((x) => x.path === 'reconcile.status')
      return r === undefined ? null : r.query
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
