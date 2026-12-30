// The Accounts tree's columns (S0329; A-accounts.md Part A §1 "Columns", MR4, MR9; board 1): Account and Balance by
// default; Type, Allowed currencies, Opened, Last transaction and Documents in the column menu, off by default. Each
// with its cell and its plain text for ⌘C (amounts as plain decimals with their codes: a balance is several amounts).
// Every name, code and date is drawn as text (INV-09).
// - **Account** (MR9; the tree's indentation and chevron are the DataTable's, S0312): the part of the name the server
//   names (`segment`); a root in bold, with its kind muted after it when its name is not its kind (MR4:
//   "Vermoegen · Assets"); a parent no `open` names muted (board 1's "Interest"); a closed account with "Closed
//   2024-03-01" muted after it; a paperclip with the count of its documents ("2 documents" to a screen reader, MR3-23);
//   then the reconciliation marker (`ReconcileMarker.vue`, S0337: board 1 draws it after the paperclip).
// - **Balance**: `BalanceCell.vue`.
import { Paperclip } from '@lucide/vue'
import { h, type FunctionalComponent, type VNode } from 'vue'

import type { CellProps, TableColumn } from '../../components/app/table/types'
import { formatCount } from '../../domain/format'
import BalanceCell from './BalanceCell.vue'
import ReconcileMarker from './ReconcileMarker.vue'
import type { AccountRow } from './tree'

type Cell = FunctionalComponent<CellProps<AccountRow, never>>
const CELL_PROPS = ['block', 'line']
const cellOf = (draw: (r: AccountRow) => VNode | string | null): Cell => {
  const cell: Cell = (props) => draw(props.block)
  cell.props = CELL_PROPS
  return cell
}

/** "2 documents". */
const documentsWords = (n: number): string => (n === 1 ? '1 document' : `${formatCount(n)} documents`)

/** A root whose name is not its kind shows the kind (MR4). */
const kindAfter = (r: AccountRow): string | null => (r.root && r.kind !== null && r.kind !== r.segment ? r.kind : null)

function accountCell(r: AccountRow): VNode {
  const kind = kindAfter(r)
  // `data-account`: the row the details panel follows (S2007)
  return h('span', { class: 'ft-account inline-flex min-w-0 items-center gap-2', 'data-account': r.name }, [
    h(
      'span',
      { class: ['truncate', r.root ? 'font-semibold' : '', r.declared || r.root ? '' : 'text-muted-foreground'] },
      r.segment,
    ),
    kind === null ? null : h('span', { class: 'text-muted-foreground text-[13px] whitespace-nowrap' }, `· ${kind}`),
    r.closeDate === null
      ? null
      : h('span', { class: 'text-muted-foreground text-[13px] whitespace-nowrap' }, `Closed ${r.closeDate}`),
    r.documents === null || r.documents === 0
      ? null
      : h(
          'span',
          {
            class: 'text-muted-foreground inline-flex items-center gap-0.5 text-[13px] whitespace-nowrap',
          },
          [
            h(Paperclip, { 'aria-hidden': 'true', class: 'size-3.5' }),
            h('span', { 'aria-hidden': 'true' }, formatCount(r.documents)),
            h('span', { class: 'sr-only' }, documentsWords(r.documents)),
          ],
        ),
    h(ReconcileMarker, { block: r }),
  ])
}

/** The Balance cell's plain text (⌘C and the row's name): each commodity with its pending part, then the note. */
export function balanceText(r: AccountRow): string {
  return (r.balance?.all ?? []).map((f) => (f.pending === null ? f.text : `${f.text} (${f.pending})`)).join('; ')
}

const textColumn = (
  id: string,
  header: string,
  width: number,
  draw: (r: AccountRow) => string,
): TableColumn<AccountRow, never> => ({
  id,
  header,
  kind: 'text',
  scope: 'block',
  width: { initial: width, min: 80 },
  hidden: true,
  cell: cellOf((r) => h('span', { class: 'whitespace-nowrap' }, draw(r))),
  copyText: draw,
})

export const ACCOUNT_COLUMNS: readonly TableColumn<AccountRow, never>[] = [
  {
    id: 'account',
    header: 'Account',
    scope: 'block',
    kind: 'text',
    width: { initial: 420, min: 200 },
    pinned: true,
    hideable: false,
    cell: cellOf(accountCell),
    copyText: (r) => r.name,
  },
  {
    id: 'balance',
    header: 'Balance',
    scope: 'block',
    kind: 'text',
    align: 'end',
    width: { initial: 520, min: 160 },
    hideable: false,
    cell: BalanceCell,
    copyText: balanceText,
  },
  textColumn('type', 'Type', 120, (r) => r.kind ?? ''),
  textColumn('currencies', 'Allowed currencies', 160, (r) =>
    r.declared ? (r.currencies === null ? 'Any currency' : r.currencies.join(', ')) : '',
  ),
  textColumn('opened', 'Opened', 120, (r) => r.openDate ?? ''),
  textColumn('last', 'Last transaction', 140, (r) => r.lastLine ?? ''),
  {
    ...textColumn('documents', 'Documents', 110, (r) => (r.documents === null ? '' : String(r.documents))),
    kind: 'number',
    align: 'end',
  },
]
