// What the header's controls show and do (S2538; B-boards "Header", [UX-A9], [UX4-D3], [UX4-D4], [MR2-6]), pure. A
// value comes from the address when the person chose it, else from what a run said its default is; the choices and
// today are the run's too, never the browser's (INV-07). While a new run goes on the last answer's lists stay, so a
// control never leaves under the person's hand; no figure is taken from an older answer.
import type { DashboardRun } from '../../api/schemas'
import type { Recipe, RecipeParam } from './recipe'

/** A default as a run told it: its value (null: it has none), and its generator's words (`Current year`). */
interface Default {
  readonly value: string | null
  readonly label: string | null
  readonly generator: string | null
}

/** What the runs of this visit have said of the dashboard's parameters. */
export interface Told {
  /** The newest answer, whatever it was asked: its lists and its today. */
  readonly last: DashboardRun | null
  readonly defaults: ReadonlyMap<string, Default>
}
export const NOTHING_TOLD: Told = { last: null, defaults: new Map() }

const written = (v: string | number | boolean | null): string | null => (v === null ? null : String(v))

/** `told` after `answer` to a run asked with the values `given`: a parameter not given, or whose value did not fit,
 * shows its default. */
export function hear(told: Told, answer: DashboardRun, given: ReadonlyMap<string, string>): Told {
  const defaults = new Map(told.defaults)
  for (const p of answer.params)
    if (!given.has(p.name) || p.rejected)
      defaults.set(p.name, {
        value: written(p.value),
        label: p.generated?.label ?? null,
        generator: p.generated?.gen ?? null,
      })
  return { last: answer, defaults }
}

/** `told` with the defaults of `answer`, to a question that gave no value at all; what is shown stays. */
export const hearDefaults = (told: Told, answer: DashboardRun): Told => ({
  last: told.last,
  defaults: hear(told, answer, new Map()).defaults,
})

/** A day's year and month, as `2026` and `12`. */
function partsOf(day: string): { readonly year: number; readonly month: number } {
  return { year: Number(day.slice(0, 4)), month: Number(day.slice(5, 7)) }
}

/** What today makes of a generator, by the newest answer's day; null for one that is no matter of the calendar. */
function byToday(generator: string | null, told: Told): string | null {
  if (told.last === null) return null
  const today = partsOf(told.last.today)
  if (generator === 'currentYear') return String(today.year)
  return generator === 'currentMonth' ? String(today.month) : null
}

function defaultOf(name: string, told: Told): Default | undefined {
  const known = told.defaults.get(name)
  if (known === undefined) return undefined
  const value = byToday(known.generator, told)
  return value === null ? known : { ...known, value }
}

/** Whether `param`'s default has to be asked for: another value was chosen from the start, and today does not say. */
export const defaultUnknown = (param: RecipeParam, told: Told): boolean =>
  param.type === 'select' &&
  param.generator !== null &&
  told.last !== null &&
  !told.defaults.has(param.name) &&
  byToday(param.generator, told) === null

export interface Choice {
  /** The value it writes in the address; null: none, so the default is followed again. */
  readonly value: string | null
  readonly label: string
}

/** The words of a default no run of this visit has shown (another value was chosen from the start): the backend's own
 * (`app.recipes.core.params.LABELS`; a test holds them equal). */
const WORDS: Readonly<Record<string, string>> = {
  currentYear: 'Current year',
  currentMonth: 'Current month',
}
export const GENERATOR_WORDS = WORDS
const CHOOSE = 'Choose…'

/** The choices `run` lists for the one of `params` named `name`; null when it has no list. */
function listIn(run: DashboardRun | null, params: DashboardRun['params'], name: string): readonly Choice[] | null {
  const at = params.find((p) => p.name === name)?.options
  if (at === undefined || at === null) return null
  return (run?.option_lists[at]?.options ?? []).map((o) => ({ value: String(o.value), label: o.label }))
}
/** A parameter's choices as the last run listed them; null when it has no list. */
const listed = (name: string, told: Told) => listIn(told.last, told.last?.params ?? [], name)

/** A card's choices of its parameter `name` as `run` listed them. */
export const listedFor = (run: DashboardRun | null, card: string | null, name: string): readonly Choice[] =>
  listIn(run, run?.widgets.find((w) => w.id === card)?.params ?? [], name) ?? []

export const valueOf = (name: string, given: ReadonlyMap<string, string>, told: Told): string | null =>
  given.get(name) ?? defaultOf(name, told)?.value ?? null

const labelOf = (name: string, value: string, told: Told): string =>
  listed(name, told)?.find((c) => c.value === value)?.label ?? value

/** The default's line in the list: `Current year (2026)`; null when the parameter has no generator, when the ledger
 * gives it no value (no default currency), and while no run has said it. */
function defaultChoice(param: RecipeParam, told: Told): Choice | null {
  if (param.generator === null) return null
  const known = defaultOf(param.name, told)
  const value = known === undefined ? byToday(param.generator, told) : known.value
  if (value === null) return null
  const words = Object.hasOwn(WORDS, param.generator) ? WORDS[param.generator] : undefined
  return { value: null, label: `${known?.label ?? words ?? 'Default'} (${labelOf(param.name, value, told)})` }
}

/** What a choice's closed control says. */
export function shownText(param: RecipeParam, given: ReadonlyMap<string, string>, told: Told): string {
  const chosen = given.get(param.name)
  if (chosen !== undefined) return labelOf(param.name, chosen, told)
  const fallback = defaultChoice(param, told)
  if (fallback !== null) return fallback.label
  const value = defaultOf(param.name, told)?.value
  if (value === undefined) return told.last === null ? '' : CHOOSE
  return value === null ? CHOOSE : labelOf(param.name, value, told)
}

/** A parameter's list, its default first; values outside its bounds are left out. */
export function choicesOf(param: RecipeParam, given: ReadonlyMap<string, string>, told: Told): readonly Choice[] {
  const first = defaultChoice(param, told)
  const values = (listed(param.name, told) ?? []).filter((c) => inBounds(param, c.value ?? '', given, told))
  return first === null ? values : [first, ...values]
}

export function boundsOf(
  param: RecipeParam,
  given: ReadonlyMap<string, string>,
  told: Told,
): { readonly min: string | null; readonly max: string | null } {
  return {
    min: (param.minParam === null ? null : valueOf(param.minParam, given, told)) ?? param.min,
    max: (param.maxParam === null ? null : valueOf(param.maxParam, given, told)) ?? param.max,
  }
}

/** Whether `value` lies within the parameter's bounds: days by the calendar, anything else as numbers; a value that is
 * no number has none. */
export function inBounds(param: RecipeParam, value: string, given: ReadonlyMap<string, string>, told: Told): boolean {
  const { min, max } = boundsOf(param, given, told)
  if (param.type === 'date') return (min === null || value >= min) && (max === null || value <= max)
  const n = Number(value)
  const below = min !== null && n < Number(min)
  const above = max !== null && n > Number(max)
  return !below && !above
}

/** The controls the header draws, in the one order of every dashboard (the owner, 2026-12-20: "Any dates/years/months/
 * days first, then currency pickers."): a hidden one, and one whose condition does not hold, are left out. */
export function drawnParams(recipe: Recipe, given: ReadonlyMap<string, string>, told: Told): readonly RecipeParam[] {
  const periodNames = [recipe.period?.year, recipe.period?.month]
  const rank = (p: RecipeParam) =>
    p.type === 'date' || p.source === 'years' || periodNames.includes(p.name) ? 0 : p.source === 'currencies' ? 2 : 1
  return recipe.params
    .filter((p) => !p.hidden && (p.showWhen === null || valueOf(p.showWhen.param, given, told) === p.showWhen.equals))
    .map((p, i) => ({ p, i }))
    .sort((a, b) => rank(a.p) - rank(b.p) || a.i - b.i)
    .map(({ p }) => p)
}

// --- ‹ and › -----------------------------------------------------------------------------------------------------------
interface Period {
  readonly year: number
  readonly month: number | null
}

const whole = (v: string | null): number | null => {
  const n = v === null || v.trim() === '' ? Number.NaN : Number(v)
  return Number.isSafeInteger(n) ? n : null
}

function shownPeriod(recipe: Recipe, given: ReadonlyMap<string, string>, told: Told): Period | null {
  if (recipe.period === null) return null
  const year = whole(valueOf(recipe.period.year, given, told))
  if (year === null) return null
  if (recipe.period.month === null) return { year, month: null }
  const month = whole(valueOf(recipe.period.month, given, told))
  return month === null || month < 1 || month > 12 ? null : { year, month }
}

function stepped({ year, month }: Period, by: 1 | -1): Period {
  if (month === null) return { year: year + by, month }
  const next = month + by
  if (next < 1) return { year: year - 1, month: 12 }
  if (next > 12) return { year: year + 1, month: 1 }
  return { year, month: next }
}

/** The choices that step the period by one, or null where there is no further one: the Year list's ends. Both the year
 * and the month are written, so a bookmark keeps them; a step that lands on today's period writes neither where its
 * default is the current one, so the tab follows the calendar again ([UX4-D3]). */
export function stepOf(
  recipe: Recipe,
  given: ReadonlyMap<string, string>,
  told: Told,
  by: 1 | -1,
): ReadonlyMap<string, string | null> | null {
  const from = shownPeriod(recipe, given, told)
  const period = recipe.period
  if (from === null || period === null || told.last === null) return null
  const to = stepped(from, by)
  const years = (listed(period.year, told) ?? []).flatMap((c) => whole(c.value) ?? [])
  if (years.length > 0 && (to.year < Math.min(...years) || to.year > Math.max(...years))) return null
  const today = partsOf(told.last.today)
  const isToday = to.year === today.year && (to.month === null || to.month === today.month)
  const follows = (name: string, generator: string) =>
    isToday && recipe.params.some((p) => p.name === name && p.generator === generator)
  const changes = new Map<string, string | null>([
    [period.year, follows(period.year, 'currentYear') ? null : String(to.year)],
  ])
  if (period.month !== null) changes.set(period.month, follows(period.month, 'currentMonth') ? null : String(to.month))
  return changes
}
