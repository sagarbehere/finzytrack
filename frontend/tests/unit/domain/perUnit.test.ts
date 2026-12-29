// [INV-06] [CAP-TXN-INLINE-EDIT] The per-unit display (S1058, A-transactions TS16; R2-T12: "the total divided by the
// units, rounded half-even to the total's written scale … a display only"; S1010 RF-4: a cost total the same way,
// `{per # total}` as Beancount's `per + total / |units|`). Exact decimal arithmetic, never a float (INV-06). The
// figures here are worked by hand; the generated Beancount vectors are the oracle (`perUnit.oracle.test.ts`).
import { describe, expect, it } from 'vitest'

import { parseMoney, type Money } from '../../../src/domain/money'
import { perUnitCost, perUnitPrice } from '../../../src/domain/perUnit'

const m = (text: string): Money => {
  const value = parseMoney(text)
  if (value === null) throw new TypeError(text)
  return value
}

describe('perUnitPrice (a total price @@)', () => {
  it("R2-T12's example: −10 VTI @@ 2,300.00 USD is 230.00 each; after 10 → 5 the total stays and it is 460.00", () => {
    expect(perUnitPrice(m('2300.00'), m('-10'))).toBe('230.00')
    expect(perUnitPrice(m('2300.00'), m('-5'))).toBe('460.00')
  })
  it("rounds half-even at the total's written scale, and keeps that scale", () => {
    expect(perUnitPrice(m('0.05'), m('2'))).toBe('0.02')
    expect(perUnitPrice(m('0.15'), m('2'))).toBe('0.08')
    expect(perUnitPrice(m('1000'), m('3'))).toBe('333')
    expect(perUnitPrice(m('1000.00'), m('3'))).toBe('333.33')
    expect(perUnitPrice(m('2000.00'), m('3'))).toBe('666.67')
    expect(perUnitPrice(m('1.00'), m('0.5'))).toBe('2.00')
  })
  it('is exact past 2^53 (no float)', () => {
    expect(perUnitPrice(m('90071992547409930.00'), m('3'))).toBe('30023997515803310.00')
  })
  it('must not pass: zero units, a negative total (Beancount refuses a negative price)', () => {
    expect(perUnitPrice(m('2300.00'), m('0'))).toBeNull()
    expect(perUnitPrice(m('2300.00'), m('-0.000'))).toBeNull()
    expect(perUnitPrice(m('-2300.00'), m('10'))).toBeNull()
  })
})

describe('perUnitCost (a cost total {{}} or {per # total})', () => {
  it('a total cost of 2,100.00 USD over 10 units is 210.00 each; after 10 → 5 the total stays and it is 420.00', () => {
    expect(perUnitCost(m('10'), m('2100.00'), null)).toBe('210.00')
    expect(perUnitCost(m('5'), m('2100.00'), null)).toBe('420.00')
    expect(perUnitCost(m('-10'), m('2100.00'), null)).toBe('210.00')
  })
  it('{per # total}: per + total / |units| at the larger written scale (502.12 + 9.95/10 = 503.115 → 503.12)', () => {
    expect(perUnitCost(m('10'), m('9.95'), m('502.12'))).toBe('503.12')
    expect(perUnitCost(m('3'), m('10'), m('1.0001'))).toBe('4.3334')
  })
  it('a negative cost total keeps its sign, as Beancount computes it; a zero result has none', () => {
    expect(perUnitCost(m('2'), m('-0.05'), null)).toBe('-0.02')
    expect(perUnitCost(m('1000'), m('-0.4'), null)).toBe('0.0')
  })
  it('must not pass: zero units', () => {
    expect(perUnitCost(m('0'), m('2100.00'), null)).toBeNull()
    expect(perUnitCost(m('0.00'), m('9.95'), m('502.12'))).toBeNull()
  })
})
