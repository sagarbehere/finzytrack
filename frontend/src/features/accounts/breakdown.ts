// The balance breakdown, pure (S0337, A-accounts UI1b; parity 6.1-6.6 and S.7; MR3-23; board 1 "+2 more on
// Brokerage, opened"; CAP-ACCT-BREAKDOWN): every commodity of a row's balance, in the cell's order (the ledger's
// operating currencies first, then by code: S.7, never "largest first", which has no meaning across currencies), a
// search on the commodity's code (ASCII case ignored), and a sort on either column, each way (Balance by the amounts as
// written, exact: `compareMoney`). No amount is computed here.
import { compareMoney } from '../../domain/money'
import type { FigureWords } from './tree'

export type BreakdownSort = { readonly by: 'commodity' | 'balance'; readonly up: boolean } | null

// eslint-disable-next-line no-restricted-syntax -- ASCII letters for a case-blind search, not a currency code
const lower = (s: string) => s.replace(/[A-Z]/g, (c) => c.toLowerCase())

/** The lines shown: those whose code holds `text`, in the cell's order or by `sort`. */
export function breakdownLines(all: readonly FigureWords[], text: string, sort: BreakdownSort): readonly FigureWords[] {
  const wanted = lower(text.trim())
  const found = wanted === '' ? [...all] : all.filter((f) => lower(f.commodity).includes(wanted))
  if (sort === null) return found
  const sign = sort.up ? 1 : -1
  return found.sort((a, b) =>
    sort.by === 'commodity'
      ? sign * (a.commodity < b.commodity ? -1 : a.commodity > b.commodity ? 1 : 0)
      : sign * compareMoney(a.value, b.value) || (a.commodity < b.commodity ? -1 : 1),
  )
}

/** A press on a column's header: that column ascending, again descending, a third time the cell's order. */
export function nextBreakdownSort(now: BreakdownSort, by: 'commodity' | 'balance'): BreakdownSort {
  if (now?.by !== by) return { by, up: true }
  return now.up ? { by, up: false } : null
}
