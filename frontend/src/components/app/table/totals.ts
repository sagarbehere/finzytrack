// What the totals footer shows (A-transactions.md Part B, B.1.3 "One generation, one count", B.1.8 "TotalsFooter";
// shared-layer §5 `transactions.totals`; S0226). Pure (INV-12): the component draws what this decides.
// - The sums are the server's, for the **whole** filter (never the loaded rows; v0.3's 7.10 summed what was loaded,
//   in floats rounded to 2 places): each total is the answer's own string, drawn by the one formatter, never parsed,
//   added or rounded here (INV-06, EP-23).
// - **One generation:** the sums are shown only when the totals answer is of the same ledger generation as the rows on
//   screen; otherwise (still reading, the rows of two generations, the totals of another) "Totals · computing…". A
//   generation that is not known on either side is never taken as equal.
// - `by_root` is grouped by root **in the server's order** (ADR-0024: the frontend names no root), one group per run of
//   the same root, its commodities in the order sent.
import { generationOf, type LedgerVersion } from '../../../domain/brands'
import type { Money } from '../../../domain/money'

export interface CommodityTotal {
  readonly commodity: string
  readonly total: Money
}
export interface RootTotal extends CommodityTotal {
  readonly root: string
}
/** The `transactions.totals` answer's data (shared-layer §5). */
export interface Totals {
  readonly by_root: readonly RootTotal[]
  readonly account: readonly CommodityTotal[] | null
  readonly transactions: number
  readonly unbalanced: number
}

/** The account filter, for the headline: its name and whether its sub-accounts are in. */
export interface AccountFilter {
  readonly name: string
  readonly match: 'exact' | 'subtree'
}

export interface RootGroup {
  readonly root: string
  readonly amounts: readonly CommodityTotal[]
}

export type FooterView =
  | { readonly kind: 'computing' }
  | { readonly kind: 'failed' }
  | {
      readonly kind: 'shown'
      /** The account filter's headline, when an account is filtered and the answer has its sums. */
      readonly headline: { readonly label: string; readonly amounts: readonly CommodityTotal[] } | null
      readonly roots: readonly RootGroup[]
      readonly transactions: number
      readonly unbalanced: number
    }

export interface FooterInput {
  /** The totals answer, with its generation; undefined until one arrived. */
  readonly totals?: { readonly data: Totals; readonly ledgerVersion: LedgerVersion | null } | undefined
  /** The last totals read failed. */
  readonly failed: boolean
  /** The one generation of the rows on screen (`useCursorPages`' `ledgerVersion`), or null. */
  readonly rowsVersion: LedgerVersion | null
  readonly account: AccountFilter | null
}

const sameGeneration = (a: LedgerVersion | null, b: LedgerVersion | null) =>
  a !== null && b !== null && generationOf(a) === generationOf(b)

export function footerView(input: FooterInput): FooterView {
  const { totals } = input
  if (totals === undefined || !sameGeneration(totals.ledgerVersion, input.rowsVersion))
    return input.failed ? { kind: 'failed' } : { kind: 'computing' }
  const { data } = totals
  const headline =
    input.account === null || data.account === null
      ? null
      : {
          label:
            input.account.match === 'subtree'
              ? `${input.account.name} and sub-accounts, matching postings, whole filter:`
              : `${input.account.name}, matching postings, whole filter:`,
          amounts: data.account,
        }
  return {
    kind: 'shown',
    headline,
    roots: groupByRoot(data.by_root),
    transactions: data.transactions,
    unbalanced: data.unbalanced,
  }
}

/** One group per run of the same root, in the order sent. */
export function groupByRoot(rows: readonly RootTotal[]): RootGroup[] {
  const out: { root: string; amounts: CommodityTotal[] }[] = []
  for (const { root, commodity, total } of rows) {
    const last = out.at(-1)
    if (last?.root === root) last.amounts.push({ commodity, total })
    else out.push({ root, amounts: [{ commodity, total }] })
  }
  return out
}
