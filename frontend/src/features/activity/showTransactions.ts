// "Show Transactions" (S0263, S-U2 U2-6; S1027: the page's name, conventions §1, MR8; Part A "The Activity page" Actions, D5; "A change's detail page", D10's
// "Check the ledger: show these transactions"; board 6), pure (INV-12): the Transactions filters for a change's whole
// date range, its earliest to its latest transaction date, with the chip "From: change of 2026-12-02".
// Stated limit (BL-0461): D5 also narrows to the change's accounts when they are all under one parent. The window may not
// take an account name apart to find that parent (EP-23, ADR-0024) and no read answers it yet, so the dates alone are
// given. A change that lists no transactions (or none with a readable date) gives no link.
import { parseCivilDate, type CivilDate } from '../../domain/brands'
import { compareDates } from '../../domain/dates'
import type { TxnFilters } from '../../domain/transactionFilters'

export interface ShowTransactions {
  readonly filters: Partial<TxnFilters>
  /** The chip's words after "From: ". */
  readonly from: string
  /** The menu item's words: "Show Transactions (2026-11-28 to 2026-11-30)". */
  readonly label: string
}

/** The link for a change whose transactions are dated `dates`, made at `when` (`2026-12-02 14:32`, the app's form). */
export function showTransactions(dates: readonly string[] | null, when: string): ShowTransactions | null {
  let first: CivilDate | null = null
  let last: CivilDate | null = null
  for (const raw of dates ?? []) {
    const d = parseCivilDate(raw)
    if (d === null) continue
    if (first === null || compareDates(d, first) < 0) first = d
    if (last === null || compareDates(d, last) > 0) last = d
  }
  if (first === null || last === null) return null
  const range = first === last ? first : `${first} to ${last}`
  return {
    filters: { period: { range: { from: first, to: last } } },
    from: `change of ${when.slice(0, 10)}`,
    label: `Show Transactions (${range})`,
  }
}
