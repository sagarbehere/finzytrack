// The frontend's one number formatter (ADR-0023 and its amendment of 2026-12-01; EP-23; L3-08; BL-0250;
// design/specs/verticals/A-transactions.md Part B, B.1.8; S0222), one wrapper over `Intl.NumberFormat` as ADR-0023
// says. Every amount the app shows is written here; elsewhere in `src` a platform number formatter is refused by the
// lint (`frontend/eslint.config.js`, EP-23).
// - Grouping follows the currency, never the computer's locale: lakh and crore for INR, NPR, PKR, BDT and LKR
//   (`12,34,56,789`, `Intl.NumberFormat('en-IN')`), thousands for every other (`12,345,678`, `en-US`). A quantity
//   (a share count, fund units) follows its price currency when the caller passes it (`groupingFor`); BL-0382: no read
//   gives the commodity → price-currency map or the reporting currency yet, so a quantity with no price currency
//   passed is grouped by thousands.
// - The decimal mark is always `.` and the separator always `,` (both locales write them; ADR-0023's amendment).
//   `none` writes no separator: a money field before its currency is chosen (ADR-0023 amendment, F5c; S1051).
// - The value is never changed: the integer digits are grouped over `BigInt` (exact at any length, no float; INV-06)
//   and the digits after the mark are appended as written (the written scale: never rounded, padded or cut; derived
//   numbers arrive quantized from the server).
// - The sign: the real minus sign U+2212 for a negative value; none for a value whose digits are all zero (`-0.00` is
//   `0.00`); `+` for a positive value only when `signed`; no sign at all with `magnitude` (S0263: "off by 100.35 more",
//   where the words carry the direction).
// - `minDecimals` (S0329): a computed balance shown at its commodity's display precision: zeros appended up to that
//   many decimals, a longer written fraction kept as written (conventions §3, JB-13; never rounded). Stated limit
//   (S0329 fix round 1, V5): the padding stops at 20 decimals (`MAX_PAD`), so a commodity whose served precision is
//   larger shows 20 (its written digits always in full) rather than failing the amount; a precision that is no whole
//   number of decimals (negative, a fraction) is refused.
// - `formatCount`: a whole count of things (rows, bytes), grouped by thousands.
// A value that is not Money (only reachable by a cast past the edge's check) is refused with a TypeError, never drawn
// as some other number.

import { signOf, splitMoney, type Money } from './money'

/** How the integer digits are grouped; `none` for a money field whose currency is not chosen yet (S1051, F5c). */
export type Grouping = 'lakh' | 'thousands' | 'none'

const LAKH_CURRENCIES: ReadonlySet<string> = new Set(['INR', 'NPR', 'PKR', 'BDT', 'LKR'])
export const MINUS = '−'

// @concept number-format
const GROUPERS: Readonly<Record<Grouping, Intl.NumberFormat>> = {
  lakh: new Intl.NumberFormat('en-IN', { useGrouping: true }),
  thousands: new Intl.NumberFormat('en-US', { useGrouping: true }),
  none: new Intl.NumberFormat('en-US', { useGrouping: false }),
}

/** How a commodity's numbers are grouped: by lakh for the five currencies, or for a quantity priced in one of them. */
export function groupingFor(commodity: string, priceCurrency?: string): Grouping {
  const lakh = LAKH_CURRENCIES.has(commodity) || (priceCurrency !== undefined && LAKH_CURRENCIES.has(priceCurrency))
  return lakh ? 'lakh' : 'thousands'
}

/** The most decimals `minDecimals` pads to (a display precision is a commodity's, served by the backend unbounded). */
const MAX_PAD = 20

/** A Money as the app shows it: grouped, its fraction as written, the real minus sign. */
export function formatAmount(
  value: Money,
  grouping: Grouping,
  options: { signed?: boolean; magnitude?: boolean; minDecimals?: number } = {},
): string {
  if (typeof value !== 'string') throw new TypeError('not a Money value')
  const { integer, fraction: written } = splitMoney(value)
  const sign = options.magnitude === true ? 0 : signOf(value)
  const prefix = sign < 0 ? MINUS : sign > 0 && options.signed === true ? '+' : ''
  const grouped = GROUPERS[grouping].format(BigInt(integer))
  // S0329 (conventions §3, JB-13): a computed balance at its commodity's display precision: zeros appended up to it,
  // a longer written fraction kept (never rounded)
  const pad = options.minDecimals ?? 0
  if (!Number.isInteger(pad) || pad < 0) throw new TypeError('not a number of decimals')
  const fraction = written.padEnd(Math.min(pad, MAX_PAD), '0')
  return `${prefix}${grouped}${fraction === '' ? '' : `.${fraction}`}`
}

/** A whole count, grouped by thousands ("2,906 transactions"). */
export function formatCount(count: number): string {
  if (!Number.isSafeInteger(count) || count < 0) throw new TypeError('not a count')
  return GROUPERS.thousands.format(count)
}
