// [CAP-TXN-GRID] [CAP-TXN-INLINE-EDIT] [INV-09] A posting's cost and price as written (S1058, A-transactions TS16;
// Part A "A posting with a cost or a price shows it under its amount in Beancount's terms, as written": "−10 VTI
// {210.00 USD, 2024-01-03} @@ 2,300.00 USD"; B.2.2 "As written", TS1's columns; board 3). Drawn from the parts, in
// Beancount's order, the numbers through the one formatter (grouped by their currency, the real minus sign, the digits
// after the point as written). Nothing is parsed from ledger text (ADR-0024).
import { describe, expect, it } from 'vitest'

import { parseCivilDate, type CivilDate } from '../../../src/domain/brands'
import { parseMoney, type Money } from '../../../src/domain/money'
import {
  costText,
  postingText,
  priceText,
  wholeLineText,
  writtenOf,
  type WrittenCost,
  type WrittenRow,
} from '../../../src/domain/written'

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
const cost = (c: Partial<WrittenCost> & Pick<WrittenCost, 'form'>): WrittenCost => ({
  per: null,
  total: null,
  commodity: null,
  date: null,
  label: null,
  ...c,
})

describe('costText', () => {
  it('a per-unit cost with its date: {210.00 USD, 2024-01-03}', () => {
    expect(costText(cost({ form: '{}', per: m('210.00'), commodity: 'USD', date: d('2024-01-03') }))).toBe(
      '{210.00 USD, 2024-01-03}',
    )
  })
  it('a total cost, grouped: {{2,100.00 USD}}; in lakh for INR: {{1,00,000.00 INR}}', () => {
    expect(costText(cost({ form: '{{}}', total: m('2100.00'), commodity: 'USD' }))).toBe('{{2,100.00 USD}}')
    expect(costText(cost({ form: '{{}}', total: m('100000.00'), commodity: 'INR' }))).toBe('{{1,00,000.00 INR}}')
  })
  it('per and total: {502.12 # 9.95 USD}; a total alone in {}: {# 9.95 USD}', () => {
    expect(costText(cost({ form: '{}', per: m('502.12'), total: m('9.95'), commodity: 'USD' }))).toBe(
      '{502.12 # 9.95 USD}',
    )
    expect(costText(cost({ form: '{}', total: m('9.95'), commodity: 'USD' }))).toBe('{# 9.95 USD}')
  })
  it("a reduction's lot specs: {}, a date alone, a label alone, and all the parts with a label", () => {
    expect(costText(cost({ form: '{}' }))).toBe('{}')
    expect(costText(cost({ form: '{}', date: d('2025-01-10') }))).toBe('{2025-01-10}')
    expect(costText(cost({ form: '{}', label: 'valued at statement' }))).toBe('{"valued at statement"}')
    expect(
      costText(
        cost({
          form: '{{}}',
          total: m('26140.00'),
          commodity: 'USD',
          date: d('2026-11-30'),
          label: 'valued at statement',
        }),
      ),
    ).toBe('{{26,140.00 USD, 2026-11-30, "valued at statement"}}')
  })
  it('a number with its currency left out ({100}) stays without one; the written scale is kept', () => {
    expect(costText(cost({ form: '{}', per: m('100') }))).toBe('{100}')
    expect(costText(cost({ form: '{}', per: m('1.50000'), commodity: 'EUR' }))).toBe('{1.50000 EUR}')
  })
  it('a negative number takes the real minus sign', () => {
    expect(costText(cost({ form: '{{}}', total: m('-5.00'), commodity: 'USD' }))).toBe('{{−5.00 USD}}')
  })
})

describe('priceText', () => {
  it('@ per unit and @@ total, grouped by the price currency', () => {
    expect(priceText({ form: '@', amount: m('1.08'), commodity: 'USD' })).toBe('@ 1.08 USD')
    expect(priceText({ form: '@@', amount: m('2300.00'), commodity: 'USD' })).toBe('@@ 2,300.00 USD')
  })
  it('a price whose number or currency was left out shows what was written', () => {
    expect(priceText({ form: '@@', amount: m('2300'), commodity: null })).toBe('@@ 2,300')
    expect(priceText({ form: '@', amount: null, commodity: 'USD' })).toBe('@ USD')
  })
})

describe('postingText (the editor\'s "Reads as")', () => {
  it("board 3's posting: −10 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD", () => {
    expect(
      postingText({
        units: m('-10'),
        commodity: 'VTI',
        cost: cost({ form: '{}', per: m('210.00'), commodity: 'USD', date: d('2024-01-03') }),
        price: { form: '@@', amount: m('2300.00'), commodity: 'USD' },
      }),
    ).toBe('−10 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD')
  })
  it('units are grouped by their own commodity, never by the price currency (fix round 1, RT1-6)', () => {
    expect(
      postingText({
        units: m('-100000.00'),
        commodity: 'USD',
        cost: null,
        price: { form: '@', amount: m('83.10'), commodity: 'INR' },
      }),
    ).toBe('−100,000.00 USD @ 83.10 INR')
    expect(postingText({ units: m('100000.00'), commodity: 'INR', cost: null, price: null })).toBe('1,00,000.00 INR')
  })
  it('an amount left out shows only what is written', () => {
    expect(postingText({ units: null, commodity: null, cost: null, price: null })).toBe('')
    expect(postingText({ units: null, commodity: 'USD', cost: null, price: null })).toBe('USD')
  })
  it('a label is drawn as given, as text (INV-09)', () => {
    expect(
      postingText({ units: m('1'), commodity: 'X', cost: cost({ form: '{}', label: '<b>"x"</b>' }), price: null }),
    ).toBe('1 X {"<b>"x"</b>"}')
  })
})

describe("writtenOf: a row's written cost and price (fix round 1, RT1-1)", () => {
  const row = (r: Partial<WrittenRow>): WrittenRow => ({
    source_index: 0,
    cost_written: null,
    price_written: null,
    price_commodity: null,
    ...r,
  })
  // `−10 VTI {} @@ 2,300.00 USD` booked against two lots: both rows carry the written `{}` and `@@`
  const lot = row({
    cost_written: cost({ form: '{}' }),
    price_written: { form: '@@', amount: m('2300.00') },
    price_commodity: 'USD',
  })
  const cash = row({ source_index: 1 })
  it('one row per written posting: its own cost and price', () => {
    expect(writtenOf([lot, cash], 0)).toEqual({ cost: '{}', price: '@@ 2,300.00 USD', whole: false })
    expect(writtenOf([lot, cash], 1)).toBeNull()
  })
  it('a line booked as two rows: once, on its first row, marked whole line; nothing under the other lot', () => {
    const second = { ...lot }
    expect(writtenOf([lot, second, cash], 0)).toEqual({ cost: '{}', price: '@@ 2,300.00 USD', whole: true })
    expect(writtenOf([lot, second, cash], 1)).toBeNull()
    expect(wholeLineText('@@ 2,300.00 USD', true)).toBe('whole line: @@ 2,300.00 USD')
    expect(wholeLineText('@@ 2,300.00 USD', false)).toBe('@@ 2,300.00 USD')
    expect(wholeLineText(null, true)).toBe('')
  })
  it("must not pass: a lot row drawn with the whole line's total under its own units", () => {
    const second = { ...lot }
    expect(writtenOf([lot, second], 1)).toBeNull()
    expect(writtenOf([lot, second], 0)?.whole).toBe(true)
  })
  it('a row no written posting stands at draws its own facts, never merged', () => {
    expect(
      writtenOf(
        [row({ source_index: null, price_written: { form: '@', amount: m('1.08') }, price_commodity: 'USD' })],
        0,
      ),
    ).toEqual({
      cost: null,
      price: '@ 1.08 USD',
      whole: false,
    })
  })
})
