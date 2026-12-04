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

/** What a field reads with. */
export interface ReadContext {
  readonly today: CivilDate
}

/** A field's reading: its value (absent when the URL gives none) and the names it could not read. */
export interface FieldRead<V> {
  readonly value?: V
  readonly leftOut: readonly string[]
}

/** One name's text: undefined when absent or empty; `invalid` when repeated or valueless. */
export type Raw = string | undefined | typeof INVALID
export const INVALID: unique symbol = Symbol('invalid')

/** One input of a "+ Filter" form. */
export interface MenuInput {
  readonly key: string
  readonly label: string
  /** `choice`: one of `choices` (radio buttons); `text`: a text box. */
  readonly kind: 'text' | 'choice'
  readonly choices?: readonly { readonly value: string; readonly label: string }[]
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
  const hasFilters = schema.fields.some((f) => f.group === 'filter' && f.names.some((n) => query[n] !== undefined))
  const values: Record<string, unknown> = {}
  const leftOut: string[] = []
  for (const f of schema.fields) {
    const r = f.read(raw, ctx)
    leftOut.push(...r.leftOut)
    const v = r.value ?? f.fallback?.(hasFilters, ctx)
    if (v !== undefined) values[f.id] = v
  }
  return { values: values as Vs, leftOut }
}

/** The query for `values`: every name the schema does not know kept from `query`, then each field's own names. */
export function writeFilters<Vs>(schema: FilterSchema<Vs>, values: Vs, query: Query): Record<string, string> {
  const own = new Set(schema.fields.flatMap((f) => f.names))
  const out: Record<string, string> = {}
  for (const [k, v] of Object.entries(query)) if (!own.has(k) && typeof v === 'string') out[k] = v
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
