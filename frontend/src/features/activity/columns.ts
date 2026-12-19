// The Activity list's columns (S0252; S-U2 Part A "The Activity page" table; boards 1, 3, 7), each with its cell and its
// plain text for ⌘C, and the card layout under 640 px of the table's own width (D7, board 3: line one the status, when,
// who and the review pill; then the summary; then the first net-effect pill). Every text a change holds is drawn as
// text (Vue's text nodes; never as markup, INV-09). Amounts are drawn by MoneyText as the server sent them (EP-23).
// An outside row (board 7) is drawn in the same columns: its words in Status ("Outside change, no Undo") and What (the
// sentence, and its details once opened), not across the table on `muted` as board 7 draws it (S0252, Decisions).
// S1027 (the UX red team's UX-3, UX-9): the Net effect of a change not saved reads "Would have changed:" before its
// pills, of one that cannot be told (or still saving) "If saved:"; When is as wide as its date and time; the outside
// row's words wrap inside Status, never over When.
import { CircleHelp, CircleX, FileWarning, LoaderCircle, TriangleAlert, Undo2 } from '@lucide/vue'
import { h, type FunctionalComponent, type VNode } from 'vue'

import type { ListedChange } from '../../api/schemas'
import MoneyText from '../../components/app/MoneyText.vue'
import type { CellProps, TableCards, TableColumn } from '../../components/app/table/types'
import { markers, moreText, reviewMark, whoParts, whoText, type Marker } from './rows'
import type { RowView } from './view'
import { WhoText } from './WhoText'

type Cell = FunctionalComponent<CellProps<RowView, null>>
const CELL_PROPS = ['block', 'line']
const cellOf = (draw: (v: RowView) => VNode | string | null): Cell => {
  const cell: Cell = (props) => draw(props.block)
  cell.props = CELL_PROPS
  return cell
}
const column = (
  id: string,
  header: string,
  width: number,
  draw: (v: RowView) => VNode | string | null,
  copyText: (v: RowView) => string,
): TableColumn<RowView, null> => ({
  id,
  header,
  kind: 'text',
  scope: 'block',
  width: { initial: width, min: 80 },
  cell: cellOf(draw),
  copyText,
})
const changeOf = (v: RowView): ListedChange | null => v.row.change

const OUTSIDE_WORDS = 'Outside change, no Undo'
/** A record by a newer Finzytrack (S0263, BL-0446; T1): listed with its time and these words, no summary. */
export const NEWER_WORDS = 'Recorded by a newer Finzytrack'
const isNewer = (v: RowView) => v.row.change === null && v.outside === null

const ICONS: Readonly<Record<Marker['id'], typeof TriangleAlert>> = {
  breaks: TriangleAlert,
  unknown: CircleHelp,
  'not-saved': CircleX,
  saving: LoaderCircle,
  undone: Undo2,
  'undone-unknown': CircleHelp,
}
function marker(m: Marker): VNode {
  return h(
    'span',
    {
      class: [
        // the words wrap inside the cell, never over When, whatever the font's width (S1029, UX-9)
        'inline-flex items-start gap-1',
        m.danger ? 'text-amount-negative' : 'text-muted-foreground',
      ],
    },
    [
      h(ICONS[m.id], { class: 'mt-0.5 size-3.5 shrink-0', 'aria-hidden': 'true' }),
      h('span', { 'aria-hidden': 'true' }, m.text),
      h('span', { class: 'sr-only' }, m.spoken),
    ],
  )
}

/** A net-effect pill: the account, then the amount with its sign (MoneyText), as the server sent it. */
function pill(line: ListedChange['net_effect'][number], second: boolean): VNode {
  return h(
    'span',
    {
      class: [
        'border-block-line rounded-md border px-2 py-0.5 [overflow-wrap:anywhere]',
        // the card shows the first pill only (board 3)
        second ? '[.ft-card_&]:hidden' : '',
      ],
    },
    [`${line.account} `, h(MoneyText, { amount: line.delta, commodity: line.commodity, signed: true })],
  )
}

/** The words before a change's pills when it is not plainly saved (S1027, UX-3; INV-22), else null. */
function netLead(c: Pick<ListedChange, 'status'>): string | null {
  if (c.status === 'not_applied') return 'Would have changed:'
  return c.status === 'applied' ? null : 'If saved:'
}

function netCell(c: ListedChange): VNode {
  if (c.net_effect.length === 0 && c.net_effect_more === 0)
    return h('span', { class: 'text-muted-foreground' }, 'No balance changes')
  const lead = netLead(c)
  const [first, second] = c.net_effect
  const tableMore = moreText(c, 2)
  const cardMore = moreText(c, 1)
  return h('span', { class: 'inline-flex flex-wrap items-baseline gap-1.5' }, [
    lead === null ? null : h('span', { class: 'font-semibold' }, lead),
    first === undefined ? null : pill(first, false),
    second === undefined ? null : pill(second, true),
    tableMore === null ? null : h('span', { class: 'text-muted-foreground [.ft-card_&]:hidden' }, tableMore),
    cardMore === null ? null : h('span', { class: 'text-muted-foreground hidden [.ft-card_&]:inline' }, cardMore),
  ])
}

export const ACTIVITY_COLUMNS: readonly TableColumn<RowView, null>[] = [
  column(
    'status',
    'Status',
    140,
    (v) => {
      // the words wrap inside the cell (S1027, UX-9: never over When)
      if (v.outside !== null)
        return h('span', { class: 'inline-flex items-start gap-1 font-semibold' }, [
          h(FileWarning, { class: 'mt-0.5 size-3.5 shrink-0', 'aria-hidden': 'true' }),
          OUTSIDE_WORDS,
        ])
      if (isNewer(v))
        return h('span', { class: 'text-muted-foreground inline-flex items-start gap-1' }, [
          h(CircleHelp, { class: 'mt-0.5 size-3.5 shrink-0', 'aria-hidden': 'true' }),
          NEWER_WORDS,
        ])
      const c = changeOf(v)
      const ms = c === null ? [] : markers(c)
      // nothing for a saved change: no element, so a card's meta line puts no "·" for it
      return ms.length === 0 ? null : h('span', { class: 'inline-flex flex-col gap-0.5' }, ms.map(marker))
    },
    (v) => {
      if (v.outside !== null) return OUTSIDE_WORDS
      if (isNewer(v)) return NEWER_WORDS
      const c = changeOf(v)
      return c === null
        ? ''
        : markers(c)
            .map((m) => m.text)
            .join('; ')
    },
  ),
  column(
    'when',
    'When',
    // "2026-11-28 15:55" with the cell's padding (S1027, UX-9: 130 cut its time into Who)
    156,
    (v) => h('span', { class: 'whitespace-nowrap tabular-nums' }, v.when),
    (v) => v.when,
  ),
  column(
    'who',
    'Who',
    150,
    (v) => {
      const c = changeOf(v)
      return c === null ? null : h(WhoText, whoParts(c))
    },
    (v) => {
      const c = changeOf(v)
      return c === null ? '' : whoText(c)
    },
  ),
  column(
    'what',
    'What',
    280,
    (v) => {
      if (v.outside !== null)
        return h('span', { class: 'block' }, [
          h('span', { class: 'block' }, v.outside.text),
          ...(v.outside.details === null
            ? []
            : [
                h(
                  'span',
                  { class: 'mt-1 block text-[13px] leading-relaxed' },
                  v.outside.details.map((line, i, all) =>
                    h('span', { class: ['block', i === all.length - 1 ? 'text-muted-foreground' : ''] }, line),
                  ),
                ),
              ]),
        ])
      const c = changeOf(v)
      if (c === null) return null
      return h('span', { class: 'block min-w-0' }, [
        h('span', { class: 'block' }, c.summary),
        c.reason === null || c.reason === ''
          ? null
          : h('span', { class: 'text-muted-foreground block truncate text-[12.5px]' }, c.reason),
      ])
    },
    (v) => v.outside?.text ?? changeOf(v)?.summary ?? '',
  ),
  column(
    'net',
    'Net effect',
    240,
    (v) => {
      const c = changeOf(v)
      return c === null ? null : netCell(c)
    },
    (v) => {
      const c = changeOf(v)
      if (c === null) return ''
      const lines = c.net_effect.map((l) => `${l.account} ${l.delta} ${l.commodity}`)
      const more = moreText(c, c.net_effect.length)
      const lead = netLead(c)
      const text = [...lines, ...(more === null ? [] : [more])].join('; ')
      return lead === null || text === '' ? text : `${lead} ${text}`
    },
  ),
  column(
    'reviewed',
    'Reviewed',
    120,
    (v) => {
      const c = changeOf(v)
      const mark = c === null ? null : reviewMark(c)
      if (mark === null) return null
      const pill = h(
        'span',
        { class: 'bg-chip text-chip-foreground rounded-full px-2 py-0.5 text-[12px] font-semibold whitespace-nowrap' },
        mark.text,
      )
      // the help is seen as well as heard (S0255, BL-0442 F9; EP-31: nothing hover-only, and no information element
      // dropped): a line under the pill, in the card's line too
      if (mark.help === null) return pill
      return h('span', { class: 'inline-flex flex-col items-start gap-0.5' }, [
        pill,
        h('span', { class: 'text-muted-foreground text-[12px] leading-snug font-normal' }, mark.help),
      ])
    },
    (v) => {
      const c = changeOf(v)
      return (c === null ? null : reviewMark(c))?.text ?? ''
    },
  ),
]

/** Board 3: under 640 px of the table's own width, two-line cards (with the first pill on a line of its own). */
export const ACTIVITY_CARDS: TableCards = {
  below: 640,
  lines: [{ columns: ['status', 'when', 'who', 'reviewed'], meta: true }, { columns: ['what'] }, { columns: ['net'] }],
}
