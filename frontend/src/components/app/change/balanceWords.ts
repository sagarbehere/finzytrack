// A broken reconciled balance in plain words (S0263, S-U2 U2-6; Part A "ChangeView" item 1; shared-layer §3.4;
// "Finance meaning"), pure (INV-12). A `balance` line says what the statement showed; it is checked at the start of its
// written date, so it confirms the end of the day before (conventions §1, JA-7). Since S0306 (BL-0520; owner,
// 2026-12-12: "One wording for all (Recommended)"; conventions §3 as amended by MR14 and UX-D8) one sentence serves every
// account kind: the figures as stored, then the gap as the signed change the ledger would need, statement minus ledger
// (the negation of the server's `off_by`, after − statement, Beancount's own numbers, S0239). No word reads a direction
// from the account's kind (MR14: "never, ever assume that all numbers of a particular account have a particular
// sign"). Nothing here computes money (EP-23): the figures are drawn as they are, the gap with its sign turned.
// - "Liabilities:Card at the end of 2026-11-30: the statement says −1,240.00 (your ledger agreed); after this change
//   your ledger has −1,340.35: to agree, it would need +100.35 EUR."
// - When Beancount's numbers may be rounded (any of the three is null): "… at the end of 2026-11-30: after this change
//   your ledger no longer agrees with the statement."
// Every sentence speaks of "after this change" and "would need", so it is true before a save (ProposalReview, the Undo
// preview), after it and when the save cannot be told (BL-0470; S0263 fix round 1, verifier V1b: no "now").
// - The band's short form (S0306; S1015 fix round 1, verifier V-1: anchored the same way; S1027, the UX red team's
//   UX-12: one colon): "Liabilities:Card at the end of 2026-11-30: after this change your ledger would need +100.35 EUR
//   to agree", or with no figure "… at the end of 2026-11-30: after this change your ledger no longer agrees with the
//   statement".
import { parseCivilDate } from '../../../domain/brands'
import { dayBefore } from '../../../domain/dates'
import { formatAmount, groupingFor, MINUS } from '../../../domain/format'
import { signOf, type Money } from '../../../domain/money'
import type { ShownBreak } from './types'

/** "at the end of 2026-11-30" for a check written 2026-12-01 (JA-7); the written date as it is when it is not one. */
export function checkDay(date: string): string {
  const d = parseCivilDate(date)
  const day = d === null ? null : dayBefore(d) // none before 0001-01-01 (fix round 1, F4)
  return day === null ? `on ${date}` : `at the end of ${day}`
}

/** The change the ledger would need to agree, signed, with its currency: "+60.00 EUR" when the ledger is short of the
 * statement (`off_by` < 0), "−60.00 EUR" when it has more; a zero difference carries no sign (conventions §3). */
export function needFigure(offBy: Money, commodity: string): string {
  const sign = -signOf(offBy)
  const n = formatAmount(offBy, groupingFor(commodity), { magnitude: true })
  return `${sign > 0 ? '+' : sign < 0 ? MINUS : ''}${n} ${commodity}`
}

/** The sentence when Beancount's numbers may be rounded (no figure), without its full stop. */
const noFigure = (day: string) => ` ${day}: after this change your ledger no longer agrees with the statement`

/** What follows the account's name in the sentence (the page draws the name as a link). */
export function breakRest(b: ShownBreak): string {
  const day = checkDay(b.date)
  if (b.expected === null || b.actual === null || b.off_by === null) return `${noFigure(day)}.`
  const g = groupingFor(b.commodity)
  return (
    ` ${day}: the statement says ${formatAmount(b.expected, g)} (your ledger agreed); ` +
    `after this change your ledger has ${formatAmount(b.actual, g)}: to agree, it would need ` +
    `${needFigure(b.off_by, b.commodity)}.`
  )
}

/** The whole sentence of one broken balance. */
export function breakSentence(b: ShownBreak): string {
  return `${b.account}${breakRest(b)}`
}

/** The band's short form of one broken balance, without its full stop (the module's docstring): the change the ledger
 * would need after this change, which needs only the server's `off_by`. */
export function breakNeed(b: Pick<ShownBreak, 'account' | 'date' | 'commodity' | 'off_by'>): string {
  const day = checkDay(b.date)
  if (b.off_by === null) return `${b.account}${noFigure(day)}`
  return `${b.account} ${day}: after this change your ledger would need ${needFigure(b.off_by, b.commodity)} to agree`
}
