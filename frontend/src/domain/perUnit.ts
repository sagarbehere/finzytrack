// The per-unit display of a total (S1058, A-transactions TS16; R2-T12 as amended by the owner on 2026-12-29, S1010
// RF-4; B.2.3 "The per-unit display under `@@`"): a figure the window shows, never one it writes. Exact decimal
// arithmetic over `BigInt` (INV-06: no float), the same division as Beancount's, then **rounded half-even to six
// decimals (or to the written scale, when that is longer), its trailing zeros trimmed down to the written scale**
// (owner, 2026-12-29: "Show up to 6 decimals (Rec.)": 1 USD over 8 units is 0.125, 10,000.00 INR over 123.456 units
// 81.000518, 2,300.00 over 10 is 230.00):
// - **A total price `@@`** (`perUnitPrice`): the total divided by the units' size (Beancount's parser divides by
//   `abs(units)`). `−10 VTI @@ 2,300.00 USD` is 230.00 each; after the units change to −5 the total stays (Q4) and it
//   is 460.00. None for zero units, and none for a negative total (Beancount refuses a negative price).
// - **A cost total** (`perUnitCost`): `{{total}}` the same; `{per # total}` is Beancount's `per + total / |units|`
//   (`booking_full.compute_cost_number`), its written scale the larger of the two (the larger drops no written digit).
//   A negative total keeps its sign, as Beancount computes it. None for zero units.
// - **A figure Beancount booked** (`shownFigure`, the "auto" cost of one unit): six decimals at most, trimmed, and
//   whether the rounding changed a digit (the caller marks only such a figure "≈").
// A figure that rounds to zero has no sign (`-0.00` is `0.00`). The oracle is Beancount's own division over a generated
// set (`corpora/vectors/per_unit/`, `tests/unit/domain/perUnit.oracle.test.ts`); the window computes exactly, so it
// differs from Beancount's 28-digit context only for a tie past 28 significant digits (the generator keeps no such case).
import { compareMoney, parseMoney, splitMoney, type Money } from './money'

/** A Money as an exact fraction: its digits, and its scale (the digits written after the point). */
interface Exact {
  readonly digits: bigint
  readonly scale: number
}

function exact(value: Money): Exact {
  const { negative, integer, fraction } = splitMoney(value)
  const digits = BigInt(`${integer}${fraction}`)
  return { digits: negative ? -digits : digits, scale: fraction.length }
}

const TEN = 10n
const pow10 = (n: number): bigint => TEN ** BigInt(n)
const abs = (n: bigint): bigint => (n < 0n ? -n : n)
/** The decimals a per-unit figure is rounded to at most (owner, 2026-12-29), unless the written scale is longer. */
const SHOWN_DECIMALS = 6

/** `value` with its trailing zeros after the point trimmed, never below `keep` decimals. */
function trimmed(value: Money, keep: number): Money {
  const { negative, integer, fraction } = splitMoney(value)
  let f = fraction
  while (f.length > keep && f.endsWith('0')) f = f.slice(0, -1)
  const money = parseMoney(`${negative ? '-' : ''}${integer}${f === '' ? '' : `.${f}`}`)
  if (money === null) throw new TypeError('not a Money value')
  return money
}
/** `numerator / denominator` as shown: half-even at six decimals (or `written`, if longer), trimmed to `written`. */
function shown(numerator: bigint, denominator: bigint, written: number): Money {
  return trimmed(rounded(numerator, denominator, Math.max(written, SHOWN_DECIMALS)), written)
}

/** `numerator / denominator` (denominator > 0) rounded half-even to `scale` digits after the point, as plain Money. */
function rounded(numerator: bigint, denominator: bigint, scale: number): Money {
  const scaled = numerator * pow10(scale)
  const size = abs(scaled)
  let q = size / denominator
  const r = size % denominator
  if (2n * r > denominator || (2n * r === denominator && q % 2n === 1n)) q += 1n
  const digits = q.toString().padStart(scale + 1, '0')
  const text = scale === 0 ? digits : `${digits.slice(0, -scale)}.${digits.slice(-scale)}`
  const money = parseMoney(scaled < 0n && q !== 0n ? `-${text}` : text)
  if (money === null) throw new TypeError('not a Money value')
  return money
}

/** The price of one unit under a total price `@@` (R2-T12), or null when it is not shown. */
export function perUnitPrice(total: Money, units: Money): Money | null {
  const t = exact(total)
  const u = exact(units)
  if (u.digits === 0n || t.digits < 0n) return null
  // t / 10^ts ÷ |u| / 10^us = t · 10^us / (|u| · 10^ts)
  return shown(t.digits * pow10(u.scale), abs(u.digits) * pow10(t.scale), t.scale)
}

/** The cost of one unit under a cost total (`{{total}}`, or `{per # total}` with `per`), or null when not shown. */
export function perUnitCost(units: Money, total: Money, per: Money | null): Money | null {
  const u = exact(units)
  if (u.digits === 0n) return null
  const t = exact(total)
  const p = per === null ? { digits: 0n, scale: 0 } : exact(per)
  const size = abs(u.digits)
  // (t / 10^ts + p / 10^ps · |u| / 10^us) / (|u| / 10^us) = (t · 10^us · 10^ps + p · |u| · 10^ts) / (|u| · 10^ts · 10^ps)
  const numerator = t.digits * pow10(u.scale) * pow10(p.scale) + p.digits * size * pow10(t.scale)
  const denominator = size * pow10(t.scale) * pow10(p.scale)
  return shown(numerator, denominator, Math.max(t.scale, per === null ? 0 : p.scale))
}

/** A figure Beancount booked, as shown: unchanged within six decimals; else half-even at six, trimmed, `rounded`. */
export function shownFigure(value: Money): { readonly value: Money; readonly rounded: boolean } {
  const v = exact(value)
  if (v.scale <= SHOWN_DECIMALS) return { value, rounded: false }
  const shownValue = trimmed(rounded(v.digits, pow10(v.scale), SHOWN_DECIMALS), 0)
  // fix round 2, A10: "≈" only when the rounding changed a digit (`100.00000000` is 100 exactly)
  return { value: shownValue, rounded: compareMoney(shownValue, value) !== 0 }
}
