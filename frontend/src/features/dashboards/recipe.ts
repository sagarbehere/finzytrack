// What the page's frame reads of a dashboard's recipe (S2538, BB1a; B-core B.1): its parameters, its period and its
// cards' places. The backend checks a recipe; here every value is read as what it says it is or as nothing, so a broken
// file never stops the page (S2524). A card no area places is not shown (B.1). Nothing is taken from a name: the
// period's parameters are the recipe's `period`, and the Currency is the one whose choices are `currencies`.
export interface RecipeParam {
  readonly name: string
  readonly label: string
  readonly type: 'select' | 'date' | 'number' | 'boolean'
  /** The generator of its default (`currentYear`), or null. */
  readonly generator: string | null
  /** The source of its choices (`years`, `currencies`), or null. */
  readonly source: string | null
  readonly hidden: boolean
  /** A card's parameter that follows the dashboard's of its name. */
  readonly inherits: boolean
  readonly showWhen: { readonly param: string; readonly equals: string } | null
  readonly min: string | null
  readonly max: string | null
  readonly minParam: string | null
  readonly maxParam: string | null
}

export interface RecipeCard {
  /** Null for a card whose id cannot be read: the run answers such cards without one too. */
  readonly id: string | null
  readonly title: string
  readonly params: readonly RecipeParam[]
}

export interface Recipe {
  readonly params: readonly RecipeParam[]
  /** The parameters that make a year or a month; null for another period, or none: only these step with ‹ ›. */
  readonly period: { readonly year: string; readonly month: string | null } | null
  readonly cards: readonly RecipeCard[]
}

type Fields = Readonly<Record<string, unknown>>
const fields = (v: unknown): Fields =>
  typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Fields) : Object.freeze({})
const list = (v: unknown): readonly unknown[] => (Array.isArray(v) ? v : [])
const text = (v: unknown): string | null => (typeof v === 'string' && v !== '' ? v : null)
/** A scalar as an address writes it. */
const scalar = (v: unknown): string | null =>
  typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean' ? String(v) : null

const TYPES = ['select', 'date', 'number', 'boolean'] as const

function param(v: unknown): RecipeParam | null {
  const p = fields(v)
  const name = text(p['name'])
  const type = TYPES.find((t) => t === p['type'])
  if (name === null || type === undefined) return null
  const when = fields(p['showWhen'])
  const on = text(when['param'])
  const equals = scalar(when['equals'])
  return {
    name,
    label: text(p['label']) ?? name,
    type,
    generator: text(fields(p['default'])['$gen']),
    source: text(p['optionsFrom']),
    hidden: p['hidden'] === true,
    inherits: p['inherits'] === true,
    showWhen: on === null || equals === null ? null : { param: on, equals },
    min: scalar(p['min']),
    max: scalar(p['max']),
    minParam: text(p['minParam']),
    maxParam: text(p['maxParam']),
  }
}
const params = (v: unknown): readonly RecipeParam[] =>
  list(v).flatMap((one) => {
    const read = param(one)
    return read === null ? [] : [read]
  })

/** The recipe of a document `dashboards.get` gave, or null when it is not one. */
export function readRecipe(document: string | null): Recipe | null {
  if (document === null) return null
  let parsed: unknown
  try {
    parsed = JSON.parse(document)
  } catch {
    return null
  }
  const d = fields(parsed)
  if (!Array.isArray(d['widgets'])) return null
  const own = params(d['params'])
  const period = fields(d['period'])
  const year = text(period['year'])
  const month = text(period['month'])
  const declared = (name: string) => own.some((p) => p.name === name)
  return {
    params: own,
    period: year !== null && declared(year) && (month === null || declared(month)) ? { year, month } : null,
    cards: list(d['widgets']).flatMap((w) => {
      const card = fields(w)
      const id = text(card['id'])
      if (id !== null && text(card['area']) === null) return []
      return [{ id, title: text(card['title']) ?? id ?? 'A card without a name', params: params(card['params']) }]
    }),
  }
}
