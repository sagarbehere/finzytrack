// [CAP-TXN-MODIFIED] [CAP-TXN-OPLOG] S1059 fix round 2: the confirming verifier's findings (V2-1..V2-6), each as the case
// that failed on dc108512 beside its near miss (EP-29). V2-1 follows the owner's rule of 2026-12-29 ("Whole row: written
// only"): a row with a step is drawn from what is written, on every line. Expected values from that rule, the spec and
// the contract, never from this code. Invented data (INV-23).
import { readFileSync } from 'node:fs'
import { resolve as resolvePath } from 'node:path'

import { describe, expect, it } from 'vitest'

import type { AllScope, StepAnswer, TransactionItem } from '../../../../../src/api/schemas'
import {
  addHandStep,
  addScopeStep,
  changedElsewhere,
  EMPTY_DRAFT,
  NOT_EDITABLE,
  rebase,
  twinKeys,
  undoable,
  type Draft,
  type HandAction,
  type Made,
} from '../../../../../src/features/transactions/draft/draft'
import { decodeStep, SHAPES, UNKNOWN_STEP } from '../../../../../src/features/transactions/draft/encode'
import { UNSTATED, viewOf } from '../../../../../src/features/transactions/draft/view'
import { block, changed, everywhere, held, line, nowhere } from './blocks'

function ok(made: Made): Draft {
  if (!made.ok) throw new Error(made.why)
  return made.draft
}
function hand(d: Draft, id: string, blocks: readonly TransactionItem[], action: HandAction): Draft {
  return ok(addHandStep(d, { id, label: '', blocks, action, onScreen: everywhere, ambiguous: nowhere }))
}
function viewAfter(b: TransactionItem, ...actions: HandAction[]) {
  return viewOf(
    b,
    actions.reduce((d, a, i) => hand(d, `s${String(i)}`, [b], a), EMPTY_DRAFT),
  )
}

type Schema = {
  required?: string[]
  properties: Record<string, Record<string, unknown>>
}
const SCHEMAS = (
  JSON.parse(readFileSync(resolvePath(import.meta.dirname, '../../../../../../contracts/openapi.json'), 'utf8')) as {
    components: { schemas: Record<string, Schema> }
  }
).components.schemas

const NO_COST = { form: '{}', per: null, total: null, commodity: null, date: null, label: null }
// `-5 VTI {}` in Assets:BrokerA, booked from two of BrokerA's lots (-3 at 100.00 USD, -2 at 120.00 USD)
const SPLIT = block(7, {
  postings: [
    line({
      account: 'Assets:BrokerA',
      amount: '-3',
      commodity: 'VTI',
      cost_amount: '100.00',
      cost_commodity: 'USD',
      cost_date: '2024-01-05',
      cost_written: NO_COST,
      balance_after: [{ commodity: 'VTI', units: '7' }],
    }),
    line({
      account: 'Assets:BrokerA',
      amount: '-2',
      commodity: 'VTI',
      cost_amount: '120.00',
      cost_commodity: 'USD',
      cost_date: '2024-02-05',
      cost_written: NO_COST,
      balance_after: [{ commodity: 'VTI', units: '5' }],
    }),
    line({
      account: 'Assets:Cash',
      amount: '600',
      commodity: 'USD',
      source_index: 1,
      balance_after: [{ commodity: 'USD', units: '900' }],
    }),
  ],
})

/** No booked figure on any line: the owner's rule. */
function writtenOnly(item: TransactionItem): boolean {
  return item.postings.every(
    (p) =>
      p.cost_amount === null &&
      p.cost_commodity === null &&
      p.cost_date === null &&
      p.cost_label === null &&
      p.price_amount === null &&
      p.balance_after === null &&
      p.source_index !== null,
  )
}

describe('V2-1: a row with any step is drawn from what is written only, on every line (owner, 2026-12-29)', () => {
  const cases: readonly [string, HandAction][] = [
    ['an account change on a two-lot sale', { kind: 'posting', source_index: 0, set: { account: 'Assets:BrokerB' } }],
    ['a commodity change', { kind: 'posting', source_index: 0, set: { commodity: 'VXUS' } }],
    ['replace_account', { kind: 'replace_account', from_account: 'Assets:BrokerA', to_account: 'Assets:BrokerB' }],
    ['a payee-only edit', { kind: 'set', field: 'payee', value: 'Broker' }],
    ['a tag', { kind: 'tags', add: ['trip'] }],
  ]
  for (const [name, action] of cases)
    it(`${name}: one written line per posting, no lot, cost or balance shown`, () => {
      const v = viewAfter(SPLIT, action)
      expect(v.item.postings).toHaveLength(2)
      expect(writtenOnly(v.item)).toBe(true)
      // the sale's units are the written posting's, which the list does not state: worked out when you save
      expect([v.item.postings[0]?.amount, v.unstated.has('posting:0:units')]).toEqual([null, true])
      // the written cost spec stays as written
      expect(v.item.postings[0]?.cost_written).toEqual(NO_COST)
    })

  it('the moved sale shows BrokerB with none of BrokerA’s lot figures', () => {
    const v = viewAfter(SPLIT, { kind: 'posting', source_index: 0, set: { account: 'Assets:BrokerB' } })
    expect(v.item.postings.map((p) => [p.account, p.amount, p.cost_amount])).toEqual([
      ['Assets:BrokerB', null, null],
      ['Assets:Cash', '600', null],
    ])
    expect(v.old.get('posting:0:account')).toBe('Assets:BrokerA')
  })

  it('old values are the written ones: a split’s units are not stated, a one-line posting’s are', () => {
    expect(
      viewAfter(SPLIT, { kind: 'posting', source_index: 0, set: { units: '-6' } }).old.get('posting:0:units'),
    ).toBe(UNSTATED)
    expect(
      viewAfter(SPLIT, { kind: 'posting', source_index: 1, set: { units: '601' } }).old.get('posting:1:units'),
    ).toBe('600')
  })

  it('near miss: a row with no step is the block as the list gave it, lots and all', () => {
    expect(viewOf(SPLIT, EMPTY_DRAFT).item).toEqual(SPLIT)
    const other = hand(EMPTY_DRAFT, 's1', [block(1)], { kind: 'delete' })
    expect(viewOf(SPLIT, other).item).toEqual(SPLIT)
  })
})

describe('V2-2: twins with one key digest are a stated limit', () => {
  it('two identical entries look like one row given twice: twinKeys cannot name them (the save’s TARGET_AMBIGUOUS refuses)', () => {
    expect(twinKeys([block(1), block(1)]).size).toBe(0)
    expect(twinKeys([block(1), block(1, { key_digest: 'other' })]).size).toBe(1)
  })
})

/** Element reads while `run` runs: every element an array, set or map yields to an iterator or a callback (V2-3: the
 * cost is counted, never timed; EP-28). */
function countReads(run: () => void): number {
  let n = 0
  const saved: [object, PropertyKey, unknown][] = []
  const iter = (proto: object, key: PropertyKey): void => {
    const orig = (proto as Record<PropertyKey, (...a: unknown[]) => Iterator<unknown>>)[key] as (
      ...a: unknown[]
    ) => Iterator<unknown>
    saved.push([proto, key, orig])
    ;(proto as Record<PropertyKey, unknown>)[key] = function (this: unknown, ...a: unknown[]) {
      const it = orig.apply(this, a)
      return {
        next() {
          const r = it.next()
          if (r.done !== true) n++
          return r
        },
        [Symbol.iterator]() {
          return this
        },
      }
    }
  }
  const each = (proto: object, key: string): void => {
    const orig = (proto as Record<string, (...a: unknown[]) => unknown>)[key] as (...a: unknown[]) => unknown
    saved.push([proto, key, orig])
    ;(proto as Record<string, unknown>)[key] = function (
      this: unknown,
      cb: (...a: unknown[]) => unknown,
      ...rest: unknown[]
    ) {
      return orig.call(
        this,
        function (this: unknown, ...a: unknown[]) {
          n++
          return cb.apply(this, a)
        },
        ...rest,
      )
    }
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
  try {
    run()
  } finally {
    for (const [proto, key, orig] of saved.reverse()) (proto as Record<PropertyKey, unknown>)[key] = orig
  }
  return n
}

describe('V2-3: the stated cost (B.2.3), counted', () => {
  function draftOf(n: number): { d: Draft; rows: TransactionItem[] } {
    const rows = Array.from({ length: n }, (_, i) => block(i))
    let d = hand(EMPTY_DRAFT, 'a', rows, { kind: 'set', field: 'payee', value: 'x' })
    d = hand(d, 'b', rows, { kind: 'set', field: 'narration', value: 'y' })
    const scope: AllScope = {
      kind: 'all',
      filters: {} as AllScope['filters'],
      excluded: rows.map((b) => held(Number(b.id.slice(1)))),
      at_step: { ledger_version: 'v', count: n },
    }
    d = ok(addScopeStep(d, { id: 'c', label: '', scope, action: { kind: 'set', field: 'flag', value: '!' } }))
    return { d, rows }
  }

  it('a row’s view and an undo across other fields read the same number of elements at any draft size', () => {
    const reads = (n: number) => {
      const { d, rows } = draftOf(n)
      const last = rows[n - 1] as TransactionItem
      viewOf(last, d, () => true)
      undoable(d, 'a') // warm the per-draft index and the steps' footprints (built once, O(n))
      return [countReads(() => viewOf(last, d, () => true)), countReads(() => undoable(d, 'a'))]
    }
    const small = reads(200)
    expect(reads(3000)).toEqual(small)
  })

  it('an undo across a later step on the same field and other rows reads in proportion to the rows, not their square', () => {
    const reads = (n: number) => {
      const a = Array.from({ length: n }, (_, i) => block(i))
      const b = Array.from({ length: n }, (_, i) => block(i + n))
      let d = hand(EMPTY_DRAFT, 'a', a, { kind: 'set', field: 'payee', value: 'x' })
      d = hand(d, 'b', b, { kind: 'set', field: 'payee', value: 'y' })
      expect(undoable(d, 'a').ok).toBe(true)
      return countReads(() => undoable(d, 'a'))
    }
    const r1 = reads(200)
    const r2 = reads(1600)
    // eight times the rows: about eight times the reads (linear), never sixty-four (every pair compared)
    expect(r2).toBeLessThan(r1 * 12)
    expect(r2).toBeGreaterThan(0)
  })
})

describe('V2-4: a row no file holds any more (a plugin’s now)', () => {
  it('is marked changed elsewhere and Apply my edit refuses it as not editable', () => {
    const d = hand(EMPTY_DRAFT, 's1', [block(1)], { kind: 'set', field: 'payee', value: 'x' })
    const now = changed(block(1), 'x', { key_digest: null })
    expect(changedElsewhere(d, now)).toBe(true)
    expect(viewOf(now, d).stale).toBe(true)
    expect(rebase(d, { id: 'r', label: '', blocks: [now], ambiguous: nowhere }).made).toEqual({
      ok: false,
      why: NOT_EDITABLE,
    })
  })
})

describe('V2-5, V2-6: the decoder’s shapes are the contract’s', () => {
  const base = { id: 'r.0', label: '', reached_off_screen: false }
  const T = { kind: 'targets', targets: [held(1)] }

  it('refuses a nested part missing what it requires, a wrong type, an empty list', () => {
    const bad = [
      { ...base, scope: T, action: { kind: 'posting_add', posting: { units: '1' } } },
      { ...base, scope: T, action: { kind: 'posting_add', posting: { account: 'A', cost: { per: '1' } } } },
      {
        ...base,
        scope: T,
        action: { kind: 'posting_add', posting: { account: 'A', meta: [{ key: 'k', type: 'text' }] } },
      },
      {
        ...base,
        scope: {
          kind: 'all',
          filters: {},
          at_step: { ledger_version: 'v', count: 1 },
          excluded: [{ id: 't1', content_hash: 'h1', key_digest: null }],
        },
        action: { kind: 'delete' },
      },
      { ...base, scope: T, action: { kind: 'posting', source_index: '0', set: { units: '5' } } },
      { ...base, scope: T, action: { kind: 'posting', source_index: 1.5, set: { units: '5' } } },
      { ...base, scope: T, action: { kind: 'posting', source_index: 0, set: { units: 5 } } },
      { ...base, scope: { kind: 'targets', targets: [] }, action: { kind: 'delete' } },
      {
        ...base,
        scope: null,
        action: { kind: 'add', transaction: { date: '2026-01-01', narration: 'x', postings: [] } },
      },
      {
        ...base,
        scope: { kind: 'all', filters: {}, at_step: { ledger_version: 'v', count: '1' } },
        action: { kind: 'delete' },
      },
    ]
    for (const b of bad)
      expect([b, decodeStep(b as unknown as StepAnswer)]).toEqual([b, { ok: false, why: UNKNOWN_STEP }])
    const good = {
      ...base,
      scope: T,
      action: { kind: 'posting', source_index: 0, set: { units: '5', cost: { form: '{}' } } },
    }
    expect(decodeStep(good as unknown as StepAnswer).ok).toBe(true)
  })

  it('[inventory] every part, text, whole number and non-empty list of each shape is the contract’s', () => {
    const refs = (x: unknown): string[] =>
      x !== null && typeof x === 'object'
        ? Object.entries(x).flatMap(([k, v]) => (k === '$ref' ? [String(v).split('/').at(-1) as string] : refs(v)))
        : []
    const kinds = (v: Record<string, unknown>): string[] =>
      Array.isArray(v['anyOf'])
        ? (v['anyOf'] as Record<string, unknown>[]).flatMap(kinds)
        : [typeof v['type'] === 'string' ? v['type'] : '$ref' in v ? 'ref' : '?']
    for (const [name, shape] of Object.entries(SHAPES)) {
      const props = SCHEMAS[name]?.properties ?? {}
      const parts = Object.entries(props)
        .filter(([, v]) => refs(v).some((r) => r in SHAPES))
        .map(([k]) => k)
      const only = (t: string) =>
        Object.entries(props)
          .filter(([, v]) => {
            const ks = kinds(v).filter((k) => k !== 'null')
            return ks.length === 1 && ks[0] === t
          })
          .map(([k]) => k)
          .sort()
      const nonEmpty = Object.entries(props)
        .filter(([, v]) => typeof v['minItems'] === 'number' && v['minItems'] >= 1)
        .map(([k]) => k)
        .sort()
      expect([name, Object.keys(shape.parts ?? {}).sort()]).toEqual([name, parts.sort()])
      expect([name, [...shape.strings].sort()]).toEqual([name, only('string')])
      expect([name, [...(shape.integers ?? [])].sort()]).toEqual([name, only('integer')])
      expect([name, [...(shape.nonEmpty ?? [])].sort()]).toEqual([name, nonEmpty])
    }
  })
})
