// The gallery table page's invented data (S0223; INV-23): transactions with the transaction grid's columns of the
// approved mock-up (v13: #, Date, Payee, Narration, Account, Amount, Currency), each column with its cell and its
// plain text for ⌘C (the amount as the plain decimal). S0225: Flag and Memo too, hidden until shown in the column menu
// (v0.3's 2.4, 2.6); Date, Account and Amount always shown (board 2's "always"); # pinned with no grip. S0237: Date,
// Payee and Amount sort (the server's keys, shared-layer §5 SQ5); Date, Payee, Narration, Account and Amount are
// edited with the plain text editor in cell mode.
// S1055 (A-transactions TS15): `CELL_COLUMNS`, the same columns with the typed cell editors, for the cell mode.
import { h, type FunctionalComponent } from 'vue'

import MoneyText from '../../components/app/MoneyText.vue'
import type { CellEdit, CellProps, TableBlock, TableColumn } from '../../components/app/table/types'
import { parseCivilDate } from '../../domain/brands'
import { parseMoney, type Money } from '../../domain/money'

/** The shell harness's workspace key (S0233), invented. */
export const HARNESS_WORKSPACE = '0123456789abcdef'

export interface Txn {
  n: number
  date: string
  flag: string
  payee: string
  narration: string
  memo: string
  /** Tags and links as the ledger writes them (`#trip ^inv-12`; S1055). */
  tags: string
}
export interface Posting {
  account: string
  amount: Money
  currency: string
}

const money = (wire: string): Money => {
  const value = parseMoney(wire)
  if (value === null) throw new TypeError(`specimen ${wire} is not Money`)
  return value
}
const PAYEES = ['Market Hall', 'City Power', 'Corner Bakery', 'Metro Transit', 'Northwind Telecom', 'Hardware Store']
const NARRATIONS = ['Weekly shop', 'Electricity, November', 'Birthday cake', '', 'Mobile plan, November', 'Paint']
const ACCOUNTS = ['Expenses:Food:Groceries', 'Expenses:Utilities', 'Expenses:Food:Bakery', 'Expenses:Transport']

/** Invented transactions, newest first; every seventh has three postings and every eleventh a long narration that
 * wraps (a measured height). Every call makes new objects, as a refetch would. */
export function makeBlocks(count: number): TableBlock<Txn, Posting>[] {
  const out: TableBlock<Txn, Posting>[] = []
  for (let i = 0; i < count; i++) {
    const cents = 100 + ((i * 7919) % 99000)
    const whole = String(Math.floor(cents / 100))
    const frac = String(cents % 100).padStart(2, '0')
    const amount = `${whole}.${frac}`
    const day = String(1 + (i % 28)).padStart(2, '0')
    const narration =
      i % 11 === 5
        ? 'A long narration that wraps onto a second line inside its fixed column, so its block is taller'
        : (NARRATIONS[i % NARRATIONS.length] ?? '')
    const lines: Posting[] = [
      { account: ACCOUNTS[i % ACCOUNTS.length] ?? 'Expenses:Other', amount: money(amount), currency: 'EUR' },
      { account: 'Assets:Bank:Checking', amount: money(`-${amount}`), currency: 'EUR' },
    ]
    if (i % 7 === 3) lines.splice(1, 0, { account: 'Assets:Receivable', amount: money('0.00'), currency: 'EUR' })
    out.push({
      id: `t${String(i)}`,
      block: {
        n: i + 1,
        date: `2026-11-${day}`,
        flag: i % 9 === 4 ? '!' : '*',
        payee: PAYEES[i % PAYEES.length] ?? '',
        narration,
        memo: i % 5 === 2 ? 'Paid by card' : '',
        tags: i % 4 === 1 ? '#work ^exp-118' : '',
      },
      lines,
    })
  }
  return out
}

type Cell = FunctionalComponent<CellProps<Txn, Posting>>
const CELL_PROPS = ['block', 'line']
const text = (get: (props: CellProps<Txn, Posting>) => string): Cell => {
  const cell: Cell = (props) => get(props)
  cell.props = CELL_PROPS
  return cell
}
const AmountCell: Cell = (props) =>
  props.line === undefined
    ? null
    : h(MoneyText, { amount: props.line.amount, commodity: props.line.currency, hideCommodity: true })
AmountCell.props = CELL_PROPS

export const COLUMNS: TableColumn<Txn, Posting>[] = [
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
    editor: { kind: 'text', value: (b) => b.date },
    header: 'Date',
    kind: 'text',
    scope: 'block',
    hideable: false,
    width: { initial: 112, min: 96 },
    cell: text((p) => p.block.date),
    copyText: (b) => b.date,
  },
  {
    id: 'flag',
    header: 'Flag',
    kind: 'text',
    scope: 'block',
    hidden: true,
    width: { initial: 60, min: 40 },
    cell: text((p) => p.block.flag),
    copyText: (b) => b.flag,
  },
  {
    id: 'payee',
    sortKey: 'payee',
    editor: { kind: 'text', value: (b) => b.payee },
    header: 'Payee',
    kind: 'text',
    scope: 'block',
    width: { initial: 170, min: 80 },
    cell: text((p) => p.block.payee),
    copyText: (b) => b.payee,
  },
  {
    id: 'narration',
    editor: { kind: 'text', value: (b) => b.narration },
    header: 'Narration',
    kind: 'text',
    scope: 'block',
    width: { initial: 220, min: 80 },
    cell: text((p) => p.block.narration),
    copyText: (b) => b.narration,
  },
  {
    id: 'memo',
    header: 'Memo',
    kind: 'text',
    scope: 'block',
    hidden: true,
    width: { initial: 150, min: 80 },
    cell: text((p) => p.block.memo),
    copyText: (b) => b.memo,
  },
  {
    id: 'account',
    editor: { kind: 'text', value: (_b, l) => l?.account ?? '' },
    header: 'Account',
    kind: 'text',
    scope: 'line',
    hideable: false,
    width: { initial: 220, min: 100 },
    cell: text((p) => p.line?.account ?? ''),
    copyText: (_b, l) => l?.account ?? '',
  },
  {
    id: 'amount',
    sortKey: 'amount',
    editor: { kind: 'text', value: (_b, l) => l?.amount ?? '' },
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
    cell: text((p) => p.line?.currency ?? ''),
    copyText: (_b, l) => l?.currency ?? '',
  },
]

/** S1055 (A-transactions TS15): the same columns with the typed cell editors, for the gallery's cell mode: Flag (one
 * of Beancount's flags), "Tags and links" after Memo (hidden until shown, as on the Transactions page; chips), Account
 * (the account picker over the invented server's accounts open on the row's date) and Currency (the commodity picker
 * over its commodities). Date, Payee, Narration and Amount keep the plain text editor. */
const TYPED: Partial<Record<string, TableColumn<Txn, Posting>['editor']>> = {
  flag: { kind: 'flag', value: (b) => b.flag },
  account: {
    kind: 'account',
    ws: HARNESS_WORKSPACE,
    value: (_b, l) => l?.account ?? '',
    openOn: (b) => parseCivilDate(b.date) ?? undefined,
  },
  currency: { kind: 'commodity', ws: HARNESS_WORKSPACE, value: (_b, l) => l?.currency ?? '' },
}
const TAGS: TableColumn<Txn, Posting> = {
  id: 'tags',
  editor: { kind: 'chips', value: (b) => b.tags },
  header: 'Tags and links',
  kind: 'text',
  scope: 'block',
  hidden: true,
  width: { initial: 150, min: 80 },
  cell: text((p) => p.block.tags),
  copyText: (b) => b.tags,
}
export const CELL_COLUMNS: TableColumn<Txn, Posting>[] = COLUMNS.flatMap((c) => {
  const editor = TYPED[c.id]
  const typed = editor === undefined ? c : { ...c, editor }
  return c.id === 'memo' ? [typed, TAGS] : [typed]
})

/** A kept edit's new block (S0237; S1055 adds the flag, the tags and links and the currency): a new object, as the
 * page's draft would give (O3). */
export function editedBlock(b: TableBlock<Txn, Posting>, edit: CellEdit): TableBlock<Txn, Posting> {
  if (edit.line === null) {
    // S1055: the flag and the tags and links too
    const field = edit.columnId as 'date' | 'flag' | 'payee' | 'narration' | 'tags'
    return { ...b, block: { ...b.block, [field]: edit.value } }
  }
  const amount: Money | null = edit.columnId === 'amount' ? parseMoney(edit.value) : null
  const lines = b.lines.map((l, i) => {
    if (i !== edit.line) return l
    if (edit.columnId === 'account') return { ...l, account: edit.value }
    if (edit.columnId === 'currency') return { ...l, currency: edit.value }
    return amount === null ? l : { ...l, amount }
  })
  return { ...b, lines }
}
