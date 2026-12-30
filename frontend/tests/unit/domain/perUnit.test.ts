// [INV-06] [CAP-TXN-INLINE-EDIT] The per-unit display (S1058, A-transactions TS16; R2-T12 as amended by the owner on
// 2026-12-29, "Show up to 6 decimals (Rec.)": the total divided by the units, half-even at six decimals or the longer
// written scale, trailing zeros trimmed down to the written scale, a display only; S1010 RF-4: a cost total the same
// way, `{per # total}` as Beancount's `per + total / |units|`). Exact decimal arithmetic, never a float (INV-06). The
// figures here are worked by hand; the generated Beancount vectors are the oracle (`perUnit.oracle.test.ts`).
import { describe, expect, it } from 'vitest'

import { parseMoney, type Money } from '../../../src/domain/money'
import { perUnitCost, perUnitPrice, shownFigure } from '../../../src/domain/perUnit'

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
  it('six decimals at most, half-even, trimmed down to the written scale (owner, 2026-12-29)', () => {
    expect(perUnitPrice(m('1'), m('8'))).toBe('0.125')
    expect(perUnitPrice(m('10000.00'), m('123.456'))).toBe('81.000518')
    expect(perUnitPrice(m('1000'), m('3'))).toBe('333.333333')
    expect(perUnitPrice(m('2000.00'), m('3'))).toBe('666.666667')
    expect(perUnitPrice(m('1.00'), m('0.5'))).toBe('2.00')
    expect(perUnitPrice(m('2300'), m('10'))).toBe('230')
    // ties at the sixth decimal go to the even digit
    expect(perUnitPrice(m('0.000003'), m('2'))).toBe('0.000002')
    expect(perUnitPrice(m('0.000005'), m('2'))).toBe('0.000002')
    // a written scale longer than six is kept
    expect(perUnitPrice(m('1.00000000'), m('3'))).toBe('0.33333333')
  })
  it('must not pass: rounding to the written scale alone (the rule before 2026-12-29)', () => {
    expect(perUnitPrice(m('1'), m('8'))).not.toBe('0')
    expect(perUnitPrice(m('10000.00'), m('123.456'))).not.toBe('81.00')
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
  it('{per # total}: per + total / |units| (502.12 + 9.95/10 = 503.115), trimmed to the larger written scale', () => {
    expect(perUnitCost(m('10'), m('9.95'), m('502.12'))).toBe('503.115')
    expect(perUnitCost(m('3'), m('10'), m('1.0001'))).toBe('4.333433')
    expect(perUnitCost(m('10'), m('10.00'), m('1.0000'))).toBe('2.0000')
  })
  it('a negative cost total keeps its sign, as Beancount computes it; a zero result has none', () => {
    expect(perUnitCost(m('2'), m('-0.05'), null)).toBe('-0.025')
    expect(perUnitCost(m('100000000'), m('-0.4'), null)).toBe('0.0')
  })
  it('must not pass: zero units', () => {
    expect(perUnitCost(m('0'), m('2100.00'), null)).toBeNull()
    expect(perUnitCost(m('0.00'), m('9.95'), m('502.12'))).toBeNull()
  })
})

describe('shownFigure (a figure Beancount booked, "auto")', () => {
  it('within six decimals: as booked, not rounded', () => {
    expect(shownFigure(m('230.00'))).toEqual({ value: '230.00', rounded: false })
    expect(shownFigure(m('0.125000'))).toEqual({ value: '0.125000', rounded: false })
  })
  it('longer: half-even at six, trimmed, marked rounded', () => {
    expect(shownFigure(m('333.3333333333333333333333333'))).toEqual({ value: '333.333333', rounded: true })
    expect(shownFigure(m('1.2500005'))).toEqual({ value: '1.25', rounded: true })
    expect(shownFigure(m('-2.0000000001'))).toEqual({ value: '-2', rounded: true })
  })
  it('fix round 2, A10: exact past six decimals is not marked rounded (100.00000000 is 100)', () => {
    expect(shownFigure(m('100.00000000'))).toEqual({ value: '100', rounded: false })
    expect(shownFigure(m('1.2500000'))).toEqual({ value: '1.25', rounded: false })
  })
})
