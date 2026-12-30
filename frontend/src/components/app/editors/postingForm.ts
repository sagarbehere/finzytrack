// The posting editor's rules, pure (S1058, A-transactions TS16; Part A "Amount with cost or price", Δ15 / Q4, R2-T12,
// "auto"; B.2.3 the posting editor; S1010 RF-4; INV-12: logic out of the component). Three steps:
// - **What the rows state** (`readPosting`): the mirror's rows are booked; TS1 says how each written posting's cost and
//   price were written and whether its amount was left out (`auto`), not its units. Booking never changes a written
//   number, so one booked row at a written place (`source_index`) gives the written units and commodity. Several rows
//   at one place that are not "auto" (a sale booked against several lots, a plugin's copy) do not state them: `split`,
//   and the editor says so instead of opening. A row with no written place (a pad's, a plugin's): `not_written`. An
//   amount left out: no written units or commodity (whether a currency was written beside it is not stated), and
//   Beancount's figure of each row at that place, shown as "auto".
// - **What the form shows** (`formOf`, `readsAs`, the per-unit lines): the parts as written. Under `@@`, the price of
//   one unit as R2-T12 says, "≈ … each (not written)"; under a cost total (`{{total}}`, `{per # total}`) the cost of one
//   unit the same way (RF-4). A cost with no number written (`{}`, a lot spec, `{# total}`) is worked out by booking:
//   Beancount's booked figure is shown "auto" while the units are as read, and "auto: worked out when you save" after a
//   units edit, since which figure booking then takes (the other lines' for a new lot, the lots' own for a sale) is not
//   stated.
// - **What a kept edit sends** (`changeOf`): the propose step's shape (`PostingEdit`: `set` and `clear`), only the parts
//   that differ from what was read, compared exactly as text (the written scale is the user's: `10.0` → `10.00` is a
//   change). A units edit sends no price and no cost, so a `@@` total and a cost total stay as written (Q4, RF-4; the
//   engine never touches a part not asked). A cost or a price that changed is sent whole: the cost with its date and
//   label (the engine replaces a cost whole). None clears it. A new cost's date is left empty, never the transaction's:
//   Beancount gives a new lot that date anyway, and on a sale a written date narrows the lots matched. Refused, with one
//   line: a price without an amount or currency (the step needs both), units without a commodity, a label over
//   `LABEL_MAX` (IMP-0146); and (fix round 1, RT1-5) what Beancount or the engine would refuse: a negative price, a
//   total cost with no amount, zero units under a total, units left out under a total. A label written empty (`""`) is
//   kept as written, distinct from no label (RT1-2).
// - **The boxes' texts** (fix round 1, V1, V2; `readBoxes`, `shownForm`): a kept edit reads each box's whole text, as
//   the box would; one that does not read refuses the edit. **A switch of form** (`switchCost`, `switchPrice`; owner,
//   2026-12-29: "Clear the number (Rec.)") empties that part's numbers, the `# total` part too.
import { parseCivilDate, type CivilDate } from '../../../domain/brands'
import { formatAmount, groupingFor } from '../../../domain/format'
import { parseTypedAmount, signOf, type Money } from '../../../domain/money'
import { perUnitCost, perUnitPrice, shownFigure } from '../../../domain/perUnit'
import { postingText, type WrittenCost, type WrittenPrice } from '../../../domain/written'

/** The longest cost label the editor takes (IMP-0146: one cap per input). */
export const LABEL_MAX = 1024
const LABEL_TOO_LONG = 'Too long: at most 1,024 characters.'
export const PRICE_NEEDS = 'A price needs an amount and a currency.'
const UNITS_NEED = 'Choose a commodity for the units.'
const NEGATIVE_PRICE = 'A price cannot be negative.'
const TOTAL_COST_NEEDS = 'A total cost needs an amount.'
const ZERO_UNDER_TOTAL = 'Units cannot be zero under a total.'
const UNITS_UNDER_TOTAL = 'Fill in the units: a total needs them.'
const ZERO_WITH_COST = 'Units cannot be zero with a cost.'
const NEGATIVE_COST = 'A cost cannot be negative.'

/** A booked row as `transactions.list` answers it (the fields the editor reads; the page's `TransactionPosting`). */
export interface BookedPosting {
  readonly account: string
  readonly amount: Money | null
  readonly commodity: string | null
  readonly auto: boolean | null
  readonly source_index: number | null
  readonly cost_written: WrittenCost | null
  readonly price_written: { readonly form: '@' | '@@'; readonly amount: Money | null } | null
  readonly price_commodity: string | null
  readonly cost_amount: Money | null
  readonly cost_commodity: string | null
}

/** A written posting, as the rows state it. */
export interface PostingFacts {
  readonly account: string
  readonly sourceIndex: number
  /** The units as written; null when the amount was left out. */
  readonly units: Money | null
  readonly commodity: string | null
  /** Beancount's figure for an amount left out, one per commodity booked; empty when the amount is written. */
  readonly auto: readonly { readonly amount: Money; readonly commodity: string }[]
  readonly cost: WrittenCost | null
  /** Beancount's booked cost of one unit (shown "auto" for a cost with no number written). */
  readonly bookedCost: { readonly number: Money; readonly commodity: string | null } | null
  readonly price: WrittenPrice | null
}

export type PostingRead =
  | { readonly kind: 'ok'; readonly facts: PostingFacts }
  | { readonly kind: 'split'; readonly count: number }
  | { readonly kind: 'not_written' }

/** What the rows state about the written posting of row `line` (see the module's comment). */
export function readPosting(lines: readonly BookedPosting[], line: number): PostingRead {
  const row = lines[line]
  if (row?.source_index == null) return { kind: 'not_written' }
  const at = lines.filter((l) => l.source_index === row.source_index)
  const auto = row.auto === true
  if (at.length > 1 && !(auto && at.every((l) => l.auto === true))) return { kind: 'split', count: at.length }
  const price = row.price_written
  return {
    kind: 'ok',
    facts: {
      account: row.account,
      sourceIndex: row.source_index,
      units: auto ? null : row.amount,
      commodity: auto ? null : row.commodity,
      auto: auto
        ? at.flatMap((l) =>
            l.amount === null || l.commodity === null ? [] : [{ amount: l.amount, commodity: l.commodity }],
          )
        : [],
      cost: row.cost_written,
      bookedCost: row.cost_amount === null ? null : { number: row.cost_amount, commodity: row.cost_commodity },
      price: price === null ? null : { form: price.form, amount: price.amount, commodity: row.price_commodity },
    },
  }
}

/** The cost part of the form: `amount` is the per-unit number under `{}` and the total under `{{}}`; `total` is the
 * `# total` of a `{per # total}` (only under `{}`). */
export interface CostForm {
  readonly form: 'none' | '{}' | '{{}}'
  readonly amount: Money | null
  readonly total: Money | null
  readonly currency: string | null
  readonly date: CivilDate | null
  /** The label; null for none, `''` for a label written empty (`{""}`, RT1-2). */
  readonly label: string | null
}
export interface PriceForm {
  readonly form: 'none' | '@' | '@@'
  readonly amount: Money | null
  readonly currency: string | null
}
export interface PostingForm {
  readonly units: Money | null
  readonly commodity: string | null
  readonly cost: CostForm
  readonly price: PriceForm
}

/** The form as read. */
export function formOf(f: PostingFacts): PostingForm {
  const c = f.cost
  const cost: CostForm =
    c === null
      ? { form: 'none', amount: null, total: null, currency: null, date: null, label: null }
      : {
          form: c.form,
          amount: c.form === '{}' ? c.per : c.total,
          total: c.form === '{}' ? c.total : null,
          currency: c.commodity,
          date: c.date,
          label: c.label,
        }
  const p = f.price
  const price: PriceForm =
    p === null
      ? { form: 'none', amount: null, currency: null }
      : { form: p.form, amount: p.amount, currency: p.commodity }
  return { units: f.units, commodity: f.commodity, cost, price }
}

/** The cost as the form writes it, or null for none. */
function writtenCost(c: CostForm): WrittenCost | null {
  if (c.form === 'none') return null
  return {
    form: c.form,
    per: c.form === '{}' ? c.amount : null,
    total: c.form === '{}' ? c.total : c.amount,
    commodity: c.currency,
    date: c.date,
    label: c.label,
  }
}
function writtenPrice(p: PriceForm): WrittenPrice | null {
  return p.form === 'none' ? null : { form: p.form, amount: p.amount, commodity: p.currency }
}

/** The editor's "Reads as" line: the posting's amount part as the form writes it. */
export function readsAs(form: PostingForm): string {
  return postingText({
    units: form.units,
    commodity: form.commodity,
    cost: writtenCost(form.cost),
    price: writtenPrice(form.price),
  })
}

/** The step's cost (`CostSpec`), its price (`PriceSpec`) and the change (`PostingEdit`), as `transactions.propose_changes`
 * takes them (B.2.3; `app.transactions.steps`). */
export interface CostSpec {
  readonly form: '{}' | '{{}}'
  readonly per: string | null
  readonly total: string | null
  readonly currency: string | null
  readonly date: string | null
  readonly label: string | null
}
interface PriceSpec {
  readonly form: '@' | '@@'
  readonly number: string
  readonly currency: string
}
type Clearable = 'units' | 'commodity' | 'cost' | 'price'
export interface PostingChange {
  readonly kind: 'posting'
  readonly source_index: number
  readonly set: {
    readonly units?: string
    readonly commodity?: string
    readonly cost?: CostSpec
    readonly price?: PriceSpec
  }
  readonly clear: readonly Clearable[]
}

export type PostingOutcome =
  | { readonly kind: 'unchanged' }
  | { readonly kind: 'change'; readonly change: PostingChange }
  | { readonly kind: 'refused'; readonly part: 'units' | 'price' | 'cost' | 'label'; readonly message: string }

const sameCost = (a: WrittenCost | null, b: WrittenCost | null): boolean =>
  a === null || b === null
    ? a === b
    : a.form === b.form &&
      a.per === b.per &&
      a.total === b.total &&
      a.commodity === b.commodity &&
      a.date === b.date &&
      a.label === b.label
const samePrice = (a: WrittenPrice | null, b: WrittenPrice | null): boolean =>
  a === null || b === null ? a === b : a.form === b.form && a.amount === b.amount && a.commodity === b.commodity

/** What keeping `form` sends for the posting `f` (see the module's comment). */
export function changeOf(f: PostingFacts, form: PostingForm): PostingOutcome {
  if ((form.cost.label ?? '').length > LABEL_MAX) return { kind: 'refused', part: 'label', message: LABEL_TOO_LONG }
  const set: { units?: string; commodity?: string; cost?: CostSpec; price?: PriceSpec } = {}
  const clear: Clearable[] = []
  if (form.units !== f.units) {
    if (form.units === null) clear.push('units')
    else if (form.commodity === null) return { kind: 'refused', part: 'units', message: UNITS_NEED }
    else set.units = form.units
  }
  if (form.commodity !== null && form.commodity !== f.commodity) set.commodity = form.commodity
  const cost = writtenCost(form.cost)
  if (!sameCost(cost, f.cost)) {
    if (cost === null) clear.push('cost')
    else
      set.cost = {
        form: cost.form,
        per: cost.per,
        total: cost.total,
        currency: cost.commodity,
        date: cost.date,
        label: cost.label,
      }
  }
  const price = writtenPrice(form.price)
  if (!samePrice(price, f.price)) {
    if (price === null) clear.push('price')
    else if (price.amount === null || price.commodity === null)
      return { kind: 'refused', part: 'price', message: PRICE_NEEDS }
    else set.price = { form: price.form, number: price.amount, currency: price.commodity }
  }
  if (Object.keys(set).length === 0 && clear.length === 0) return { kind: 'unchanged' }
  const broken = refusalOf(form)
  if (broken !== null) return { kind: 'refused', part: broken.part, message: broken.message }
  return { kind: 'change', change: { kind: 'posting', source_index: f.sourceIndex, set, clear } }
}

/** What Beancount or the engine would refuse in the posting the form writes (RT1-5), or null. */
function refusalOf(form: PostingForm): { part: 'units' | 'price' | 'cost'; message: string } | null {
  const p = form.price
  if (p.form !== 'none' && p.amount !== null && signOf(p.amount) < 0) return { part: 'price', message: NEGATIVE_PRICE }
  const c = form.cost
  if (c.form === '{{}}' && c.amount === null) return { part: 'cost', message: TOTAL_COST_NEEDS }
  const total = p.form === '@@' || (c.form === '{{}}' && c.amount !== null) || (c.form === '{}' && c.total !== null)
  if (total && form.units === null) return { part: 'units', message: UNITS_UNDER_TOTAL }
  if (total && form.units !== null && signOf(form.units) === 0) return { part: 'units', message: ZERO_UNDER_TOTAL }
  if (c.form === 'none') return null
  // fix round 2, A9: Beancount's booking refuses a cost on zero units ("Amount is zero") and a negative cost of one
  // unit ("Cost is negative"; booking_full, its check after booking)
  if (form.units !== null && signOf(form.units) === 0) return { part: 'units', message: ZERO_WITH_COST }
  const each = costOfOne(form)
  return each !== null && signOf(each) < 0 ? { part: 'cost', message: NEGATIVE_COST } : null
}

/** The cost of one unit the form writes, when its written numbers state it (else null: booking works it out). */
function costOfOne(form: PostingForm): Money | null {
  const c = form.cost
  const per = c.form === '{}' ? c.amount : null
  const total = c.form === '{{}}' ? c.amount : c.total
  if (total === null) return per
  if (c.form === '{}' && per === null) return null
  return form.units === null ? null : perUnitCost(form.units, total, per)
}

const each = (value: Money, currency: string | null): string => {
  const shown = formatAmount(value, currency === null ? 'thousands' : groupingFor(currency))
  return `≈ ${shown}${currency === null ? '' : ` ${currency}`} each (not written)`
}

/** Under `@@`: the price of one unit (R2-T12), or null. */
export function priceEachLine(form: PostingForm): string | null {
  const p = form.price
  if (p.form !== '@@' || p.amount === null || form.units === null) return null
  const value = perUnitPrice(p.amount, form.units)
  return value === null ? null : each(value, p.currency)
}

/** Under a cost: the cost of one unit (RF-4), Beancount's booked figure ("auto"), or null. */
export function costEachLine(f: PostingFacts, form: PostingForm): string | null {
  const c = form.cost
  if (c.form === 'none') return null
  const total = c.form === '{{}}' ? c.amount : c.total
  const per = c.form === '{}' ? c.amount : null
  if (total !== null && (c.form === '{{}}' || per !== null)) {
    if (form.units === null) return null
    const value = perUnitCost(form.units, total, per)
    return value === null ? null : each(value, c.currency)
  }
  if (per !== null) return null
  // no number written: booking works it out
  if (form.units !== f.units || !sameCost(writtenCost(c), f.cost)) return 'auto: worked out when you save'
  const booked = f.bookedCost
  if (booked === null) return null
  // six decimals at most, as the per-unit lines (owner, 2026-12-29); a rounded figure is marked ≈
  const figure = shownFigure(booked.number)
  const shown = formatAmount(figure.value, booked.commodity === null ? 'thousands' : groupingFor(booked.commodity))
  return `auto: ${figure.rounded ? '≈ ' : ''}${shown}${booked.commodity === null ? '' : ` ${booked.commodity}`} each`
}

/** The boxes whose text the editor reads at a kept edit. */
export type BoxName = 'units' | 'cost' | 'costTotal' | 'price' | 'date'
type Read = { readonly kind: 'value'; readonly value: Money | CivilDate | null } | { readonly kind: 'refused' }

/** A box's whole text, read as the box itself reads it: a money box by the one parser, the date as an ISO date. */
function readText(name: BoxName, text: string): Read {
  const t = text.trim()
  if (t === '') return { kind: 'value', value: null }
  const value = name === 'date' ? parseCivilDate(t) : parseTypedAmount(t)
  return value === null ? { kind: 'refused' } : { kind: 'value', value }
}
function withBox(form: PostingForm, name: BoxName, value: Money | CivilDate | null): PostingForm {
  switch (name) {
    case 'units':
      return { ...form, units: value as Money | null }
    case 'cost':
      return { ...form, cost: { ...form.cost, amount: value as Money | null } }
    case 'costTotal':
      return { ...form, cost: { ...form.cost, total: value as Money | null } }
    case 'price':
      return { ...form, price: { ...form.price, amount: value as Money | null } }
    case 'date':
      return { ...form, cost: { ...form.cost, date: value as CivilDate | null } }
  }
}

/** The form with every box's unread text read whole, or the boxes whose text does not read (V1, V2). */
export function readBoxes(
  form: PostingForm,
  texts: ReadonlyMap<BoxName, string>,
): { readonly kind: 'read'; readonly form: PostingForm } | { readonly kind: 'refused'; readonly boxes: BoxName[] } {
  let out = form
  const refused: BoxName[] = []
  for (const [name, text] of texts) {
    const read = readText(name, text)
    if (read.kind === 'refused') refused.push(name)
    else out = withBox(out, name, read.value)
  }
  return refused.length > 0 ? { kind: 'refused', boxes: refused } : { kind: 'read', form: out }
}

/** The form with the boxes' texts that read: what the lines show while typing (never what is kept). */
export function shownForm(form: PostingForm, texts: ReadonlyMap<BoxName, string>): PostingForm {
  let out = form
  for (const [name, text] of texts) {
    const read = readText(name, text)
    if (read.kind === 'value') out = withBox(out, name, read.value)
  }
  return out
}

/** A switch of the cost's form: a new form empties its numbers (owner, 2026-12-29: "Clear the number (Rec.)"). */
export function switchCost(cost: CostForm, form: CostForm['form']): CostForm {
  return form === cost.form ? cost : { ...cost, form, amount: null, total: null }
}
/** A switch of the price's form: a new form empties its number (the same answer). */
export function switchPrice(price: PriceForm, form: PriceForm['form']): PriceForm {
  return form === price.form ? price : { ...price, form, amount: null }
}

/** Under the units: Beancount's figure while the amount is left out ("auto"), or null. */
export function autoLine(f: PostingFacts, form: PostingForm): string | null {
  if (form.units !== null || f.auto.length === 0) return null
  const parts = f.auto.map((a) => `${formatAmount(a.amount, groupingFor(a.commodity))} ${a.commodity}`)
  return `auto: ${parts.join(', ')}`
}

/** The label a Label box's text stands for (fix round 2, A8): its text; an empty box is the label written empty
 * (`""`) when that is what was written, else no label. So a box left as written, even after typing and deleting,
 * changes nothing. */
export function labelOf(text: string, written: WrittenCost | null): string | null {
  return text !== '' ? text : written?.label === '' ? '' : null
}
