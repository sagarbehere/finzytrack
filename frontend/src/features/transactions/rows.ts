// The Transactions page's rows with the draft on them (S1067, A-transactions TS19a; B.2.3 "The view", "The Show changes
// component"; Part A "The draft and saving"; CAP-TXN-MODIFIED). Pure (INV-12): the grid draws what this gives.
// - **A row** is the list's transaction (`item`, as the server gave it) and its view under the draft (`viewOf`):
//   `listed` (no step), `deleted` (struck through, "will be deleted when you save", Keep) or `edited`, whose cells are
//   the written parts only (the owner's "Build from written", S1059): an edited line's units that Beancount works out
//   at save (left out, or a posting booked as several lines) are not drawn as a figure.
// - **Its lines** (`ShownLine`): a listed or deleted row's booked postings, as the list gave them; an edited row's
//   written lines, then the lines a step added. With Show changes on, a line a step removed is drawn too, struck
//   through, at its place (`removed`), so the change is seen in the table (3.20, 3.22).
// - **The old value of a cell** (Show changes; R2-T25, R2-D34): the view's `old` at the cell's path, as written (I7);
//   an added line's cells were empty; "(empty)" for an empty side. Never a figure Beancount worked out.
// - **Locked** (BL-1165; Δ5): a row a save sent (the targets of the sent steps) takes no edit until the outcome is
//   read: "This row is being saved.".
// - **The closed mark** (BL-1157; Part A "a closed account already on the transaction stays, marked closed"; board 3):
//   the Account cell of an account the ledger closed says "closed <date>", from `accounts.list`'s close date.
import type { TransactionItem, TransactionPosting } from '../../api/schemas'
import { EMPTY_SIDE_TEXT } from '../../components/app/table/changedWords'
import type { Money } from '../../domain/money'
import { parseMoney } from '../../domain/money'
import { costText, priceText } from '../../domain/written'
import { rowKey, type Draft, type RowKey } from './draft/draft'
import { LOCKED } from './draft/keptStore'
import { viewOf, type EditedLine, type TxnView } from './draft/view'
import { blockId } from './view'

/** One line of a row as the grid draws it. */
export interface ShownLine {
  readonly source_index: number | null
  readonly account: string
  /** The units: booked (a row with no step) or as written (an edited row); null when not stated. */
  readonly amount: Money | null
  readonly commodity: string | null
  readonly auto: boolean
  readonly cost_written: TransactionPosting['cost_written']
  readonly price_written: TransactionPosting['price_written']
  readonly price_commodity: string | null
  readonly memo: string | null
  /** The view's path of the line on an edited row (`posting:<i>`, `posting:+<n>`); null on a row with no step. */
  readonly path: string | null
  /** The posting as Beancount booked it (a row with no step, or deleted); null on an edited row. */
  readonly booked: TransactionPosting | null
  /** A line a step removed, drawn with Show changes on (struck through, read-only). */
  readonly removed: boolean
  /** The n-th line a step added (`posting_add`), else null. */
  readonly added: number | null
}

/** A transaction as a table block: its place in the loaded list (#), the item the server sent, and the draft on it. */
export interface TxnRow {
  readonly n: number
  readonly item: TransactionItem
  readonly view: TxnView
  /** Why the row's cells take no edit now (a save sent its steps), or null. */
  readonly locked: string | null
  readonly showChanges: boolean
}

const booked = (p: TransactionPosting): ShownLine => ({
  source_index: p.source_index,
  account: p.account,
  amount: p.amount,
  commodity: p.commodity,
  auto: p.auto === true,
  cost_written: p.cost_written,
  price_written: p.price_written,
  price_commodity: p.price_commodity,
  memo: p.memo,
  path: null,
  booked: p,
  removed: false,
  added: null,
})

const written = (l: EditedLine, path: string, added: number | null): ShownLine => ({
  source_index: l.source_index,
  account: l.account,
  amount: l.units === null ? null : parseMoney(l.units),
  commodity: l.commodity,
  auto: l.auto,
  cost_written: l.cost_written,
  price_written: l.price_written,
  price_commodity: l.price_commodity,
  memo: l.memo,
  path,
  booked: null,
  removed: false,
  added,
})

/** The lines the grid draws for a row (the module's comment). */
export function linesOf(row: Pick<TxnRow, 'item' | 'view' | 'showChanges'>): readonly ShownLine[] {
  const v = row.view
  if (v.kind !== 'edited') return row.item.postings.map(booked)
  let added = 0
  const out: ShownLine[] = v.row.lines.map((l) =>
    l.source_index === null
      ? written(l, `posting:+${String(added)}`, added++)
      : written(l, `posting:${String(l.source_index)}`, null),
  )
  if (!row.showChanges) return out
  // a removed place: its first booked posting, struck through, before the first line with a later place
  for (const path of v.old.keys()) {
    const m = /^posting:(\d+)$/.exec(path)
    if (m === null) continue
    const index = Number(m[1])
    const p = row.item.postings.find((x) => x.source_index === index)
    if (p === undefined) continue
    const line: ShownLine = { ...booked(p), path, booked: null, removed: true }
    const at = out.findIndex((x) => x.source_index === null || x.source_index > index)
    out.splice(at < 0 ? out.length : at, 0, line)
  }
  return out
}

/** The transaction's own fields as the row shows them: the list's, or the draft's written ones. */
export function fieldsOf(row: Pick<TxnRow, 'item' | 'view'>): {
  readonly date: string
  readonly flag: string | null
  readonly payee: string | null
  readonly narration: string
  readonly tags: readonly string[]
  readonly links: readonly string[]
} {
  const v = row.view
  return v.kind === 'edited' ? v.row : row.item
}

/** Tags and links in one cell, as the ledger writes them: `#trip #summer ^lease-2026`. */
export function tagsAndLinksOf(f: { readonly tags: readonly string[]; readonly links: readonly string[] }): string {
  return [...f.tags.map((t) => `#${t}`), ...f.links.map((l) => `^${l}`)].join(' ')
}

/** What an empty side of a change reads (3.22). */
export const EMPTY_SIDE = EMPTY_SIDE_TEXT

/** The old written value of a column's cell on `line` (null: the cell did not change), as text. Show changes draws it
 * struck through over the new (R2-T25). */
export function oldOf(row: Pick<TxnRow, 'view'>, line: ShownLine | undefined, column: string): string | null {
  const v = row.view
  if (v.kind !== 'edited') return null
  const old = v.old
  const text = (x: unknown): string => (typeof x === 'string' && x !== '' ? x : EMPTY_SIDE)
  switch (column) {
    case 'date':
    case 'flag':
    case 'payee':
    case 'narration':
      return old.has(column) ? text(old.get(column)) : null
    case 'tags': {
      if (!old.has('tags') && !old.has('links')) return null
      const was = tagsAndLinksOf({
        tags: (old.has('tags') ? old.get('tags') : v.row.tags) as readonly string[],
        links: (old.has('links') ? old.get('links') : v.row.links) as readonly string[],
      })
      return text(was)
    }
    default:
      break
  }
  if (line === undefined || line.path === null || line.removed) return null
  if (line.added !== null) return ['account', 'amount', 'currency'].includes(column) ? EMPTY_SIDE : null
  const part = { account: 'account', amount: 'units', currency: 'commodity', cost: 'cost', price: 'price' }[column]
  if (part === undefined) return null
  const key = `${line.path}:${part}`
  if (!old.has(key)) return null
  const was = old.get(key)
  if (part === 'cost') return was === null ? EMPTY_SIDE : costText(was as NonNullable<Parameters<typeof costText>[0]>)
  if (part === 'price') {
    const p = was as { written: { form: '@' | '@@'; amount: Money | null } | null; currency: string | null } | null
    return p?.written == null ? EMPTY_SIDE : priceText({ ...p.written, commodity: p.currency })
  }
  return typeof was === 'string' ? text(was) : EMPTY_SIDE
}

/** The rows a save sent: every target of a sent step (BL-1165). */
export function lockedRows(draft: Draft, sent: ReadonlySet<string>): ReadonlySet<RowKey> {
  const out = new Set<RowKey>()
  if (sent.size === 0) return out
  for (const s of draft.steps)
    if (sent.has(s.id) && s.scope?.kind === 'targets') for (const t of s.scope.targets) out.add(rowKey(t))
  return out
}

/** The page's rows: one per list item, each with its view and lock; a row keeps its object while nothing it draws
 * changed (P3: an unchanged row is not drawn again). */
export function rowMaker(): (
  items: readonly TransactionItem[],
  ctx: {
    readonly draft: Draft
    readonly locked: ReadonlySet<RowKey>
    readonly showChanges: boolean
    readonly ambiguous: (key: RowKey) => boolean
  },
) => readonly { readonly id: string; readonly block: TxnRow; readonly lines: readonly ShownLine[] }[] {
  type Made = {
    readonly id: string
    readonly block: TxnRow
    readonly lines: readonly ShownLine[]
    readonly sig: string
  }
  const made = new WeakMap<TransactionItem, Made>()
  return (items, ctx) =>
    items.map((item, i) => {
      const n = i + 1
      const id = blockId(item)
      const view = viewOf(item, ctx.draft, () => false, ctx.ambiguous)
      const locked = ctx.locked.has(id) ? LOCKED : null
      const sig = `${String(n)}|${view.kind}|${view.steps.join(',')}|${String(view.stale)}|${locked ?? ''}|${
        view.kind === 'edited' && ctx.showChanges ? 'c' : ''
      }`
      const kept = made.get(item)
      if (kept?.sig === sig) return kept
      const block: TxnRow = { n, item, view, locked, showChanges: ctx.showChanges }
      const row: Made = { id, block, lines: linesOf(block), sig }
      made.set(item, row)
      return row
    })
}

/** The closed mark of an account on the row (BL-1157): "closed 2026-11-30", or null when the ledger has not closed it. */
export function closedMark(close: string | null | undefined): string | null {
  return close == null ? null : `closed ${close}`
}

/** The references the draft's hand steps name, each once, in the order first named (`transactions.of_targets`'s input). */
export function draftTargets(draft: Draft): readonly { readonly id: string; readonly content_hash: string }[] {
  const out = new Map<RowKey, { readonly id: string; readonly content_hash: string }>()
  for (const s of draft.steps)
    if (s.scope?.kind === 'targets')
      for (const t of s.scope.targets)
        if (!out.has(rowKey(t))) out.set(rowKey(t), { id: t.id, content_hash: t.content_hash })
  return [...out.values()]
}
