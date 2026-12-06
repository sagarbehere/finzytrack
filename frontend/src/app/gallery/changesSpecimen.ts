// The gallery cards page's invented data (S0249; INV-23): a list of changes as Activity will show them (S-U2 Part A,
// "The Activity page", the table's columns; board 1), drawn by the DataTable in row mode, and as two-line cards under
// 640 px (D7, board 3). Each column with its cell and its plain text for ⌘C. Only a specimen: Activity's real columns,
// words and data are U2-5's (CAP-ACT-PAGE).
import { TriangleAlert } from '@lucide/vue'
import { h, type FunctionalComponent } from 'vue'

import MoneyText from '../../components/app/MoneyText.vue'
import type { CellProps, TableBlock, TableCards, TableColumn } from '../../components/app/table/types'
import { parseMoney, type Money } from '../../domain/money'

export interface Change {
  n: number
  when: string
  who: string
  summary: string
  reason: string
  breaks: boolean
  reviewed: boolean
  net: { account: string; amount: Money; currency: string } | null
  more: number
}

const money = (wire: string): Money => {
  const value = parseMoney(wire)
  if (value === null) throw new TypeError(`specimen ${wire} is not Money`)
  return value
}
const WHO = ['Claude Desktop', 'You', 'AI Assistant', 'You']
const SUMMARIES = [
  'Add 3 transactions dated 2026-11-28 to 2026-11-30.',
  'Add 1 transaction dated 2026-12-02 with 2 postings.',
  'Edit 1 transaction dated 2026-11-29.',
  'Change the narration of 1 transaction dated 2026-11-27, a long summary that wraps onto a second line on a card.',
]
const NETS = [
  { account: 'Liabilities:Card', amount: '-100.35' },
  { account: 'Expenses:Home:Repairs', amount: '105.00' },
  null,
  { account: 'Expenses:Food:Groceries', amount: '45.20' },
] as const

/** Invented changes, newest first; every fourth an agent's that broke a reconciled balance and is not reviewed. */
export function makeChanges(count: number): TableBlock<Change, null>[] {
  const out: TableBlock<Change, null>[] = []
  for (let i = 0; i < count; i++) {
    const minute = String(59 - (i % 60)).padStart(2, '0')
    const hour = String(23 - (Math.floor(i / 60) % 24)).padStart(2, '0')
    const day = String(28 - (Math.floor(i / 1440) % 27)).padStart(2, '0')
    const who = WHO[i % WHO.length] ?? 'You'
    const net = NETS[i % NETS.length] ?? null
    out.push({
      id: `c${String(i)}`,
      block: {
        n: i + 1,
        when: `2026-11-${day} ${hour}:${minute}`,
        who,
        summary: SUMMARIES[i % SUMMARIES.length] ?? '',
        reason: who === 'You' ? '' : 'Imported from the card statement the user shared.',
        breaks: i % 4 === 0,
        reviewed: who === 'You' || i % 3 === 0,
        net: net === null ? null : { account: net.account, amount: money(net.amount), currency: 'EUR' },
        more: i % 4 === 0 ? 2 : i % 4 === 1 ? 1 : 0,
      },
      lines: [null],
    })
  }
  return out
}

type Cell = FunctionalComponent<CellProps<Change, null>>
const CELL_PROPS = ['block', 'line']
const cellOf = (draw: (c: Change) => ReturnType<typeof h> | string | null): Cell => {
  const cell: Cell = (props) => draw(props.block)
  cell.props = CELL_PROPS
  return cell
}
const column = (
  id: string,
  header: string,
  width: number,
  cell: Cell,
  copyText: (c: Change) => string,
): TableColumn<Change, null> => ({
  id,
  header,
  kind: 'text',
  scope: 'block',
  width: { initial: width, min: 60 },
  cell,
  copyText,
})

export const CHANGE_COLUMNS: TableColumn<Change, null>[] = [
  // nothing for a change with nothing to say: the cell draws no element, so a card's meta line puts no "·" for it
  column(
    'status',
    'Status',
    150,
    cellOf((c) =>
      c.breaks
        ? h('span', { class: 'text-amount-negative inline-flex items-center gap-1' }, [
            h(TriangleAlert, { class: 'size-3.5', 'aria-hidden': 'true' }),
            'Breaks a balance',
          ])
        : null,
    ),
    (c) => (c.breaks ? 'Breaks a balance' : ''),
  ),
  column(
    'when',
    'When',
    150,
    cellOf((c) => h('span', { class: 'whitespace-nowrap tabular-nums' }, c.when)),
    (c) => c.when,
  ),
  column(
    'who',
    'Who',
    130,
    cellOf((c) => c.who),
    (c) => c.who,
  ),
  column(
    'what',
    'What',
    320,
    cellOf((c) =>
      h('span', [
        c.summary,
        c.reason === '' ? null : h('span', { class: 'text-muted-foreground block truncate' }, c.reason),
      ]),
    ),
    (c) => c.summary,
  ),
  column(
    'net',
    'Net effect',
    260,
    cellOf((c) =>
      c.net === null
        ? h('span', { class: 'text-muted-foreground' }, 'No balance changes')
        : h('span', { class: 'inline-flex flex-wrap items-baseline gap-x-1.5' }, [
            h('span', { class: 'border-block-line rounded-md border px-2 py-0.5' }, [
              `${c.net.account} `,
              h(MoneyText, { amount: c.net.amount, commodity: c.net.currency, signed: true }),
            ]),
            c.more > 0 ? h('span', { class: 'text-muted-foreground' }, `+${String(c.more)} more`) : null,
          ]),
    ),
    (c) => (c.net === null ? '' : `${c.net.account} ${c.net.amount} ${c.net.currency}`),
  ),
  column(
    'reviewed',
    'Reviewed',
    120,
    cellOf((c) =>
      c.reviewed
        ? null
        : h(
            'span',
            { class: 'bg-chip text-chip-foreground rounded-full px-2 py-0.5 whitespace-nowrap' },
            'Not reviewed',
          ),
    ),
    (c) => (c.reviewed ? '' : 'Not reviewed'),
  ),
]

/** Board 3: line one the status, when, who and the review pill; then the summary; then the first pill. */
export const CHANGE_CARDS: TableCards = {
  below: 640,
  lines: [{ columns: ['status', 'when', 'who', 'reviewed'], meta: true }, { columns: ['what'] }, { columns: ['net'] }],
}
