// A broken reconciled balance in plain words (S0263, S-U2 U2-6; Part A "ChangeView" item 1, D3; shared-layer §3.4;
// "Finance meaning"), pure (INV-12). A `balance` line says what the statement showed; it is checked at the start of its
// written date, so it confirms the end of the day before (conventions §1, JA-7). Since S0300 (BL-0470) the words are
// the conventions' (§3, JA-1; D1; S-U2 Reviews, the Accounts joint review items 1 and 7): "off by" is the server's
// `off_by` (after − statement, Beancount's own numbers, S0239) said as its magnitude with its currency, and its
// direction in words with the ledger as the subject (statement minus ledger), never a signed number. Nothing here
// computes money (EP-23): the figures are drawn as they are, or as their magnitude where words carry the sign.
// - Assets (`held`): "Assets:Bank:Checking at the end of 2026-11-30: the statement says 4,210.00 (your ledger agreed);
//   after this change your ledger has 4,150.00: off by 60.00 EUR, the ledger has less."
// - Liabilities (`owed`, negative in Beancount; D1, JA-19: owe words, never a minus to read): "… the statement says
//   you owe 1,240.00 (your ledger agreed); after this change your ledger says you owe 1,340.35: off by 100.35 EUR, your
//   ledger says you owe more." A positive balance is "you are 20.00 in credit".
// - Income, Expenses and Equity (`flow`; Equity since S0263's fix round 1, owner 2026-12-07: "Neutral words"): the
//   figures as written, "off by 4.20 EUR, the ledger’s balance is higher".
// - No sense (no kind known): the figures as written and "off by 4.20 EUR" with no direction.
// - When Beancount's numbers may be rounded (any of the three is null): "… at the end of 2026-11-30: after this change
//   your ledger no longer agrees with the statement."
// Every sentence speaks of "after this change", so it is true before a save (ProposalReview, the Undo preview), after
// it and when the save cannot be told (BL-0470; S0263 fix round 1, verifier V1b: no "now" about the ledger).
import { parseCivilDate } from '../../../domain/brands'
import { dayBefore } from '../../../domain/dates'
import { formatAmount, groupingFor } from '../../../domain/format'
import { signOf, type Money } from '../../../domain/money'
import type { ShownBreak } from './types'

/** The direction words for each sense: [when the ledger is below the statement (`off_by` < 0), when above]. */
const DIRECTION = {
  held: ['the ledger has less', 'the ledger has more'],
  owed: ['your ledger says you owe more', 'your ledger says you owe less'],
  flow: ['the ledger’s balance is lower', 'the ledger’s balance is higher'],
} as const

/** "at the end of 2026-11-30" for a check written 2026-12-01 (JA-7); the written date as it is when it is not one. */
export function checkDay(date: string): string {
  const d = parseCivilDate(date)
  const day = d === null ? null : dayBefore(d) // none before 0001-01-01 (fix round 1, F4)
  return day === null ? `on ${date}` : `at the end of ${day}`
}

/** "off by 60.00 EUR, the ledger has less" (JA-1); with no sense, "off by 60.00 EUR". */
export function offByWords(offBy: Money, commodity: string, sense: ShownBreak['sense']): string {
  const n = `off by ${formatAmount(offBy, groupingFor(commodity), { magnitude: true })} ${commodity}`
  const sign = signOf(offBy)
  if (sense === null || sign === 0) return n
  return `${n}, ${DIRECTION[sense][sign < 0 ? 0 : 1]}`
}

/** A liability's balance in owe words (D1, JA-19): "you owe 1,240.00", "you are 20.00 in credit". */
function owedWords(v: Money, commodity: string): string {
  const n = formatAmount(v, groupingFor(commodity), { magnitude: true })
  return signOf(v) > 0 ? `you are ${n} in credit` : `you owe ${n}`
}

/** What follows the account's name in the sentence (the page draws the name as a link). */
export function breakRest(b: ShownBreak): string {
  const day = checkDay(b.date)
  if (b.expected === null || b.actual === null || b.off_by === null)
    return ` ${day}: after this change your ledger no longer agrees with the statement.`
  const g = groupingFor(b.commodity)
  const [statement, ledger] =
    b.sense === 'owed'
      ? [owedWords(b.expected, b.commodity), `says ${owedWords(b.actual, b.commodity)}`]
      : [formatAmount(b.expected, g), `has ${formatAmount(b.actual, g)}`]
  return (
    ` ${day}: the statement says ${statement} (your ledger agreed); ` +
    `after this change your ledger ${ledger}: ${offByWords(b.off_by, b.commodity, b.sense)}.`
  )
}

/** The whole sentence of one broken balance. */
export function breakSentence(b: ShownBreak): string {
  return `${b.account}${breakRest(b)}`
}
