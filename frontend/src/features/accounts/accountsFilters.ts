// The Accounts page's filters and **the one home of the Accounts URL contract** (S0329; A-accounts.md Part A §1
// "Layout" item 2, MR2, MR3; CAP-ACCT-FILTERS), as a schema for `useFilters` (`domain/filters.ts`).
//
// | URL names                    | value                                   | the reads                          |
// |------------------------------|-----------------------------------------|------------------------------------|
// | `period` (all, ytd, mtd, lastMonth, lastQuarter, lastYear, last<N>), else `dateFrom`, `dateTo` | a preset or a range; none: Year to date | `accounts.balances` `as_of`, `period_from` |
// | `search`                     | text                                    | `accounts.list` `text`             |
// | `closed` (`shown` only)      | "Show closed accounts" on               | none (the page hides them)         |
//
// **The period** is the shared PeriodControl's (S0227, S0314) with Transactions' and Activity's names; the page opens
// on Year to date (MR3: "This page opens on Year to date"), which the URL leaves out. A typed range is written as
// `dateFrom` and `dateTo`, an open side left out; a `period` beside dates counts and the dates are named; a date that
// does not read, or a From after the To, is left out and named. The period's end is the as-of day (Finance meaning 1):
// an open To is today, so the balances are always at the end of a day. v0.3's names (`preset`, `startDate`,
// `endDate`, `status`, `type`, `expanded`) are not read (Decisions, S0329).
import type { CivilDate } from '../../domain/brands'
import { parseCivilDate } from '../../domain/brands'
import { compareDates, formatPreset, parsePreset, periodRange, type Period } from '../../domain/dates'
import { INVALID, type FieldRead, type FilterField, type FilterSchema } from '../../domain/filters'

export interface AccountsFilters {
  readonly period: Period
  readonly search?: string | undefined
  readonly from?: undefined
  readonly closed?: true | undefined
}

type Field<K extends keyof AccountsFilters> = FilterField<AccountsFilters, K>

const absent: FieldRead<never> = { leftOut: [] }
const bad = (...names: string[]): FieldRead<never> => ({ leftOut: names })
const ok = <V>(value: V): FieldRead<V> => ({ value, leftOut: [] })

/** The page's period when the URL names none (MR3). */
const DEFAULT_PERIOD: Period = { preset: 'ytd' }

const isDefault = (p: Period): boolean => 'preset' in p && p.preset === 'ytd'

const period: Field<'period'> = {
  id: 'period',
  names: ['period', 'dateFrom', 'dateTo'],
  group: 'filter',
  fallback: () => DEFAULT_PERIOD,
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
    if ('preset' in v) return isDefault(v) ? {} : { period: formatPreset(v.preset) }
    // a range with no side at all is All time (S0314: both boxes empty)
    if (v.range.from === null && v.range.to === null) return { period: 'all' }
    return {
      ...(v.range.from === null ? {} : { dateFrom: v.range.from }),
      ...(v.range.to === null ? {} : { dateTo: v.range.to }),
    }
  },
  chip: () => null,
  input: (v, ctx) => balancesInput(v, ctx.today),
}

const search: Field<'search'> = {
  id: 'search',
  names: ['search'],
  group: 'filter',
  read(raw) {
    const v = raw('search')
    if (v === undefined) return absent
    return v === INVALID ? bad('search') : ok(v)
  },
  write: (v) => ({ search: v }),
  // drawn in the text field, not as a chip
  chip: () => null,
  input: (v) => ({ text: v }),
}

const closed: Field<'closed'> = {
  id: 'closed',
  names: ['closed'],
  group: 'view',
  read(raw) {
    const v = raw('closed')
    if (v === undefined) return absent
    return v === 'shown' ? ok(true as const) : bad('closed')
  },
  write: () => ({ closed: 'shown' }),
  // drawn as the toggle
  chip: () => null,
  input: () => ({}),
}

export const ACCOUNTS_FILTERS: FilterSchema<AccountsFilters> = {
  fields: [period, search, closed],
  // Clear leaves the period and the toggle: it clears the search (the empty states' "Clear")
  cleared: (current) => ({ period: current.period, ...(current.closed === true ? { closed: true } : {}) }),
}

/** `accounts.balances`' input for a period: balances at the end of its last day (an open end: today), Income and
 * Expenses from its first day (none: from the first posting). */
export function balancesInput(p: Period, today: CivilDate): { as_of: CivilDate; period_from?: CivilDate } {
  const r = periodRange(p, today)
  // an open end is today, or the first day when that is later (From 2027-01-01 with no To: that one day)
  const asOf = r.to ?? (r.from !== null && compareDates(r.from, today) > 0 ? r.from : today)
  return r.from === null ? { as_of: asOf } : { as_of: asOf, period_from: r.from }
}
