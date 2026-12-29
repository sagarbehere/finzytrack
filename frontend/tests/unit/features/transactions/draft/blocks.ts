// Invented transactions for the draft model's tests (INV-23): blocks as `transactions.list` answers them.
import type { HeldTarget, TransactionItem, TransactionPosting } from '../../../../../src/api/schemas'
import type { Draft, DraftStep } from '../../../../../src/features/transactions/draft/draft'
import type { TxnView } from '../../../../../src/features/transactions/draft/view'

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

/** The view of a row with a step (an edited row), or the test fails. */
export function edited(v: TxnView): Extract<TxnView, { kind: 'edited' }> {
  if (v.kind !== 'edited') throw new Error(`expected an edited row, got ${v.kind}`)
  return v
}

/** The block a row with no step (`listed`) or a deleted row shows, or the test fails. */
export function shown(v: TxnView): TransactionItem {
  if (v.kind === 'edited') throw new Error('expected a listed or deleted row, got an edited one')
  return v.item
}

/** The booked fields an edited line carries: none, by its type (the owner's "Build from written"); this reads the
 * object, so a booked field added at runtime is seen too. */
export function bookedOn(l: object | undefined): string[] {
  const booked = [
    'amount',
    'account_kind',
    'balance_after',
    'cost_amount',
    'cost_commodity',
    'cost_date',
    'cost_label',
    'price_amount',
  ]
  return l === undefined ? ['(no line)'] : booked.filter((k) => k in l)
}

let counting = false
let reads = 0

/** `o` behind a proxy that counts each property read while `countReads` runs (an array's index reads included). */
export function counted<T extends object>(o: T): T {
  return new Proxy(o, {
    get(target, key, receiver) {
      if (counting) reads++
      return Reflect.get(target, key, receiver) as unknown
    },
  })
}

/** The draft with every step's targets and exclusions behind counting proxies (the arrays and each target), so a scan
 * of a step's rows, by index or by iterator, is counted (V3-4). */
export function withCountedTargets(d: Draft): Draft {
  const steps = d.steps.map((s): DraftStep => {
    const scope = s.scope
    if (scope?.kind === 'targets')
      return { ...s, scope: { ...scope, targets: counted(scope.targets.map((t) => counted(t))) } }
    if (scope?.kind === 'all' && scope.excluded !== undefined)
      return { ...s, scope: { ...scope, excluded: counted(scope.excluded.map((t) => counted(t))) } }
    return s
  })
  return { steps, bases: d.bases }
}

/** Element reads while `run` runs: every element an array, set or map yields to an iterator or a callback, every
 * property read of a `counted` object, and every index read of an array `Array.from` makes (V2-3, V3-4: the cost is
 * counted, never timed; EP-28). */
export function countReads(run: () => void): number {
  reads = 0
  const saved: [object, PropertyKey, unknown][] = []
  const swap = (owner: object, key: PropertyKey, make: (orig: (...a: unknown[]) => unknown) => unknown): void => {
    const orig = (owner as Record<PropertyKey, (...a: unknown[]) => unknown>)[key] as (...a: unknown[]) => unknown
    saved.push([owner, key, orig])
    ;(owner as Record<PropertyKey, unknown>)[key] = make(orig)
  }
  const iter = (proto: object, key: PropertyKey): void => {
    swap(
      proto,
      key,
      (orig) =>
        function (this: unknown, ...a: unknown[]) {
          const it = orig.apply(this, a) as Iterator<unknown>
          return {
            next() {
              const r = it.next()
              if (r.done !== true) reads++
              return r
            },
            [Symbol.iterator]() {
              return this
            },
          }
        },
    )
  }
  const each = (proto: object, key: string): void => {
    swap(
      proto,
      key,
      (orig) =>
        function (this: unknown, cb: (...a: unknown[]) => unknown, ...rest: unknown[]) {
          return orig.call(
            this,
            function (this: unknown, ...a: unknown[]) {
              reads++
              return cb.apply(this, a)
            },
            ...rest,
          )
        },
    )
  }
  for (const k of ['find', 'findIndex', 'some', 'every', 'filter', 'map', 'forEach', 'flatMap'])
    each(Array.prototype, k)
  for (const k of [Symbol.iterator, 'values', 'keys', 'entries']) {
    iter(Array.prototype, k)
    iter(Set.prototype, k)
    iter(Map.prototype, k)
  }
  each(Set.prototype, 'forEach')
  each(Map.prototype, 'forEach')
  swap(
    Array,
    'from',
    (orig) =>
      function (this: unknown, ...a: unknown[]) {
        return counted(orig.apply(this, a) as object)
      },
  )
  counting = true
  try {
    run()
  } finally {
    counting = false
    for (const [owner, key, orig] of saved.reverse()) (owner as Record<PropertyKey, unknown>)[key] = orig
  }
  return reads
}
