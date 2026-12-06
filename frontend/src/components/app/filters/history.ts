// The filters' history rules, pure (S0227; A-transactions.md Part B, B.1.6; INV-12): which history step a settled
// change makes, a query's identity, and the toast's words for the values a link gave that the page left out.
import type { Query } from '../../../domain/filters'

/** A settled change: a new entry (`push`), or, for more typing in the same focus of the text field after its first
 * entry, the same entry (`replace`), so one search is one Back step. */
export function historyStep(typing: boolean, typingPushed: boolean): 'push' | 'replace' {
  return typing && typingPushed ? 'replace' : 'push'
}

/** A query's identity: its names and values, in name order (the order of names in a URL means nothing here). */
export function queryKey(query: Query): string {
  const entries = Object.entries(query)
    .filter(([, v]) => v !== undefined)
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
  return JSON.stringify(entries)
}

/** The one toast's words (D19): "This link had a filter the page could not read: dateFrom. It was left out." */
export function leftOutText(names: readonly string[]): string {
  const list = names.join(', ')
  return names.length === 1
    ? `This link had a filter the page could not read: ${list}. It was left out.`
    : `This link had filters the page could not read: ${list}. They were left out.`
}
