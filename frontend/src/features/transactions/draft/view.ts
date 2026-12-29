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
//   number of a `{per # total}` cost; an added line with metadata) is not applied and is listed in `problems`, never
//   thrown.
// - **A step that names a line by its place, on a row changed elsewhere whose lines moved** (I5: the version it was
//   made on and this one differ place by place, or that version is not held) is not drawn at its place: it may name
//   another line now. It is listed in `problems` until the user settles the row (Apply my edit is refused for it too).
// - **Nothing booked is shown for a written posting a step touches** (I7): when a step sets or clears its units, cost
//   or price, the posting shows as one line with its written parts only (a sale booked from two lots shares one
//   written posting): units as written or set (none for units Beancount fills in, `auto`), the cost and price as
//   written; the booked figures (the per-unit cost and price Beancount works out, the running balance) are blank. The
//   units of a posting booked as several lines are not stated by the list (only each lot's are), so they are blank
//   and listed in `unstated` ("worked out when you save"), and their old value is `UNSTATED`. Once any line's units,
//   cost or price changes, or a line is added or removed, the units Beancount fills in on another line and every
//   running balance of the row are blank too. No sign is assumed for any account.
// - **A field changed** when its value's text differs from the old text (I6: as written, `1.50` over `1.5` is a
//   change); tags and links compare as sets, as the fold sends them; a price compares with its currency.
// - **Scope steps** apply only where the caller says the step selects the row (`inScope`, from TS22's scope marks),
//   and never on a row the step excludes.
import type { CostSpec, PostingSpec, TransactionItem, TransactionPosting } from '../../../api/schemas'
import { blockId } from '../view'
import {
  changedElsewhere,
  handStepsOn,
  placesHold,
  scopeSteps,
  TWINS,
  type Draft,
  type DraftAction,
  type Effective,
} from './draft'

type CostWritten = NonNullable<TransactionPosting['cost_written']>
type PriceWritten = TransactionPosting['price_written']
type MetaEditAction = Extract<DraftAction, { kind: 'meta' }>

export const NO_PLACE = 'The transaction has no written line at this place.'
export const REMOVED = 'An earlier step removed this line.'
export const POSTING_META = 'A line’s metadata cannot be changed yet.'
export const RENAME = 'A metadata key cannot be renamed yet.'
export const NO_FROM = 'The step names no account to replace.'
export const COMPOUND = 'This cost is written with a per-unit number and a total; give both.'
export const ADD_META = 'A line added to a transaction cannot carry metadata yet.'
export const PLACE_MOVED =
  'This line edit cannot be placed on the changed transaction: its lines changed elsewhere. Drop your edit and make it again.'

/** The old value of a field the list does not state (the units of a posting booked as several lines). */
export const UNSTATED = Symbol('unstated')

interface ViewProblem {
  readonly stepId: string
  readonly why: string
}

export interface TxnView {
  /** The block as the steps leave it (the original when it is deleted). */
  readonly item: TransactionItem
  /** Each changed field's old value, by path: `date`, `flag`, `payee`, `narration`, `tags`, `links`,
   * `posting:<i>:account|units|commodity|cost|price` (a price as `{written, currency}`), `posting:<i>` (a removed
   * place), `posting:<i>:lines` (a place booked as that many lines, shown as one) and `posting:+<n>` (an added line). */
  readonly old: ReadonlyMap<string, unknown>
  /** The paths whose value now the list does not state: blank, "worked out when you save". */
  readonly unstated: ReadonlySet<string>
  /** The lines `posting_add` added, in order (also at the end of `item.postings`). */
  readonly added: readonly PostingSpec[]
  /** The transaction's metadata changes, in order (drawn by the details, TS24). */
  readonly meta: readonly MetaEditAction[]
  readonly deleted: boolean
  /** A posting's units, cost, price, account or commodity changed, or a line was added or removed: Beancount books and
   * checks the transaction again at save. */
  readonly rebooked: boolean
  /** Changed elsewhere since a step on it was made (Δ11). */
  readonly stale: boolean
  /** The ids of the steps applied to the row, in order. */
  readonly steps: readonly string[]
  readonly problems: readonly ViewProblem[]
}

/** A written posting at its place: its booked lines, and its written parts as the steps leave them. */
interface Place {
  readonly lines: TransactionPosting[]
  removed: boolean
  /** A step set or cleared its units, cost or price: it is shown as one line, written parts only. */
  touched: boolean
  /** The units a step set (null: cleared, Beancount fills them in); undefined while no step set them. */
  units: string | null | undefined
  cost: CostWritten | null
  price: PriceWritten
  priceCurrency: string | null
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

/** A path whose old value is always shown (a removed or added line): no "now" to compare. */
const KEPT = Symbol('kept')

/** Keeps a field's first old value, with how to read its value now (to tell at the end whether it changed). */
function remember(w: Work, path: string, was: unknown, now: () => unknown = () => KEPT): void {
  if (!w.firstOld.has(path)) w.firstOld.set(path, { was, now })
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

/** A place's units as written, as the list states them: one line's (null when Beancount fills them in), or
 * `UNSTATED` for a posting booked as several lines. */
function writtenUnits(place: Place): unknown {
  if (place.units !== undefined) return place.units
  if (place.lines.length !== 1) return UNSTATED
  const line = place.lines[0] as TransactionPosting
  return line.auto === true ? null : line.amount
}

function priceOf(place: Place): unknown {
  return { written: place.price, currency: place.priceCurrency }
}

function applyPosting(w: Work, stepId: string, a: Extract<DraftAction, { kind: 'posting' }>): void {
  const place = w.places.get(a.source_index)
  if (place === undefined) return void w.problems.push({ stepId, why: NO_PLACE })
  if (place.removed) return void w.problems.push({ stepId, why: REMOVED })
  const set = a.set ?? {}
  const p = (part: string): string => `posting:${String(a.source_index)}:${part}`
  if (set.cost != null && halfOfCompound(set.cost, place.cost)) return void w.problems.push({ stepId, why: COMPOUND })
  if (set.account != null) {
    remember(w, p('account'), place.lines[0]?.account, () => place.lines[0]?.account)
    for (const l of place.lines) l.account = set.account as TransactionPosting['account']
  }
  const clear = new Set(a.clear ?? [])
  if (set.commodity != null || clear.has('commodity')) {
    remember(w, p('commodity'), place.lines[0]?.commodity, () => place.lines[0]?.commodity)
    for (const l of place.lines) l.commodity = set.commodity ?? null
  }
  if (set.units != null || clear.has('units')) {
    remember(w, p('units'), writtenUnits(place), () => writtenUnits(place))
    place.units = set.units ?? null
    place.touched = true
  }
  if (set.cost != null || clear.has('cost')) {
    remember(w, p('cost'), place.cost, () => place.cost)
    place.cost = set.cost != null ? mergedCost(set.cost, place.cost) : null
    place.touched = true
  }
  if (set.price != null || clear.has('price')) {
    remember(w, p('price'), priceOf(place), () => priceOf(place))
    place.price =
      set.price != null
        ? { form: set.price.form, amount: set.price.number as NonNullable<TransactionPosting['price_amount']> }
        : null
    place.priceCurrency = set.price?.currency ?? null
    place.touched = true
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
      if ((a.posting.meta ?? []).length > 0) return void w.problems.push({ stepId, why: ADD_META })
      remember(w, `posting:+${String(w.added.length)}`, null)
      w.added.push(a.posting)
      w.addedLines.push(addedLine(a.posting))
      return
    }
    case 'posting_remove': {
      const place = w.places.get(a.source_index)
      if (place === undefined) return void w.problems.push({ stepId, why: NO_PLACE })
      if (place.removed) return void w.problems.push({ stepId, why: REMOVED })
      remember(
        w,
        `posting:${String(a.source_index)}`,
        place.lines.map((l) => ({ ...l })),
      )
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

/** The one line a touched written posting shows: its written parts, no booked figure (I7). */
function writtenLine(place: Place): { readonly line: TransactionPosting; readonly unitsStated: boolean } {
  const first = place.lines[0] as TransactionPosting
  const units = writtenUnits(place)
  const unitsStated = units !== UNSTATED
  return {
    line: {
      ...first,
      amount: (unitsStated ? units : null) as TransactionPosting['amount'],
      auto: unitsStated && units === null,
      cost_written: place.cost,
      cost_amount: null,
      cost_commodity: null,
      cost_date: null,
      cost_label: null,
      price_written: place.price,
      price_commodity: place.priceCurrency,
      price_amount: null,
      balance_after: null,
    },
    unitsStated,
  }
}

function sameValue(path: string, a: unknown, b: unknown): boolean {
  if (path === 'tags' || path === 'links') {
    const x = new Set(a as readonly string[])
    const y = new Set(b as readonly string[])
    return x.size === y.size && [...x].every((n) => y.has(n))
  }
  return a === b || JSON.stringify(a) === JSON.stringify(b)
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
 * marks); without it no scope step applies. `ambiguous(key)` says whether the row's reference names two rows
 * (`twinKeys` over the rows the page holds, BL-0059): then no step is drawn on it, since none can tell which it is. */
export function viewOf(
  block: TransactionItem,
  draft: Draft,
  inScope: (stepId: string) => boolean = () => false,
  ambiguous: (key: string) => boolean = () => false,
): TxnView {
  const key = blockId(block)
  const scoped = scopeSteps(draft).filter((e) => inScope(e.step.id) && !e.excludedOf.has(key))
  const steps = inOrder(handStepsOn(draft, key), scoped)
  const twin = ambiguous(key)
  const lines = block.postings.map((l) => ({ ...l }))
  const places = new Map<number, Place>()
  for (const l of lines) {
    if (l.source_index === null) continue
    const place = places.get(l.source_index)
    if (place === undefined)
      places.set(l.source_index, {
        lines: [l],
        removed: false,
        touched: false,
        units: undefined,
        cost: l.cost_written,
        price: l.price_written,
        priceCurrency: l.price_commodity,
      })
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
  const applied: string[] = []
  for (const e of steps) {
    if (twin) {
      w.problems.push({ stepId: e.step.id, why: TWINS })
      continue
    }
    if (!placesHold(draft, e, block)) {
      w.problems.push({ stepId: e.step.id, why: PLACE_MOVED })
      continue
    }
    applied.push(e.step.id)
    applyAction(w, e.step.id, e.step.action)
  }
  const stale = !twin && changedElsewhere(draft, block)
  if (w.deleted)
    return {
      item: block,
      old: new Map(),
      unstated: new Set(),
      added: [],
      meta: [],
      deleted: true,
      rebooked: false,
      stale,
      steps: applied,
      problems: w.problems,
    }
  const old = new Map<string, unknown>()
  for (const [path, { was, now }] of w.firstOld) {
    const is = now()
    if (is === KEPT || !sameValue(path, was, is)) old.set(path, was)
  }
  // the row books again only when a line's written parts really changed (a value set to itself changes nothing)
  const rebooked = [...old.keys()].some((k) => k.startsWith('posting'))
  const unstated = new Set<string>()
  const postings: TransactionPosting[] = []
  for (const l of lines) {
    const i = l.source_index
    const place = i === null ? undefined : places.get(i)
    if (place?.removed === true) continue
    if (place?.touched === true) {
      if (place.lines[0] !== l) continue
      const shown = writtenLine(place)
      if (place.lines.length > 1) old.set(`posting:${String(i)}:lines`, place.lines.length)
      if (!shown.unitsStated) unstated.add(`posting:${String(i)}:units`)
      postings.push(shown.line)
      continue
    }
    if (!rebooked) {
      postings.push(l)
      continue
    }
    // another line's change: the units Beancount fills in and the running balances are worked out again at save
    const filled = l.auto === true
    if (filled && i !== null) unstated.add(`posting:${String(i)}:units`)
    postings.push({ ...l, amount: filled ? null : l.amount, balance_after: null })
  }
  postings.push(...w.addedLines)
  return {
    item: { ...w.item, postings },
    old,
    unstated,
    added: w.added,
    meta: w.meta,
    deleted: false,
    rebooked,
    stale,
    steps: applied,
    problems: w.problems,
  }
}
