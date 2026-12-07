// [CAP-ACT-PAGE] [INV-07] The Activity page's URL contract (S0252; S-U2 Part A "Filter bar", B.2 item 1, B.4): each
// filter's URL names, its op input (`changes.list`'s names), its chip, and what a link that does not read leaves out.
// The period is the shared PeriodControl's, default All, and its days become the trail's instants in the computer's
// zone. Must not pass: a UTC day; All written into the URL; a name equal to a fixed Who choice drawn alike.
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
  it('a period that does not read is left out and named; dates are not this page’s names', () => {
    expect(read({ period: 'soon' })).toEqual({ values: { period: { preset: 'all' } }, leftOut: ['period'] })
    // `dateFrom` is not a name of this page: kept as it is when the URL is written, never read
    const r = read({ dateFrom: '2026-01-01' })
    expect(r.leftOut).toEqual([])
    expect(writeFilters(berlin, r.values, { dateFrom: '2026-01-01' })).toEqual({ dateFrom: '2026-01-01' })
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
  it('must not pass: a name equal to a fixed choice drawn as that choice', () => {
    const w = whoChoices(['AI Assistant', 'You'], 0, undefined)
    const labels = w.choices.map((c) => c.label)
    expect(new Set(labels).size).toBe(labels.length)
    expect(labels).toEqual(['All', 'You', 'AI Assistant', 'AI Assistant (an agent)', 'You (an agent)'])
    expect(whoOf(w.choices[3]?.value ?? '')).toEqual({ client: 'AI Assistant' })
    expect(whoOf(w.choices[2]?.value ?? '')).toEqual({ kind: 'assistant' })
  })
  it('[BL-0441] W3: must not pass: a claimed name that reads as a fixed choice once white space folds, or by case', () => {
    const shown = (s: string) => s.replace(/\s+/g, ' ').trim().toLowerCase()
    const w = whoChoices(['AI  Assistant', 'you', 'Claude Desktop, saved by You', 'Y0u'], 0, undefined)
    const labels = w.choices.map((c) => shown(c.label))
    expect(new Set(labels).size).toBe(labels.length)
    expect(w.choices.map((c) => c.label).slice(3)).toEqual([
      'AI  Assistant (an agent)',
      'you (an agent)',
      'Claude Desktop, saved by You (an agent)',
      'Y0u (an agent)',
    ])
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
