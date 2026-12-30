// Show Activity from the Transactions page (S1046, A-transactions TS12; Part A "Show Activity", D13; shared-layer §6;
// S-U2 U2-6), pure: the link to Activity filtered to one transaction, by its key digest (Activity's `entry` and
// `entryLabel`, `features/activity/activityFilters.ts`; Activity's `useShowInActivity` opens the change that wrote it
// when exactly one names it, else keeps the list). A transaction with no key digest (`transactions.list`, S0234: no
// parsed transaction stands at its place, as a pad's, or two do; mirror README) has no link, and the page says that
// fact, never a guess at its cause (verifier F3) and never another key in its place.
import type { RouteLocationRaw } from 'vue-router'

import type { TransactionItem } from '../../api/schemas'

/** Why a transaction has no Activity link: the fact, not its cause. */
export const NO_KEY = 'Activity cannot show this transaction’s changes: it has no key to find them by.'

/** A transaction's short name ("Market Hall, 2026-11-29"; the narration when it has no payee): the ⋯'s name and
 * Activity's chip ("Transaction: Market Hall, 2026-11-29"). Ledger text, drawn as text where it is shown (INV-09). */
export function rowLabelOf(item: Pick<TransactionItem, 'payee' | 'narration' | 'date'>): string {
  const name = item.payee !== null && item.payee !== '' ? item.payee : item.narration
  return name === '' ? item.date : `${name}, ${item.date}`
}

/** Activity filtered to `item` in workspace `ws`, or null when no change can have written it (no key digest). */
export function activityLinkOf(
  ws: string,
  item: Pick<TransactionItem, 'key_digest' | 'payee' | 'narration' | 'date'>,
): RouteLocationRaw | null {
  if (item.key_digest === null) return null
  return { name: 'activity', params: { ws }, query: { entry: item.key_digest, entryLabel: rowLabelOf(item) } }
}
