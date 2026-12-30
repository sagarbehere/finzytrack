// The invented server's answers for the Accounts page's details panel (S2007, A-accounts UI1c; INV-23: every account,
// figure, id, note and file here is made up): `accounts.get` as the sidecar sends it for board 2's accounts (Checking
// with its failing check, its padded and older checks, 14 in all, its metadata, note and documents; FD with its
// investment keys; a savings account with a value Finzytrack does not know and a key that does not apply; every other
// account with its open line and nothing else), `metadata.vocabulary` (the sidecar's registry, two of its fields and
// the booking methods), and `transactions.list` with `limit 1` (the panel's count and span: Checking's 298
// transactions from 2019-01-02 to 2026-11-29; 12 for any other account). Nothing is computed from another figure.
/* eslint-disable no-restricted-syntax -- invented accounts (INV-23): the sidecar's answers, as it sends them */

const page = <T>(items: readonly T[]) => ({ items, next_cursor: null, prev_cursor: null, total: null })

const check = (day_end: string, amount: string, more: Record<string, unknown> = {}) => ({
  target: { kind: 'balance', account: 'Assets:Bank:Checking', date: day_end, key_digest: 'c'.repeat(64) },
  day_end,
  commodity: 'EUR',
  amount,
  passes: true,
  off_by: null,
  pad: null,
  tolerance: '0.010',
  ...more,
})

const MONTHS = ['08', '07', '06', '05', '04', '03', '02', '01'] as const
const CHECKING_CHECKS = [
  check('2026-11-30', '6992.00', { passes: false, off_by: '-157.00' }),
  check('2026-10-31', '5000.00', { pad: { date: '2026-10-01', source: 'Equity:Adjustments', units: '12.00' } }),
  check('2026-09-30', '4812.20'),
  ...MONTHS.map((m) => check(`2026-${m}-28`, '4500.00')),
  check('2025-12-31', '4100.00'),
  check('2025-11-30', '3900.00'),
  check('2025-10-31', '3800.00'),
]

const open = (
  date: string,
  currencies: readonly string[] | null,
  meta: readonly { key: string; value: string | null }[],
) => ({
  date,
  currencies,
  booking: null,
  meta,
  key_digest: 'o'.repeat(64),
})

/** `accounts.get`'s answer for `name`, or null for a name the ledger does not have. */
export function detailAnswer(name: string, kind: string, declared: boolean, closed: string | null) {
  const base = {
    name,
    account_kind: kind,
    declared,
    open: declared ? open('2019-01-01', null, []) : null,
    close: closed === null ? null : { date: closed, reason: null, key_digest: 'x'.repeat(64) },
    counts: { lines: 12, transactions: 12, first: '2026-01-05', last: '2026-12-10' },
    checks: page([]),
    notes: page([]),
    documents: page([]),
    recognised: [] as { key: string; spelling_found: string; applies: boolean }[],
    last_pad: null,
  }
  if (name === 'Assets:Bank:Checking')
    return {
      ...base,
      open: open(
        '2019-01-01',
        ['EUR'],
        [
          { key: 'description', value: 'Main household account.' },
          { key: 'account_number', value: '…7731' },
          { key: 'swift_bic', value: 'DEMOEUBBXXX' },
          { key: 'ofx-bank-id', value: 'CHK-7731' },
          { key: 'branch-name', value: 'Harbour Street' },
        ],
      ),
      counts: { lines: 600, transactions: 298, first: '2019-01-02', last: '2026-11-29' },
      checks: page(CHECKING_CHECKS),
      notes: page([
        {
          target: { kind: 'note', account: name, date: '2026-11-02', key_digest: 'n'.repeat(64) },
          date: '2026-11-02',
          comment: 'Card replaced; the new card ends 4410.',
        },
      ]),
      documents: page(
        [
          ['2026-11-30', '/ledger/docs/Assets/Bank/Checking/checking-2026-11.pdf', 'ledger'],
          ['2026-10-31', '/ledger/docs/Assets/Bank/Checking/checking-2026-10.pdf', 'ledger'],
          ['2026-09-30', '/ledger/docs/Assets/Bank/Checking/2026-09-30.checking-2026-09.pdf', 'folder'],
        ].map(([date, path, source]) => ({
          target: source === 'ledger' ? { kind: 'document', account: name, date, key_digest: 'd'.repeat(64) } : null,
          date,
          path,
          source,
        })),
      ),
      last_pad: { date: '2026-10-01', source: 'Equity:Adjustments' },
    }
  if (name === 'Assets:India:FD')
    return {
      ...base,
      open: open(
        '2025-04-01',
        ['INR'],
        [
          { key: 'account-type', value: 'cd' },
          { key: 'interest-rate', value: '7.10%' },
          { key: 'maturity-date', value: '2027-03-31' },
          { key: 'interest-account', value: 'Income:Interest:FD' },
        ],
      ),
      recognised: [
        { key: 'account-type', spelling_found: 'account-type', applies: true },
        { key: 'interest-rate', spelling_found: 'interest-rate', applies: true },
        { key: 'maturity-date', spelling_found: 'maturity-date', applies: true },
        { key: 'interest-account', spelling_found: 'interest-account', applies: true },
      ],
    }
  if (name === 'Assets:India:Savings')
    return {
      ...base,
      open: open(
        '2021-06-01',
        ['INR'],
        [
          { key: 'account_type', value: 'fd' },
          { key: 'maturity_date', value: '2027-03-31' },
        ],
      ),
      recognised: [
        { key: 'account-type', spelling_found: 'account_type', applies: true },
        { key: 'maturity-date', spelling_found: 'maturity_date', applies: false },
      ],
    }
  return base
}

const field = (key: string, label: string, kind: string, more: Record<string, unknown> = {}) => ({
  key,
  spellings: [key, key.replace('-', '_')],
  label,
  hint: '',
  kind,
  values: null,
  requires: null,
  applies_to: { kinds: ['Assets'], cash_only: true },
  account_kinds: null,
  ...more,
})

/** `metadata.vocabulary`'s answer (the registry's fields, in its order, and Beancount's booking methods). */
export const VOCABULARY = {
  fields: [
    field('account-type', 'Account type', 'list', {
      values: [
        { value: 'savings', label: 'Savings account' },
        { value: 'checking', label: 'Checking account' },
        { value: 'cd', label: 'CD or fixed deposit' },
      ],
    }),
    field('interest-rate', 'Interest rate', 'percent', { requires: { key: 'account-type', values: ['cd'] } }),
    field('maturity-date', 'Matures on', 'date', { requires: { key: 'account-type', values: ['cd'] } }),
    field('interest-account', 'Interest income account', 'account', {
      requires: { key: 'account-type', values: ['cd'] },
      account_kinds: ['Income'],
    }),
  ],
  booking: ['STRICT', 'STRICT_WITH_SIZE', 'NONE', 'AVERAGE', 'FIFO', 'LIFO', 'HIFO'].map((method) => ({
    method,
    label: method,
    line: '',
    available: method !== 'AVERAGE',
    why_not: method === 'AVERAGE' ? 'Average cost is not offered: Finzytrack keeps each lot’s own cost.' : null,
  })),
  default_booking: 'STRICT',
}

const posting = (account: string, amount: string, index: number) => ({
  account,
  account_kind: 'Assets',
  amount,
  commodity: 'EUR',
  cost_amount: null,
  cost_commodity: null,
  cost_date: null,
  cost_label: null,
  memo: null,
  price_amount: null,
  price_commodity: null,
  source_index: index,
  price_written: null,
  cost_written: null,
  auto: false,
  balance_after: null,
})

/** `transactions.list`'s answer to the panel's `limit 1` read: the newest or oldest transaction of the account and the
 * count (Checking's 298; any other account's 12). */
export function spanAnswer(query: Readonly<Record<string, string>>) {
  const account = query['account'] ?? ''
  const checking = account === 'Assets:Bank:Checking'
  const oldest = query['direction'] === 'asc'
  const date = checking ? (oldest ? '2019-01-02' : '2026-11-29') : oldest ? '2026-01-05' : '2026-12-10'
  const item = {
    id: 't1',
    content_hash: 'h1',
    key_digest: 'e'.repeat(64),
    date,
    flag: '*',
    payee: 'Market Hall',
    narration: 'Invented transaction',
    tags: [],
    links: [],
    memo: null,
    document_count: 0,
    postings: [posting(account, '-10.00', 0), posting('Expenses:Food:Groceries', '10.00', 1)],
    unbalanced: null,
  }
  return { items: [item], next_cursor: null, prev_cursor: null, total: checking ? 298 : 12 }
}
