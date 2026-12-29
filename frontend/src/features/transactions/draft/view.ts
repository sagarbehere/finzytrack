// A row as the draft leaves it (S1059, A-transactions TS17; B.2.3 "The view"; CAP-TXN-MODIFIED): `viewOf(block, draft)`
// gives the block with the steps on it applied, each changed field's old value (Show changes: the old struck through
// over the new), and what the screen marks. Pure (INV-12).
// - **The steps do what `app.transactions.fold` (TS6) does** with them on the server (I7), in the draft's order:
//   `set` a field; `append` to the payee or narration as it is then (a payee that is none takes the text alone); `tags`
//   and `links` added and removed as sets; `posting` sets and clears the parts of the written posting at its place
//   (`source_index`), a cost keeping the date, label and currency it does not give, and its numbers when it gives
//   neither and keeps the form; `posting_add` adds a line after the others; `posting_remove` takes the place out;
//   `replace_account` moves every written posting then on `from` to `to`; `meta` changes are listed (the list's
//   blocks carry no metadata); `delete` and `keep` mark and unmark the row, and a deleted row shows only the delete
//   (its other steps are kept for a Keep). A step the server would refuse on this row (a place the row has no written
//   posting at, or one an earlier step removed; a posting's metadata; a rename; `replace_account` without `from`; one
//   number of a `{per # total}` cost) is not applied and is listed in `problems`, never thrown.
// - **Nothing is booked or computed here** (I7): a written posting whose units, cost or price a step changes shows as
//   one line (a sale booked from two lots shares one written posting) with the written parts and no booked figures,
//   since Beancount books it at save; units left out show as `auto`. No sign is assumed for any account.
// - **A field changed** when its value's text differs from the old text (I6: as written, `1.50` over `1.5` is a
//   change); tags and links compare as sets, as the fold sends them.
// - **Scope steps** apply only where the caller says the step selects the row (`inScope`, from TS22's scope marks),
//   and never on a row the step excludes.
import type { CostSpec, PostingSpec, TransactionItem, TransactionPosting } from '../../../api/schemas'
import { blockId } from '../view'
import {
  changedElsewhere,
  handStepsOn,
  rowKey,
  scopeSteps,
  type DraftAction,
  type Draft,
  type Effective,
} from './draft'

type CostWritten = NonNullable<TransactionPosting['cost_written']>
type MetaEditAction = Extract<DraftAction, { kind: 'meta' }>

export const NO_PLACE = 'The transaction has no written line at this place.'
export const REMOVED = 'An earlier step removed this line.'
export const POSTING_META = 'A line’s metadata cannot be changed yet.'
export const RENAME = 'A metadata key cannot be renamed yet.'
export const NO_FROM = 'The step names no account to replace.'
export const COMPOUND = 'This cost is written with a per-unit number and a total; give both.'

export interface ViewProblem {
  readonly stepId: string
  readonly why: string
}

export interface TxnView {
  /** The block as the steps leave it (the original when it is deleted). */
  readonly item: TransactionItem
  /** Each changed field's old value, by path: `date`, `flag`, `payee`, `narration`, `tags`, `links`,
   * `posting:<i>:account|units|commodity|cost|price` and `posting:<i>` (a removed place). */
  readonly old: ReadonlyMap<string, unknown>
  /** The lines `posting_add` added, in order (also at the end of `item.postings`). */
  readonly added: readonly PostingSpec[]
  /** The transaction's metadata changes, in order (drawn by the details, TS24). */
  readonly meta: readonly MetaEditAction[]
  readonly deleted: boolean
  /** A posting's units, cost, price, account or commodity changed, or a line was added or removed: Beancount books and
   * checks the transaction again at save. */
  readonly rebooked: boolean
  /** Changed elsewhere since a hand step on it was made (Δ11). */
  readonly stale: boolean
  /** The ids of the steps applied to the row, in order. */
  readonly steps: readonly string[]
  readonly problems: readonly ViewProblem[]
}

interface Place {
  lines: TransactionPosting[]
  removed: boolean
}

interface Work {
  item: TransactionItem
  places: Map<number, Place>
  added: PostingSpec[]
  addedLines: TransactionPosting[]
  meta: MetaEditAction[]
  deleted: boolean
  firstOld: Map<string, { readonly was: unknown; readonly now: () => unknown }>
  problems: ViewProblem[]
}

/** A path whose old value is always shown (a removed or added line, lines made one): no "now" to compare. */
const KEPT = Symbol('kept')

/** Keeps a field's first old value, with how to read its value now (to tell at the end whether it changed). */
function remember(w: Work, path: string, was: unknown, now: () => unknown = () => KEPT): void {
  if (!w.firstOld.has(path)) w.firstOld.set(path, { was, now })
}

function cloneLine(p: TransactionPosting): TransactionPosting {
  return { ...p }
}

function nameSet(add: readonly string[], now: readonly string[], remove: readonly string[]): string[] {
  const gone = new Set(remove)
  const out: string[] = []
  for (const n of [...now, ...add]) if (!gone.has(n) && !out.includes(n)) out.push(n)
  return out
}

/** The fold's `merged_cost` (S1013): the cost to write for `asked` on a posting whose cost is now `base`. */
export function mergedCost(asked: CostSpec, base: CostWritten | null): CostWritten {
  const b = base
  let per: string | null = null
  let total: string | null = null
  if (asked.per != null || asked.total != null) {
    per = asked.per ?? null
    total = asked.total ?? null
  } else if (b !== null && b.form === asked.form) {
    per = b.per
    total = b.total
  }
  return {
    form: asked.form,
    per: per as CostWritten['per'],
    total: total as CostWritten['total'],
    commodity: asked.currency ?? b?.commodity ?? null,
    date: (asked.date ?? b?.date ?? null) as CostWritten['date'],
    label: (asked.label ?? b?.label ?? null) as CostWritten['label'],
  }
}

function halfOfCompound(asked: CostSpec, base: CostWritten | null): boolean {
  if (base === null || base.form !== asked.form || base.per === null || base.total === null) return false
  return (asked.per == null) !== (asked.total == null)
}

/** The written posting at a place, made one line before its units, cost or price change. */
function oneLine(w: Work, i: number, place: Place): TransactionPosting {
  const first = place.lines[0] as TransactionPosting
  if (place.lines.length > 1) {
    remember(w, `posting:${String(i)}:lines`, place.lines.length)
    place.lines = [first]
  }
  return first
}

/** A line's units as written: null when left out for Beancount to fill in ("auto"). */
function unitsOf(line: TransactionPosting): unknown {
  return line.auto === true ? null : line.amount
}

function unbook(line: TransactionPosting): void {
  line.balance_after = null
}

function applyPosting(w: Work, stepId: string, a: Extract<DraftAction, { kind: 'posting' }>): void {
  const place = w.places.get(a.source_index)
  if (place === undefined) return void w.problems.push({ stepId, why: NO_PLACE })
  if (place.removed) return void w.problems.push({ stepId, why: REMOVED })
  const set = a.set ?? {}
  const p = (part: string): string => `posting:${String(a.source_index)}:${part}`
  if (set.cost != null && halfOfCompound(set.cost, place.lines[0]?.cost_written ?? null))
    return void w.problems.push({ stepId, why: COMPOUND })
  if (set.account != null) {
    remember(w, p('account'), place.lines[0]?.account, () => place.lines[0]?.account)
    for (const l of place.lines) l.account = set.account as TransactionPosting['account']
  }
  if (set.commodity != null) {
    remember(w, p('commodity'), place.lines[0]?.commodity, () => place.lines[0]?.commodity)
    for (const l of place.lines) l.commodity = set.commodity
  }
  const clear = new Set(a.clear ?? [])
  if (clear.has('commodity')) {
    remember(w, p('commodity'), place.lines[0]?.commodity, () => place.lines[0]?.commodity)
    for (const l of place.lines) l.commodity = null
  }
  const touchesBooking = set.units != null || set.cost != null || set.price != null
  const clearsBooking = clear.has('units') || clear.has('cost') || clear.has('price')
  if (touchesBooking || clearsBooking) {
    const line = oneLine(w, a.source_index, place)
    if (set.units != null || clear.has('units')) {
      remember(w, p('units'), unitsOf(line), () => unitsOf(line))
      line.amount = (set.units ?? null) as TransactionPosting['amount']
      line.auto = set.units == null
    }
    if (set.cost != null || clear.has('cost')) {
      remember(w, p('cost'), line.cost_written, () => line.cost_written)
      line.cost_written = set.cost != null ? mergedCost(set.cost, line.cost_written) : null
      line.cost_amount = null
      line.cost_commodity = null
      line.cost_date = null
      line.cost_label = null
    }
    if (set.price != null || clear.has('price')) {
      remember(w, p('price'), line.price_written, () => line.price_written)
      line.price_written =
        set.price != null
          ? { form: set.price.form, amount: set.price.number as NonNullable<TransactionPosting['price_amount']> }
          : null
      line.price_amount = null
      line.price_commodity = set.price?.currency ?? null
    }
    unbook(line)
  }
}

function applyAction(w: Work, stepId: string, a: DraftAction): void {
  const item = w.item
  switch (a.kind) {
    case 'set': {
      remember(w, a.field, item[a.field], () => item[a.field])
      if (a.field === 'tags' || a.field === 'links') {
        const names = Array.isArray(a.value) ? a.value : []
        item[a.field] = nameSet(names, [], []) as TransactionItem['tags']
      } else if (a.field === 'payee') {
        item.payee = (typeof a.value === 'string' ? a.value : null) as TransactionItem['payee']
      } else if (a.field === 'narration') {
        item.narration = (typeof a.value === 'string' ? a.value : '') as TransactionItem['narration']
      } else if (a.field === 'date') {
        item.date = a.value as TransactionItem['date']
      } else {
        item.flag = typeof a.value === 'string' ? a.value : null
      }
      return
    }
    case 'append': {
      remember(w, a.field, item[a.field], () => item[a.field])
      const now = item[a.field]
      const next = now === null ? a.text : `${now}${a.text}`
      if (a.field === 'payee') item.payee = next as TransactionItem['payee']
      else item.narration = next as TransactionItem['narration']
      return
    }
    case 'tags':
    case 'links': {
      remember(w, a.kind, item[a.kind], () => item[a.kind])
      item[a.kind] = nameSet(a.add ?? [], item[a.kind], a.remove ?? []) as TransactionItem['tags']
      return
    }
    case 'posting':
      applyPosting(w, stepId, a)
      return
    case 'posting_add': {
      remember(w, `posting:+${String(w.added.length)}`, null)
      w.added.push(a.posting)
      w.addedLines.push(addedLine(a.posting))
      return
    }
    case 'posting_remove': {
      const place = w.places.get(a.source_index)
      if (place === undefined) return void w.problems.push({ stepId, why: NO_PLACE })
      if (place.removed) return void w.problems.push({ stepId, why: REMOVED })
      remember(w, `posting:${String(a.source_index)}`, place.lines.map(cloneLine))
      place.removed = true
      return
    }
    case 'replace_account': {
      if (a.from_account == null) return void w.problems.push({ stepId, why: NO_FROM })
      for (const [i, place] of [...w.places].sort(([x], [y]) => x - y)) {
        if (place.removed || place.lines[0]?.account !== a.from_account) continue
        remember(w, `posting:${String(i)}:account`, place.lines[0].account, () => place.lines[0]?.account)
        for (const l of place.lines) l.account = a.to_account as TransactionPosting['account']
      }
      return
    }
    case 'meta': {
      if (a.source_index != null) return void w.problems.push({ stepId, why: POSTING_META })
      if (a.op === 'rename') return void w.problems.push({ stepId, why: RENAME })
      w.meta.push(a)
      return
    }
    case 'delete':
      w.deleted = true
      return
    case 'keep':
      w.deleted = false
      return
    case 'add':
    case 'drop_mine':
    case 'rebase':
      return
  }
}

function addedLine(p: PostingSpec): TransactionPosting {
  return {
    account: p.account as TransactionPosting['account'],
    account_kind: null,
    amount: (p.units ?? null) as TransactionPosting['amount'],
    auto: p.units == null,
    balance_after: null,
    commodity: p.commodity ?? null,
    cost_amount: null,
    cost_commodity: null,
    cost_date: null,
    cost_label: null,
    cost_written: p.cost == null ? null : mergedCost(p.cost, null),
    memo: null,
    price_amount: null,
    price_commodity: p.price?.currency ?? null,
    price_written:
      p.price == null
        ? null
        : { form: p.price.form, amount: p.price.number as NonNullable<TransactionPosting['price_amount']> },
    source_index: null,
  }
}

function sameValue(path: string, a: unknown, b: unknown): boolean {
  if (path === 'tags' || path === 'links') {
    const x = new Set(a as readonly string[])
    const y = new Set(b as readonly string[])
    return x.size === y.size && [...x].every((n) => y.has(n))
  }
  return JSON.stringify(a) === JSON.stringify(b)
}

function inOrder(hand: readonly Effective[], scoped: readonly Effective[]): readonly Effective[] {
  const out: Effective[] = []
  let i = 0
  let j = 0
  while (i < hand.length || j < scoped.length) {
    const h = hand[i]
    const s = scoped[j]
    if (s === undefined || (h !== undefined && h.index < s.index)) {
      out.push(h as Effective)
      i++
    } else {
      out.push(s)
      j++
    }
  }
  return out
}

/** The block as the draft's steps leave it. `inScope(stepId)` says whether a scope step selects this row (TS22's
 * marks); without it no scope step applies. */
export function viewOf(
  block: TransactionItem,
  draft: Draft,
  inScope: (stepId: string) => boolean = () => false,
): TxnView {
  const key = blockId(block)
  const scoped = scopeSteps(draft).filter(
    (e) => inScope(e.step.id) && !(e.excluded ?? []).some((t) => rowKey(t) === key),
  )
  const steps = inOrder(handStepsOn(draft, key), scoped)
  const lines = block.postings.map(cloneLine)
  const places = new Map<number, Place>()
  for (const l of lines) {
    if (l.source_index === null) continue
    const place = places.get(l.source_index)
    if (place === undefined) places.set(l.source_index, { lines: [l], removed: false })
    else place.lines.push(l)
  }
  const w: Work = {
    item: { ...block, tags: [...block.tags], links: [...block.links] },
    places,
    added: [],
    addedLines: [],
    meta: [],
    deleted: false,
    firstOld: new Map(),
    problems: [],
  }
  for (const e of steps) applyAction(w, e.step.id, e.step.action)
  const stale = changedElsewhere(draft, block)
  const ids = steps.map((e) => e.step.id)
  if (w.deleted)
    return {
      item: block,
      old: new Map(),
      added: [],
      meta: [],
      deleted: true,
      rebooked: false,
      stale,
      steps: ids,
      problems: w.problems,
    }
  const old = new Map<string, unknown>()
  for (const [path, { was, now }] of w.firstOld) {
    const is = now()
    if (is === KEPT || !sameValue(path, was, is)) old.set(path, was)
  }
  const postings: TransactionPosting[] = []
  for (const l of lines) {
    if (l.source_index === null) {
      postings.push(l)
      continue
    }
    const place = places.get(l.source_index) as Place
    if (!place.removed && place.lines.includes(l)) postings.push(l)
  }
  postings.push(...w.addedLines)
  return {
    item: { ...w.item, postings },
    old,
    added: w.added,
    meta: w.meta,
    deleted: false,
    rebooked: [...old.keys()].some((k) => k.startsWith('posting')),
    stale,
    steps: ids,
    problems: w.problems,
  }
}
