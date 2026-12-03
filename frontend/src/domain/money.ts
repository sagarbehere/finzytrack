// The wire's `Money` (ADR-0023, ADR-0038; INV-06; BL-0226; design/specs/verticals/A-transactions.md Part B, B.1.8):
// an exact decimal in plain notation, `-?digits[.digits]` (ADR-0038's S7 amendment: no exponent, no grouping, no `+`),
// as the sidecar writes it (`app.domain.money.plain`) and the edge checks it (`api/decode.ts`, through `BRANDS`).
// It is never read as a float: the formatter (`domain/format.ts`) groups the integer digits over `BigInt` and keeps the
// fraction digits as written. Nothing here computes: decimal.js arrives with the first computation (BL-0226).
// - `splitMoney`: the sign, the integer digits and the fraction digits, as written (`-0.50` → negative, `0`, `50`).
// - `signOf`: -1, 0 or 1; a value whose digits are all zero is 0 (`-0.00` included), so it is drawn with no sign
//   and no colour.
// A value that does not parse is refused: null from `parseMoney`; a TypeError from the others, which only a cast past
// the type can reach.

/** The structural brand `domain/brands.ts` and the generated types write (so the two are one type). */
export type Money = string & { readonly __ftBrand: 'Money' }

// @concept number-parsing
const GRAMMAR = /^(-?)([0-9]+)(?:\.([0-9]+))?$/

/** The check of the `Money` brand: the text itself, or null when it is not plain decimal notation. */
export function parseMoney(wire: string): Money | null {
  return GRAMMAR.test(wire) ? (wire as Money) : null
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
