// A row as the draft leaves it (S1059, A-transactions TS17; B.2.3 "The view"; CAP-TXN-MODIFIED): `viewOf(block, draft)`
// gives the row with the steps on it applied, each changed field's old value (Show changes: the old struck through
// over the new), and what the screen marks. Pure (INV-12).
// - **Three kinds of view.** A row with no step is `listed`: the block as the list gave it. A deleted row is `deleted`:
//   the block as the list gave it (only the delete is sent; its other steps stay for a Keep). A row with any other step
//   is `edited`, and **an edited row is built up from what is written only** (the owner's rule of 2026-12-29, "Build
//   from written", after "Whole row: written only"): it has a type of its own, `EditedRow`, whose fields are the
//   written ones (`WRITTEN_BLOCK_FIELDS`, `WRITTEN_POSTING_FIELDS`) and nothing Beancount works out, so no booked field
//   (`unbalanced`, booked units, lots, booked costs and prices, running balances, a plugin's lines) can be shown on it:
//   the compiler refuses one, and an inventory test refuses a field the contract gains until it is classified. Each
//   field is copied in by name, never spread from the booked block. Where Beancount fills something in (units left
//   out, the units of a posting booked as several lines, the commodity of a line whose units are left out, the
//   transaction's balance, a plugin's lines) the view lists it in `unstated`: "worked out when you save". Always:
//   any line's units or commodity that is not written (null) is unstated, whatever made it so (left out, a split,
//   cleared by a step, an added line without one). Stated limit inherited from the mirror (design/specs/mirror
//   README, "As-written columns", stated limits): a currency left out of a written amount is not recorded, so the
//   list's commodity there is the one Beancount filled in, and an edited row shows it as written (BL-1163).
// - **The steps do what `app.transactions.fold` (TS6) does** with them on the server (I7), in the draft's order:
//   `set` a field; `append` to the payee or narration as it is then (a payee that is none takes the text alone); `tags`
//   and `links` added and removed as sets; `posting` sets and clears the parts of the written posting at its place
//   (`source_index`), a cost keeping the date, label and currency it does not give, and its numbers when it gives
//   neither and keeps the form; `posting_add` adds a line after the others; `posting_remove` takes the place out;
//   `replace_account` moves every written posting then on `from` to `to`; `meta` changes are listed (the list's
//   blocks carry no metadata); `delete` and `keep` mark and unmark the row. A step the server would refuse on this row
//   (a place the row has no written posting at, or one an earlier step removed; a posting's metadata; a rename;
//   `replace_account` without `from`; one number of a `{per # total}` cost; an added line with metadata) is not applied
//   and is listed in `problems`, never thrown.
// - **A step that names a line by its place, on a row changed elsewhere whose lines moved** (I5: the version it was
//   made on and this one differ place by place, or that version is not held) is not drawn at its place: it may name
//   another line now. It is listed in `problems` until the user settles the row (Apply my edit is refused for it too).
// - **A field changed** (`old`) only when a step changed it and its value's text differs from the old text (I6: as
//   written, `1.50` over `1.5` is a change); tags and links compare as sets, as the fold sends them; a price compares
//   with its currency. Old values are the written ones. No sign is assumed for any account.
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

/** The old value of a field the list does not state as written (the units of a posting booked as several lines, the
 * commodity of a line whose units are left out). */
export const UNSTATED = Symbol('unstated')

/** The list's transaction fields, each classified (the inventory test holds this to the contract's `TransactionBlock`):
 * written ones are copied into an edited row by name; `postings` becomes its `lines`; booked ones never reach it. */
export const WRITTEN_BLOCK_FIELDS = [
  'id',
  'content_hash',
  'key_digest',
  'date',
  'flag',
  'payee',
  'narration',
  'tags',
  'links',
  'memo',
  'document_count',
] as const
export const BOOKED_BLOCK_FIELDS = ['unbalanced'] as const

/** The list's posting fields, each classified (held to the contract's `PostingItem`): an edited line has the written
 * ones plus `units` (the units as written, which the list states only for a line booked once with units given);
 * `commodity` and `price_commodity` are the written currencies (null or `unstated` where Beancount fills them in). */
export const WRITTEN_POSTING_FIELDS = [
  'source_index',
  'account',
  'auto',
  'commodity',
  'cost_written',
  'price_written',
  'price_commodity',
  'memo',
] as const
/** The parts of a written cost and a written price (held to the contract's `CostWritten` and `PriceWritten`), copied
 * into an edited line by name. */
export const WRITTEN_COST_FIELDS = ['form', 'per', 'total', 'commodity', 'date', 'label'] as const
export const WRITTEN_PRICE_FIELDS = ['form', 'amount'] as const
export const BOOKED_POSTING_FIELDS = [
  'amount',
  'account_kind',
  'balance_after',
  'cost_amount',
  'cost_commodity',
  'cost_date',
  'cost_label',
  'price_amount',
] as const

/** A written posting of an edited row: its written parts only. `source_index` is null for a line a step added. */
export interface EditedLine {
  readonly source_index: number | null
  readonly account: string
  /** The units as written or set; null when not stated (`auto`, or a posting booked as several lines). */
  readonly units: string | null
  /** The units are left out for Beancount to fill in. */
  readonly auto: boolean
  /** The commodity as written or set; null when not stated (a line whose units are left out). */
  readonly commodity: string | null
  readonly cost_written: CostWritten | null
  readonly price_written: PriceWritten
  readonly price_commodity: string | null
  readonly memo: string | null
}

/** A transaction with an unsaved edit, as written: no field Beancount works out (the owner's "Build from written"). */
export interface EditedRow {
  readonly id: TransactionItem['id']
  readonly content_hash: string
  readonly key_digest: string | null
  readonly date: string
  readonly flag: string | null
  readonly payee: string | null
  readonly narration: string
  readonly tags: readonly string[]
  readonly links: readonly string[]
  readonly memo: string | null
  readonly document_count: number
  readonly lines: readonly EditedLine[]
}

interface ViewProblem {
  readonly stepId: string
  readonly why: string
}

interface ViewCommon {
  /** Changed elsewhere since a step on it was made (Δ11). */
  readonly stale: boolean
  /** The ids of the steps applied to the row, in order. */
  readonly steps: readonly string[]
  readonly problems: readonly ViewProblem[]
}

export type TxnView =
  | (ViewCommon & {
      /** `listed`: no step on the row; `deleted`: the row is deleted (its other steps kept for a Keep). */
      readonly kind: 'listed' | 'deleted'
      readonly item: TransactionItem
    })
  | (ViewCommon & {
      readonly kind: 'edited'
      readonly row: EditedRow
      /** Each field a step changed, with its old written value, by path: `date`, `flag`, `payee`, `narration`, `tags`,
       * `links`, `posting:<i>:account|units|commodity|cost|price` (a price as `{written, currency}`), `posting:<i>` (a
       * removed place) and `posting:+<n>` (an added line). */
      readonly old: ReadonlyMap<string, unknown>
      /** What Beancount works out at save, not stated here: `unbalanced`, `posting:<i>:units`,
       * `posting:<i>:commodity`, `posting:plugin`. */
      readonly unstated: ReadonlySet<string>
      /** The lines `posting_add` added, in order (also at the end of `row.lines`). */
      readonly added: readonly PostingSpec[]
      /** The transaction's metadata changes, in order (drawn by the details, TS24). */
      readonly meta: readonly MetaEditAction[]
      /** A posting's written parts changed, or a line was added or removed: Beancount books and checks it again at save. */
      readonly rebooked: boolean
    })

/** A written posting at its place, as the steps leave it. */
interface Place {
  readonly index: number
  removed: boolean
  account: string
  units: string | null | typeof UNSTATED
  auto: boolean
  commodity: string | null | typeof UNSTATED
  cost: CostWritten | null
  price: PriceWritten
  priceCurrency: string | null
  readonly memo: string | null
}

/** The transaction's written fields, as the steps leave them. */
interface Fields {
  date: string
  flag: string | null
  payee: string | null
  narration: string
  tags: string[]
  links: string[]
}

interface Work {
  fields: Fields
  places: Map<number, Place>
  added: PostingSpec[]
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

/** A written posting from the lines the list booked at its place: only what is written. The units are stated for a
 * line booked once with its units given; left out (`auto`) they and their commodity are Beancount's. */
function placeOf(index: number, lines: readonly TransactionPosting[]): Place {
  const first = lines[0] as TransactionPosting
  const auto = first.auto === true
  return {
    index,
    removed: false,
    account: first.account,
    units: auto ? null : lines.length === 1 ? first.amount : UNSTATED,
    auto,
    commodity: auto ? UNSTATED : first.commodity,
    cost: costCopy(first.cost_written),
    price: priceCopy(first.price_written),
    priceCurrency: first.price_written === null ? null : first.price_commodity,
    memo: first.memo,
  }
}

/** The cost as written, copied field by field by name (`WRITTEN_COST_FIELDS`): nothing else the list may add. */
function costCopy(c: CostWritten | null): CostWritten | null {
  if (c === null) return null
  return { form: c.form, per: c.per, total: c.total, commodity: c.commodity, date: c.date, label: c.label }
}

/** The price as written, copied field by field by name (`WRITTEN_PRICE_FIELDS`). */
function priceCopy(p: PriceWritten): PriceWritten {
  return p === null ? null : { form: p.form, amount: p.amount }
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
    remember(w, p('account'), place.account, () => place.account)
    place.account = set.account
  }
  const clear = new Set(a.clear ?? [])
  if (set.commodity != null || clear.has('commodity')) {
    remember(w, p('commodity'), place.commodity, () => place.commodity)
    place.commodity = set.commodity ?? null
  }
  if (set.units != null || clear.has('units')) {
    remember(w, p('units'), place.units, () => place.units)
    place.units = set.units ?? null
    place.auto = set.units == null
  }
  if (set.cost != null || clear.has('cost')) {
    remember(w, p('cost'), place.cost, () => place.cost)
    place.cost = set.cost != null ? mergedCost(set.cost, place.cost) : null
  }
  if (set.price != null || clear.has('price')) {
    remember(w, p('price'), priceOf(place), () => priceOf(place))
    place.price =
      set.price != null
        ? { form: set.price.form, amount: set.price.number as NonNullable<TransactionPosting['price_amount']> }
        : null
    place.priceCurrency = set.price?.currency ?? null
  }
}

function applyAction(w: Work, stepId: string, a: DraftAction): void {
  const f = w.fields
  switch (a.kind) {
    case 'set': {
      remember(w, a.field, f[a.field], () => f[a.field])
      if (a.field === 'tags' || a.field === 'links') f[a.field] = nameSet(Array.isArray(a.value) ? a.value : [], [], [])
      else if (a.field === 'payee') f.payee = typeof a.value === 'string' ? a.value : null
      else if (a.field === 'narration') f.narration = typeof a.value === 'string' ? a.value : ''
      else if (a.field === 'date') f.date = typeof a.value === 'string' ? a.value : f.date
      else f.flag = typeof a.value === 'string' ? a.value : null
      return
    }
    case 'append': {
      remember(w, a.field, f[a.field], () => f[a.field])
      const now = f[a.field]
      const next = now === null ? a.text : `${now}${a.text}`
      if (a.field === 'payee') f.payee = next
      else f.narration = next
      return
    }
    case 'tags':
    case 'links': {
      remember(w, a.kind, f[a.kind], () => f[a.kind])
      f[a.kind] = nameSet(a.add ?? [], f[a.kind], a.remove ?? [])
      return
    }
    case 'posting':
      applyPosting(w, stepId, a)
      return
    case 'posting_add': {
      if ((a.posting.meta ?? []).length > 0) return void w.problems.push({ stepId, why: ADD_META })
      remember(w, `posting:+${String(w.added.length)}`, null)
      w.added.push(a.posting)
      return
    }
    case 'posting_remove': {
      const place = w.places.get(a.source_index)
      if (place === undefined) return void w.problems.push({ stepId, why: NO_PLACE })
      if (place.removed) return void w.problems.push({ stepId, why: REMOVED })
      remember(w, `posting:${String(a.source_index)}`, lineOf(place))
      place.removed = true
      return
    }
    case 'replace_account': {
      if (a.from_account == null) return void w.problems.push({ stepId, why: NO_FROM })
      for (const [i, place] of [...w.places].sort(([x], [y]) => x - y)) {
        if (place.removed || place.account !== a.from_account) continue
        remember(w, `posting:${String(i)}:account`, place.account, () => place.account)
        place.account = a.to_account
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

/** A place as an edited line: its written parts copied by name. */
function lineOf(place: Place): EditedLine {
  return {
    source_index: place.index,
    account: place.account,
    units: place.units === UNSTATED ? null : place.units,
    auto: place.auto,
    commodity: place.commodity === UNSTATED ? null : place.commodity,
    cost_written: costCopy(place.cost),
    price_written: priceCopy(place.price),
    price_commodity: place.priceCurrency,
    memo: place.memo,
  }
}

/** An added posting as an edited line. */
function addedLine(p: PostingSpec): EditedLine {
  return {
    source_index: null,
    account: p.account,
    units: p.units ?? null,
    auto: p.units == null,
    commodity: p.commodity ?? null,
    cost_written: p.cost == null ? null : mergedCost(p.cost, null),
    price_written:
      p.price == null
        ? null
        : { form: p.price.form, amount: p.price.number as NonNullable<TransactionPosting['price_amount']> },
    price_commodity: p.price?.currency ?? null,
    memo: null,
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

/** The row as the draft's steps leave it. `inScope(stepId)` says whether a scope step selects this row (TS22's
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
  const stale = !twin && changedElsewhere(draft, block)
  if (steps.length === 0) return { kind: 'listed', item: block, stale, steps: [], problems: [] }
  const byPlace = new Map<number, TransactionPosting[]>()
  let plugin = false
  for (const l of block.postings) {
    if (l.source_index === null) {
      plugin = true
      continue
    }
    const at = byPlace.get(l.source_index)
    if (at === undefined) byPlace.set(l.source_index, [l])
    else at.push(l)
  }
  const places = new Map<number, Place>()
  for (const [i, lines] of byPlace) places.set(i, placeOf(i, lines))
  const w: Work = {
    fields: {
      date: block.date,
      flag: block.flag,
      payee: block.payee,
      narration: block.narration,
      tags: [...block.tags],
      links: [...block.links],
    },
    places,
    added: [],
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
  if (w.deleted) return { kind: 'deleted', item: block, stale, steps: applied, problems: w.problems }
  const old = new Map<string, unknown>()
  for (const [path, { was, now }] of w.firstOld) {
    const is = now()
    if (is === KEPT || !sameValue(path, was, is)) old.set(path, was)
  }
  const unstated = new Set<string>(['unbalanced'])
  if (plugin) unstated.add('posting:plugin')
  const lines: EditedLine[] = []
  // For every line, written or added: units or a commodity not stated as written are Beancount's to fill in.
  const shown = (path: string, line: EditedLine): void => {
    if (line.units === null) unstated.add(`${path}:units`)
    if (line.commodity === null) unstated.add(`${path}:commodity`)
    lines.push(line)
  }
  for (const place of [...places.values()].sort((x, y) => x.index - y.index))
    if (!place.removed) shown(`posting:${String(place.index)}`, lineOf(place))
  for (const [n, p] of w.added.entries()) shown(`posting:+${String(n)}`, addedLine(p))
  const f = w.fields
  const row: EditedRow = {
    id: block.id,
    content_hash: block.content_hash,
    key_digest: block.key_digest,
    date: f.date,
    flag: f.flag,
    payee: f.payee,
    narration: f.narration,
    tags: f.tags,
    links: f.links,
    memo: block.memo,
    document_count: block.document_count,
    lines,
  }
  return {
    kind: 'edited',
    row,
    old,
    unstated,
    added: w.added,
    meta: w.meta,
    rebooked: [...old.keys()].some((k) => k.startsWith('posting')),
    stale,
    steps: applied,
    problems: w.problems,
  }
}
