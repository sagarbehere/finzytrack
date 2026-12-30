// The gallery table page's invented data (S0223; INV-23): transactions with the transaction grid's columns of the
// approved mock-up (v13: #, Date, Payee, Narration, Account, Amount, Currency), each column with its cell and its
// plain text for ⌘C (the amount as the plain decimal). S0225: Flag and Memo too, hidden until shown in the column menu
// (v0.3's 2.4, 2.6); Date, Account and Amount always shown (board 2's "always"); # pinned with no grip. S0237: Date,
// Payee and Amount sort (the server's keys, shared-layer §5 SQ5); Date, Payee, Narration, Account and Amount are
// edited with the plain text editor in cell mode.
// S1055 (A-transactions TS15): `CELL_COLUMNS`, the same columns with the typed cell editors, for the cell mode.
// S1058 (TS16): Amount draws a posting's cost and price as written and "auto" (`PostingAmount`); in cell mode it opens
// the posting editor (Enter, ⌘E); `makeBlocks(n, true)` puts five invented investment transactions first (a sale with a
// cost, its date and `@@`; a buy with a cost total; a card payment abroad with `@`; a sale with `@@` booked against two
// lots, whose written cost and price show once, "whole line:", RT1-1; a buy with `{per # total}`, fix round 2).
import { h, type FunctionalComponent } from 'vue'

import type { BookedPosting, CostSpec, PostingChange } from '../../components/app/editors/postingForm'
import { readPosting } from '../../components/app/editors/postingForm'
import PostingAmount from '../../components/app/PostingAmount.vue'
import type { CellEdit, CellProps, TableBlock, TableColumn } from '../../components/app/table/types'
import { parseCivilDate, type CivilDate } from '../../domain/brands'
import { parseMoney, type Money } from '../../domain/money'
import { postingText, writtenOf, type WrittenCost, type WrittenPrice } from '../../domain/written'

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
  /** S1058: how the posting was written (TS1's facts), each absent when not written. */
  cost?: WrittenCost
  price?: WrittenPrice
  /** The amount was left out, and Beancount filled it in. */
  auto?: boolean
  /** Beancount's booked cost of one unit (for a cost with no number written). */
  bookedCost?: Money
  /** The written posting's place in its transaction (default: the line's own index); two lines with one place are one
   * written posting booked as two lots. */
  source?: number
}

const money = (wire: string): Money => {
  const value = parseMoney(wire)
  if (value === null) throw new TypeError(`specimen ${wire} is not Money`)
  return value
}
const PAYEES = ['Market Hall', 'City Power', 'Corner Bakery', 'Metro Transit', 'Northwind Telecom', 'Hardware Store']
const NARRATIONS = ['Weekly shop', 'Electricity, November', 'Birthday cake', '', 'Mobile plan, November', 'Paint']
const ACCOUNTS = ['Expenses:Food:Groceries', 'Expenses:Utilities', 'Expenses:Food:Bakery', 'Expenses:Transport']

const date = (text: string): CivilDate => {
  const value = parseCivilDate(text)
  if (value === null) throw new TypeError(`specimen ${text} is not a date`)
  return value
}
const cost = (c: Partial<WrittenCost> & Pick<WrittenCost, 'form'>): WrittenCost => ({
  per: null,
  total: null,
  commodity: null,
  date: null,
  label: null,
  ...c,
})
const txn = (n: number, day: string, payee: string, narration: string): Txn => ({
  n,
  date: `2026-11-${day}`,
  flag: '*',
  payee,
  narration,
  memo: '',
  tags: '',
})
/** S1058: five invented investment and currency transactions (board 3's #3 among them). */
function investments(): TableBlock<Txn, Posting>[] {
  const gains: Posting = { account: 'Income:Investments:Gains', amount: money('-200.00'), currency: 'USD', auto: true }
  // `−10 VTI {} @@ 2,300.00 USD` booked against two lots: both rows carry the written `{}` and `@@` (RT1-1)
  const lot: Posting = {
    account: 'Assets:Broker:VTI',
    amount: money('-10'),
    currency: 'VTI',
    cost: cost({ form: '{}' }),
    price: { form: '@@', amount: money('2300.00'), commodity: 'USD' },
    source: 0,
  }
  return [
    {
      id: 'v0',
      block: txn(1, '05', 'Broker', 'Sell 10 VTI'),
      lines: [
        {
          account: 'Assets:Broker:VTI',
          amount: money('-10'),
          currency: 'VTI',
          cost: cost({ form: '{}', per: money('210.00'), commodity: 'USD', date: date('2024-01-03') }),
          price: { form: '@@', amount: money('2300.00'), commodity: 'USD' },
          bookedCost: money('210.00'),
        },
        { account: 'Assets:Broker:Cash', amount: money('2300.00'), currency: 'USD' },
        gains,
      ],
    },
    {
      id: 'v1',
      block: txn(2, '04', 'Broker', 'Buy 5 VTI'),
      lines: [
        {
          account: 'Assets:Broker:VTI',
          amount: money('5'),
          currency: 'VTI',
          cost: cost({ form: '{{}}', total: money('1050.00'), commodity: 'USD' }),
          bookedCost: money('210.00'),
        },
        { account: 'Assets:Broker:Cash', amount: money('-1050.00'), currency: 'USD', auto: true },
      ],
    },
    {
      id: 'v2',
      block: txn(3, '03', 'Hotel Lisboa', 'Two nights'),
      lines: [
        {
          account: 'Expenses:Travel',
          amount: money('100.00'),
          currency: 'EUR',
          price: { form: '@', amount: money('1.08'), commodity: 'USD' },
        },
        { account: 'Liabilities:Card', amount: money('-108.00'), currency: 'USD' },
      ],
    },
    {
      id: 'v3',
      block: txn(4, '02', 'Broker', 'Sell 10 VTI from two lots'),
      lines: [
        { ...lot, amount: money('-4') },
        { ...lot, amount: money('-6') },
        { account: 'Assets:Broker:Cash', amount: money('2300.00'), currency: 'USD', source: 1 },
      ],
    },
    {
      // fix round 2: a cost per unit plus a fee in total, `{502.12 # 9.95 USD}`
      id: 'v4',
      block: txn(5, '01', 'Broker', 'Buy 10 VTI with a fee'),
      lines: [
        {
          account: 'Assets:Broker:VTI',
          amount: money('10'),
          currency: 'VTI',
          cost: cost({ form: '{}', per: money('502.12'), total: money('9.95'), commodity: 'USD' }),
          bookedCost: money('503.115'),
        },
        { account: 'Assets:Broker:Cash', amount: money('-5031.15'), currency: 'USD', auto: true },
      ],
    },
  ]
}

/** Invented transactions, newest first; every seventh has three postings and every eleventh a long narration that
 * wraps (a measured height). Every call makes new objects, as a refetch would. S1058: `invest` puts the five
 * investment transactions first (#1-#4), the others after them. */
export function makeBlocks(count: number, invest = false): TableBlock<Txn, Posting>[] {
  const out: TableBlock<Txn, Posting>[] = invest ? investments() : []
  const shift = out.length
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
        n: shift + i + 1,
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
  return out.map(withLines)
}

type Cell = FunctionalComponent<CellProps<Txn, Posting>>
const CELL_PROPS = ['block', 'line']
const text = (get: (props: CellProps<Txn, Posting>) => string): Cell => {
  const cell: Cell = (props) => get(props)
  cell.props = CELL_PROPS
  return cell
}
/** Each drawn posting's block lines (the Amount cell draws a split line's written cost and price once, RT1-1). */
const linesOf = new WeakMap<Posting, readonly Posting[]>()
function withLines<T extends TableBlock<Txn, Posting>>(b: T): T {
  for (const l of b.lines) linesOf.set(l, b.lines)
  return b
}
const AmountCell: Cell = (props) => {
  const l = props.line
  if (l === undefined) return null
  const lines = linesOf.get(l) ?? [l]
  return h(PostingAmount, {
    amount: l.amount,
    commodity: l.currency,
    auto: l.auto === true,
    written: writtenOf(booked(lines), lines.indexOf(l)),
  })
}
AmountCell.props = CELL_PROPS

/** S1058: a block's lines as the booked rows `transactions.list` answers (the posting editor reads them). */
function booked(lines: readonly Posting[]): BookedPosting[] {
  return lines.map((l, i) => ({
    account: l.account,
    amount: l.amount,
    commodity: l.currency,
    auto: l.auto === true,
    source_index: l.source ?? i,
    cost_written: l.cost ?? null,
    price_written: l.price === undefined ? null : { form: l.price.form, amount: l.price.amount },
    price_commodity: l.price?.commodity ?? null,
    cost_amount: l.bookedCost ?? null,
    cost_commodity: l.cost?.commodity ?? null,
  }))
}
/** S1058: the Amount cell's value for the posting editor: the line's amount part as it reads. */
function postingValue(l: Posting | undefined): string {
  if (l === undefined) return ''
  return postingText({
    units: l.auto === true ? null : l.amount,
    commodity: l.auto === true ? null : l.currency,
    cost: l.cost ?? null,
    price: l.price ?? null,
  })
}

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

/** S1058: the posting editor on Amount, reading the block's lines as booked rows. */
const POSTING: TableColumn<Txn, Posting>['editor'] = {
  kind: 'posting',
  ws: HARNESS_WORKSPACE,
  value: (_b, l) => postingValue(l),
  posting: (_b, lines, line) => readPosting(booked(lines), line),
}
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
  amount: POSTING,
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
  const change = edit.posting
  const lines = b.lines.map((l, i) => {
    if (i !== edit.line) return l
    if (change !== undefined) return withChange(l, change)
    if (edit.columnId === 'account') return { ...l, account: edit.value }
    if (edit.columnId === 'currency') return { ...l, currency: edit.value }
    return amount === null ? l : { ...l, amount }
  })
  return withLines({ ...b, lines })
}

const specCost = (c: CostSpec): WrittenCost => ({
  form: c.form,
  per: c.per === null ? null : money(c.per),
  total: c.total === null ? null : money(c.total),
  commodity: c.currency,
  date: c.date === null ? null : date(c.date),
  label: c.label,
})
/** S1058: a posting with the editor's change, as the draft will show it (the gallery's own stand-in, TS17): the
 * amount Beancount would fill in for cleared units is not computed here, the old figure stays, marked "auto". */
function withChange(l: Posting, change: PostingChange): Posting {
  const { units, commodity, cost, price } = change.set
  const out: Posting = { ...l }
  if (units !== undefined) Object.assign(out, { amount: money(units), auto: false })
  if (commodity !== undefined) out.currency = commodity
  if (cost !== undefined) {
    out.cost = specCost(cost)
    delete out.bookedCost
  }
  if (price !== undefined) out.price = { form: price.form, amount: money(price.number), commodity: price.currency }
  for (const part of change.clear) {
    if (part === 'units') out.auto = true
    if (part === 'cost') delete out.cost
    if (part === 'price') delete out.price
  }
  return out
}
