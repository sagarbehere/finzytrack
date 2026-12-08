// A broken reconciled balance in plain words (S0263, S-U2 U2-6; Part A "ChangeView" item 1, D3; shared-layer §3.4;
// "Finance meaning"), pure (INV-12). A `balance` line says what the statement showed on a date; "off by" is the
// server's `off_by` (after − statement, Beancount's own numbers, S0239), drawn as it is: nothing here computes (EP-23).
// - The facts: "Liabilities:Card on 2026-12-01: statement −1,240.00 (the ledger matched it); after this change
//   −1,340.35, off by −100.35 EUR."
// - The plain sentence, by the account's `sense` as the server gives it (ADR-0024: the window names no kind) and the
//   sign of `off_by`, naming the unit (fix round 1, finance red team F3): `held` (Assets) "The ledger now has 60.00 EUR
//   less in this account than the statement."; `owed` (Liabilities, negative in Beancount) "The ledger now says you
//   owe 100.35 EUR more than the statement." (− means more owed); `flow` (Income, Expenses and, since fix round 1,
//   Equity: credit-normal, so "has … more" would read backwards, finance red team F1) "The balance is now 4.20 EUR
//   higher than the statement.". No sense, or an `off_by` of zero: the facts alone.
// - Facts only (`plain: false`): for a change that may not have been saved (Cannot tell), the page states no "now"
//   about the ledger (fix round 1, verifier V1b).
// - When Beancount's numbers may be rounded (any of the three is null): "… on 2026-11-30: no longer matches the
//   statement."
import { formatAmount, groupingFor } from '../../../domain/format'
import { signOf } from '../../../domain/money'
import type { ShownBreak } from './types'

/** The words for each sense: [when off_by is below the statement, when above]. */
const WORDS = {
  held: (n: string, below: boolean) =>
    `The ledger now has ${n} ${below ? 'less' : 'more'} in this account than the statement.`,
  owed: (n: string, below: boolean) =>
    `The ledger now says you owe ${n} ${below ? 'more' : 'less'} than the statement.`,
  flow: (n: string, below: boolean) => `The balance is now ${n} ${below ? 'lower' : 'higher'} than the statement.`,
} as const

/** The plain sentence for one broken balance, or null when there is none to say. */
export function plainWords(b: ShownBreak): string | null {
  if (b.off_by === null || b.sense === null) return null
  const sign = signOf(b.off_by)
  if (sign === 0) return null
  const n = `${formatAmount(b.off_by, groupingFor(b.commodity), { magnitude: true })} ${b.commodity}`
  return WORDS[b.sense](n, sign < 0)
}

/** What follows the account's name in the sentence (the page draws the name as a link); `plain: false` leaves out the
 * plain sentence about the ledger now. */
export function breakRest(b: ShownBreak, plain = true): string {
  if (b.expected === null || b.actual === null || b.off_by === null)
    return ` on ${b.date}: no longer matches the statement.`
  const g = groupingFor(b.commodity)
  const facts =
    ` on ${b.date}: statement ${formatAmount(b.expected, g)} (the ledger matched it); ` +
    `after this change ${formatAmount(b.actual, g)}, off by ${formatAmount(b.off_by, g)} ${b.commodity}.`
  const words = plain ? plainWords(b) : null
  return words === null ? facts : `${facts} ${words}`
}

/** The facts of one broken balance, then its plain sentence. */
export function breakSentence(b: ShownBreak): string {
  return `${b.account}${breakRest(b)}`
}
