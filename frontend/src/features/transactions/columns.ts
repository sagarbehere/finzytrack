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
// - **S1067 (TS19a): editing and the draft.** The cells edit with TS15's and TS16's editors (Date, Payee and Narration
//   with the text editor; Flag; Tags and links as chips; Account and Currency pickers of what the ledger declares;
//   Amount's posting editor, ⌘E); a cell draws its row as the draft leaves it (`rows.ts`: an edited row's written parts
//   only; an edited line's units Beancount works out at save read "at save"); a deleted row is struck through with
//   "will be deleted when you save" and Keep; with Show changes on, a changed cell draws its old value struck through
//   over the new (`ChangedCell`, R2-D34's words), an added line's cells over "(empty)", a removed line struck through.
//   The Account cell of an account the ledger closed says "closed <date>" (BL-1157; board 3).
// Not here yet: Balance (TS33).
import { h, type FunctionalComponent, type VNodeChild } from 'vue'

import type { TransactionItem } from '../../api/schemas'
import type { BookedPosting, PostingChange } from '../../components/app/editors/postingForm'
import { readPosting } from '../../components/app/editors/postingForm'
import PostingAmount from '../../components/app/PostingAmount.vue'
import ChangedCell from '../../components/app/table/ChangedCell.vue'
import { Button } from '../../components/ui/button'
import type { CellProps, TableColumn } from '../../components/app/table/types'
import { parseCivilDate } from '../../domain/brands'
import { postingText, rowWritten, wholeLineText, writtenOf } from '../../domain/written'
import { fieldsOf, oldOf, tagsAndLinksOf, type ShownLine, type TxnRow } from './rows'
import StatusCell from './StatusCell.vue'
import { rowStatusText } from './status'

export type { TxnRow } from './rows'
export type TxnLine = ShownLine

/** The id of the page's line that says how the Amount sort orders the list (R2-D20; the Amount header's description). */
export const SORT_HELP_ID = 'transactions-sort-words'

/** What the page gives its columns. */
export interface ColumnActions {
  /** The workspace whose accounts and commodities the pickers offer. */
  readonly ws: string
  /** The deleted row's Keep (R2-D15; ⌥K by keyboard). */
  keep(row: TxnRow): void
  /** "closed 2026-11-30" for an account the ledger closed, else null (BL-1157). */
  closed(account: string): string | null
  /** The posting editor's kept change asked of the server (S1074): its refusal's words, or null to keep. */
  checkPosting?(row: TxnRow, line: number, change: PostingChange): Promise<string | null>
}

type Cell = FunctionalComponent<CellProps<TxnRow, TxnLine>>
const CELL_PROPS = ['block', 'line']

/** A cell's text as drawn: struck through on a deleted row or a removed line; with Show changes on, old over new. */
function shownNode(label: string, column: string, props: CellProps<TxnRow, TxnLine>, now: string): VNodeChild {
  if (props.block.view.kind === 'deleted' || props.line?.removed === true) return h('s', now)
  const old = props.block.showChanges ? oldOf(props.block, props.line, column) : null
  return old === null ? now : h(ChangedCell, { label, old, now })
}

/** A text cell (`shownNode`). */
function shown(label: string, column: string, get: (props: CellProps<TxnRow, TxnLine>) => string): Cell {
  const cell: Cell = (props) => shownNode(label, column, props, get(props))
  cell.props = CELL_PROPS
  return cell
}

/** The written cost and price a line shows: once on a line booked as several rows, marked "whole line:" (RT1-1). */
function shownWritten(row: TxnRow, l: TxnLine | undefined): ReturnType<typeof writtenOf> {
  if (l === undefined) return null
  if (row.view.kind === 'edited' || l.booked === null) return writtenOf([l], 0)
  return writtenOf(row.item.postings, row.item.postings.indexOf(l.booked))
}

/** The Amount cell: the amount ("auto" when Beancount fills it in; "at save" for an edited line's units Beancount
 * works out when you save), with the written cost and price under it. */
function amountCell(): Cell {
  const cell: Cell = (props) => {
    const l = props.line
    if (l === undefined) return null
    const edited = props.block.view.kind === 'edited'
    let drawn: VNodeChild = null
    if (l.amount !== null)
      drawn = h(PostingAmount, {
        amount: l.amount,
        commodity: l.commodity ?? '',
        auto: l.auto,
        written: shownWritten(props.block, l),
      })
    else if (edited) drawn = h('span', { class: 'text-muted-foreground text-xs italic' }, l.auto ? 'auto' : 'at save')
    if (props.block.view.kind === 'deleted' || l.removed) return h('s', { class: 'block' }, [drawn])
    const old = props.block.showChanges ? oldOf(props.block, l, 'amount') : null
    return old === null ? drawn : h(ChangedCell, { label: 'Amount', old, now: l.amount ?? '' }, () => drawn)
  }
  cell.props = CELL_PROPS
  return cell
}

/** The Account cell, with the closed mark (BL-1157). */
function accountCell(actions: ColumnActions): Cell {
  const cell: Cell = (props) => {
    const drawn = shownNode('Account', 'account', props, props.line?.account ?? '')
    const mark = props.line === undefined ? null : actions.closed(props.line.account)
    if (mark === null) return drawn
    return h('span', { class: 'inline-flex flex-wrap items-baseline gap-1' }, [
      drawn,
      h('span', { class: 'bg-chip text-muted-foreground rounded px-1 text-[11px] leading-4' }, mark),
    ])
  }
  cell.props = CELL_PROPS
  return cell
}

/** The Payee cell: on a deleted row, "will be deleted when you save" and Keep (R2-D32, R2-D15; board 4). */
function payeeCell(actions: ColumnActions): Cell {
  const cell: Cell = (props) => {
    const drawn = shownNode('Payee', 'payee', props, fieldsOf(props.block).payee ?? '')
    if (props.block.view.kind !== 'deleted') return drawn
    return h('span', { class: 'flex flex-col' }, [
      drawn,
      h('span', { class: 'text-destructive text-xs' }, [
        'will be deleted when you save · ',
        // a pointer's Keep; by keyboard ⌥K, and the row's ⋯ lists it: the grid keeps its one Tab stop
        h(
          Button,
          {
            variant: 'link',
            size: 'sm',
            tabindex: -1,
            class: 'h-auto p-0 text-xs',
            onClick: (e: MouseEvent) => {
              e.stopPropagation()
              actions.keep(props.block)
            },
          },
          () => 'Keep',
        ),
      ]),
    ])
  }
  cell.props = CELL_PROPS
  return cell
}

/** The Memo cell's text (B-J18): the posting's own, else the transaction's; empty when neither has one. */
export function memoOf(row: Pick<TxnRow, 'item'>, line: { readonly memo: string | null } | undefined): string {
  return line?.memo ?? row.item.memo ?? ''
}

/** Tags and links in one cell, as the ledger writes them: `#trip #summer ^lease-2026`. */
export function tagsAndLinks(item: Pick<TransactionItem, 'tags' | 'links'>): string {
  return tagsAndLinksOf(item)
}

/** A line as the posting editor reads it (`postingForm.readPosting`). */
function bookedOf(l: TxnLine): BookedPosting {
  const b = l.booked
  return {
    account: l.account,
    amount: l.amount,
    commodity: l.commodity,
    auto: l.auto,
    source_index: l.source_index,
    cost_written: l.cost_written,
    price_written: l.price_written,
    price_commodity: l.price_commodity,
    cost_amount: b?.cost_amount ?? null,
    cost_commodity: b?.cost_commodity ?? null,
  }
}

/** The Amount cell's value for the posting editor: the line's amount part as it reads. */
function postingValue(l: TxnLine | undefined): string {
  if (l === undefined) return ''
  const p = l.price_written
  return postingText({
    units: l.auto ? null : l.amount,
    commodity: l.auto ? null : l.commodity,
    cost: l.cost_written,
    price: p === null ? null : { form: p.form, amount: p.amount, commodity: l.price_commodity },
  })
}

/** The grid's columns for the page (the module's comment). */
export function transactionColumns(actions: ColumnActions): readonly TableColumn<TxnRow, TxnLine>[] {
  return [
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
      copyText: (b) => rowStatusText(b),
    },
    {
      id: 'n',
      header: '#',
      kind: 'number',
      scope: 'block',
      pinned: true,
      resizable: false,
      width: { initial: 56, min: 48 },
      cell: shown('#', 'n', (p) => String(p.block.n)),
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
      editor: { kind: 'text', value: (b) => fieldsOf(b).date },
      cell: shown('Date', 'date', (p) => fieldsOf(p.block).date),
      copyText: (b) => fieldsOf(b).date,
    },
    {
      id: 'flag',
      header: 'Flag',
      kind: 'text',
      scope: 'block',
      hidden: true,
      width: { initial: 60, min: 40 },
      editor: { kind: 'flag', value: (b) => fieldsOf(b).flag ?? '' },
      cell: shown('Flag', 'flag', (p) => fieldsOf(p.block).flag ?? ''),
      copyText: (b) => fieldsOf(b).flag ?? '',
    },
    {
      id: 'payee',
      sortKey: 'payee',
      header: 'Payee',
      kind: 'text',
      scope: 'block',
      width: { initial: 170, min: 80 },
      editor: { kind: 'text', value: (b) => fieldsOf(b).payee ?? '' },
      cell: payeeCell(actions),
      copyText: (b) => fieldsOf(b).payee ?? '',
    },
    {
      id: 'narration',
      header: 'Narration',
      kind: 'text',
      scope: 'block',
      width: { initial: 220, min: 80 },
      editor: { kind: 'text', value: (b) => fieldsOf(b).narration },
      cell: shown('Narration', 'narration', (p) => fieldsOf(p.block).narration),
      copyText: (b) => fieldsOf(b).narration,
    },
    {
      id: 'memo',
      header: 'Memo',
      kind: 'text',
      scope: 'line',
      hidden: true,
      width: { initial: 150, min: 80 },
      cell: shown('Memo', 'memo', (p) => memoOf(p.block, p.line)),
      copyText: (b, l) => memoOf(b, l),
    },
    {
      id: 'tags',
      header: 'Tags and links',
      kind: 'text',
      scope: 'block',
      hidden: true,
      width: { initial: 150, min: 80 },
      editor: { kind: 'chips', value: (b) => tagsAndLinksOf(fieldsOf(b)) },
      cell: shown('Tags and links', 'tags', (p) => tagsAndLinksOf(fieldsOf(p.block))),
      copyText: (b) => tagsAndLinksOf(fieldsOf(b)),
    },
    {
      id: 'account',
      header: 'Account',
      kind: 'text',
      scope: 'line',
      hideable: false,
      width: { initial: 240, min: 100 },
      editor: {
        kind: 'account',
        ws: actions.ws,
        value: (_b, l) => l?.account ?? '',
        openOn: (b) => parseCivilDate(fieldsOf(b).date) ?? undefined,
      },
      cell: accountCell(actions),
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
      editor: {
        kind: 'posting',
        ws: actions.ws,
        value: (_b, l) => postingValue(l),
        posting: (_b, lines, line) => readPosting(lines.map(bookedOf), line),
        ...(actions.checkPosting === undefined
          ? {}
          : {
              check: (b: TxnRow, _lines: readonly TxnLine[], line: number, change: PostingChange) =>
                (actions.checkPosting as NonNullable<ColumnActions['checkPosting']>)(b, line, change),
            }),
      },
      cell: amountCell(),
      copyText: (_b, l) => l?.amount ?? '',
    },
    {
      id: 'currency',
      header: 'Currency',
      kind: 'text',
      scope: 'line',
      width: { initial: 90, min: 70 },
      editor: { kind: 'commodity', ws: actions.ws, value: (_b, l) => l?.commodity ?? '' },
      cell: shown('Currency', 'currency', (p) => p.line?.commodity ?? ''),
      copyText: (_b, l) => l?.commodity ?? '',
    },
    {
      id: 'cost',
      header: 'Cost',
      kind: 'text',
      scope: 'line',
      hidden: true,
      width: { initial: 200, min: 80 },
      cell: shown('Cost', 'cost', (p) => {
        const w = shownWritten(p.block, p.line)
        return w === null ? '' : wholeLineText(w.cost, w.whole)
      }),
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
      cell: shown('Price', 'price', (p) => {
        const w = shownWritten(p.block, p.line)
        return w === null ? '' : wholeLineText(w.price, w.whole)
      }),
      copyText: (_b, l) => (l === undefined ? '' : (rowWritten(l).price ?? '')),
    },
  ]
}

/** The columns with no page around them (the tests'): no Keep, no closed mark, no workspace for the pickers. */
export const TRANSACTION_COLUMNS: readonly TableColumn<TxnRow, TxnLine>[] = transactionColumns({
  ws: '',
  keep: () => undefined,
  closed: () => null,
})
