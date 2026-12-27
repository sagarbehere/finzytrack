// The Transactions page's view, pure (S1045, A-transactions TS11; INV-12: logic out of components).
// - **Blocks:** one table block per `transactions.list` item, made once per item object and its place (P3: an unchanged
//   item keeps its block, so its drawn row is kept); a block's id is the item's `(id, content_hash)`.
// - **The selection line** (Part A "Bulk edit", S.7, R2-D5; board 4): "40 selected (12 not on screen)" and whether
//   "Select all N matching" is offered. "Not on screen" counts the selected transactions that are not in the loaded
//   pages (a row scrolled out of view but loaded counts as on screen). Every count comes from the selection, the loaded
//   ids and the list's own total; with no total nothing is claimed about the rows not loaded.
// - **The sort words** (R2-D20): sorting by Amount orders transactions by their largest posting amount, sign ignored,
//   among the postings the posting filters select (all of them when none is set), whatever the currency.
import type { TransactionItem } from '../../api/schemas'
import { isSelected, selectedCount, type Selection } from '../../components/app/table/selection'
import type { TableBlock, TableSort } from '../../components/app/table/types'
import { formatCount } from '../../domain/format'
import type { TxnFilters } from '../../domain/transactionFilters'
import type { TxnLine, TxnRow } from './columns'

export type TxnBlock = TableBlock<TxnRow, TxnLine>

/** The block id of a list item: its reference `(id, content_hash)` (BL-0059: the id alone may repeat). */
export function blockId(item: TransactionItem): string {
  return `${item.id}\u0000${item.content_hash}`
}

/** A maker of the page's blocks: each item's block is made once per place and kept while the item object and its
 * place stay the same. */
export function blockMaker(): (items: readonly TransactionItem[]) => readonly TxnBlock[] {
  const made = new WeakMap<TransactionItem, TxnBlock>()
  return (items) =>
    items.map((item, i) => {
      const n = i + 1
      const kept = made.get(item)
      if (kept?.block.n === n) return kept
      const block: TxnBlock = { id: blockId(item), block: { n, item }, lines: item.postings }
      made.set(item, block)
      return block
    })
}

export interface SelectionLine {
  /** "40 selected (12 not on screen)", or null when nothing is selected. */
  readonly text: string | null
  /** "Select all 4,213 matching" is offered (more match than are selected); its label. */
  readonly selectAll: string | null
  /** Every matching transaction is selected ("All 4,213 matching are selected"), for the control's disabled state. */
  readonly allSelected: boolean
}

const NONE: SelectionLine = { text: null, selectAll: null, allSelected: false }

/** The selection line for `selection` over the loaded block ids, the read matching `total` transactions (null:
 * unknown). */
export function selectionLine(selection: Selection, loaded: readonly string[], total: number | null): SelectionLine {
  const count = selectedCount(selection, total)
  if (count === 0) return NONE
  if (count === null) {
    // "all matching" with no total: say what is known, claim nothing about the rest
    return { text: 'All matching selected', selectAll: null, allSelected: true }
  }
  const onScreen = loaded.filter((id) => isSelected(selection, id)).length
  const hidden = count - onScreen
  const text =
    hidden > 0
      ? `${formatCount(count)} selected (${formatCount(hidden)} not on screen)`
      : `${formatCount(count)} selected`
  const allSelected = total !== null && count >= total
  const selectAll =
    total === null
      ? null
      : allSelected
        ? `All ${formatCount(total)} matching are selected`
        : `Select all ${formatCount(total)} matching`
  return { text, selectAll, allSelected }
}

/** Whether a filter selects postings (account, account contains, account type, currency, amount): the amount sort then
 * reads only the postings they select (shared-layer §5 SQ5). */
function postingFiltered(f: TxnFilters): boolean {
  return (
    f.account !== undefined ||
    f.accountContains !== undefined ||
    f.accountType !== undefined ||
    f.currency !== undefined ||
    f.amount !== undefined
  )
}

/** The line that says how an Amount sort orders the list (R2-D20); null for the other sorts. */
export function sortWords(sort: TableSort, filters: TxnFilters): string | null {
  if (sort.key !== 'amount') return null
  const among = postingFiltered(filters) ? ' among the lines these filters select' : ''
  return `Sorted by each transaction’s largest amount${among}, sign ignored, whatever the currency (100.00 USD and 100.00 INR sort together).`
}
