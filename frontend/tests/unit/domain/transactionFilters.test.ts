// [CAP-TXN-QUERY] [CAP-TXN-DEEPLINK] The Transactions URL contract (S0227; A-transactions.md Part B, B.1.3 SQ6, B.1.6,
// B.1.16 Q1; inventory 7.13-7.31): every URL name read, written back and turned into the op's flat input; a value that
// does not read is left out and named; parameters the schema does not know are kept. The rule that keeps a filter from
// selecting a different set than the bar shows: for every field, its chip (or its period or text) is drawn exactly
// when its part of the input is sent, and the input is the same function of the URL as the bar.
// Must not pass: an invalid date, `dateFrom` after `dateTo`, a negative or exponent amount, `unbalanced=false` sent,
// a value read that the input then lacks, a chip without its input.
import { describe, expect, it } from 'vitest'

import { queryLimitsOf } from '../../../src/api/limits'
import { parseCivilDate, type CivilDate } from '../../../src/domain/brands'
import {
  chipsOf,
  filterInput,
  menuFields,
  readFilters,
  viewInput,
  writeFilters,
  type Query,
} from '../../../src/domain/filters'
import { TRANSACTION_FILTERS as S, type TxnFilters } from '../../../src/domain/transactionFilters'

function d(s: string): CivilDate {
  const c = parseCivilDate(s)
  if (c === null) throw new TypeError(s)
  return c
}
const today = d('2026-12-05')
const ctx = { today }
const read = (q: Query) => readFilters(S, q, ctx)
const input = (q: Query) => filterInput(S, read(q).values, ctx)

describe('reading a link (7.30, B.1.16)', () => {
  it('opens on the last 90 days when the URL has no filter (7.29)', () => {
    const r = read({})
    expect(r.leftOut).toEqual([])
    expect(r.values.period).toEqual({ preset: { days: 90 } })
    expect(input({})).toEqual({ date_from: '2026-09-07', date_to: '2026-12-05' })
    // a URL with only a view parameter, or one the schema does not know, has no filter either
    expect(read({ sort: 'amount', blocks: '50' }).values.period).toEqual({ preset: { days: 90 } })
  })
  it('a link with filters but no dates: no lower bound, up to today (v0.3: a missing dateTo is today)', () => {
    expect(input({ search: 'rent' })).toEqual({ text: 'rent', date_to: '2026-12-05' })
    expect(input({ dateFrom: '2026-01-01' })).toEqual({ date_from: '2026-01-01', date_to: '2026-12-05' })
    expect(input({ dateTo: '2025-12-31' })).toEqual({ date_to: '2025-12-31' })
  })
  it('every v0.3 name keeps its meaning', () => {
    expect(
      input({
        dateFrom: '2026-01-01',
        dateTo: '2026-03-31',
        search: 'Market',
        payeeContains: 'hall',
        narrationContains: 'shop',
        accountContains: 'food',
        tagsContain: 'trip',
        linksContain: 'inv',
        currency: 'EUR',
        flag: '!',
        accountType: 'Expenses',
        amountGreaterThan: '50',
        amountLessThan: '200.50',
      }),
    ).toEqual({
      date_from: '2026-01-01',
      date_to: '2026-03-31',
      text: 'Market',
      payee_contains: 'hall',
      narration_contains: 'shop',
      account_contains: 'food',
      tags_contain: 'trip',
      links_contain: 'inv',
      currency: 'EUR',
      flag: '!',
      account_kind: 'Expenses',
      amount_min: '50',
      amount_max: '200.50',
    })
  })
  it('v0.4’s names', () => {
    expect(
      input({
        period: 'all',
        account: 'Expenses:Food',
        tag: 'household',
        link: '^inv-12',
        meta: 'store=north=east',
        docs: 'at_least',
        docsCount: '2',
        unbalanced: 'true',
      }),
    ).toEqual({
      account: 'Expenses:Food',
      account_match: 'subtree',
      tag: 'household',
      link: 'inv-12',
      meta_key: 'store',
      meta_value: 'north=east',
      docs: 'at_least',
      docs_count: 2,
      unbalanced: true,
    })
    expect(input({ period: 'all', account: 'Assets:Bank', accountMatch: 'exact' })).toEqual({
      account: 'Assets:Bank',
      account_match: 'exact',
    })
    expect(input({ period: 'all', tag: '#household' })).toEqual({ tag: 'household' })
    expect(input({ period: 'all', docs: 'without' })).toEqual({ docs: 'without' })
  })
  it('the period presets give their dates against today', () => {
    // year and month to date end today, as v0.3 (owner, 2026-12-05: "Up to today, as v0.3 (Recommended)")
    expect(input({ period: 'mtd' })).toEqual({ date_from: '2026-12-01', date_to: '2026-12-05' })
    expect(input({ period: 'ytd' })).toEqual({ date_from: '2026-01-01', date_to: '2026-12-05' })
    expect(input({ period: 'last7' })).toEqual({ date_from: '2026-11-29', date_to: '2026-12-05' })
    expect(input({ period: 'all' })).toEqual({})
  })
  it('year and quarter become the period, met with the dates (7.23; v0.3 combined them with AND)', () => {
    expect(input({ year: '2024' })).toEqual({ date_from: '2024-01-01', date_to: '2024-12-31' })
    expect(input({ year: '2024', quarter: '2' })).toEqual({ date_from: '2024-04-01', date_to: '2024-06-30' })
    expect(input({ year: '2024', dateFrom: '2024-05-10' })).toEqual({ date_from: '2024-05-10', date_to: '2024-12-31' })
  })
  it('V-year: a link to the current year or quarter ends today, as v0.3 (a missing dateTo is today, then AND)', () => {
    expect(input({ year: '2026' })).toEqual({ date_from: '2026-01-01', date_to: '2026-12-05' })
    expect(input({ year: '2026', quarter: '4' })).toEqual({ date_from: '2026-10-01', date_to: '2026-12-05' })
    // must not pass: the current year runs to 31 December
    expect(input({ year: '2026' })).not.toHaveProperty('date_to', '2026-12-31')
    // a link's own end still bounds it
    expect(input({ year: '2026', dateTo: '2026-12-31' })).toEqual({ date_from: '2026-01-01', date_to: '2026-12-31' })
  })
  it('a view parameter is no filter: sort and from never reach the input', () => {
    expect(input({ period: 'all', sort: 'amount', dir: 'asc', from: 'Spending · Rent' })).toEqual({})
    const v = read({ period: 'all', sort: 'amount', dir: 'asc', from: 'Spending · Rent' }).values
    expect(viewInput(S, v)).toEqual({ sort: 'amount', direction: 'asc' })
    expect(viewInput(S, read({}).values)).toEqual({ sort: 'date', direction: 'desc' })
    expect(v.from).toBe('Spending · Rent')
  })
})

describe('a value that does not read is left out and named (D19, B.1.12)', () => {
  const bad: [Query, string[]][] = [
    [{ dateFrom: '2026-02-30' }, ['dateFrom']],
    [{ dateFrom: '20260101' }, ['dateFrom']],
    [{ dateTo: 'today' }, ['dateTo']],
    [{ dateFrom: '2026-05-01', dateTo: '2026-04-01' }, ['dateFrom', 'dateTo']],
    [{ amountGreaterThan: '-5' }, ['amountGreaterThan']],
    [{ amountGreaterThan: '1e3' }, ['amountGreaterThan']],
    [{ amountLessThan: '1,000.00' }, ['amountLessThan']],
    [{ amountLessThan: 'abc' }, ['amountLessThan']],
    [{ flag: '**' }, ['flag']],
    [{ flag: ' ' }, ['flag']],
    [{ accountMatch: 'below' }, ['accountMatch']],
    [{ accountMatch: 'exact' }, ['accountMatch']], // no account to match
    [{ unbalanced: 'false' }, ['unbalanced']],
    [{ unbalanced: '1' }, ['unbalanced']],
    [{ meta: 'store' }, ['meta']],
    [{ meta: '=north' }, ['meta']],
    [{ meta: 'store=' }, ['meta']],
    [{ docs: 'some' }, ['docs']],
    [{ docs: 'at_least' }, ['docs', 'docsCount']],
    [{ docs: 'at_most', docsCount: '-1' }, ['docs', 'docsCount']],
    [{ docs: 'at_most', docsCount: '1.5' }, ['docs', 'docsCount']],
    [{ docs: 'with', docsCount: '2' }, ['docsCount']],
    [{ docsCount: '2' }, ['docsCount']],
    [{ year: '1999' }, ['year']],
    [{ year: '2024', quarter: '5' }, ['quarter']],
    [{ quarter: '2' }, ['quarter']], // v0.3: that quarter of every year, which a date range cannot say
    [{ year: '2024', dateFrom: '2025-01-01' }, ['year']],
    // V-toast: a quarter that misses the dates with its year is named too
    [{ year: '2024', quarter: '2', dateFrom: '2025-01-01' }, ['year', 'quarter']],
    [{ period: 'year' }, ['period']],
    [{ period: 'mtd', dateFrom: '2026-01-01', year: '2024' }, ['dateFrom', 'year']],
    [{ sort: 'narration' }, ['sort']],
    [{ dir: 'up' }, ['dir']],
    [{ tag: ['a', 'b'] }, ['tag']], // one tag at a time (shared-layer §5)
    [{ search: [null] }, ['search']],
  ]
  for (const [q, names] of bad)
    it(`${JSON.stringify(q)} leaves out ${names.join(', ')}`, () => {
      const r = read(q)
      expect(r.leftOut).toEqual(names)
      // must not pass: a value left out still reaches the input
      const sent = filterInput(S, r.values, ctx)
      const keysOf: Record<string, string[]> = {
        amountGreaterThan: ['amount_min'],
        amountLessThan: ['amount_max'],
        flag: ['flag'],
        unbalanced: ['unbalanced'],
        meta: ['meta_key', 'meta_value'],
        docs: ['docs'],
        docsCount: ['docs_count'],
        accountMatch: ['account_match'],
        tag: ['tag'],
        search: ['text'],
      }
      for (const name of names) for (const k of keysOf[name] ?? []) expect(sent, k).not.toHaveProperty(k)
    })
  it('the left-out dates fall back to the rules above, never to a guess', () => {
    expect(input({ dateFrom: '2026-02-30', search: 'x' })).toEqual({ text: 'x', date_to: '2026-12-05' })
    // a period wins over dates, which are named
    expect(input({ period: 'mtd', dateFrom: '2026-01-01' })).toEqual({
      date_from: '2026-12-01',
      date_to: '2026-12-05',
    })
  })
  it('an empty value is no filter and no complaint', () => {
    const r = read({ search: '', tag: '', currency: '', period: 'all' })
    expect(r.leftOut).toEqual([])
    expect(filterInput(S, r.values, ctx)).toEqual({})
  })
  it('V-empty: ?search= alone opens like the empty URL (the last 90 days), not "until today"', () => {
    expect(input({ search: '' })).toEqual(input({}))
    expect(read({ search: '', blocks: '9' }).values.period).toEqual({ preset: { days: 90 } })
  })
  it('must not pass: unbalanced=false is sent (BL-0397: true or nothing)', () => {
    expect(input({ unbalanced: 'false', period: 'all' })).toEqual({})
    expect(input({ unbalanced: 'true', period: 'all' })).toEqual({ unbalanced: true })
  })
})

describe('writing the URL', () => {
  it('a link read and written back is canonical: dates explicit, year and quarter gone, unknown names kept', () => {
    const q = { search: 'rent', year: '2024', quarter: '1', blocks: '50', theme: 'dark' }
    const out = writeFilters(S, read(q).values, q)
    expect(out).toEqual({
      dateFrom: '2024-01-01',
      dateTo: '2024-03-31',
      search: 'rent',
      blocks: '50',
      theme: 'dark',
    })
    // a missing dateTo is written as the today it stood for
    expect(writeFilters(S, read({ dateFrom: '2026-01-01' }).values, {})).toEqual({
      dateFrom: '2026-01-01',
      dateTo: '2026-12-05',
    })
  })
  it('round trips: what is written reads back to the same values and the same input', () => {
    const links: Query[] = [
      {},
      { period: 'all' },
      { period: 'last30', flag: '*' },
      { period: 'lastQuarter', account: 'Expenses', accountMatch: 'exact', currency: 'USD' },
      { dateFrom: '2026-01-01', dateTo: '2026-02-01', amountGreaterThan: '0.5' },
      { period: 'all', meta: 'k=v', docs: 'at_most', docsCount: '0', unbalanced: 'true', sort: 'payee', dir: 'asc' },
      { period: 'ytd', tag: 'trip', link: 'inv', from: 'Net worth · Assets', accountType: 'Assets' },
      { dateFrom: '2026-01-01', dateTo: 'open', currency: 'EUR' },
      { period: 'all', payeeContains: '50%_off', narrationContains: 'a', tagsContain: 'b', linksContain: 'c' },
    ]
    for (const q of links) {
      const v = read(q).values
      const w = writeFilters(S, v, {})
      const again = read(w)
      expect(again.leftOut, JSON.stringify(q)).toEqual([])
      expect(again.values, JSON.stringify(q)).toEqual(v)
      expect(writeFilters(S, again.values, {}), JSON.stringify(q)).toEqual(w)
    }
  })
  it('a preset is written as its name, so a bookmark stays rolling', () => {
    const v: TxnFilters = { ...read({}).values, period: { preset: 'mtd' } }
    expect(writeFilters(S, v, {})).toEqual({ period: 'mtd' })
    expect(writeFilters(S, { ...v, period: { preset: { days: 90 } } }, {})).toEqual({ period: 'last90' })
  })
  it('the default sort is not written; another is', () => {
    const v = read({ period: 'all' }).values
    expect(writeFilters(S, v, {})).toEqual({ period: 'all' })
    expect(writeFilters(S, { ...v, sort: { key: 'amount' as const, direction: 'asc' as const } }, {})).toEqual({
      period: 'all',
      sort: 'amount',
      dir: 'asc',
    })
  })
  it('V-unknown: a repeated or valueless parameter the schema does not know is kept untouched', () => {
    const q: Query = { period: 'all', pin: ['a', 'b'], bare: null }
    expect(writeFilters(S, read(q).values, q)).toEqual({ period: 'all', pin: ['a', 'b'], bare: null })
  })
  it('V-drill: a range with an open end is written as one and reads back open; no bound at all is All', () => {
    const open = { ...read({}).values, period: { range: { from: d('2026-01-01'), to: null } } }
    const w = writeFilters(S, open, {})
    expect(w).toEqual({ dateFrom: '2026-01-01', dateTo: 'open' })
    expect(filterInput(S, read(w).values, ctx)).toEqual({ date_from: '2026-01-01' })
    const none = { ...read({}).values, period: { range: { from: null, to: null } } }
    expect(writeFilters(S, none, {})).toEqual({ period: 'all' })
  })
  it('the schema’s own names are always rewritten from the values, never kept from the old query', () => {
    expect(writeFilters(S, read({ period: 'all' }).values, { tag: 'old', year: '2020', search: 'x' })).toEqual({
      period: 'all',
    })
  })
})

describe('what the bar shows is what the read sends', () => {
  const links: Query[] = [
    { period: 'all', search: 'x' },
    { period: 'all', account: 'Expenses' },
    { period: 'all', account: 'Assets:Bank', accountMatch: 'exact' },
    { period: 'all', accountContains: 'food' },
    { period: 'all', payeeContains: 'p' },
    { period: 'all', narrationContains: 'n' },
    { period: 'all', tagsContain: 't' },
    { period: 'all', linksContain: 'l' },
    { period: 'all', tag: 'household' },
    { period: 'all', link: 'inv-12' },
    { period: 'all', flag: '*' },
    { period: 'all', flag: '!' },
    { period: 'all', flag: 'P' },
    { period: 'all', accountType: 'Assets' },
    { period: 'all', currency: 'EUR' },
    { period: 'all', amountGreaterThan: '50.00' },
    { period: 'all', amountLessThan: '200' },
    { period: 'all', amountGreaterThan: '50.00', amountLessThan: '200' },
    { period: 'all', docs: 'with' },
    { period: 'all', docs: 'without' },
    { period: 'all', docs: 'at_least', docsCount: '2' },
    { period: 'all', docs: 'at_most', docsCount: '1' },
    { period: 'all', meta: 'store=north' },
    { period: 'all', unbalanced: 'true' },
    { period: 'all', from: 'Spending · Groceries' },
  ]
  it('each filter has exactly its chip, and the input carries exactly that filter (verifier V9: pair by pair)', () => {
    const pairs: [Query, string | null, Record<string, unknown>][] = [
      [{ search: 'x' }, null, { text: 'x' }],
      [
        { account: 'Expenses' },
        'Account: Expenses (and sub-accounts)',
        { account: 'Expenses', account_match: 'subtree' },
      ],
      [
        { account: 'Assets:Bank', accountMatch: 'exact' },
        'Account: Assets:Bank',
        { account: 'Assets:Bank', account_match: 'exact' },
      ],
      [{ accountContains: 'food' }, 'Account contains “food”', { account_contains: 'food' }],
      [{ payeeContains: 'p' }, 'Payee contains “p”', { payee_contains: 'p' }],
      [{ narrationContains: 'n' }, 'Narration contains “n”', { narration_contains: 'n' }],
      [{ tagsContain: 't' }, 'Tags contain “t”', { tags_contain: 't' }],
      [{ linksContain: 'l' }, 'Links contain “l”', { links_contain: 'l' }],
      [{ tag: 'household' }, 'Tag #household', { tag: 'household' }],
      [{ link: 'inv-12' }, 'Link ^inv-12', { link: 'inv-12' }],
      [{ flag: '*' }, 'Flag * Cleared', { flag: '*' }],
      [{ flag: '!' }, 'Flag ! Pending', { flag: '!' }],
      [{ flag: 'P' }, 'Flag P', { flag: 'P' }],
      [{ accountType: 'Assets' }, 'Account type: Assets', { account_kind: 'Assets' }],
      [{ currency: 'EUR' }, 'Currency EUR', { currency: 'EUR' }],
      [{ amountGreaterThan: '50.00' }, 'Amount > 50.00 (either sign)', { amount_min: '50.00' }],
      [{ amountLessThan: '200' }, 'Amount < 200 (either sign)', { amount_max: '200' }],
      [
        { amountGreaterThan: '50.00', amountLessThan: '200' },
        'Amount > 50.00 and < 200 (either sign)',
        { amount_min: '50.00', amount_max: '200' },
      ],
      [{ docs: 'with' }, 'With documents', { docs: 'with' }],
      [{ docs: 'without' }, 'Without documents', { docs: 'without' }],
      [{ docs: 'at_least', docsCount: '2' }, 'At least 2 documents', { docs: 'at_least', docs_count: 2 }],
      [{ docs: 'at_most', docsCount: '1' }, 'At most 1 document', { docs: 'at_most', docs_count: 1 }],
      [{ meta: 'store=north' }, 'Metadata store = north', { meta_key: 'store', meta_value: 'north' }],
      [{ unbalanced: 'true' }, 'Unbalanced only', { unbalanced: true }],
      [{ from: 'Spending · Groceries' }, 'From: Spending · Groceries', {}],
    ]
    for (const [q, chip, sent] of pairs) {
      const v = read({ period: 'all', ...q }).values
      expect(
        chipsOf(S, v).map((c) => c.text),
        JSON.stringify(q),
      ).toEqual(chip === null ? [] : [chip])
      expect(filterInput(S, v, ctx), JSON.stringify(q)).toEqual(sent)
    }
    expect(pairs.map(([q]) => ({ period: 'all', ...q }))).toEqual(links)
  })
  it('must not pass: with every chip removed, nothing is sent but the period', () => {
    for (const q of links) {
      let v = read(q).values
      for (const c of chipsOf(S, v)) v = { ...v, [c.id]: undefined }
      v = { ...v, search: undefined }
      expect(filterInput(S, v, ctx), JSON.stringify(q)).toEqual({})
    }
  })
  it('a contains-filter or account type from a link shows as a removable chip (B.1.16)', () => {
    const chips = chipsOf(S, read({ accountContains: 'food', accountType: 'Assets' }).values)
    expect(chips.map((c) => c.id)).toEqual(['accountContains', 'accountType'])
  })
  it('user text in a chip is kept as text', () => {
    const chips = chipsOf(S, read({ period: 'all', payeeContains: '<b>x</b>' }).values)
    expect(chips[0]?.text).toBe('Payee contains “<b>x</b>”')
  })
})

describe('"+ Filter": the forms (B.1.6)', () => {
  const field = (id: string) => {
    const f = S.fields.find((x) => x.id === id)
    if (f?.menu === undefined) throw new TypeError(id)
    return f.menu
  }
  it('offers each form field with no value yet, in the schema’s order; never the period, text, account or links-only ones', () => {
    const v = read({ period: 'all', tag: 'trip' }).values
    expect(menuFields(S, v).map((f) => f.id)).toEqual([
      'link',
      'flag',
      'accountType',
      'currency',
      'amount',
      'docs',
      'meta',
      'unbalanced',
    ])
  })
  it('builds each value, and what it builds is shown and sent', () => {
    const built: [string, Record<string, string>, string, Record<string, unknown>][] = [
      ['amount', { min: '50', max: '' }, 'Amount > 50 (either sign)', { amount_min: '50' }],
      ['amount', { min: '', max: '12.50' }, 'Amount < 12.50 (either sign)', { amount_max: '12.50' }],
      ['tag', { value: '#trip' }, 'Tag #trip', { tag: 'trip' }],
      ['link', { value: ' ^inv-1 ' }, 'Link ^inv-1', { link: 'inv-1' }],
      ['currency', { value: 'USD' }, 'Currency USD', { currency: 'USD' }],
      ['flag', { flag: '!' }, 'Flag ! Pending', { flag: '!' }],
      ['docs', { mode: 'without' }, 'Without documents', { docs: 'without' }],
      ['docs', { mode: 'at_most', count: '3' }, 'At most 3 documents', { docs: 'at_most', docs_count: 3 }],
      ['meta', { key: 'store', value: 'north' }, 'Metadata store = north', { meta_key: 'store', meta_value: 'north' }],
      ['unbalanced', {}, 'Unbalanced only', { unbalanced: true }],
      ['accountType', { kind: 'Kind X' }, 'Account type: Kind X', { account_kind: 'Kind X' }],
    ]
    for (const [id, texts, chip, sent] of built) {
      const r = field(id).build(texts)
      if (!('value' in r)) throw new TypeError(`${id}: ${r.error}`)
      const v = { ...read({ period: 'all' }).values, [id]: r.value }
      expect(
        chipsOf(S, v).map((c) => c.text),
        id,
      ).toEqual([chip])
      expect(filterInput(S, v, ctx), id).toEqual(sent)
      // and the URL it writes reads back the same
      expect(read(writeFilters(S, v, {}) as Query).values, id).toEqual(v)
    }
  })
  it('"Account type" (S0241): one choice the page gives (the ledger’s kinds); the schema lists none (ADR-0024)', () => {
    const menu = field('accountType')
    expect(menu.label).toBe('Account type')
    expect(menu.inputs).toEqual([{ key: 'kind', label: 'Account type', kind: 'choice', pageChoices: true }])
    expect(menu.build({})).toEqual({ error: 'Choose an account type.' })
  })
  it('must not pass: a form that does not read gives a value', () => {
    const refused: [string, Record<string, string>][] = [
      ['amount', { min: '', max: '' }],
      ['amount', { min: '-5', max: '' }],
      ['amount', { min: '5', max: '1e3' }],
      ['amount', { min: '1,000', max: '' }],
      ['tag', { value: '  ' }],
      ['tag', { value: '#' }],
      ['currency', { value: '' }],
      ['flag', { flag: '' }],
      ['flag', { flag: 'P' }],
      ['docs', {}],
      ['docs', { mode: 'at_least', count: '' }],
      ['docs', { mode: 'at_least', count: '-1' }],
      ['meta', { key: 'store', value: '' }],
      ['meta', { key: 'a=b', value: 'c' }],
      ['accountType', { kind: '' }],
      ['accountType', {}],
    ]
    for (const [id, texts] of refused)
      expect(field(id).build(texts), `${id} ${JSON.stringify(texts)}`).toHaveProperty('error')
  })
})

describe('V-limits: a value the operation refuses is left out and named (B.1.12), with the contract’s limits', () => {
  const limited = (q: Query) =>
    readFilters(S, q, { today, limits: queryLimitsOf('/api/w/{ws}/ops/transactions.totals') })
  it('a 501-character search, a 1001-character account and a 31-digit amount are left out, not sent', () => {
    expect(limited({ period: 'all', search: 'x'.repeat(501) }).leftOut).toEqual(['search'])
    expect(limited({ period: 'all', account: 'A'.repeat(1001) }).leftOut).toEqual(['account'])
    const r = limited({ period: 'all', amountGreaterThan: '1'.repeat(31) })
    expect(r.leftOut).toEqual(['amountGreaterThan'])
    expect(filterInput(S, r.values, ctx)).toEqual({})
  })
  it('the limits count characters as the server does: 500 emoji are within, 501 are not', () => {
    expect(limited({ period: 'all', search: '😀'.repeat(500) }).leftOut).toEqual([])
    expect(limited({ period: 'all', search: '😀'.repeat(501) }).leftOut).toEqual(['search'])
  })
  it('values within the limits are kept: 500 characters, 30 digits', () => {
    const r = limited({ period: 'all', search: 'x'.repeat(500), amountLessThan: '9'.repeat(30) })
    expect(r.leftOut).toEqual([])
    expect(filterInput(S, r.values, ctx)).toEqual({ text: 'x'.repeat(500), amount_max: '9'.repeat(30) })
  })
})
