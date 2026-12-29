// [CAP-TXN-MODIFIED] S1059 fix round 4: the short confirming check's Lows (V4-1..V4-4), on the owner's rule "Build from
// written". Each case beside its near miss (EP-29). Invented data (INV-23).
import { readFileSync } from 'node:fs'
import { resolve as resolvePath } from 'node:path'

import { describe, expect, it } from 'vitest'

import type { TransactionItem } from '../../../../../src/api/schemas'
import {
  addHandStep,
  EMPTY_DRAFT,
  type Draft,
  type HandAction,
} from '../../../../../src/features/transactions/draft/draft'
import { viewOf, WRITTEN_COST_FIELDS, WRITTEN_PRICE_FIELDS } from '../../../../../src/features/transactions/draft/view'
import { block, edited, everywhere, line, nowhere } from './blocks'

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

describe('V4-1: any line’s commodity that is not written is worked out at save', () => {
  it('a cleared commodity on a line with its units written', () => {
    const v = viewAfter(block(1), { kind: 'posting', source_index: 1, clear: ['commodity'] })
    expect(v.row.lines[1]).toMatchObject({ units: '-10.00', commodity: null })
    expect([v.unstated.has('posting:1:commodity'), v.unstated.has('posting:1:units')]).toEqual([true, false])
  })

  it('an added line with units and no commodity; one with neither (m5, m9)', () => {
    const units = viewAfter(block(1), { kind: 'posting_add', posting: { account: 'Assets:Card', units: '-1.00' } })
    expect(units.row.lines[2]).toMatchObject({ units: '-1.00', auto: false, commodity: null })
    expect([units.unstated.has('posting:+0:commodity'), units.unstated.has('posting:+0:units')]).toEqual([true, false])
    const bare = viewAfter(block(1), { kind: 'posting_add', posting: { account: 'Assets:Card' } })
    expect(bare.row.lines[2]).toMatchObject({ units: null, auto: true, commodity: null })
    expect([bare.unstated.has('posting:+0:units'), bare.unstated.has('posting:+0:commodity')]).toEqual([true, true])
  })

  it('near miss: a line with both written states both', () => {
    const v = viewAfter(block(1), { kind: 'set', field: 'payee', value: 'x' })
    expect([v.unstated.has('posting:0:units'), v.unstated.has('posting:0:commodity')]).toEqual([false, false])
  })
})

describe('V4-3: written cost and price are copied by name, held to the contract', () => {
  it('[inventory] the copied parts are the contract’s CostWritten and PriceWritten', () => {
    expect([...WRITTEN_COST_FIELDS].sort()).toEqual(Object.keys(SCHEMAS['CostWritten']?.properties ?? {}).sort())
    expect([...WRITTEN_PRICE_FIELDS].sort()).toEqual(Object.keys(SCHEMAS['PriceWritten']?.properties ?? {}).sort())
  })

  it('a field the list adds inside a written cost or price does not reach an edited line, and nothing is shared', () => {
    const cost = {
      form: '{}',
      per: '100',
      total: null,
      commodity: 'USD',
      date: null,
      label: null,
      booked_per: '100.00',
    }
    const price = { form: '@', amount: '5', booked: '5.00' }
    const b = block(5, {
      postings: [
        line({ amount: '10', commodity: 'VTI', cost_written: cost, price_written: price, price_commodity: 'USD' }),
        line({ account: 'Assets:Cash', amount: '-1000', commodity: 'USD', source_index: 1 }),
      ],
    })
    const l = viewAfter(b, { kind: 'set', field: 'payee', value: 'x' }).row.lines[0]
    expect(Object.keys(l?.cost_written ?? {}).sort()).toEqual([...WRITTEN_COST_FIELDS].sort())
    expect(Object.keys(l?.price_written ?? {}).sort()).toEqual([...WRITTEN_PRICE_FIELDS].sort())
    expect(l?.cost_written).not.toBe(b.postings[0]?.cost_written)
  })
})

describe('V4-4: memos are copied as written (m11, m17)', () => {
  it('the transaction’s and each line’s memo reach the edited row', () => {
    const b = block(1, {
      memo: 'from the bank',
      postings: [line({ memo: 'lunch with A' }), line({ account: 'Assets:Bank', amount: '-10.00', source_index: 1 })],
    })
    const v = viewAfter(b, { kind: 'set', field: 'payee', value: 'x' })
    expect([v.row.memo, v.row.lines[0]?.memo, v.row.lines[1]?.memo]).toEqual(['from the bank', 'lunch with A', null])
  })
})
