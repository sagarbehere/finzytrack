// A page's filters as a closed schema (S0227; A-transactions.md Part B, B.1.6): each field owns its URL names, reads
// them (a value, nothing, or the names it could not read), writes its value back, says its chip's words and gives its
// part of the operation's flat input. Pure (INV-12): `useFilters` (components/app/filters) runs it against the router,
// and the Transactions page's schema (`transactionFilters.ts`) is the one home of that page's URL contract.
// - **Only the schema's names are read**; a value that does not read is left out and named (B.1.12: one toast says
//   so), never guessed. Parameters the schema does not know are kept as they are when the URL is written.
// - **The input is a function of the values alone** (and today, for a rolling period), so a filter shown is a filter
//   sent: a field's chip is drawn exactly when its `input` part is non-empty (tests/unit/domain/transactionFilters).
// - A field of the `view` group (the sort, the drill-down's label) is no filter: it is not in `filterInput`, which is
//   what the totals take, and counts for nothing when deciding whether a URL has any filter.
import type { CivilDate } from './brands'

/** A route's query as vue-router gives it: a name's value is a string, null (`?a`) or an array (`?a=1&a=2`). */
export type Query = Readonly<Record<string, string | null | readonly (string | null)[] | undefined>>

/** One operation input's limits, as its contract declares them (`api/generated/limits.gen.ts`, through the page). */
interface InputLimit {
  readonly maxLength?: number
  readonly minLength?: number
  readonly pattern?: string
  readonly minimum?: number
  readonly maximum?: number
}
export type InputLimits = Readonly<Record<string, InputLimit>>

/** What a field reads with: today, and the operation's input limits when the page gives them. */
export interface ReadContext {
  readonly today: CivilDate
  readonly limits?: InputLimits
}

/** Whether one input value keeps its limit: text by its length in characters (code points, as the server counts),
 * text by its pattern, a number by its bounds. */
function withinLimit(value: unknown, limit: InputLimit | undefined): boolean {
  if (limit === undefined) return true
  if (typeof value === 'string') {
    const length = Array.from(value).length
    if (limit.maxLength !== undefined && length > limit.maxLength) return false
    if (limit.minLength !== undefined && length < limit.minLength) return false
    if (limit.pattern !== undefined && !new RegExp(limit.pattern, 'u').test(value)) return false
  }
  if (typeof value === 'number') {
    if (limit.maximum !== undefined && value > limit.maximum) return false
    if (limit.minimum !== undefined && value < limit.minimum) return false
  }
  return true
}

/** A field's reading: its value (absent when the URL gives none) and the names it could not read. */
export interface FieldRead<V> {
  readonly value?: V
  readonly leftOut: readonly string[]
}

/** One name's text: undefined when absent or empty; `invalid` when repeated or valueless. */
export type Raw = string | undefined | typeof INVALID
export const INVALID: unique symbol = Symbol('invalid')

/** One choice of a "+ Filter" form's `choice` input. */
export interface MenuChoice {
  readonly value: string
  readonly label: string
  /** The label is a name an agent gave: drawn with the agent mark after it (S0269, BL-0444). */
  readonly agent?: boolean
}

/** One input of a "+ Filter" form. */
export interface MenuInput {
  readonly key: string
  readonly label: string
  /** `choice`: one of `choices` (radio buttons); `text`: a text box. */
  readonly kind: 'text' | 'choice'
  readonly choices?: readonly MenuChoice[]
  /** The page gives the choices (they come from the ledger, such as the account kinds; S0241): the bar takes them
   * from its `choices` by the field's id, and leaves the field out of "+ Filter" while there are none. */
  readonly pageChoices?: boolean
  readonly placeholder?: string
  /** A decimal number is typed (the phone's keypad). */
  readonly decimal?: boolean
  /** Shown only while the input `key` has one of `values`. */
  readonly when?: { readonly key: string; readonly values: readonly string[] }
}

/** A field's entry in "+ Filter" (B.1.6): its label, its form and what the form gives. */
export interface MenuSpec<V> {
  readonly label: string
  readonly inputs: readonly MenuInput[]
  /** The value the form's texts give, or the one sentence that says what to fix. */
  build(texts: Readonly<Record<string, string>>): { readonly value: V } | { readonly error: string }
}

export interface FilterField<Vs, K extends keyof Vs & string> {
  readonly id: K
  /** The URL names it reads and writes, in the order a toast names them. */
  readonly names: readonly string[]
  readonly group: 'filter' | 'view'
  /** Reads its names. `raw(name)` is that name's text (see `Raw`). */
  read(raw: (name: string) => Raw, ctx: ReadContext): FieldRead<NonNullable<Vs[K]>>
  /** The value used when the URL has none: for a field every values object carries (the period, the sort). */
  readonly fallback?: (hasFilters: boolean, ctx: ReadContext) => NonNullable<Vs[K]>
  write(value: NonNullable<Vs[K]>): Readonly<Record<string, string>>
  /** Its chip's words, or null when the bar draws it another way (the period, the text field). */
  chip(value: NonNullable<Vs[K]>): string | null
  /** Its part of the operation's flat input. */
  input(value: NonNullable<Vs[K]>, ctx: ReadContext): Readonly<Record<string, unknown>>
  /** Offered in "+ Filter" while it has no value. */
  readonly menu?: MenuSpec<NonNullable<Vs[K]>>
}

export interface FilterSchema<Vs> {
  readonly fields: readonly FilterField<Vs, keyof Vs & string>[]
  /** The values "Clear filters" leaves from `current` (B.1.6; v0.3's 7.27 empties every field; a page keeps its view). */
  cleared(current: Vs): Vs
}

function rawOf(query: Query): (name: string) => Raw {
  return (name) => {
    const v = query[name]
    if (v === undefined) return undefined
    if (v === null || Array.isArray(v)) return INVALID
    return v === '' ? undefined : (v as string)
  }
}

/** The values a URL gives, and the names it could not read (in the schema's order). */
export function readFilters<Vs>(
  schema: FilterSchema<Vs>,
  query: Query,
  ctx: ReadContext,
): { values: Vs; leftOut: string[] } {
  const raw = rawOf(query)
  // an empty value is no filter (`?search=` reads as nothing), so it is none here either
  const hasFilters = schema.fields.some((f) => f.group === 'filter' && f.names.some((n) => raw(n) !== undefined))
  const values: Record<string, unknown> = {}
  const leftOut: string[] = []
  for (const f of schema.fields) {
    const r = f.read(raw, ctx)
    leftOut.push(...r.leftOut)
    let value = r.value
    // a value the operation would refuse (its contract's limits) is left out and named, never sent
    if (value !== undefined && ctx.limits !== undefined) {
      const limits = ctx.limits
      const part = f.input(value, ctx)
      if (Object.entries(part).some(([k, x]) => !withinLimit(x, limits[k]))) {
        value = undefined
        leftOut.push(...f.names.filter((n) => raw(n) !== undefined && !r.leftOut.includes(n)))
      }
    }
    const v = value ?? f.fallback?.(hasFilters, ctx)
    if (v !== undefined) values[f.id] = v
  }
  return { values: values as Vs, leftOut }
}

/** A written query: the schema's names as strings, every other name kept as it was (repeated or valueless too). */
export type WrittenQuery = Record<string, string | null | (string | null)[]>

/** The query for `values`: every name the schema does not know kept from `query` untouched, then each field's own. */
export function writeFilters<Vs>(schema: FilterSchema<Vs>, values: Vs, query: Query): WrittenQuery {
  const own = new Set(schema.fields.flatMap((f) => f.names))
  const out: WrittenQuery = {}
  for (const [k, v] of Object.entries(query)) {
    if (own.has(k) || v === undefined) continue
    out[k] = typeof v === 'string' || v === null ? v : Array.from(v)
  }
  for (const f of schema.fields) {
    const v = values[f.id]
    if (v !== undefined && v !== null) Object.assign(out, f.write(v))
  }
  return out
}

function inputOf<Vs>(
  schema: FilterSchema<Vs>,
  values: Vs,
  ctx: ReadContext,
  group: 'filter' | 'view',
): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const f of schema.fields) {
    const v = values[f.id]
    if (f.group === group && v !== undefined && v !== null) Object.assign(out, f.input(v, ctx))
  }
  return out
}

/** The operation's flat filter input (what the list and the totals both take). */
export function filterInput<Vs>(schema: FilterSchema<Vs>, values: Vs, ctx: ReadContext): Record<string, unknown> {
  return inputOf(schema, values, ctx, 'filter')
}

/** The view's part of a list's input (the sort). */
export function viewInput<Vs>(schema: FilterSchema<Vs>, values: Vs): Record<string, unknown> {
  // a view field's input never depends on today: reading it here is a bug, so it throws
  const noToday: ReadContext = {
    get today(): CivilDate {
      throw new TypeError('a view field read today')
    },
  }
  return inputOf(schema, values, noToday, 'view')
}

/** One chip: the field it stands for and its words. */
export interface Chip {
  readonly id: string
  readonly text: string
}

/** The chips for `values`, in the schema's order. */
export function chipsOf<Vs>(schema: FilterSchema<Vs>, values: Vs): Chip[] {
  const out: Chip[] = []
  for (const f of schema.fields) {
    const v = values[f.id]
    if (v === undefined || v === null) continue
    const text = f.chip(v)
    if (text !== null) out.push({ id: f.id, text })
  }
  return out
}

/** The fields "+ Filter" offers for `values`: those with a form and no value yet, in the schema's order. */
export function menuFields<Vs>(schema: FilterSchema<Vs>, values: Vs): FilterField<Vs, keyof Vs & string>[] {
  return schema.fields.filter((f) => f.menu !== undefined && (values[f.id] === undefined || values[f.id] === null))
}
