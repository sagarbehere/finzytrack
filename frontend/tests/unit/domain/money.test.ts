// @vitest-environment node
// [CAP-UI-MONEY-FORMAT] [INV-06] The wire's `Money` brand (ADR-0023, ADR-0038; BL-0226; A-transactions.md Part B,
// B.1.8; S0222): an exact decimal in plain notation, `-?digits[.digits]` (no exponent, no grouping, no `+`), checked at
// the edge and never read as a float. `splitMoney` gives its sign, integer digits and fraction digits as written;
// `signOf` its sign, where a value whose digits are all zero (minus zero included) is zero.
import { describe, expect, it } from 'vitest'

import { BRANDS } from '../../../src/domain/brands'
import { formatAmount, type Grouping } from '../../../src/domain/format'
import {
  compareMoney,
  parseMoney,
  parseTypedAmount,
  signOf,
  splitMoney,
  TYPED_AMOUNT_MAX,
  type Money,
} from '../../../src/domain/money'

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

// S1051 (BL-0360; ADR-0023 and its amendment of 2026-12-01; visual-language §9 F5c): a typed amount, as MoneyInput reads
// it. The decimal mark is always `.`; a comma is only a group separator, and only in well-formed groups (thousands or
// lakh, either in any currency), so a comma that could be a decimal comma is refused, never read either way. ASCII
// digits only. The digits after the point are kept as typed (the written scale). The result is the wire's plain Money.
describe('[INV-06] [CAP-UI-PICKERS] parseTypedAmount', () => {
  it.each([
    ['0', '0'],
    ['84.30', '84.30'],
    ['-84.30', '-84.30'],
    ['−84.30', '-84.30'],
    ['+84.30', '84.30'],
    ['1,234.50', '1234.50'],
    ['1,234,567.50', '1234567.50'],
    ['12,34,567.50', '1234567.50'],
    ['1,00,00,000', '10000000'],
    ['−12,34,56,789.50', '-123456789.50'],
    ['999', '999'],
    ['1,000', '1000'],
    ['12,345', '12345'],
    ['1.500', '1.500'],
    ['0.00000001', '0.00000001'],
    ['007.50', '7.50'],
    ['-000', '-0'],
    ['-0.00', '-0.00'],
    ['.5', '0.5'],
    ['-.25', '-0.25'],
    ['5.', '5'],
    ['  84.30\t', '84.30'],
    ['\u00a084.30\u00a0', '84.30'],
    ['1'.repeat(30), '1'.repeat(30)],
    [`-${'9'.repeat(30)}.5`, `-${'9'.repeat(30)}.5`],
  ])('reads %j as %s', (typed, wire) => {
    expect(parseTypedAmount(typed)).toBe(wire)
  })

  // must-not-pass: each is refused, never read as some number
  it.each([
    ['a decimal comma', '1,5'],
    ['a decimal comma with two digits', '12,34'],
    ['a group of four', '1,2345'],
    ['a group of two at the end', '1,234,56'],
    ['a lakh group of three in the middle', '12,345,67,890'],
    ['a thousands head over three digits', '1234,567'],
    ['a lakh head of three digits', '123,45,678'],
    ['a thousands head of 0 (a decimal comma)', '0,500'],
    ['a thousands head of 00', '00,500'],
    ['a negative thousands head of 0', '-0,250'],
    ['a thousands head with a leading zero', '012,345'],
    ['a lakh head of 0', '0,12,345'],
    ['a lakh head with a leading zero', '01,23,456'],
    ['two commas together', '1,,234'],
    ['a leading comma', ',123'],
    ['a trailing comma', '123,'],
    ['a comma after the point', '1.234,56'],
    ['a comma in the fraction', '1.234,567'],
    ['a space as separator', '1 234.50'],
    ['a no-break space as separator', '1\u00a0234.50'],
    ['an apostrophe as separator', "1'234.50"],
    ['a point as separator', '1.234.567'],
    ['parentheses for a negative', '(84.30)'],
    ['a trailing minus', '84.30-'],
    ['a double minus', '--5'],
    ['a minus and a plus', '-+5'],
    ['a space after the sign', '- 5'],
    ['a currency symbol', '₹5'],
    ['a currency code', '5 EUR'],
    ['a Dr word', '84.30 DR'],
    ['Arabic-Indic digits', '٨٤٫٣٠'],
    ['Persian digits', '۸۴.۳۰'],
    ['Devanagari digits', '८४.३०'],
    ['full-width digits', '８４.３０'],
    ['an exponent', '1e5'],
    ['infinity', 'Infinity'],
    ['not a number', 'NaN'],
    ['a hexadecimal number', '0x10'],
    ['an underscore separator', '1_000'],
    ['the empty text', ''],
    ['a blank text', '   '],
    ['a point alone', '.'],
    ['a sign alone', '-'],
    ['a sign and a point', '-.'],
    ['two points', '1.2.3'],
  ])('refuses %s (%j)', (_label, typed) => {
    expect(parseTypedAmount(typed)).toBeNull()
  })

  it('refuses a text over TYPED_AMOUNT_MAX (64) characters before reading it (the cap), and reads one at it', () => {
    expect(TYPED_AMOUNT_MAX).toBe(64)
    expect(parseTypedAmount('1'.repeat(64))).toBe('1'.repeat(64))
    expect(parseTypedAmount('1'.repeat(65))).toBeNull()
    // the cap counts the text as typed, white space included
    expect(parseTypedAmount(` ${'1'.repeat(64)}`)).toBeNull()
  })

  it('gives plain Money the wire check accepts', () => {
    for (const typed of ['1,234.50', '−7', '.5', '12,34,567']) {
      const value = parseTypedAmount(typed)
      expect(value).not.toBeNull()
      expect(parseMoney(value ?? '')).toBe(value)
    }
  })
})

/** Seeded Money values: a sign, 1 to 30 integer digits (leading zeros included), 0 to 10 fraction digits. */
function* seededTyped(count: number, seed: number): Generator<string> {
  let state = seed >>> 0
  const next = (n: number): number => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0
    return state % n
  }
  for (let i = 0; i < count; i++) {
    const digits = (length: number) => Array.from({ length }, () => String(next(10))).join('')
    const integer = digits(1 + next(30))
    const fraction = next(3) === 0 ? '' : `.${digits(next(11))}`
    yield `${next(2) === 0 ? '-' : ''}${integer}${fraction === '.' ? '' : fraction}`
  }
}

describe('[INV-06] what MoneyInput shows reads back to the same value (property, 3,000 seeded values per grouping)', () => {
  it.each(['lakh', 'thousands', 'none'] as const)('%s', (grouping: Grouping) => {
    for (const wire of seededTyped(3000, grouping.length * 7919)) {
      const value = parseMoney(wire)
      if (value === null) throw new Error(`not Money: ${wire}`)
      const shown = formatAmount(value, grouping)
      const read = parseTypedAmount(shown)
      expect(read, `${wire} shown as ${shown}`).not.toBeNull()
      const back = read ?? value
      expect(compareMoney(back, value) === 0, wire).toBe(true)
      // the written scale is kept: the same digits after the point
      expect(splitMoney(back).fraction, wire).toBe(splitMoney(value).fraction)
    }
  })
})
