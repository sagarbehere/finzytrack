// [CAP-TXN-MODIFIED] [CAP-TXN-OPLOG] S1059 fix round 3: the confirming verifier's findings (V3-1..V3-6) on the owner's
// rule of 2026-12-29, "Build from written": a row with a step is its own type, built from the written fields only.
// Each case beside its near miss (EP-29); expected values from that rule and the contract. Invented data (INV-23).
import { readFileSync } from 'node:fs'
import { resolve as resolvePath } from 'node:path'

import { describe, expect, it } from 'vitest'

import type { StepAnswer, TransactionItem } from '../../../../../src/api/schemas'
import {
  addHandStep,
  EMPTY_DRAFT,
  type Draft,
  type HandAction,
} from '../../../../../src/features/transactions/draft/draft'
import { decodeStep, UNKNOWN_STEP } from '../../../../../src/features/transactions/draft/encode'
import {
  BOOKED_BLOCK_FIELDS,
  BOOKED_POSTING_FIELDS,
  viewOf,
  WRITTEN_BLOCK_FIELDS,
  WRITTEN_POSTING_FIELDS,
  type EditedLine,
  type EditedRow,
} from '../../../../../src/features/transactions/draft/view'
import { block, edited, everywhere, held, line, nowhere } from './blocks'

function hand(d: Draft, id: string, blocks: readonly TransactionItem[], action: HandAction): Draft {
  const m = addHandStep(d, { id, label: '', blocks, action, onScreen: everywhere, ambiguous: nowhere })
  if (!m.ok) throw new Error(m.why)
  return m.draft
}
function viewAfter(b: TransactionItem, ...actions: HandAction[]) {
  return edited(
    viewOf(
      b,
      actions.reduce((d, a, i) => hand(d, `s${String(i)}`, [b], a), EMPTY_DRAFT),
    ),
  )
}

const SCHEMAS = (
  JSON.parse(readFileSync(resolvePath(import.meta.dirname, '../../../../../../contracts/openapi.json'), 'utf8')) as {
    components: { schemas: Record<string, { properties: Record<string, unknown> }> }
  }
).components.schemas

describe('V3-1..V3-3: an edited row is built from what is written, by construction', () => {
  it('[inventory] every field the list gives is classified written or booked (the contract’s TransactionBlock, PostingItem)', () => {
    const block = Object.keys(SCHEMAS['TransactionBlock']?.properties ?? {}).sort()
    expect([...WRITTEN_BLOCK_FIELDS, ...BOOKED_BLOCK_FIELDS, 'postings'].sort()).toEqual(block)
    const posting = Object.keys(SCHEMAS['PostingItem']?.properties ?? {}).sort()
    expect([...WRITTEN_POSTING_FIELDS, ...BOOKED_POSTING_FIELDS].sort()).toEqual(posting)
  })

  it('an edited row holds the written fields and nothing else, at runtime too', () => {
    const v = viewAfter(block(1), { kind: 'set', field: 'payee', value: 'x' })
    expect(Object.keys(v.row).sort()).toEqual([...WRITTEN_BLOCK_FIELDS, 'lines'].sort())
    for (const l of v.row.lines) expect(Object.keys(l).sort()).toEqual([...WRITTEN_POSTING_FIELDS, 'units'].sort())
  })

  it('[type] the compiler refuses a booked field on an edited row or line', () => {
    const v = viewAfter(block(1), { kind: 'set', field: 'payee', value: 'x' })
    const row: EditedRow = v.row
    const l = row.lines[0] as EditedLine
    // @ts-expect-error `unbalanced` is Beancount's: not on an edited row
    expect(row.unbalanced).toBeUndefined()
    // @ts-expect-error `postings` are the list's booked lines: an edited row has `lines`
    expect(row.postings).toBeUndefined()
    // @ts-expect-error `amount` is the booked units: an edited line has `units`
    expect(l.amount).toBeUndefined()
    // @ts-expect-error the running balance is booked
    expect(l.balance_after).toBeUndefined()
    // @ts-expect-error a booked cost
    expect(l.cost_amount).toBeUndefined()
    // @ts-expect-error a booked price
    expect(l.price_amount).toBeUndefined()
  })

  it('V3-1: an edit that fixes the balance shows no old "unbalanced"; it is worked out at save', () => {
    const off = block(1, {
      unbalanced: [{ commodity: 'INR', residual: '0.10', tolerance: '0.005' }],
      postings: [
        line({ amount: '10.10', commodity: 'INR' }),
        line({ account: 'Assets:Bank', amount: '-10.00', commodity: 'INR', source_index: 1 }),
      ],
    })
    const v = viewAfter(off, { kind: 'posting', source_index: 0, set: { units: '10.00' } })
    expect('unbalanced' in v.row).toBe(false)
    expect(v.unstated.has('unbalanced')).toBe(true)
  })

  it('V3-2: a line whose units are left out states no commodity (Beancount fills it in)', () => {
    const auto = block(2, {
      postings: [
        line({ amount: '10.00', commodity: 'EUR' }),
        line({ account: 'Assets:Cash', amount: '-10.00', commodity: 'EUR', source_index: 1, auto: true }),
      ],
    })
    const v = viewAfter(auto, { kind: 'posting', source_index: 0, set: { commodity: 'USD' } })
    expect(v.row.lines[1]).toMatchObject({ units: null, auto: true, commodity: null })
    expect([v.unstated.has('posting:1:units'), v.unstated.has('posting:1:commodity')]).toEqual([true, true])
    // near miss: a line with its units written states its commodity
    expect(v.row.lines[0]).toMatchObject({ units: '10.00', commodity: 'USD' })
  })

  it('V3-3: a line left out that Beancount books in two commodities is one written line, units left out', () => {
    const multi = block(3, {
      postings: [
        line({ amount: '10.00', commodity: 'EUR' }),
        line({ account: 'Expenses:Other', amount: '5.00', commodity: 'USD', source_index: 1 }),
        line({ account: 'Assets:Cash', amount: '-10.00', commodity: 'EUR', source_index: 2, auto: true }),
        line({ account: 'Assets:Cash', amount: '-5.00', commodity: 'USD', source_index: 2, auto: true }),
      ],
    })
    const v = viewAfter(multi, { kind: 'set', field: 'payee', value: 'x' })
    expect(v.row.lines.map((l) => [l.source_index, l.account, l.units, l.auto, l.commodity])).toEqual([
      [0, 'Expenses:Uncategorized', '10.00', false, 'EUR'],
      [1, 'Expenses:Other', '5.00', false, 'USD'],
      [2, 'Assets:Cash', null, true, null],
    ])
  })
})

describe('V3-5: old values are only what the user’s steps changed', () => {
  it('a payee-only edit on a two-lot sale changes the payee and nothing else', () => {
    const split = block(7, {
      postings: [
        line({ account: 'Assets:BrokerA', amount: '-3', commodity: 'VTI' }),
        line({ account: 'Assets:BrokerA', amount: '-2', commodity: 'VTI' }),
        line({ account: 'Assets:Cash', amount: '600', commodity: 'USD', source_index: 1 }),
      ],
    })
    const v = viewAfter(split, { kind: 'set', field: 'payee', value: 'Broker' })
    expect([...v.old.keys()]).toEqual(['payee'])
    expect(v.rebooked).toBe(false)
  })
})

describe('V3-6: the decoder checks each field’s kind and allowed values, from the contract', () => {
  const base = { id: 'r.0', label: '', reached_off_screen: false }
  const T = { kind: 'targets', targets: [held(1)] }
  it('refuses a list given as a text, a wrong kind, a value outside the allowed ones', () => {
    const bad = [
      { ...base, scope: T, action: { kind: 'tags', add: 'abc', remove: [] } },
      { ...base, scope: T, action: { kind: 'tags', add: [1] } },
      { ...base, scope: T, action: { kind: 'set', field: 'date', value: 20260101 } },
      { ...base, scope: T, action: { kind: 'set', field: 'tags', value: [1, 2] } },
      { ...base, scope: T, action: { kind: 'set', field: 'postings', value: 'x' } },
      { ...base, scope: T, action: { kind: 'meta', op: 'drop', key: 'k' } },
      { ...base, scope: T, action: { kind: 'meta', op: 'set', key: 'k', type: 'money', value: '1' } },
      { ...base, scope: T, action: { kind: 'posting', source_index: 0, set: { cost: { form: '{x}' } } } },
      {
        ...base,
        scope: T,
        action: { kind: 'posting', source_index: 0, set: { price: { form: '#', number: '1', currency: 'USD' } } },
      },
      { ...base, scope: T, action: { kind: 'posting', source_index: 0, clear: ['amount'] } },
      { ...base, scope: T, action: { kind: 'append', field: 'date', text: 'x' } },
      { ...base, scope: T, action: { kind: 'delete', extra: 1 } },
    ]
    for (const b of bad)
      expect([b, decodeStep(b as unknown as StepAnswer)]).toEqual([b, { ok: false, why: UNKNOWN_STEP }])
  })

  it('near misses: each allowed kind and value is read', () => {
    const good = [
      { ...base, scope: T, action: { kind: 'tags', add: ['abc'], remove: [] } },
      { ...base, scope: T, action: { kind: 'set', field: 'tags', value: ['a', 'b'] } },
      { ...base, scope: T, action: { kind: 'set', field: 'payee', value: null } },
      { ...base, scope: T, action: { kind: 'meta', op: 'set', key: 'k', type: 'amount', value: '1 USD' } },
      {
        ...base,
        scope: T,
        action: { kind: 'posting', source_index: 0, set: { cost: { form: '{{}}' } }, clear: ['price'] },
      },
    ]
    for (const g of good) expect([g, decodeStep(g as unknown as StepAnswer).ok]).toEqual([g, true])
  })
})
