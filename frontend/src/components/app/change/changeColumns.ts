// ChangeView's transaction columns (S0263, S-U2 U2-6; Part A "ChangeView" item 5; boards 2, 4, 6): #, Date, Payee,
// Narration (the transaction's cells, spanning its postings) and Account, Amount, Currency (one per posting), drawn as
// the transaction grid (`gridLines: 'ledger'`). A changed value draws its earlier value struck through before the new
// one, and a screen reader hears "was 45.00, now 105.00"; a removed transaction, or a posting the change took away, is
// struck through whole. Every text is drawn as text (INV-09); amounts by MoneyText as the server sent them (EP-23).
// ⌘C copies the values as they are now.
// S1027 (the UX red team's UX-7, UX-17): a table of one currency names it in the Amount header ("Amount (EUR)") and has
// no Currency column (conventions §3, MR2-3: "Header when one, inline when mixed"); Payee and Narration take a smaller
// share, so the amounts show in the review dialog at a normal window width.
import { h, type FunctionalComponent, type VNode } from 'vue'

import { formatAmount, groupingFor } from '../../../domain/format'
import type { Money } from '../../../domain/money'
import MoneyText from '../MoneyText.vue'
import type { CellProps, TableColumn } from '../table/types'
import type { EntryRow, PostingLine, Shown } from './changeEntries'

type Props = CellProps<EntryRow, PostingLine>
type Col = TableColumn<EntryRow, PostingLine>

const cell = (draw: (p: Props) => VNode | string | null): FunctionalComponent<Props> => {
  const c: FunctionalComponent<Props> = (props) => draw(props)
  c.props = ['block', 'line']
  return c
}

const spoken = (v: string) => (v === '' ? 'empty' : v)

/** A text value, struck through when gone, else its earlier value struck before it. */
function textOf(s: Shown<string>, struck: boolean): VNode | string {
  if (struck) return h('s', s.now)
  if (s.old === null) return s.now
  return h('span', [
    h('s', { class: 'text-muted-foreground', 'aria-hidden': 'true' }, s.old.value),
    ' ',
    h('span', { 'aria-hidden': 'true' }, s.now),
    h('span', { class: 'sr-only' }, `was ${spoken(s.old.value)}, now ${spoken(s.now)}`),
  ])
}

const moneyText = (v: Money | null, commodity: string) =>
  v === null ? '' : formatAmount(v, groupingFor(commodity), { signed: false })
const money = (v: Money | null, commodity: string): VNode | string =>
  v === null ? '' : h(MoneyText, { amount: v, commodity, hideCommodity: true })

function amountOf(l: PostingLine, removed: boolean): VNode | string {
  const commodity = l.commodity.now
  if (removed || l.gone) return h('s', money(l.amount.now, commodity))
  const old = l.amount.old
  if (old === null) return money(l.amount.now, commodity)
  return h('span', [
    h('s', { class: 'text-muted-foreground', 'aria-hidden': 'true' }, moneyText(old.value, commodity)),
    ' ',
    h('span', { 'aria-hidden': 'true' }, [money(l.amount.now, commodity)]),
    h(
      'span',
      { class: 'sr-only' },
      `was ${spoken(moneyText(old.value, commodity))}, now ${spoken(moneyText(l.amount.now, commodity))}`,
    ),
  ])
}

const block = (
  id: string,
  header: string,
  width: number,
  draw: (r: EntryRow) => VNode | string,
  copy: (r: EntryRow) => string,
  extra: Partial<Col> = {},
): Col => ({
  id,
  header,
  scope: 'block',
  kind: 'text',
  width: { initial: width, min: 48 },
  cell: cell((p) => draw(p.block)),
  copyText: (r) => copy(r),
  ...extra,
})

const line = (
  id: string,
  header: string,
  width: number,
  draw: (l: PostingLine, r: EntryRow) => VNode | string,
  copy: (l: PostingLine) => string,
  extra: Partial<Col> = {},
): Col => ({
  id,
  header,
  scope: 'line',
  kind: 'text',
  width: { initial: width, min: 60 },
  cell: cell((p) => (p.line === undefined ? null : draw(p.line, p.block))),
  copyText: (_r, l) => (l === undefined ? '' : copy(l)),
  ...extra,
})

const COLUMNS = (currency: string | null): readonly Col[] => [
  block(
    'n',
    '#',
    52,
    (r) => String(r.n),
    (r) => String(r.n),
    {
      kind: 'number',
      pinned: true,
      hideable: false,
      resizable: false,
    },
  ),
  block(
    'date',
    'Date',
    112,
    (r) => textOf(r.date, r.removed),
    (r) => r.date.now,
  ),
  block(
    'payee',
    'Payee',
    150,
    (r) => textOf(r.payee, r.removed),
    (r) => r.payee.now,
  ),
  block(
    'narration',
    'Narration',
    200,
    (r) =>
      h('span', { class: 'flex flex-col' }, [
        h('span', [textOf(r.narration, r.removed)]),
        r.meta.now === '' && r.meta.old === null
          ? null
          : h('span', { class: 'text-muted-foreground text-xs' }, [textOf(r.meta, r.removed)]),
      ]),
    (r) => r.narration.now,
  ),
  line(
    'account',
    'Account',
    240,
    (l, r) => textOf(l.account, r.removed || l.gone),
    (l) => l.account.now,
  ),
  line(
    'amount',
    currency === null ? 'Amount' : `Amount (${currency})`,
    130,
    (l, r) => amountOf(l, r.removed),
    (l) => l.amount.now ?? '',
    {
      kind: 'number',
      align: 'end',
    },
  ),
  ...(currency === null
    ? [
        line(
          'currency',
          'Currency',
          90,
          (l, r) => textOf(l.commodity, r.removed || l.gone),
          (l) => l.commodity.now,
        ),
      ]
    : []),
]

/** The columns for a change of one currency (its code) or of several (null). A new array each call: the caller keeps
 * it (a computed over the currency). */
export const changeColumns = (currency: string | null): readonly Col[] => COLUMNS(currency)
