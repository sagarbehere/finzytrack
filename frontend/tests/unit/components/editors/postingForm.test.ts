// [CAP-TXN-INLINE-EDIT] [INV-15] The posting editor's rules, pure (S1058, A-transactions TS16; Part A "Amount with cost
// or price", Δ15 / Q4, R2-T12; B.2.3 the posting editor; S1010 RF-4). What the editor reads from the booked rows, what it
// shows, and what a change sends: the step's own shape (`PostingEdit`: `set` and `clear`), only the parts the user
// changed; a cost or a price whole.
// Must not pass: a units edit that sends the @@ total or the cost (Q4, RF-4); a cost edit that drops its date or label;
// an unchanged form that sends anything; a split or unwritten line opened as if its units were known.
import { describe, expect, it } from 'vitest'

import {
  changeOf,
  costEachLine,
  formOf,
  priceEachLine,
  readPosting,
  readsAs,
  autoLine,
  LABEL_MAX,
  type BookedPosting,
  type PostingFacts,
  type PostingForm,
} from '../../../../src/components/app/editors/postingForm'
import { parseCivilDate, type CivilDate } from '../../../../src/domain/brands'
import { parseMoney, type Money } from '../../../../src/domain/money'

const m = (text: string): Money => {
  const value = parseMoney(text)
  if (value === null) throw new TypeError(text)
  return value
}
const d = (text: string): CivilDate => {
  const value = parseCivilDate(text)
  if (value === null) throw new TypeError(text)
  return value
}
const row = (p: Partial<BookedPosting>): BookedPosting => ({
  account: 'Assets:Broker:VTI',
  amount: m('-10'),
  commodity: 'VTI',
  auto: false,
  source_index: 0,
  cost_written: null,
  price_written: null,
  price_commodity: null,
  cost_amount: null,
  cost_commodity: null,
  ...p,
})
// board 3's posting: −10 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD
const SALE = row({
  cost_written: { form: '{}', per: m('210.00'), total: null, commodity: 'USD', date: d('2024-01-03'), label: null },
  cost_amount: m('210.00'),
  cost_commodity: 'USD',
  price_written: { form: '@@', amount: m('2300.00') },
  price_commodity: 'USD',
})
const CASH = row({ account: 'Assets:Broker:Cash', amount: m('2300.00'), commodity: 'USD', source_index: 1 })
function facts(lines: readonly BookedPosting[], at = 0): PostingFacts {
  const read = readPosting(lines, at)
  if (read.kind !== 'ok') throw new Error(read.kind)
  return read.facts
}

describe('readPosting: what the booked rows state about the written posting', () => {
  it('one booked row at its written place: its units, commodity, cost and price as written', () => {
    const f = facts([SALE, CASH])
    expect(f).toMatchObject({ account: 'Assets:Broker:VTI', sourceIndex: 0, units: '-10', commodity: 'VTI' })
    expect(f.cost).toMatchObject({ form: '{}', per: '210.00', commodity: 'USD', date: '2024-01-03' })
    expect(f.price).toEqual({ form: '@@', amount: '2300.00', commodity: 'USD' })
    expect(f.auto).toEqual([])
  })
  it("an amount left out: no written units or commodity; Beancount's figure of each row at that place", () => {
    const lines = [
      row({ account: 'Expenses:Food', amount: m('84.30'), commodity: 'EUR', source_index: 0 }),
      row({ account: 'Assets:Bank', amount: m('-84.30'), commodity: 'EUR', auto: true, source_index: 1 }),
    ]
    const f = facts(lines, 1)
    expect(f.units).toBeNull()
    expect(f.commodity).toBeNull()
    expect(f.auto).toEqual([{ amount: '-84.30', commodity: 'EUR' }])
  })
  it('an amount left out booked in two currencies: both figures', () => {
    const lines = [
      row({ amount: m('-5.00'), commodity: 'EUR', auto: true, source_index: 2 }),
      row({ amount: m('-7.00'), commodity: 'USD', auto: true, source_index: 2 }),
    ]
    expect(facts(lines, 1).auto).toEqual([
      { amount: '-5.00', commodity: 'EUR' },
      { amount: '-7.00', commodity: 'USD' },
    ])
  })
  it('must not pass: a line booked as several lots is not opened as if its units were known', () => {
    const lots = [
      row({
        amount: m('-4'),
        cost_written: { form: '{}', per: null, total: null, commodity: null, date: null, label: null },
      }),
      row({
        amount: m('-6'),
        cost_written: { form: '{}', per: null, total: null, commodity: null, date: null, label: null },
      }),
      CASH,
    ]
    expect(readPosting(lots, 0)).toEqual({ kind: 'split', count: 2 })
    expect(readPosting(lots, 1)).toEqual({ kind: 'split', count: 2 })
    expect(readPosting(lots, 2).kind).toBe('ok')
  })
  it("must not pass: a line with no written posting (a pad's, a plugin's) is not opened", () => {
    expect(readPosting([row({ source_index: null })], 0)).toEqual({ kind: 'not_written' })
  })
})

describe('changeOf: what a kept edit sends (the step `PostingEdit`)', () => {
  it('must not pass: an unchanged form sends nothing', () => {
    const f = facts([SALE, CASH])
    expect(changeOf(f, formOf(f))).toEqual({ kind: 'unchanged' })
  })
  it('Q4: a units edit sends the units only; the @@ total and the cost stay as written', () => {
    const f = facts([SALE, CASH])
    const form: PostingForm = { ...formOf(f), units: m('-5') }
    expect(changeOf(f, form)).toEqual({
      kind: 'change',
      change: { kind: 'posting', source_index: 0, set: { units: '-5' }, clear: [] },
    })
  })
  it('RF-4: a units edit under a cost total sends no cost: the total stays', () => {
    const f = facts([
      row({
        amount: m('10'),
        cost_written: { form: '{{}}', per: null, total: m('2100.00'), commodity: 'USD', date: null, label: null },
      }),
    ])
    const out = changeOf(f, { ...formOf(f), units: m('5') })
    expect(out).toEqual({
      kind: 'change',
      change: { kind: 'posting', source_index: 0, set: { units: '5' }, clear: [] },
    })
  })
  it("a cost correction sends the whole cost, with the cost's date and label as written (RF-4's test)", () => {
    const f = facts([
      row({
        amount: m('10'),
        cost_written: {
          form: '{{}}',
          per: null,
          total: m('2100.00'),
          commodity: 'USD',
          date: d('2024-01-03'),
          label: 'lot A',
        },
      }),
    ])
    const form = formOf(f)
    const out = changeOf(f, { ...form, cost: { ...form.cost, amount: m('2150.00') } })
    expect(out).toEqual({
      kind: 'change',
      change: {
        kind: 'posting',
        source_index: 0,
        set: {
          cost: { form: '{{}}', per: null, total: '2150.00', currency: 'USD', date: '2024-01-03', label: 'lot A' },
        },
        clear: [],
      },
    })
  })
  it('a change of the date alone, or of the label alone, sends the whole cost (mutant same-cost-ignores-date)', () => {
    const f = facts([SALE, CASH])
    const form = formOf(f)
    expect(changeOf(f, { ...form, cost: { ...form.cost, date: d('2024-01-04') } })).toEqual({
      kind: 'change',
      change: {
        kind: 'posting',
        source_index: 0,
        set: { cost: { form: '{}', per: '210.00', total: null, currency: 'USD', date: '2024-01-04', label: null } },
        clear: [],
      },
    })
    expect(changeOf(f, { ...form, cost: { ...form.cost, label: 'lot A' } })).toMatchObject({
      change: { set: { cost: { date: '2024-01-03', label: 'lot A' } } },
    })
  })
  it('{per # total}: an edit of the per-unit part keeps the total part', () => {
    const f = facts([
      row({
        amount: m('10'),
        cost_written: { form: '{}', per: m('502.12'), total: m('9.95'), commodity: 'USD', date: null, label: null },
      }),
    ])
    const form = formOf(f)
    const out = changeOf(f, { ...form, cost: { ...form.cost, amount: m('502.00') } })
    expect(out).toMatchObject({
      kind: 'change',
      change: { set: { cost: { form: '{}', per: '502.00', total: '9.95' } } },
    })
  })
  it('a price edit sends the whole price; None clears it; None on the cost clears the cost', () => {
    const f = facts([SALE, CASH])
    const form = formOf(f)
    expect(changeOf(f, { ...form, price: { form: '@', amount: m('230.00'), currency: 'USD' } })).toEqual({
      kind: 'change',
      change: {
        kind: 'posting',
        source_index: 0,
        set: { price: { form: '@', number: '230.00', currency: 'USD' } },
        clear: [],
      },
    })
    expect(changeOf(f, { ...form, price: { ...form.price, form: 'none' } })).toEqual({
      kind: 'change',
      change: { kind: 'posting', source_index: 0, set: {}, clear: ['price'] },
    })
    expect(changeOf(f, { ...form, cost: { ...form.cost, form: 'none' } })).toEqual({
      kind: 'change',
      change: { kind: 'posting', source_index: 0, set: {}, clear: ['cost'] },
    })
  })
  it("the written scale is the user's: 10.0 → 10.00 is a change", () => {
    const f = facts([row({ amount: m('10.0'), commodity: 'EUR' })])
    expect(changeOf(f, { ...formOf(f), units: m('10.00') })).toMatchObject({ kind: 'change' })
  })
  it('emptying the units leaves the amount for Beancount to fill in (clear units); a picked commodity is set', () => {
    const f = facts([row({ amount: m('10'), commodity: 'EUR' })])
    expect(changeOf(f, { ...formOf(f), units: null })).toEqual({
      kind: 'change',
      change: { kind: 'posting', source_index: 0, set: {}, clear: ['units'] },
    })
    expect(changeOf(f, { ...formOf(f), commodity: 'USD' })).toEqual({
      kind: 'change',
      change: { kind: 'posting', source_index: 0, set: { commodity: 'USD' }, clear: [] },
    })
  })
  it('must not pass: a price with no amount or no currency; units with no commodity; a label over the cap', () => {
    const f = facts([SALE, CASH])
    const form = formOf(f)
    expect(changeOf(f, { ...form, price: { form: '@@', amount: null, currency: 'USD' } })).toEqual({
      kind: 'refused',
      part: 'price',
      message: 'A price needs an amount and a currency.',
    })
    expect(changeOf(f, { ...form, price: { form: '@', amount: m('1'), currency: null } })).toMatchObject({
      kind: 'refused',
      part: 'price',
    })
    const auto = facts([row({ amount: m('-5.00'), commodity: 'EUR', auto: true })])
    expect(changeOf(auto, { ...formOf(auto), units: m('-5.00') })).toEqual({
      kind: 'refused',
      part: 'units',
      message: 'Choose a commodity for the units.',
    })
    expect(changeOf(f, { ...form, cost: { ...form.cost, label: 'x'.repeat(LABEL_MAX + 1) } })).toEqual({
      kind: 'refused',
      part: 'label',
      message: 'Too long: at most 1,024 characters.',
    })
    expect(changeOf(f, { ...form, cost: { ...form.cost, label: 'x'.repeat(LABEL_MAX) } }).kind).toBe('change')
  })
  it('a new cost has no date unless the user gives one (never the transaction date)', () => {
    const f = facts([row({ amount: m('10'), commodity: 'VTI' })])
    const form = formOf(f)
    expect(form.cost).toEqual({ form: 'none', amount: null, total: null, currency: null, date: null, label: '' })
    const out = changeOf(f, { ...form, cost: { ...form.cost, form: '{}', amount: m('210.00'), currency: 'USD' } })
    expect(out).toMatchObject({ change: { set: { cost: { form: '{}', per: '210.00', date: null, label: null } } } })
  })
})

describe('the per-unit lines (R2-T12; S1010 RF-4)', () => {
  it('@@: "≈ 230.00 USD each (not written)", and after 10 → 5 "≈ 460.00 USD each (not written)"', () => {
    const f = facts([SALE, CASH])
    expect(priceEachLine(formOf(f))).toBe('≈ 230.00 USD each (not written)')
    expect(priceEachLine({ ...formOf(f), units: m('-5') })).toBe('≈ 460.00 USD each (not written)')
  })
  it('grouped by the currency: ≈ 1,00,000.00 INR each', () => {
    const f = facts([
      row({
        amount: m('2'),
        commodity: 'GOLD',
        price_written: { form: '@@', amount: m('200000.00') },
        price_commodity: 'INR',
      }),
    ])
    expect(priceEachLine(formOf(f))).toBe('≈ 1,00,000.00 INR each (not written)')
  })
  it('must not pass: no line under @, with no units, zero units, or a negative total', () => {
    const f = facts([SALE, CASH])
    const form = formOf(f)
    expect(priceEachLine({ ...form, price: { ...form.price, form: '@' } })).toBeNull()
    expect(priceEachLine({ ...form, units: null })).toBeNull()
    expect(priceEachLine({ ...form, units: m('0') })).toBeNull()
    expect(priceEachLine({ ...form, price: { ...form.price, amount: m('-2300.00') } })).toBeNull()
  })
  it('a cost total: ≈ each, after a units edit too (the total stays)', () => {
    const f = facts([
      row({
        amount: m('10'),
        cost_written: { form: '{{}}', per: null, total: m('2100.00'), commodity: 'USD', date: null, label: null },
      }),
    ])
    expect(costEachLine(f, formOf(f))).toBe('≈ 210.00 USD each (not written)')
    expect(costEachLine(f, { ...formOf(f), units: m('5') })).toBe('≈ 420.00 USD each (not written)')
  })
  it('{per # total}: ≈ per + total / units each', () => {
    const f = facts([
      row({
        amount: m('10'),
        cost_written: { form: '{}', per: m('502.12'), total: m('9.95'), commodity: 'USD', date: null, label: null },
      }),
    ])
    expect(costEachLine(f, formOf(f))).toBe('≈ 503.12 USD each (not written)')
  })
  it('a cost with no number written: Beancount\'s booked figure, "auto"; after a units edit, worked out on save', () => {
    const f = facts([
      row({
        amount: m('10'),
        cost_written: { form: '{}', per: null, total: null, commodity: null, date: null, label: null },
        cost_amount: m('230.00'),
        cost_commodity: 'USD',
      }),
    ])
    expect(costEachLine(f, formOf(f))).toBe('auto: 230.00 USD each')
    expect(costEachLine(f, { ...formOf(f), units: m('5') })).toBe('auto: worked out when you save')
  })
  it('must not pass: a per-unit cost as written gets no line; no line with no cost', () => {
    const f = facts([SALE, CASH])
    expect(costEachLine(f, formOf(f))).toBeNull()
    const plain = facts([CASH])
    expect(costEachLine(plain, formOf(plain))).toBeNull()
  })
  it('"auto" under the units: Beancount\'s figure while the units are left out', () => {
    const f = facts([row({ amount: m('-84.30'), commodity: 'EUR', auto: true })])
    expect(autoLine(f, formOf(f))).toBe('auto: −84.30 EUR')
    expect(autoLine(f, { ...formOf(f), units: m('1') })).toBeNull()
    const plain = facts([CASH])
    expect(autoLine(plain, formOf(plain))).toBeNull()
  })
})

describe('readsAs', () => {
  it("board 3's line, and it follows the form as typed", () => {
    const f = facts([SALE, CASH])
    expect(readsAs(formOf(f))).toBe('−10 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD')
    expect(readsAs({ ...formOf(f), units: m('-5') })).toBe('−5 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD')
  })
})
