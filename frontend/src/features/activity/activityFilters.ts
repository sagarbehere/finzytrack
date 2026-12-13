// The Activity page's filters and **the one home of the Activity URL contract** (S0252; S-U2 Part A "Filter bar", B.2
// item 1, B.4 `activityFilters.ts`), as a schema for `useFilters` (`domain/filters.ts`). The op input names are
// `changes.list`'s (S0240, S0250, S0251).
//
// | URL names                    | value                                   | op input                         |
// |------------------------------|-----------------------------------------|----------------------------------|
// | `period` (all, ytd, mtd, lastMonth, lastQuarter, lastYear, last<N>), else `dateFrom`, `dateTo` | a preset or a range; none: All | `since`, `until` (instants) |
// | `account`, `accountMatch`    | an account and its match (Transactions' names and words) | `account`, `account_match` |
// | `kind` (window, assistant)   | Who: You, AI Assistant                  | `kind`                           |
// | `client`                     | Who: a claimed name                     | `client`                         |
// | `reviewed` (true, false)     | Reviewed, Not reviewed                  | `reviewed`                       |
// | `flagged` (true only)        | Breaks a reconciled balance ("+ Filter") | `flagged: true`                 |
// | `entry` (64 hex), `entryLabel` | one transaction (Show in Activity's link, U2-6) | `entry`                  |
//
// **The period** is the shared PeriodControl's (S0227), with exactly its presets (owner, 2026-12-06: "Any such filters
// should be consistent across the application"); the default is All (the trail keeps at most 1,000 changes), which the
// URL leaves out. Its days are turned into the trail's instants in the computer's time zone (`rangeInstants`): `since`
// at the first day's start, `until` at the start of the day after the last. **A typed range** (the bar's From and To
// boxes, S0314; fix round 1, verifier V2) is written as `dateFrom` and `dateTo` (Transactions' names), an open side
// left out; read back the same way. A `period` beside dates counts and the dates are named; a date that does not read,
// or a From after the To, is left out and named. **Who** is one choice: a `client` with a `kind` beside it leaves the `kind` out (named);
// `kind=agent` is not a choice here (left out and named). Every value that does not read is left out and named.
import { parseCivilDate, type CivilDate } from '../../domain/brands'
import { compareDates, formatPreset, parsePreset, periodRange, rangeInstants, type Period } from '../../domain/dates'
import { INVALID, type FieldRead, type FilterField, type FilterSchema, type MenuChoice } from '../../domain/filters'
import { ASSISTANT, claimedName, YOU } from './rows'

/** Who made the change: the window ("You") or the assistant by kind, or a name an agent claimed. */
export type Who = { readonly kind: 'window' | 'assistant' } | { readonly client: string }

export interface ActivityFilters {
  readonly period: Period
  readonly search?: undefined
  readonly from?: undefined
  readonly account?: { readonly name: string; readonly match: 'exact' | 'subtree' } | undefined
  readonly who?: Who | undefined
  readonly reviewed?: boolean | undefined
  readonly flagged?: true | undefined
  readonly entry?: { readonly hash: string; readonly label: string | null } | undefined
}

type Field<K extends keyof ActivityFilters> = FilterField<ActivityFilters, K>

const absent: FieldRead<never> = { leftOut: [] }
const bad = (...names: string[]): FieldRead<never> => ({ leftOut: names })
const ok = <V>(value: V): FieldRead<V> => ({ value, leftOut: [] })

const ALL: Period = { preset: 'all' }

function periodField(timeZone: string): Field<'period'> {
  return {
    id: 'period',
    names: ['period', 'dateFrom', 'dateTo'],
    group: 'filter',
    fallback: () => ALL,
    read(raw) {
      const given = ['dateFrom', 'dateTo'].filter((n) => raw(n) !== undefined)
      const p = raw('period')
      if (p !== undefined) {
        const preset = p === INVALID ? null : parsePreset(p)
        return preset === null ? bad('period', ...given) : { value: { preset }, leftOut: given }
      }
      if (given.length === 0) return absent
      const date = (n: string): CivilDate | null | undefined => {
        const v = raw(n)
        return v === undefined ? undefined : v === INVALID ? null : parseCivilDate(v)
      }
      const from = date('dateFrom')
      const to = date('dateTo')
      const leftOut = [...(from === null ? ['dateFrom'] : []), ...(to === null ? ['dateTo'] : [])]
      if (leftOut.length > 0) return bad(...leftOut)
      if (from != null && to != null && compareDates(from, to) > 0) return bad('dateFrom', 'dateTo')
      return ok({ range: { from: from ?? null, to: to ?? null } })
    },
    write: (v) => {
      if ('preset' in v) return v.preset === 'all' ? {} : { period: formatPreset(v.preset) }
      return {
        ...(v.range.from === null ? {} : { dateFrom: v.range.from }),
        ...(v.range.to === null ? {} : { dateTo: v.range.to }),
      }
    },
    chip: () => null,
    input(v, ctx) {
      const { since, until } = rangeInstants(periodRange(v, ctx.today), timeZone)
      return { ...(since === null ? {} : { since }), ...(until === null ? {} : { until }) }
    },
  }
}

// The same URL names, words and default (sub-accounts) as Transactions' account filter (`domain/transactionFilters.ts`)
const account: Field<'account'> = {
  id: 'account',
  names: ['account', 'accountMatch'],
  group: 'filter',
  read(raw) {
    const name = raw('account')
    const m = raw('accountMatch')
    const match = m === undefined ? 'subtree' : m === 'exact' || m === 'subtree' ? m : null
    if (name === undefined) return m === undefined ? absent : bad('accountMatch')
    if (name === INVALID) return bad('account', ...(m === undefined ? [] : ['accountMatch']))
    if (match === null) return { value: { name, match: 'subtree' }, leftOut: ['accountMatch'] }
    return ok({ name, match })
  },
  write: (v) => (v.match === 'subtree' ? { account: v.name } : { account: v.name, accountMatch: 'exact' }),
  chip: (v) => `Account: ${v.name}${v.match === 'subtree' ? ' (and sub-accounts)' : ''}`,
  input: (v) => ({ account: v.name, account_match: v.match }),
}

const who: Field<'who'> = {
  id: 'who',
  names: ['kind', 'client'],
  group: 'filter',
  read(raw) {
    const kind = raw('kind')
    const client = raw('client')
    if (client === INVALID) return bad('client', ...(kind === undefined ? [] : ['kind']))
    if (client !== undefined) return { value: { client }, leftOut: kind === undefined ? [] : ['kind'] }
    if (kind === undefined) return absent
    return kind === 'window' || kind === 'assistant' ? ok({ kind }) : bad('kind')
  },
  write: (v) => ('client' in v ? { client: v.client } : { kind: v.kind }),
  // drawn by its own field (Who ▾), not as a chip
  chip: () => null,
  input: (v) => ('client' in v ? { client: v.client } : { kind: v.kind }),
}

const reviewed: Field<'reviewed'> = {
  id: 'reviewed',
  names: ['reviewed'],
  group: 'filter',
  read(raw) {
    const v = raw('reviewed')
    if (v === undefined) return absent
    return v === 'true' ? ok(true) : v === 'false' ? ok(false) : bad('reviewed')
  },
  write: (v) => ({ reviewed: v ? 'true' : 'false' }),
  chip: () => null,
  input: (v) => ({ reviewed: v }),
}

const flagged: Field<'flagged'> = {
  id: 'flagged',
  names: ['flagged'],
  group: 'filter',
  read(raw) {
    const v = raw('flagged')
    if (v === undefined) return absent
    return v === 'true' ? ok(true as const) : bad('flagged')
  },
  write: () => ({ flagged: 'true' }),
  chip: () => 'Breaks a reconciled balance',
  input: () => ({ flagged: true }),
  menu: { label: 'Breaks a reconciled balance', inputs: [], build: () => ({ value: true as const }) },
}

const ENTRY = /^[0-9a-f]{64}$/
const entry: Field<'entry'> = {
  id: 'entry',
  names: ['entry', 'entryLabel'],
  group: 'filter',
  read(raw) {
    const hash = raw('entry')
    const label = raw('entryLabel')
    if (hash === undefined) return label === undefined ? absent : bad('entryLabel')
    if (hash === INVALID || !ENTRY.test(hash)) return bad('entry', ...(label === undefined ? [] : ['entryLabel']))
    if (label === INVALID) return { value: { hash, label: null }, leftOut: ['entryLabel'] }
    return ok({ hash, label: label ?? null })
  },
  write: (v) => (v.label === null ? { entry: v.hash } : { entry: v.hash, entryLabel: v.label }),
  chip: (v) => `Transaction: ${v.label ?? `${v.hash.slice(0, 8)}…`}`,
  input: (v) => ({ entry: v.hash }),
}

/** The Activity page's schema; its period's days are turned into instants in `timeZone` (the computer's). */
export function activityFilters(timeZone: string): FilterSchema<ActivityFilters> {
  return {
    fields: [periodField(timeZone), account, who, reviewed, flagged, entry],
    cleared: () => ({ period: ALL }),
  }
}

/** Whether a filter other than the period is set: outside rows are listed only without one (S-U2 Part A). */
export function narrowed(v: ActivityFilters): boolean {
  return (
    v.account !== undefined ||
    v.who !== undefined ||
    v.reviewed !== undefined ||
    v.flagged !== undefined ||
    v.entry !== undefined
  )
}

// --- The Who and Reviewed fields' choices ---------------------------------------------------------------------------
const WHO_ALL = 'all'
const whoValue = (w: Who | undefined): string =>
  w === undefined ? WHO_ALL : 'client' in w ? `client:${w.client}` : `kind:${w.kind}`

/** The Who field's choices (S-U2 Part A "Filter bar", T10): All, You, AI Assistant, then the names Activity holds,
 * newest first (`changes.list`'s first page: `clients`), each drawn as the Who column draws it (`claimedName`) and
 * with the agent mark (S0269, BL-0444: so no name is ever drawn as a fixed choice); the chosen name stays offered when
 * the list does not hold it. `note` says when there are more names than the server lists. */
export function whoChoices(
  clients: readonly string[] | null,
  more: number | null,
  chosen: Who | undefined,
): { choices: MenuChoice[]; value: string; note: string | null } {
  const names = [...(clients ?? [])]
  if (chosen !== undefined && 'client' in chosen && !names.includes(chosen.client)) names.unshift(chosen.client)
  return {
    choices: [
      { value: WHO_ALL, label: 'All' },
      { value: 'kind:window', label: YOU },
      { value: 'kind:assistant', label: ASSISTANT },
      ...names.map((n) => ({ value: `client:${n}`, label: claimedName(n), agent: true })),
    ],
    value: whoValue(chosen),
    note: more !== null && more > 0 ? 'More names are not listed.' : null,
  }
}

/** The Who value a choice stands for (undefined: All). */
export function whoOf(value: string): Who | undefined {
  if (value === 'kind:window') return { kind: 'window' }
  if (value === 'kind:assistant') return { kind: 'assistant' }
  if (value.startsWith('client:')) return { client: value.slice('client:'.length) }
  return undefined
}

export const REVIEWED_CHOICES: readonly MenuChoice[] = [
  { value: 'all', label: 'All' },
  { value: 'false', label: 'Not reviewed' },
  { value: 'true', label: 'Reviewed' },
]
export const reviewedValue = (r: boolean | undefined): string => (r === undefined ? 'all' : String(r))
export const reviewedOf = (value: string): boolean | undefined =>
  value === 'true' ? true : value === 'false' ? false : undefined
