// The Transactions grid's columns (S1045, A-transactions TS11; Part A "Layout and columns", boards 1, 2, 10): one row per
// posting, the transaction's own cells spanning its postings. Shown by default: #, Date, Payee, Narration, Account,
// Amount, Currency; in the column menu: Flag, Memo, Tags and links (board 2). Date, Account and Amount are always shown
// (board 2's "always"); # stays put when the table scrolls sideways. Date, Payee and Amount sort on the server for the
// whole filter (D12, shared-layer §5 SQ5); a first press on Amount sorts largest first (board 2). Each column gives
// its plain text for ⌘C (R2-D19: TSV, a header line, one line per posting, plain amounts). Ledger text is drawn as text
// (INV-09).
// - **Status** (S1046, TS12; `StatusCell.vue`, `status.ts`): first after the checkbox, pinned with # ("Checkbox, Status
//   and # stay put when the table scrolls sideways"), always shown; its icons' words show on the focused row (R2-D26);
//   ⌘C copies its words.
// - **Memo** (B-J18): a posting's own `memo` (else its `ofx_memo`, as the server answers it), else the transaction's,
//   so a memo an import wrote on the transaction is seen on its postings.
// - **#** numbers the loaded transactions in the list's order, from 1. Stated limit: past the page bound (10 pages)
//   the pages that leave at the top take their numbers with them, so # counts from the first held row.
// - **Amount, Cost and Price** (S1058, TS16; Part A "A posting with a cost or a price shows it under its amount in
//   Beancount's terms, as written"; D9; board 3): the amount, muted and marked "auto" when Beancount filled it in, with
//   the cost and price as written under it (`PostingAmount`); Cost and Price are also own columns, in the column menu.
//   ⌘C copies the plain amount, and the cost and price as written, never the "whole line:" mark (fix round 2, C1). On
//   a line booked as several rows (a sale from two lots), the written cost and price show once, on its first row,
//   marked "whole line:" (fix round 1, RT1-1).
// Not here yet: Balance (TS33); editing (TS19).
import { h, type FunctionalComponent } from 'vue'

import type { TransactionItem, TransactionPosting } from '../../api/schemas'
import PostingAmount from '../../components/app/PostingAmount.vue'
import type { CellProps, TableColumn } from '../../components/app/table/types'
import { rowWritten, wholeLineText, writtenOf } from '../../domain/written'
import StatusCell from './StatusCell.vue'
import { statusText } from './status'

/** A transaction as a table block: its place in the loaded list (#) and the item the server sent. */
export interface TxnRow {
  readonly n: number
  readonly item: TransactionItem
}
export type TxnLine = TransactionPosting

/** The id of the page's line that says how the Amount sort orders the list (R2-D20; the Amount header's description). */
export const SORT_HELP_ID = 'transactions-sort-words'

type Cell = FunctionalComponent<CellProps<TxnRow, TxnLine>>
const CELL_PROPS = ['block', 'line']
function text(get: (props: CellProps<TxnRow, TxnLine>) => string): Cell {
  const cell: Cell = (props) => get(props)
  cell.props = CELL_PROPS
  return cell
}
/** The row's written cost and price (RT1-1: on a line booked as several rows, once, marked "whole line:"). */
const writtenAt = (row: TxnRow, l: TxnLine | undefined) =>
  l === undefined ? null : writtenOf(row.item.postings, row.item.postings.indexOf(l))
const costOf = (row: TxnRow, l: TxnLine | undefined): string => {
  const w = writtenAt(row, l)
  return w === null ? '' : wholeLineText(w.cost, w.whole)
}
const priceTextOf = (row: TxnRow, l: TxnLine | undefined): string => {
  const w = writtenAt(row, l)
  return w === null ? '' : wholeLineText(w.price, w.whole)
}
const AmountCell: Cell = (props) => {
  const l = props.line
  if (l?.amount == null) return null
  return h(PostingAmount, {
    amount: l.amount,
    commodity: l.commodity ?? '',
    auto: l.auto === true,
    written: writtenAt(props.block, l),
  })
}
AmountCell.props = CELL_PROPS

/** The Memo cell's text (B-J18): the posting's own, else the transaction's; empty when neither has one. */
export function memoOf(row: TxnRow, line: TxnLine | undefined): string {
  return line?.memo ?? row.item.memo ?? ''
}

/** Tags and links in one cell, as the ledger writes them: `#trip #summer ^lease-2026`. */
export function tagsAndLinks(item: TransactionItem): string {
  return [...item.tags.map((t) => `#${t}`), ...item.links.map((l) => `^${l}`)].join(' ')
}

export const TRANSACTION_COLUMNS: readonly TableColumn<TxnRow, TxnLine>[] = [
  {
    id: 'status',
    header: 'Status',
    kind: 'text',
    scope: 'block',
    pinned: true,
    hideable: false,
    focusAware: true,
    width: { initial: 64, min: 48 },
    cell: StatusCell,
    copyText: (b) => statusText(b.item),
  },
  {
    id: 'n',
    header: '#',
    kind: 'number',
    scope: 'block',
    pinned: true,
    resizable: false,
    width: { initial: 56, min: 48 },
    cell: text((p) => String(p.block.n)),
    copyText: (b) => String(b.n),
  },
  {
    id: 'date',
    sortKey: 'date',
    header: 'Date',
    kind: 'text',
    scope: 'block',
    hideable: false,
    width: { initial: 112, min: 96 },
    cell: text((p) => p.block.item.date),
    copyText: (b) => b.item.date,
  },
  {
    id: 'flag',
    header: 'Flag',
    kind: 'text',
    scope: 'block',
    hidden: true,
    width: { initial: 60, min: 40 },
    cell: text((p) => p.block.item.flag ?? ''),
    copyText: (b) => b.item.flag ?? '',
  },
  {
    id: 'payee',
    sortKey: 'payee',
    header: 'Payee',
    kind: 'text',
    scope: 'block',
    width: { initial: 170, min: 80 },
    cell: text((p) => p.block.item.payee ?? ''),
    copyText: (b) => b.item.payee ?? '',
  },
  {
    id: 'narration',
    header: 'Narration',
    kind: 'text',
    scope: 'block',
    width: { initial: 220, min: 80 },
    cell: text((p) => p.block.item.narration),
    copyText: (b) => b.item.narration,
  },
  {
    id: 'memo',
    header: 'Memo',
    kind: 'text',
    scope: 'line',
    hidden: true,
    width: { initial: 150, min: 80 },
    cell: text((p) => memoOf(p.block, p.line)),
    copyText: (b, l) => memoOf(b, l),
  },
  {
    id: 'tags',
    header: 'Tags and links',
    kind: 'text',
    scope: 'block',
    hidden: true,
    width: { initial: 150, min: 80 },
    cell: text((p) => tagsAndLinks(p.block.item)),
    copyText: (b) => tagsAndLinks(b.item),
  },
  {
    id: 'account',
    header: 'Account',
    kind: 'text',
    scope: 'line',
    hideable: false,
    width: { initial: 240, min: 100 },
    cell: text((p) => p.line?.account ?? ''),
    copyText: (_b, l) => l?.account ?? '',
  },
  {
    id: 'amount',
    sortKey: 'amount',
    // board 2's "Amount ↓": a first press sorts largest first; the page's sort words describe the header (R2-D20)
    firstSort: 'desc',
    sortHelpId: SORT_HELP_ID,
    header: 'Amount',
    kind: 'number',
    scope: 'line',
    align: 'end',
    hideable: false,
    width: { initial: 120, min: 80 },
    cell: AmountCell,
    copyText: (_b, l) => l?.amount ?? '',
  },
  {
    id: 'currency',
    header: 'Currency',
    kind: 'text',
    scope: 'line',
    width: { initial: 90, min: 70 },
    cell: text((p) => p.line?.commodity ?? ''),
    copyText: (_b, l) => l?.commodity ?? '',
  },
  {
    id: 'cost',
    header: 'Cost',
    kind: 'text',
    scope: 'line',
    hidden: true,
    width: { initial: 200, min: 80 },
    cell: text((p) => costOf(p.block, p.line)),
    // C1: ⌘C copies the posting's written text, never the "whole line:" words
    copyText: (_b, l) => (l === undefined ? '' : (rowWritten(l).cost ?? '')),
  },
  {
    id: 'price',
    header: 'Price',
    kind: 'text',
    scope: 'line',
    hidden: true,
    width: { initial: 150, min: 80 },
    cell: text((p) => priceTextOf(p.block, p.line)),
    copyText: (_b, l) => (l === undefined ? '' : (rowWritten(l).price ?? '')),
  },
]
