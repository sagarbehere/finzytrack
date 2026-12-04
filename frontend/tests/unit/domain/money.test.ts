// @vitest-environment node
// [CAP-UI-MONEY-FORMAT] [INV-06] The wire's `Money` brand (ADR-0023, ADR-0038; BL-0226; A-transactions.md Part B,
// B.1.8; S0222): an exact decimal in plain notation, `-?digits[.digits]` (no exponent, no grouping, no `+`), checked at
// the edge and never read as a float. `splitMoney` gives its sign, integer digits and fraction digits as written;
// `signOf` its sign, where a value whose digits are all zero (minus zero included) is zero.
import { describe, expect, it } from 'vitest'

import { BRANDS } from '../../../src/domain/brands'
import { parseMoney, signOf, splitMoney, type Money } from '../../../src/domain/money'

const money = (wire: string): Money => {
  const m = parseMoney(wire)
  if (m === null) throw new Error(`not Money: ${wire}`)
  return m
}

describe('[BL-0226] parseMoney', () => {
  it.each([
    '0',
    '-0',
    '0.00',
    '-0.00',
    '84.30',
    '-84.30',
    '1450',
    '0.00000001',
    '1'.repeat(30),
    `-${'9'.repeat(30)}.5`,
  ])('accepts %s as written', (wire) => {
    expect(parseMoney(wire)).toBe(wire)
  })

  // must-not-pass: each is refused, never read as some number
  it.each([
    ['an exponent', '1e5'],
    ['an upper-case exponent', '1E-8'],
    ["a float's long tail", '0.30000000000000004e0'],
    ['a grouped number', '1,234.50'],
    ['a plus sign', '+5'],
    ['no integer digit', '.5'],
    ['a trailing point', '5.'],
    ['a space', ' 5'],
    ['a trailing newline', '5\n'],
    ['a non-ASCII digit', '٥'],
    ['two points', '1.2.3'],
    ['a double minus', '--5'],
    ['the real minus sign', '−5'],
    ['infinity', 'Infinity'],
    ['not a number', 'NaN'],
    ['the empty text', ''],
  ])('refuses %s', (_label, wire) => {
    expect(parseMoney(wire)).toBeNull()
  })

  it('is the check of the Money brand at the edge', () => {
    expect(BRANDS.Money('12.50')).toBe('12.50')
    expect(BRANDS.Money('1e5')).toBeNull()
  })
})

describe('[BL-0226] splitMoney and signOf', () => {
  it.each([
    ['84.30', { negative: false, integer: '84', fraction: '30' }],
    ['-84.30', { negative: true, integer: '84', fraction: '30' }],
    ['1450', { negative: false, integer: '1450', fraction: '' }],
    ['-0.00', { negative: true, integer: '0', fraction: '00' }],
  ])('splits %s into its parts as written', (wire, parts) => {
    expect(splitMoney(money(wire))).toEqual(parts)
  })

  it.each([
    ['84.30', 1],
    ['0.00000001', 1],
    ['-0.00000001', -1],
    ['-1450', -1],
    ['0', 0],
    ['0.00', 0],
    ['-0', 0],
    ['-0.000', 0],
    ['000.000', 0],
  ])('the sign of %s is %i', (wire, sign) => {
    expect(signOf(money(wire))).toBe(sign)
  })

  it('refuses a value that is not Money even when cast past the type (must-not-pass)', () => {
    expect(() => splitMoney('1e5' as Money)).toThrow(TypeError)
    expect(() => signOf('1,234' as Money)).toThrow(TypeError)
  })
})
