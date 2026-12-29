// Invented transactions for the draft model's tests (INV-23): blocks as `transactions.list` answers them.
import type { HeldTarget, TransactionItem, TransactionPosting } from '../../../../../src/api/schemas'

export function line(over: Partial<Record<keyof TransactionPosting, unknown>> = {}): TransactionPosting {
  return {
    account: 'Expenses:Uncategorized',
    account_kind: 'Expenses',
    amount: '10.00',
    commodity: 'EUR',
    cost_amount: null,
    cost_commodity: null,
    cost_date: null,
    cost_label: null,
    memo: null,
    price_amount: null,
    price_commodity: null,
    source_index: 0,
    price_written: null,
    cost_written: null,
    auto: false,
    balance_after: null,
    ...over,
  } as TransactionPosting
}

/** Transaction `n`: two written postings (`Expenses:Uncategorized` 10.00 EUR at place 0, `Assets:Bank` -10.00 EUR at
 * place 1), key digest `d<n>` unless given. */
export function block(n: number, over: Partial<Record<keyof TransactionItem, unknown>> = {}): TransactionItem {
  return {
    id: `t${String(n)}`,
    content_hash: `h${String(n)}`,
    key_digest: `d${String(n)}`,
    date: '2026-11-29',
    flag: '*',
    payee: 'Café Roma',
    narration: 'Lunch',
    tags: ['food'],
    links: [],
    document_count: 0,
    unbalanced: null,
    memo: null,
    postings: [line(), line({ account: 'Assets:Bank', account_kind: 'Assets', amount: '-10.00', source_index: 1 })],
    ...over,
  } as TransactionItem
}

/** The same transaction read again after a change elsewhere: the same reference, another key digest. */
export function changed(
  b: TransactionItem,
  digest: string,
  over: Partial<Record<keyof TransactionItem, unknown>> = {},
) {
  return { ...b, key_digest: digest, ...over } as TransactionItem
}

export const everywhere = (): boolean => true

/** Transaction `n` as a step's target, `{t<n>, h<n>, d<n>}`. */
export function held(n: number): HeldTarget {
  return { id: `t${String(n)}`, content_hash: `h${String(n)}`, key_digest: `d${String(n)}` }
}

export const nowhere = (): boolean => false
