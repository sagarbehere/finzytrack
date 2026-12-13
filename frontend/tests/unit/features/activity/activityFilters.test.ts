// [CAP-ACT-PAGE] [INV-07] The Activity page's URL contract (S0252; S-U2 Part A "Filter bar", B.2 item 1, B.4): each
// filter's URL names, its op input (`changes.list`'s names), its chip, and what a link that does not read leaves out.
// The period is the shared PeriodControl's, default All, and its days become the trail's instants in the computer's
// zone. Must not pass: a UTC day; All written into the URL; a name equal to a fixed Who choice drawn without the agent mark.
import { describe, expect, it } from 'vitest'

import { parseCivilDate, type CivilDate } from '../../../../src/domain/brands'
import { chipsOf, filterInput, menuFields, readFilters, writeFilters } from '../../../../src/domain/filters'
import {
  activityFilters,
  narrowed,
  reviewedOf,
  reviewedValue,
  whoChoices,
  whoOf,
  type ActivityFilters,
} from '../../../../src/features/activity/activityFilters'

function d(s: string): CivilDate {
  const c = parseCivilDate(s)
  if (c === null) throw new TypeError(s)
  return c
}
const today = d('2026-12-07')
const ctx = { today }
const berlin = activityFilters('Europe/Berlin')
const read = (q: Record<string, string>) => readFilters(berlin, q, ctx)
const input = (v: ActivityFilters) => filterInput(berlin, v, ctx)

describe('the period (the shared presets, default All)', () => {
  it('no period is All: no time bound sent, nothing written', () => {
    const { values, leftOut } = read({})
    expect(values).toEqual({ period: { preset: 'all' } })
    expect(leftOut).toEqual([])
    expect(input(values)).toEqual({})
    expect(writeFilters(berlin, values, {})).toEqual({})
  })
  it('a preset becomes the instants of its days in the computer’s zone', () => {
    const { values } = read({ period: 'mtd' })
    expect(input(values)).toEqual({ since: '2026-11-30T23:00:00Z', until: '2026-12-07T23:00:00Z' })
    expect(writeFilters(berlin, values, {})).toEqual({ period: 'mtd' })
  })
  it('must not pass: a UTC day (east of UTC the day starts the evening before)', () => {
    const kolkata = activityFilters('Asia/Kolkata')
    const { values } = readFilters(kolkata, { period: 'last30' }, ctx)
    expect(filterInput(kolkata, values, ctx)).toEqual({
      since: '2026-11-07T18:30:00Z',
      until: '2026-12-07T18:30:00Z',
    })
  })
  it('every preset of the shared control reads and writes back', () => {
    for (const p of ['ytd', 'mtd', 'last90', 'lastMonth', 'lastQuarter', 'lastYear', 'last30', 'last7']) {
      const { values, leftOut } = read({ period: p })
      expect(leftOut, p).toEqual([])
      expect(writeFilters(berlin, values, {}), p).toEqual({ period: p })
    }
  })
  it('a period that does not read is left out and named', () => {
    expect(read({ period: 'soon' })).toEqual({ values: { period: { preset: 'all' } }, leftOut: ['period'] })
  })
})

// S0314 fix round 1 (verifier V2): the bar's From and To boxes make a range, which this page reads and writes as
// `dateFrom` and `dateTo` (Transactions' names); an open side is a missing name
describe('[CAP-UI-DATE-PRESETS] a typed range (the date boxes)', () => {
  it('a range is written as dateFrom and dateTo and read back; its days become the instants', () => {
    const range: ActivityFilters = { period: { range: { from: d('2026-03-01'), to: d('2026-12-07') } } }
    expect(writeFilters(berlin, range, {})).toEqual({ dateFrom: '2026-03-01', dateTo: '2026-12-07' })
    const back = read({ dateFrom: '2026-03-01', dateTo: '2026-12-07' })
    expect(back).toEqual({ values: range, leftOut: [] })
    expect(input(back.values)).toEqual({ since: '2026-02-28T23:00:00Z', until: '2026-12-07T23:00:00Z' })
  })
  it('an open side is left out of the URL and sends no bound', () => {
    const from: ActivityFilters = { period: { range: { from: d('2026-03-01'), to: null } } }
    expect(writeFilters(berlin, from, {})).toEqual({ dateFrom: '2026-03-01' })
    expect(read({ dateFrom: '2026-03-01' }).values).toEqual(from)
    expect(input(from)).toEqual({ since: '2026-02-28T23:00:00Z' })
    const to: ActivityFilters = { period: { range: { from: null, to: d('2026-06-30') } } }
    expect(writeFilters(berlin, to, {})).toEqual({ dateTo: '2026-06-30' })
    expect(read({ dateTo: '2026-06-30' }).values).toEqual(to)
  })
  it('a preset written replaces dates the URL held', () => {
    expect(writeFilters(berlin, { period: { preset: 'ytd' } }, { dateFrom: '2026-03-01' })).toEqual({ period: 'ytd' })
    expect(writeFilters(berlin, { period: { preset: 'all' } }, { dateTo: '2026-06-30' })).toEqual({})
  })
  it('must not pass: a date that does not read, or a From after the To, is left out and named', () => {
    expect(read({ dateFrom: '2026-02-30' })).toEqual({ values: { period: { preset: 'all' } }, leftOut: ['dateFrom'] })
    expect(read({ dateFrom: '2026-06-01', dateTo: '2026-03-01' })).toEqual({
      values: { period: { preset: 'all' } },
      leftOut: ['dateFrom', 'dateTo'],
    })
    // a period beside dates: the period counts, the dates are named
    expect(read({ period: 'ytd', dateFrom: '2026-03-01' })).toEqual({
      values: { period: { preset: 'ytd' } },
      leftOut: ['dateFrom'],
    })
  })
})

describe('account, Who, Reviewed, flagged and entry', () => {
  it('the account, with its sub-accounts by default (Transactions’ names and words)', () => {
    const { values } = read({ account: 'Expenses:Food' })
    expect(values.account).toEqual({ name: 'Expenses:Food', match: 'subtree' })
    expect(input(values)).toEqual({ account: 'Expenses:Food', account_match: 'subtree' })
    expect(chipsOf(berlin, values).map((c) => c.text)).toEqual(['Account: Expenses:Food (and sub-accounts)'])
    const exact = read({ account: 'Assets:Cash', accountMatch: 'exact' }).values
    expect(input(exact)).toEqual({ account: 'Assets:Cash', account_match: 'exact' })
    expect(writeFilters(berlin, exact, {})).toEqual({ account: 'Assets:Cash', accountMatch: 'exact' })
    expect(read({ accountMatch: 'exact' }).leftOut).toEqual(['accountMatch'])
  })
  it('Who: You and AI Assistant by kind, an agent by its claimed name; drawn by its own field, never a chip', () => {
    expect(input(read({ kind: 'window' }).values)).toEqual({ kind: 'window' })
    expect(input(read({ kind: 'assistant' }).values)).toEqual({ kind: 'assistant' })
    const named = read({ client: 'Claude Desktop' }).values
    expect(input(named)).toEqual({ client: 'Claude Desktop' })
    expect(chipsOf(berlin, named)).toEqual([])
    expect(writeFilters(berlin, named, {})).toEqual({ client: 'Claude Desktop' })
    // a client and a kind: the client is the choice, the kind is left out and named
    expect(read({ client: 'X', kind: 'window' })).toMatchObject({ values: { who: { client: 'X' } }, leftOut: ['kind'] })
    // `agent` is not one of this page's choices
    expect(read({ kind: 'agent' }).leftOut).toEqual(['kind'])
  })
  it('Reviewed: true, false, or All; anything else is left out', () => {
    expect(input(read({ reviewed: 'false' }).values)).toEqual({ reviewed: false })
    expect(input(read({ reviewed: 'true' }).values)).toEqual({ reviewed: true })
    expect(read({ reviewed: 'yes' }).leftOut).toEqual(['reviewed'])
    expect(reviewedOf(reviewedValue(false))).toBe(false)
    expect(reviewedOf(reviewedValue(undefined))).toBeUndefined()
  })
  it('"Breaks a reconciled balance" is "+ Filter"’s, a chip once set; true only', () => {
    const none = read({}).values
    expect(menuFields(berlin, none).map((f) => f.id)).toEqual(['flagged'])
    const { values } = read({ flagged: 'true' })
    expect(input(values)).toEqual({ flagged: true })
    expect(chipsOf(berlin, values).map((c) => c.text)).toEqual(['Breaks a reconciled balance'])
    expect(menuFields(berlin, values)).toEqual([])
    expect(read({ flagged: 'false' }).leftOut).toEqual(['flagged'])
  })
  it('the entry of a link, with its label as the chip; a malformed one is left out', () => {
    const hash = 'ab'.repeat(32)
    const { values } = read({ entry: hash, entryLabel: 'Market Hall, 2026-12-02' })
    expect(input(values)).toEqual({ entry: hash })
    expect(chipsOf(berlin, values).map((c) => c.text)).toEqual(['Transaction: Market Hall, 2026-12-02'])
    expect(chipsOf(berlin, read({ entry: hash }).values).map((c) => c.text)).toEqual(['Transaction: abababab…'])
    expect(read({ entry: 'AB'.repeat(32) }).leftOut).toEqual(['entry'])
    expect(read({ entryLabel: 'x' }).leftOut).toEqual(['entryLabel'])
  })
  it('a filter but the period narrows the list (outside rows show only without one)', () => {
    expect(narrowed(read({ period: 'mtd' }).values)).toBe(false)
    for (const q of [{ account: 'A' }, { kind: 'window' }, { reviewed: 'false' }, { flagged: 'true' }])
      expect(narrowed(read(q).values), JSON.stringify(q)).toBe(true)
  })
  it('Clear filters leaves All and nothing else', () => {
    const { values } = read({ period: 'mtd', client: 'X', reviewed: 'false', flagged: 'true' })
    expect(berlin.cleared(values)).toEqual({ period: { preset: 'all' } })
  })
})

describe('the Who field’s choices (S-U2 T10; the S0251 verifier’s note)', () => {
  it('All, You, AI Assistant, then the names newest first, as the server answers them', () => {
    const w = whoChoices(['Claude Desktop', 'Budget Bot'], 0, undefined)
    expect(w.choices.map((c) => c.label)).toEqual(['All', 'You', 'AI Assistant', 'Claude Desktop', 'Budget Bot'])
    expect(w.value).toBe('all')
    expect(w.note).toBeNull()
  })
  it('[BL-0444] must not pass: a name drawn as a fixed choice: every name carries the agent mark, no fixed choice does', () => {
    const names = ['AI Assistant', 'You', 'AI  Assistant', 'Claude Desktop, saved by You', 'Y0u', 'Toy Outlet']
    const w = whoChoices(names, 0, undefined)
    expect(w.choices.map((c) => [c.label, c.agent === true])).toEqual([
      ['All', false],
      ['You', false],
      ['AI Assistant', false],
      ...names.map((n) => [n, true]),
    ])
    expect(whoOf(w.choices[3]?.value ?? '')).toEqual({ client: 'AI Assistant' })
    expect(whoOf(w.choices[2]?.value ?? '')).toEqual({ kind: 'assistant' })
  })
  it('a name a screen cannot hold is drawn with U+FFFD', () => {
    expect(whoChoices(['\u202eYou'], 0, undefined).choices[3]).toEqual({
      value: 'client:\u202eYou',
      label: '\ufffdYou',
      agent: true,
    })
  })
  it('the chosen name stays offered when the server’s list does not hold it; more names are said', () => {
    const w = whoChoices(['A'], 3, { client: 'Old Agent' })
    expect(w.choices.map((c) => c.label)).toEqual(['All', 'You', 'AI Assistant', 'Old Agent', 'A'])
    expect(w.value).toBe('client:Old Agent')
    expect(w.note).toBe('More names are not listed.')
    expect(whoChoices(null, null, { kind: 'window' }).value).toBe('kind:window')
  })
  it('each choice stands for its value and back', () => {
    for (const who of [undefined, { kind: 'window' as const }, { kind: 'assistant' as const }, { client: 'kind:x' }])
      expect(whoOf(whoChoices([], 0, who).value)).toEqual(who)
  })
})
