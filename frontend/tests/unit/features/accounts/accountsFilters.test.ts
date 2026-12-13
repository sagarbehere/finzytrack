// [CAP-ACCT-FILTERS] [CAP-ACCT-PERIOD-BAL] [CAP-ACCT-DRILL] [INV-07] The Accounts page's URL contract and words, pure
// (S0329; A-accounts.md Part A §1 "Layout" item 2, MR3; Finance meaning 1, 2, 15; Flow 1): the period (opens on Year
// to date, left out of the URL), the search and "Show closed accounts"; `accounts.balances`' input (the period's end is
// the as-of day; an open end is today); the header line and its help; the drill to Transactions (the account and its
// sub-accounts; a balance's rows up to the as-of day, a total's over the period).
// Must not pass: the default written into the URL; a balance's drill starting at the period's first day; an
// Income or Expenses drill reaching before the period.
import { describe, expect, it } from 'vitest'

import { parseCivilDate, type CivilDate } from '../../../../src/domain/brands'
import { drillQuery } from '../../../../src/components/app/filters/useDrillLink'
import { readFilters, writeFilters } from '../../../../src/domain/filters'
import { ACCOUNTS_FILTERS, balancesInput } from '../../../../src/features/accounts/accountsFilters'
import type { AccountRow } from '../../../../src/features/accounts/tree'
import { drillOf, headerLine, HELP_TEXT, noOpenMatch } from '../../../../src/features/accounts/words'

function d(s: string): CivilDate {
  const c = parseCivilDate(s)
  if (c === null) throw new TypeError(s)
  return c
}
const today = d('2026-12-11')
const ctx = { today }
const read = (q: Record<string, string>) => readFilters(ACCOUNTS_FILTERS, q, ctx)

describe('[CAP-ACCT-FILTERS] the URL', () => {
  it('opens on Year to date, which the URL leaves out', () => {
    const { values, leftOut } = read({})
    expect(values).toEqual({ period: { preset: 'ytd' } })
    expect(leftOut).toEqual([])
    expect(writeFilters(ACCOUNTS_FILTERS, values, {})).toEqual({})
  })
  it('writes and reads every preset, All time included', () => {
    for (const p of ['all', 'mtd', 'last90', 'lastMonth', 'lastQuarter', 'lastYear', 'last30']) {
      const { values, leftOut } = read({ period: p })
      expect(leftOut, p).toEqual([])
      expect(writeFilters(ACCOUNTS_FILTERS, values, {}), p).toEqual({ period: p })
    }
  })
  it('writes a typed range as dateFrom and dateTo, an open side left out; both empty is All time', () => {
    const range = { period: { range: { from: d('2026-03-01'), to: d('2026-06-30') } } }
    expect(writeFilters(ACCOUNTS_FILTERS, range, {})).toEqual({ dateFrom: '2026-03-01', dateTo: '2026-06-30' })
    expect(read({ dateFrom: '2026-03-01', dateTo: '2026-06-30' }).values).toEqual(range)
    expect(writeFilters(ACCOUNTS_FILTERS, { period: { range: { from: d('2026-03-01'), to: null } } }, {})).toEqual({
      dateFrom: '2026-03-01',
    })
    expect(writeFilters(ACCOUNTS_FILTERS, { period: { range: { from: null, to: null } } }, {})).toEqual({
      period: 'all',
    })
  })
  it('must not pass: a date that does not read, or a From after the To, is left out and named', () => {
    expect(read({ dateFrom: '2026-02-30' })).toEqual({ values: { period: { preset: 'ytd' } }, leftOut: ['dateFrom'] })
    expect(read({ dateFrom: '2026-07-01', dateTo: '2026-06-30' }).leftOut).toEqual(['dateFrom', 'dateTo'])
    expect(read({ period: 'soon' }).leftOut).toEqual(['period'])
  })
  it('keeps the search and "Show closed accounts" (closed=shown); any other value is left out and named', () => {
    const { values } = read({ search: 'bank', closed: 'shown' })
    expect(values).toEqual({ period: { preset: 'ytd' }, search: 'bank', closed: true })
    expect(writeFilters(ACCOUNTS_FILTERS, values, {})).toEqual({ search: 'bank', closed: 'shown' })
    expect(read({ closed: 'yes' }).leftOut).toEqual(['closed'])
  })
  it('Clear empties the search and keeps the period and the toggle', () => {
    const v = { period: { preset: 'mtd' as const }, search: 'x', closed: true as const }
    expect(ACCOUNTS_FILTERS.cleared(v)).toEqual({ period: { preset: 'mtd' }, closed: true })
  })
})

describe('[CAP-ACCT-PERIOD-BAL] the balances’ input (Finance meaning 1, 2)', () => {
  it('a preset: balances at the end of its last day, Income and Expenses from its first', () => {
    expect(balancesInput({ preset: 'ytd' }, today)).toEqual({ as_of: '2026-12-11', period_from: '2026-01-01' })
    expect(balancesInput({ preset: 'all' }, today)).toEqual({ as_of: '2026-12-11' })
    expect(balancesInput({ preset: 'lastMonth' }, today)).toEqual({ as_of: '2026-11-30', period_from: '2026-11-01' })
  })
  it('an open end is today; a From after today with no To is that day', () => {
    expect(balancesInput({ range: { from: d('2026-03-01'), to: null } }, today)).toEqual({
      as_of: '2026-12-11',
      period_from: '2026-03-01',
    })
    expect(balancesInput({ range: { from: null, to: d('2026-06-30') } }, today)).toEqual({ as_of: '2026-06-30' })
    expect(balancesInput({ range: { from: d('2027-01-05'), to: null } }, today)).toEqual({
      as_of: '2027-01-05',
      period_from: '2027-01-05',
    })
  })
})

describe('[CAP-ACCT-PERIOD-BAL] the header line and its help (Q22)', () => {
  it('says the as-of day and the period in words', () => {
    expect(headerLine({ as_of: d('2026-12-11'), period_from: d('2026-01-01') })).toBe(
      'Balances at the end of 2026-12-11 · Income and expenses from 2026-01-01 to 2026-12-11',
    )
    expect(headerLine({ as_of: d('2026-12-11') })).toBe(
      'Balances at the end of 2026-12-11 · Income and expenses up to 2026-12-11',
    )
  })
  it('says why the root totals do not add to zero', () => {
    const help = HELP_TEXT({ as_of: d('2026-12-11'), period_from: d('2026-01-01') }).join(' ')
    expect(help).toContain('The totals do not add to zero')
    expect(help).toContain('Income and Expenses: the total from 2026-01-01 to 2026-12-11')
  })
  it('counts the closed accounts a search found (MR3-11)', () => {
    expect(noOpenMatch(1)).toBe('1 closed account does.')
    expect(noOpenMatch(3)).toBe('3 closed accounts do.')
  })
})

const row = (name: string, basis: AccountRow['basis']): AccountRow => ({
  name,
  segment: name,
  kind: null,
  root: false,
  declared: true,
  openDate: null,
  closeDate: null,
  currencies: null,
  lastLine: null,
  documents: null,
  basis,
  balance: null,
})

describe('[CAP-ACCT-DRILL] [L8.M-6] Show Transactions (Flow 1)', () => {
  const input = { as_of: d('2026-12-11'), period_from: d('2026-01-01') }
  it('a balance: the account and its sub-accounts, every transaction up to the as-of day', () => {
    const link = drillOf(row('Liabilities:Card', 'balance'), input)
    expect(drillQuery(link.filters, link.from)).toEqual({
      account: 'Liabilities:Card',
      dateTo: '2026-12-11',
      from: 'Accounts',
    })
  })
  it('a total over the period: the period’s transactions', () => {
    const link = drillOf(row('Expenses:Food', 'period'), input)
    expect(drillQuery(link.filters, link.from)).toEqual({
      account: 'Expenses:Food',
      dateFrom: '2026-01-01',
      dateTo: '2026-12-11',
      from: 'Accounts',
    })
  })
  it('a total with All time: no first day', () => {
    const link = drillOf(row('Expenses:Food', 'period'), { as_of: d('2026-12-11') })
    expect(drillQuery(link.filters, link.from)).toEqual({
      account: 'Expenses:Food',
      dateTo: '2026-12-11',
      from: 'Accounts',
    })
  })
})
