// A dashboard's choices in its address (S2538; B-boards "URL", [UX4-D3], [UX4-D5]): `?tab=year-summary&year=2026`, and
// a card's own choice under the card's id, `&expenses-pivot-table.currency=INR`. Only what the person chose is written:
// a default stays out, so a bookmark of "Current year" follows the calendar. Values are text, which the run reads by
// each parameter's type. A card's id has no point, so the first point ends it; a dashboard's parameter whose name has
// one, or is `tab`, is written after a point of its own (`.tab=…`), so the address is never read two ways.
import type { Recipe } from './recipe'

export type Query = Readonly<Record<string, string>>
/** An address as the router gives it. */
type RawQuery = Readonly<Record<string, unknown>>

type Values = ReadonlyMap<string, string>

export interface Choices {
  readonly params: Values
  /** Each card's own choices, by the card's id. */
  readonly cards: ReadonlyMap<string, Values>
}

const TAB = 'tab'
/** The longest value the run takes (`RunInput`; a test holds them equal): a longer one would refuse the whole run. */
export const MAX_VALUE = 1000
const first = (v: unknown): unknown => (Array.isArray(v) ? (v as readonly unknown[])[0] : v)

/** The address's texts: of a name given twice, the first. */
export function plainQuery(raw: RawQuery): Query {
  return Object.fromEntries(
    Object.entries(raw).flatMap(([k, v]) => {
      const one = first(v)
      return typeof one === 'string' ? [[k, one] as const] : []
    }),
  )
}

/** The dashboard an address names, or null. */
export const tabOf = (query: Query): string | null => query[TAB] ?? null
/** The address's choices, without the dashboard. */
export const withoutTab = (query: Query): Query => Object.fromEntries(Object.entries(query).filter(([k]) => k !== TAB))
export const withTab = (id: string, query: Query): Query => ({ ...query, [TAB]: id })

const nameOf = (param: string) => (param === TAB || param.includes('.') ? `.${param}` : param)

/** The choices of `query` that the recipe declares; any other name, and a value no run takes, is left out. */
export function readChoices(query: Query, recipe: Recipe): Choices {
  const given = new Map(Object.entries(query))
  const values = (names: readonly string[], key: (name: string) => string) =>
    new Map(
      names.flatMap((name) => {
        const v = given.get(key(name))
        return v === undefined || Array.from(v).length > MAX_VALUE ? [] : [[name, v] as const]
      }),
    )
  const cards = recipe.cards.flatMap((card) => {
    const id = card.id
    if (id === null) return []
    const own = values(
      card.params.map((p) => p.name),
      (name) => `${id}.${name}`,
    )
    return own.size === 0 ? [] : [[id, own] as const]
  })
  return {
    params: values(
      recipe.params.map((p) => p.name),
      nameOf,
    ),
    cards: new Map(cards),
  }
}

export function writeChoices(choices: Choices): Query {
  return Object.fromEntries([
    ...[...choices.params].map(([name, v]) => [nameOf(name), v] as const),
    ...[...choices.cards].flatMap(([id, own]) => [...own].map(([name, v]) => [`${id}.${name}`, v] as const)),
  ])
}

/** The two addresses say the same. */
export function sameQuery(a: Query, b: Query): boolean {
  const names = Object.keys(a)
  return names.length === Object.keys(b).length && names.every((k) => Object.hasOwn(b, k) && a[k] === b[k])
}

/** `values` with each of `changes` set, or taken out when null. */
function changed(values: Values, changes: ReadonlyMap<string, string | null>): Values {
  const out = new Map(values)
  for (const [name, v] of changes) {
    if (v === null) out.delete(name)
    else out.set(name, v)
  }
  return out
}

/** The choices after the header's `changes` (null: back to the default). A card that follows a changed parameter loses
 * its own choice of it ([UX4-D5]: "Every time the header currency is set, it should cascade to all cards"). */
export function chooseParams(choices: Choices, recipe: Recipe, changes: ReadonlyMap<string, string | null>): Choices {
  const cards = new Map<string, Values>()
  for (const [id, own] of choices.cards) {
    const card = recipe.cards.find((c) => c.id === id)
    const kept = new Map(
      [...own].filter(([name]) => !(changes.has(name) && card?.params.some((p) => p.name === name && p.inherits))),
    )
    if (kept.size > 0) cards.set(id, kept)
  }
  return { params: changed(choices.params, changes), cards }
}

/** The choices after card `id`'s own choice of `name` (null: back to the dashboard's). */
export function chooseForCard(choices: Choices, id: string, name: string, value: string | null): Choices {
  const own = changed(choices.cards.get(id) ?? new Map<string, string>(), new Map([[name, value]]))
  const cards = new Map([...choices.cards].filter(([other]) => other !== id))
  if (own.size > 0) cards.set(id, own)
  return { params: choices.params, cards }
}
