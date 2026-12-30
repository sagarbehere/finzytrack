// The wire's `Money` (ADR-0023, ADR-0038; INV-06; BL-0226; design/specs/verticals/A-transactions.md Part B, B.1.8):
// an exact decimal in plain notation, `-?digits[.digits]` (ADR-0038's S7 amendment: no exponent, no grouping, no `+`),
// as the sidecar writes it (`app.domain.money.plain`) and the edge checks it (`api/decode.ts`, through `BRANDS`).
// It is never read as a float: the formatter (`domain/format.ts`) groups the integer digits over `BigInt` and keeps the
// fraction digits as written. Nothing here computes: decimal.js arrives with the first computation (BL-0226).
// - `splitMoney`: the sign, the integer digits and the fraction digits, as written (`-0.50` → negative, `0`, `50`).
// - `signOf`: -1, 0 or 1; a value whose digits are all zero is 0 (`-0.00` included), so it is drawn with no sign
//   and no colour.
// - `compareMoney` (S0337, the Accounts breakdown's Balance sort): -1, 0 or 1, exact on the digits as written (no
//   float; `1.50` equals `1.5`, `-0` equals `0`). An order, not a computation.
// - `parseTypedAmount` (S1051, BL-0360; MoneyInput's reading; ADR-0023 and its amendment of 2026-12-01): an amount as
//   a user types or pastes it, read into the plain Money above. The decimal mark is always `.`; a comma is only a group
//   separator and only in well-formed groups, thousands (`1,234,567.50`) or lakh and crore (`12,34,567.50`), either
//   form in any currency (each has one value); a comma anywhere else (`1,5`, `12,34`, `1.234,56`) may be a decimal
//   comma and is refused, never read either way; a group's head never starts with 0 (`0,500` and `012,345` are the
//   European `0.500` and `12.345`: refused, as search's `_NUMBER` refuses them, S1045 V4; S1051 V3). A sign `-`, the
//   app's minus `−` (U+2212, as the formatter writes it, so the shown text reads back) or `+`; ASCII digits only;
//   white space around the text is trimmed, inside it refused. The digits after the point are kept as typed (the
//   written scale); leading zeros of an ungrouped integer part are dropped, `.5` reads as `0.5` and `5.` as `5` (the
//   same value at the same scale). Search's `_NUMBER` refuses those three spellings on purpose: it decides whether a
//   word of free text is an amount at all, while a money field knows its text is one (S1051 V7). Parentheses, a
//   trailing minus, a currency symbol or code, an exponent, other scripts' digits are refused. One cap: a text over
//   `TYPED_AMOUNT_MAX` characters is refused before it is read (IMP-0146).
// A value that does not parse is refused: null from `parseMoney` and `parseTypedAmount`; a TypeError from the others,
// which only a cast past the type can reach.

/** The structural brand `domain/brands.ts` and the generated types write (so the two are one type). */
export type Money = string & { readonly __ftBrand: 'Money' }

// @concept number-parsing
const GRAMMAR = /^(-?)([0-9]+)(?:\.([0-9]+))?$/

/** The check of the `Money` brand: the text itself, or null when it is not plain decimal notation. */
export function parseMoney(wire: string): Money | null {
  return GRAMMAR.test(wire) ? (wire as Money) : null
}

/** The longest text `parseTypedAmount` reads (IMP-0146: one cap per input). */
export const TYPED_AMOUNT_MAX = 64

// a sign, then the integer digits plain or in thousands or lakh groups, then the point and the digits after it
const TYPED = /^([-+\u2212]?)([0-9]+|[1-9][0-9]{0,2}(?:,[0-9]{3})+|[1-9][0-9]?(?:,[0-9]{2})*,[0-9]{3})?(?:\.([0-9]*))?$/

/** An amount as typed or pasted (MoneyInput), as plain Money; null when it is not one, or is over the cap. */
export function parseTypedAmount(typed: string): Money | null {
  if (typed.length > TYPED_AMOUNT_MAX) return null
  const match = TYPED.exec(typed.trim())
  if (match === null) return null
  const [, sign = '', grouped = '', fraction = ''] = match
  if (grouped === '' && fraction === '') return null
  const integer = grouped.replaceAll(',', '').replace(/^0+(?=[0-9])/, '')
  const negative = sign === '-' || sign === '\u2212'
  return parseMoney(`${negative ? '-' : ''}${integer === '' ? '0' : integer}${fraction === '' ? '' : `.${fraction}`}`)
}

export interface MoneyParts {
  negative: boolean
  integer: string
  fraction: string
}

/** The parts of a Money as written. */
export function splitMoney(value: Money): MoneyParts {
  const match = GRAMMAR.exec(value)
  if (match === null) throw new TypeError('not a Money value')
  return { negative: match[1] === '-', integer: match[2] ?? '', fraction: match[3] ?? '' }
}

/** The sign of a Money: 0 when every digit is zero, whatever its written sign. */
export function signOf(value: Money): -1 | 0 | 1 {
  const { negative, integer, fraction } = splitMoney(value)
  const zero = !/[1-9]/.test(integer) && !/[1-9]/.test(fraction)
  return zero ? 0 : negative ? -1 : 1
}

/** The order of two Money values, exact on their digits: -1, 0 or 1. */
export function compareMoney(a: Money, b: Money): -1 | 0 | 1 {
  const sa = signOf(a)
  const sb = signOf(b)
  if (sa !== sb) return sa < sb ? -1 : 1
  if (sa === 0) return 0
  const pa = splitMoney(a)
  const pb = splitMoney(b)
  const ia = pa.integer.replace(/^0+(?=.)/, '')
  const ib = pb.integer.replace(/^0+(?=.)/, '')
  const width = Math.max(pa.fraction.length, pb.fraction.length)
  const fa = pa.fraction.padEnd(width, '0')
  const fb = pb.fraction.padEnd(width, '0')
  const magnitude =
    ia.length !== ib.length
      ? ia.length < ib.length
        ? -1
        : 1
      : ia !== ib
        ? ia < ib
          ? -1
          : 1
        : fa === fb
          ? 0
          : fa < fb
            ? -1
            : 1
  return (sa < 0 ? -magnitude : magnitude) as -1 | 0 | 1
}
