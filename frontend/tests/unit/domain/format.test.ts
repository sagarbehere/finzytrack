// @vitest-environment node
// [CAP-UI-MONEY-FORMAT] [INV-06] [L3-08] The frontend's one number formatter (ADR-0023 and its amendment of
// 2026-12-01; A-transactions.md Part B, B.1.8; S0222). Grouping follows the currency, never the computer's locale:
// lakh and crore for INR, NPR, PKR, BDT and LKR (`12,34,56,789`), thousands for every other (`12,345,678`); a quantity
// follows its price currency when one is passed (BL-0382: no map yet). The decimal mark is always `.` and the separator
// always `,`. The digits after the mark are kept as written (the written scale: never rounded, padded or cut); the
// integer part is grouped over `BigInt`, exact at any length (no float). A negative value takes the real minus sign
// U+2212; a value whose digits are all zero has no sign; `signed` adds `+` to a positive value.
import { describe, expect, it } from 'vitest'

import { formatAmount, formatCount, groupingFor, type Grouping } from '../../../src/domain/format'
import { parseMoney, type Money } from '../../../src/domain/money'

const MINUS = '−'
const money = (wire: string): Money => {
  const m = parseMoney(wire)
  if (m === null) throw new Error(`not Money: ${wire}`)
  return m
}
const lakh = (wire: string, signed = false) => formatAmount(money(wire), 'lakh', { signed })
const thousands = (wire: string, signed = false) => formatAmount(money(wire), 'thousands', { signed })

describe('[L3-08] groupingFor', () => {
  it.each(['INR', 'NPR', 'PKR', 'BDT', 'LKR'])('groups %s by lakh', (c) => {
    expect(groupingFor(c)).toBe('lakh')
  })

  it.each(['USD', 'EUR', 'GBP', 'JPY', 'BTC', 'VTI', 'inr', 'INRX', 'XINR', ''])('groups %j by thousands', (c) => {
    expect(groupingFor(c)).toBe('thousands')
  })

  it('groups a quantity like its price currency, when one is passed (ADR-0023; BL-0382)', () => {
    expect(groupingFor('NIFTYBEES', 'INR')).toBe('lakh')
    expect(groupingFor('VTI', 'USD')).toBe('thousands')
    expect(groupingFor('VTI')).toBe('thousands') // BL-0382: no price-currency map yet
  })
})

describe('[L3-08] formatAmount with no grouping (S1051: a money field before its currency is chosen)', () => {
  it.each([
    ['1234567.50', '1234567.50'],
    ['-1234567.50', `${MINUS}1234567.50`],
    ['-0.00', '0.00'],
    ['007.10', '7.10'],
    ['9'.repeat(30), '9'.repeat(30)],
  ])('writes %s as %s: no separator, the minus sign U+2212, the scale kept', (wire, shown) => {
    expect(formatAmount(money(wire), 'none')).toBe(shown)
  })
})

describe('[L3-08] formatAmount: hand-checked fixtures', () => {
  // every boundary where a separator appears, in both groupings
  it.each([
    ['0', '0', '0'],
    ['999', '999', '999'],
    ['1000', '1,000', '1,000'],
    ['99999', '99,999', '99,999'],
    ['100000', '1,00,000', '100,000'],
    ['999999', '9,99,999', '999,999'],
    ['1000000', '10,00,000', '1,000,000'],
    ['9999999', '99,99,999', '9,999,999'],
    ['10000000', '1,00,00,000', '10,000,000'],
    ['123456789.50', '12,34,56,789.50', '123,456,789.50'],
    ['1234567890123', '12,34,56,78,90,123', '1,234,567,890,123'],
  ])('%s → lakh %s, thousands %s', (wire, inLakh, inThousands) => {
    expect(lakh(wire)).toBe(inLakh)
    expect(thousands(wire)).toBe(inThousands)
  })

  it('keeps 30 integer digits exactly (beyond a float)', () => {
    expect(thousands('123456789012345678901234567890')).toBe('123,456,789,012,345,678,901,234,567,890')
    expect(lakh('123456789012345678901234567890')).toBe('1,23,45,67,89,01,23,45,67,89,01,23,45,67,890')
    // 2^53 + 1, built rather than written (a 16-digit literal reads as a card number to the privacy scan): a float
    // would say …992
    expect(thousands(String(2n ** 53n + 1n))).toBe('9,007,199,254,740,993')
  })

  it('keeps the digits after the mark as written: never rounded, padded or cut', () => {
    expect(thousands('0.00000001')).toBe('0.00000001')
    expect(thousands('1234.12345678')).toBe('1,234.12345678')
    expect(thousands('1450')).toBe('1,450') // no decimals stays without decimals (no `BTC 0.00` padding)
    expect(thousands('1450.0')).toBe('1,450.0')
    expect(thousands('84.30')).toBe('84.30')
    expect(lakh('0.10')).toBe('0.10')
  })

  it('writes a negative value with the real minus sign U+2212', () => {
    expect(thousands('-84.30')).toBe(`${MINUS}84.30`)
    expect(lakh('-123456789.50')).toBe(`${MINUS}12,34,56,789.50`)
    expect(thousands('-0.00000001')).toBe(`${MINUS}0.00000001`)
    expect(thousands('-84.30')).not.toContain('-')
  })

  it('writes a value whose digits are all zero with no sign, its scale kept', () => {
    expect(thousands('0')).toBe('0')
    expect(thousands('-0')).toBe('0')
    expect(thousands('-0.00')).toBe('0.00')
    expect(thousands('0.00', true)).toBe('0.00')
    expect(thousands('-0.00', true)).toBe('0.00')
  })

  it('adds + to a positive value only when signed (the footer totals: "+9,264.60 EUR")', () => {
    expect(thousands('9264.60', true)).toBe('+9,264.60')
    expect(thousands('9264.60')).toBe('9,264.60')
    expect(thousands('-8214.20', true)).toBe(`${MINUS}8,214.20`)
  })

  // must-not-pass (B.1.11): a float, an already grouped string, an exponent. The type refuses them (Money is a
  // brand); a value cast past the type is refused at run time, never drawn as some other number.
  it.each([
    ['an exponent', '1e5'],
    ['an already grouped string', '1,234.50'],
    ["a large float's text", String(1e21)],
    ['a plus sign', '+5'],
    ['the empty text', ''],
  ])('refuses %s', (_label, wire) => {
    expect(() => formatAmount(wire as Money, 'thousands')).toThrow(TypeError)
  })

  it('takes only Money, never a number or a plain string (the type)', () => {
    // @ts-expect-error a float is not Money
    expect(() => formatAmount(0.1, 'thousands')).toThrow(TypeError)
    const plain: string = '12.50'
    // @ts-expect-error a plain string is not Money (it has not been checked)
    expect(formatAmount(plain, 'thousands')).toBe('12.50')
  })
})

// The property (B.1.11 "the BigInt property test"): for any Money, the formatted text holds exactly the same digits in
// the same order, the fraction unchanged, the sign right, and the separators exactly where the grouping rule puts
// them. The generator is seeded, so a failure names a value that reproduces.
function* seededMoney(count: number, seed: number): Generator<string> {
  let state = seed >>> 0
  const next = (n: number) => {
    // xorshift32
    state ^= state << 13
    state >>>= 0
    state ^= state >>> 17
    state ^= state << 5
    state >>>= 0
    return state % n
  }
  const digits = (length: number, first: string) =>
    first + Array.from({ length: length - 1 }, () => String(next(10))).join('')
  for (let i = 0; i < count; i++) {
    const intLength = 1 + next(30)
    const integer = intLength === 1 ? String(next(10)) : digits(intLength, String(1 + next(9)))
    const fracLength = next(3) === 0 ? 0 : 1 + next(10)
    const fraction = fracLength === 0 ? '' : `.${digits(fracLength, String(next(10)))}`
    yield `${next(2) === 0 ? '-' : ''}${integer}${fraction}`
  }
}

/** The grouping rule, written independently of the formatter: the last three digits, then threes (thousands) or twos (lakh). */
function grouped(integer: string, grouping: Grouping): string {
  if (integer.length <= 3) return integer
  const head = integer.slice(0, -3)
  const size = grouping === 'lakh' ? 2 : 3
  const parts: string[] = []
  for (let end = head.length; end > 0; end -= size) parts.unshift(head.slice(Math.max(0, end - size), end))
  return `${parts.join(',')},${integer.slice(-3)}`
}

describe('[INV-06] formatAmount keeps every digit (property, 5,000 seeded values per grouping)', () => {
  it.each(['lakh', 'thousands'] as const)('%s', (grouping) => {
    for (const wire of seededMoney(5000, grouping === 'lakh' ? 20261203 : 3122026)) {
      const negative = wire.startsWith('-')
      const [integer = '', fraction] = (negative ? wire.slice(1) : wire).split('.')
      const zero = /^[0.]+$/.test(negative ? wire.slice(1) : wire)
      const sign = negative && !zero ? MINUS : ''
      const expected = `${sign}${grouped(integer, grouping)}${fraction === undefined ? '' : `.${fraction}`}`
      expect(formatAmount(money(wire), grouping), wire).toBe(expected)
    }
  })
})

describe('[L3-08] formatCount', () => {
  it.each([
    [0, '0'],
    [999, '999'],
    [2906, '2,906'],
    [4213, '4,213'],
    [1048576, '1,048,576'],
  ])('%i → %s', (n, text) => {
    expect(formatCount(n)).toBe(text)
  })

  // must-not-pass: a count is a whole number; a fraction or a non-number is refused, never rounded
  it.each([1.5, -1, Number.NaN, Number.POSITIVE_INFINITY, 2 ** 53])('refuses %d', (n) => {
    expect(() => formatCount(n)).toThrow(TypeError)
  })
})

describe('[L3-08] formatAmount with magnitude (S0263: the words carry the direction)', () => {
  it.each([
    ['-100.35', '100.35'],
    ['100.35', '100.35'],
    ['-1234567.50', '1,234,567.50'],
    ['-0.00', '0.00'],
  ])('%s → %s', (wire, text) => {
    expect(formatAmount(money(wire), 'thousands', { magnitude: true })).toBe(text)
    // must-not-pass: a sign kept beside magnitude
    expect(formatAmount(money(wire), 'thousands', { magnitude: true, signed: true })).toBe(text)
  })
})

describe('[L3-08] [L3.M-10] formatAmount with minDecimals (S0329: a computed balance at its display precision)', () => {
  // conventions §3 (JB-13): a computed balance shows the commodity's display precision, or the largest written scale
  // of its inputs when larger; never rounded below a written amount
  it('pads the fraction with zeros up to the precision, never cuts a longer one', () => {
    const at = (wire: string, digits: number, grouping: Grouping = 'thousands') =>
      formatAmount(money(wire), grouping, { minDecimals: digits })
    expect(at('1234.5', 2)).toBe('1,234.50')
    expect(at('0', 2)).toBe('0.00')
    expect(at('-45', 2)).toBe(`${MINUS}45.00`)
    expect(at('2293687.3', 2, 'lakh')).toBe('22,93,687.30')
    expect(at('10', 0)).toBe('10')
    expect(at('12.345', 2)).toBe('12.345') // a longer written scale is kept: never rounded
    expect(at('1.5', 3)).toBe('1.500')
  })
  it('must not pass: a precision that is no whole number of decimals is refused, never guessed', () => {
    expect(() => formatAmount(money('1.5'), 'thousands', { minDecimals: -1 })).toThrow(TypeError)
    expect(() => formatAmount(money('1.5'), 'thousands', { minDecimals: 1.5 })).toThrow(TypeError)
  })
  it('a precision over 20 pads to 20 decimals and never fails the amount; a longer written fraction is kept (V5)', () => {
    // accounts.balances serves a commodity's display precision unbounded: one odd commodity must never stop the tree
    expect(formatAmount(money('1.5'), 'thousands', { minDecimals: 21 })).toBe(`1.5${'0'.repeat(19)}`)
    expect(formatAmount(money('1.5'), 'thousands', { minDecimals: 99 })).toBe(`1.5${'0'.repeat(19)}`)
    const written = `0.${'1'.repeat(25)}`
    expect(formatAmount(money(written), 'thousands', { minDecimals: 30 })).toBe(written)
  })
})
