// The Transactions page's filters and **the one home of the Transactions URL contract** (S0227; A-transactions.md
// Part B, B.1.3 SQ6, B.1.6, B.1.16; CAP-TXN-QUERY: "the URL parameter names stay as a public contract for recipe
// links"; CAP-TXN-DEEPLINK). The page (lane A) and every drill-down link (lane B, `useDrillLink`) build on it, so a link
// and the page never disagree. The op input names are `transactions.list` / `transactions.totals`' (S0231, S0234).
//
// | URL names                                          | value                         | op input                     |
// |----------------------------------------------------|-------------------------------|------------------------------|
// | `period` (all, year, month, lastMonth, lastQuarter, lastYear, last<N>), else `dateFrom`, `dateTo`, `year`, `quarter` | a preset or a range | `date_from`, `date_to` |
// | `search`                                           | text                          | `text`                       |
// | `account`, `accountMatch` (exact, subtree)          | an account and its match      | `account`, `account_match`   |
// | `accountContains`, `payeeContains`, `narrationContains`, `tagsContain`, `linksContain` (v0.3's) | text | `*_contain(s)` |
// | `tag`, `link`                                       | one tag or link (`#`/`^` optional) | `tag`, `link`           |
// | `flag`                                              | one character                 | `flag`                       |
// | `accountType`                                       | a kind, as the server names it | `account_kind`              |
// | `currency`                                          | a commodity                   | `currency`                   |
// | `amountGreaterThan`, `amountLessThan`               | plain non-negative decimals   | `amount_min`, `amount_max`   |
// | `docs` (with, without, at_least, at_most), `docsCount` | the documents rule         | `docs`, `docs_count`         |
// | `meta` (`key=value`)                                | a metadata key and value      | `meta_key`, `meta_value`     |
// | `unbalanced` (`true` only)                          | true                          | `unbalanced: true`           |
// | `sort` (date, amount, payee), `dir` (asc, desc)     | the list's order (view)       | `sort`, `direction` (list only) |
// | `from`                                              | the drill-down's label (view) | none                         |
//
// **The period** (agent, S0227): `period` names a preset (`all`, `ytd`, `mtd`, `lastMonth`, `lastQuarter`,
// `lastYear`, `last<N>`) and is resolved against today when read, so "All" is not the empty URL (which opens on the
// last 90 days, v0.3's 7.29) and a "Last 90 days" bookmark stays rolling. With no `period`: `dateFrom` as given (none:
// no lower bound), `dateTo` as given, `open` for no end, or today when missing (v0.3's `applyInitialFilters`,
// CAP-TXN-DEEPLINK); `year` (2000-2100, v0.3's 7.23) and `quarter` (1-4) are met with those dates, so a link to the
// current year ends today as in v0.3 (owner, 2026-12-05: "Up to today, as v0.3 (Recommended)"). A `period` leaves
// out the dates, year and quarter beside it (named); year and quarter that miss the dates are both named. `quarter`
// without `year` is left out: v0.3 matched that quarter of every year, which a date range cannot say. Writing is
// canonical: a preset writes `period`, a range writes its dates (today filled in, `dateTo=open` for no end, `period=all`
// for no bound at all), `year` and `quarter` are never written.
// Words: v0.3's "* Cleared", "! Pending" (7.21; Part A: one wording for flags); the amount filter is strict (7.18), so
// its chip says ">" and "<". User text (a label, a payee) stays text; the page draws it as text.
import { parseCivilDate, type CivilDate } from './brands'
import {
  compareDates,
  formatPreset,
  intersectRanges,
  parsePreset,
  periodRange,
  yearQuarterRange,
  type DateRange,
  type Period,
} from './dates'
import { INVALID, type FieldRead, type FilterField, type FilterSchema, type Raw } from './filters'
import { parseMoney, type Money } from './money'

type AccountMatch = 'exact' | 'subtree'
type SortKey = 'date' | 'amount' | 'payee'
type SortDirection = 'asc' | 'desc'
type Docs = { readonly mode: 'with' | 'without' } | { readonly mode: 'at_least' | 'at_most'; readonly count: number }

export interface TxnFilters {
  readonly from?: string | undefined
  readonly period: Period
  readonly search?: string | undefined
  readonly account?: { readonly name: string; readonly match: AccountMatch } | undefined
  readonly accountContains?: string | undefined
  readonly payeeContains?: string | undefined
  readonly narrationContains?: string | undefined
  readonly tagsContain?: string | undefined
  readonly linksContain?: string | undefined
  readonly tag?: string | undefined
  readonly link?: string | undefined
  readonly flag?: string | undefined
  readonly accountType?: string | undefined
  readonly currency?: string | undefined
  readonly amount?: { readonly min: Money | null; readonly max: Money | null } | undefined
  readonly docs?: Docs | undefined
  readonly meta?: { readonly key: string; readonly value: string } | undefined
  readonly unbalanced?: true | undefined
  readonly sort: { readonly key: SortKey; readonly direction: SortDirection }
}

/** The period the page opens on when the URL has no filter (v0.3's 7.29). */
const DEFAULT_PERIOD: Period = { preset: { days: 90 } }
export const DEFAULT_SORT = { key: 'date', direction: 'desc' } as const

type Field<K extends keyof TxnFilters> = FilterField<TxnFilters, K>

const absent: FieldRead<never> = { leftOut: [] }
const bad = (...names: string[]): FieldRead<never> => ({ leftOut: names })
const ok = <V>(value: V): FieldRead<V> => ({ value, leftOut: [] })

function date(raw: Raw): CivilDate | null | undefined {
  if (raw === undefined) return undefined
  return raw === INVALID ? null : parseCivilDate(raw)
}

function wholeNumber(raw: string, min: number, max: number): number | null {
  if (!/^[0-9]{1,6}$/.test(raw)) return null
  const n = Number(raw)
  return n >= min && n <= max ? n : null
}

const PERIOD_NAMES = ['period', 'dateFrom', 'dateTo', 'year', 'quarter']
/** `dateTo`'s word for a range with no end (S0227 fix round 1, verifier V1). */
const OPEN_END = 'open'
const period: Field<'period'> = {
  id: 'period',
  names: PERIOD_NAMES,
  group: 'filter',
  // a link with filters but no dates: up to today (v0.3); a URL with no filter at all: the last 90 days (7.29)
  fallback: (hasFilters, ctx) => (hasFilters ? { range: { from: null, to: ctx.today } } : DEFAULT_PERIOD),
  read(raw, ctx) {
    const given = ['dateFrom', 'dateTo', 'year', 'quarter'].filter((n) => raw(n) !== undefined)
    const p = raw('period')
    if (p !== undefined) {
      const preset = p === INVALID ? null : parsePreset(p)
      if (preset === null) return bad('period', ...given)
      return { value: { preset }, leftOut: given }
    }
    const leftOut: string[] = []
    let from = date(raw('dateFrom'))
    // `dateTo=open`: no end (a drill link's figure summed with no upper bound); missing: today (v0.3)
    const rawTo = raw('dateTo')
    const open = rawTo === OPEN_END
    let to = open ? undefined : date(rawTo)
    if (from === null) leftOut.push('dateFrom')
    if (to === null) leftOut.push('dateTo')
    if (from && to && compareDates(from, to) > 0) {
      leftOut.push('dateFrom', 'dateTo')
      from = undefined
      to = undefined
    }
    let range: DateRange = { from: from ?? null, to: open ? null : (to ?? ctx.today) }
    const y = raw('year')
    const q = raw('quarter')
    const year = y === undefined ? undefined : y === INVALID ? null : wholeNumber(y, 2000, 2100)
    const quarter = q === undefined ? undefined : q === INVALID ? null : wholeNumber(q, 1, 4)
    if (year === null) leftOut.push('year')
    if (quarter === null || (quarter !== undefined && !year)) leftOut.push('quarter')
    if (year) {
      const yq = yearQuarterRange(year, quarter ? (quarter as 1 | 2 | 3 | 4) : null)
      // met with the link's own dates, a missing dateTo being today: so `year=2026` ends today, as in v0.3
      // (owner, 2026-12-05: "Up to today, as v0.3 (Recommended)")
      const met = intersectRanges(range, yq)
      if (met === null) leftOut.push('year', ...(quarter ? ['quarter'] : []))
      else range = met
    }
    leftOut.sort((a, b) => PERIOD_NAMES.indexOf(a) - PERIOD_NAMES.indexOf(b))
    const names = [...new Set(leftOut)]
    if (from === undefined && to === undefined && !open && !year && given.length === 0) return absent
    return { value: { range }, leftOut: names }
  },
  write: (v) => {
    if ('preset' in v) return { period: formatPreset(v.preset) }
    // a range with no bound at all is All; an open end is written as such, so it never reads back as today
    if (v.range.from === null && v.range.to === null) return { period: formatPreset('all') }
    return {
      ...(v.range.from === null ? {} : { dateFrom: v.range.from }),
      dateTo: v.range.to ?? OPEN_END,
    }
  },
  chip: () => null,
  input: (v, ctx) => {
    const r = periodRange(v, ctx.today)
    return { ...(r.from === null ? {} : { date_from: r.from }), ...(r.to === null ? {} : { date_to: r.to }) }
  },
}

/** A field of one text value (a filter's text, `name` in the URL, `key` in the op's input). */
function text<K extends keyof TxnFilters>(
  id: K,
  key: string,
  chip: ((v: string) => string) | null,
  clean: (v: string) => string | null = (v) => v,
  menu?: { label: string; placeholder: string; error: string },
): Field<K> {
  return {
    ...(menu === undefined
      ? {}
      : {
          menu: {
            label: menu.label,
            inputs: [{ key: 'value', label: menu.label, kind: 'text' as const, placeholder: menu.placeholder }],
            build: (t: Readonly<Record<string, string>>) => {
              const typed = (t['value'] ?? '').trim()
              const c = typed === '' ? null : clean(typed)
              return c === null || c === '' ? { error: menu.error } : { value: c as NonNullable<TxnFilters[K]> }
            },
          },
        }),
    id,
    names: [id],
    group: 'filter',
    read(raw) {
      const v = raw(id)
      if (v === undefined) return absent
      const c = v === INVALID ? null : clean(v)
      return c === null ? bad(id) : (ok(c) as FieldRead<NonNullable<TxnFilters[K]>>)
    },
    write: (v) => ({ [id]: v as string }),
    chip: (v) => (chip === null ? null : chip(v as string)),
    input: (v) => ({ [key]: v }),
  }
}

const quoted = (what: string) => (v: string) => `${what} “${v}”`
const stripOnce = (mark: string) => (v: string) => {
  const s = v.startsWith(mark) ? v.slice(mark.length) : v
  return s === '' ? null : s
}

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

const FLAG_WORDS: Readonly<Record<string, string>> = { '*': 'Cleared', '!': 'Pending' }
/** v0.3's two choices (7.21), offered by "+ Filter"; a link may name any other flag. */
const FLAG_CHOICES = Object.entries(FLAG_WORDS).map(([flag, word]) => ({ flag, label: `${flag} ${word}` }))

const flag: Field<'flag'> = {
  ...text(
    'flag',
    'flag',
    (v) => `Flag ${v}${FLAG_WORDS[v] === undefined ? '' : ` ${FLAG_WORDS[v]}`}`,
    (v) => (/^\S$/u.test(v) ? v : null),
  ),
  menu: {
    label: 'Flag',
    inputs: [
      {
        key: 'flag',
        label: 'Flag',
        kind: 'choice',
        choices: FLAG_CHOICES.map((c) => ({ value: c.flag, label: c.label })),
      },
    ],
    build: (t) => {
      const f = t['flag'] ?? ''
      return FLAG_WORDS[f] === undefined ? { error: 'Choose a flag.' } : { value: f }
    },
  },
}

/** A plain non-negative decimal (the filter compares absolute amounts, 7.18), or null. */
function parseAmountBound(raw: string): Money | null {
  const m = parseMoney(raw)
  return m === null || m.startsWith('-') ? null : m
}

const amount: Field<'amount'> = {
  id: 'amount',
  names: ['amountGreaterThan', 'amountLessThan'],
  group: 'filter',
  read(raw) {
    const leftOut: string[] = []
    const bound = (name: string): Money | null => {
      const r = raw(name)
      if (r === undefined) return null
      const m = r === INVALID ? null : parseAmountBound(r)
      if (m === null) leftOut.push(name)
      return m
    }
    const min = bound('amountGreaterThan')
    const max = bound('amountLessThan')
    return min === null && max === null ? { leftOut } : { value: { min, max }, leftOut }
  },
  write: (v) => ({
    ...(v.min === null ? {} : { amountGreaterThan: v.min }),
    ...(v.max === null ? {} : { amountLessThan: v.max }),
  }),
  chip: (v) =>
    v.min !== null && v.max !== null
      ? `Amount > ${v.min} and < ${v.max} (either sign)`
      : v.min !== null
        ? `Amount > ${v.min} (either sign)`
        : `Amount < ${v.max ?? ''} (either sign)`,
  input: (v) => ({
    ...(v.min === null ? {} : { amount_min: v.min }),
    ...(v.max === null ? {} : { amount_max: v.max }),
  }),
  menu: {
    label: 'Amount',
    inputs: [
      { key: 'min', label: 'More than', kind: 'text', decimal: true },
      { key: 'max', label: 'Less than', kind: 'text', decimal: true },
    ],
    build: (t) => {
      const min = (t['min'] ?? '').trim()
      const max = (t['max'] ?? '').trim()
      if (min === '' && max === '') return { error: 'Write at least one amount.' }
      const lo = min === '' ? null : parseAmountBound(min)
      const hi = max === '' ? null : parseAmountBound(max)
      if ((min !== '' && lo === null) || (max !== '' && hi === null))
        return { error: 'Write an amount like 50 or 12.50, with no sign or commas.' }
      return { value: { min: lo, max: hi } }
    },
  },
}

const docs: Field<'docs'> = {
  id: 'docs',
  names: ['docs', 'docsCount'],
  group: 'filter',
  read(raw) {
    const mode = raw('docs')
    const c = raw('docsCount')
    const count = c === undefined ? undefined : c === INVALID ? null : wholeNumber(c, 0, 999_999)
    if (mode === undefined) return c === undefined ? absent : bad('docsCount')
    if (mode === 'with' || mode === 'without') return { value: { mode }, leftOut: c === undefined ? [] : ['docsCount'] }
    if ((mode === 'at_least' || mode === 'at_most') && count !== undefined && count !== null) return ok({ mode, count })
    if (mode === 'at_least' || mode === 'at_most') return bad('docs', 'docsCount')
    return bad('docs', ...(c === undefined ? [] : ['docsCount']))
  },
  write: (v) => ('count' in v ? { docs: v.mode, docsCount: String(v.count) } : { docs: v.mode }),
  chip: (v) =>
    'count' in v
      ? `${v.mode === 'at_least' ? 'At least' : 'At most'} ${String(v.count)} document${v.count === 1 ? '' : 's'}`
      : v.mode === 'with'
        ? 'With documents'
        : 'Without documents',
  input: (v) => ('count' in v ? { docs: v.mode, docs_count: v.count } : { docs: v.mode }),
  menu: {
    label: 'Documents',
    inputs: [
      {
        key: 'mode',
        label: 'Documents',
        kind: 'choice',
        choices: [
          { value: 'with', label: 'With documents' },
          { value: 'without', label: 'Without documents' },
          { value: 'at_least', label: 'At least…' },
          { value: 'at_most', label: 'At most…' },
        ],
      },
      {
        key: 'count',
        label: 'Number of documents',
        kind: 'text',
        when: { key: 'mode', values: ['at_least', 'at_most'] },
      },
    ],
    build: (t) => {
      const mode = t['mode']
      if (mode === 'with' || mode === 'without') return { value: { mode } }
      if (mode !== 'at_least' && mode !== 'at_most') return { error: 'Choose one.' }
      const count = wholeNumber((t['count'] ?? '').trim(), 0, 999_999)
      return count === null ? { error: 'Write a whole number, such as 1.' } : { value: { mode, count } }
    },
  },
}

const meta: Field<'meta'> = {
  id: 'meta',
  names: ['meta'],
  group: 'filter',
  read(raw) {
    const v = raw('meta')
    if (v === undefined) return absent
    if (v === INVALID) return bad('meta')
    const at = v.indexOf('=')
    const key = at < 0 ? '' : v.slice(0, at)
    const value = at < 0 ? '' : v.slice(at + 1)
    return key === '' || value === '' ? bad('meta') : ok({ key, value })
  },
  write: (v) => ({ meta: `${v.key}=${v.value}` }),
  chip: (v) => `Metadata ${v.key} = ${v.value}`,
  input: (v) => ({ meta_key: v.key, meta_value: v.value }),
  menu: {
    label: 'Metadata',
    inputs: [
      { key: 'key', label: 'Key', kind: 'text' },
      { key: 'value', label: 'Value', kind: 'text' },
    ],
    build: (t) => {
      const key = (t['key'] ?? '').trim()
      const value = (t['value'] ?? '').trim()
      return key === '' || value === '' || key.includes('=')
        ? { error: 'Write a key and a value.' }
        : { value: { key, value } }
    },
  },
}

const unbalanced: Field<'unbalanced'> = {
  id: 'unbalanced',
  names: ['unbalanced'],
  group: 'filter',
  read(raw) {
    const v = raw('unbalanced')
    if (v === undefined) return absent
    // BL-0397: true or nothing; never `false`
    return v === 'true' ? ok(true as const) : bad('unbalanced')
  },
  write: () => ({ unbalanced: 'true' }),
  chip: () => 'Unbalanced only',
  input: () => ({ unbalanced: true }),
  menu: { label: 'Unbalanced only', inputs: [], build: () => ({ value: true as const }) },
}

// "Account type" (S0241): v0.3's `accountType`, the kind as the server names it (ADR-0024); its form's choices are the
// kinds the ledger's accounts have, which the page gives (`pageChoices`): the frontend lists no root name.
const accountType: Field<'accountType'> = {
  ...text('accountType', 'account_kind', (v) => `Account type: ${v}`),
  menu: {
    label: 'Account type',
    inputs: [{ key: 'kind', label: 'Account type', kind: 'choice', pageChoices: true }],
    build: (t) => {
      const kind = t['kind'] ?? ''
      return kind === '' ? { error: 'Choose an account type.' } : { value: kind }
    },
  },
}

const SORT_KEYS: readonly SortKey[] = ['date', 'amount', 'payee']
const sort: Field<'sort'> = {
  id: 'sort',
  names: ['sort', 'dir'],
  group: 'view',
  fallback: () => DEFAULT_SORT,
  read(raw) {
    const k = raw('sort')
    const d = raw('dir')
    const key = k === undefined ? DEFAULT_SORT.key : SORT_KEYS.find((s) => s === k)
    const direction = d === undefined ? DEFAULT_SORT.direction : d === 'asc' || d === 'desc' ? d : undefined
    const leftOut = [...(key === undefined ? ['sort'] : []), ...(direction === undefined ? ['dir'] : [])]
    if (k === undefined && d === undefined) return absent
    return { value: { key: key ?? DEFAULT_SORT.key, direction: direction ?? DEFAULT_SORT.direction }, leftOut }
  },
  write: (v) =>
    v.key === DEFAULT_SORT.key && v.direction === DEFAULT_SORT.direction ? {} : { sort: v.key, dir: v.direction },
  chip: () => null,
  input: (v) => ({ sort: v.key, direction: v.direction }),
}

const from: Field<'from'> = {
  id: 'from',
  names: ['from'],
  group: 'view',
  read(raw) {
    const v = raw('from')
    return v === undefined ? absent : v === INVALID ? bad('from') : ok(v)
  },
  write: (v) => ({ from: v }),
  chip: (v) => `From: ${v}`,
  input: () => ({}),
}

export const TRANSACTION_FILTERS: FilterSchema<TxnFilters> = {
  fields: [
    from,
    period,
    text('search', 'text', null),
    account,
    text('accountContains', 'account_contains', quoted('Account contains')),
    text('payeeContains', 'payee_contains', quoted('Payee contains')),
    text('narrationContains', 'narration_contains', quoted('Narration contains')),
    text('tagsContain', 'tags_contain', quoted('Tags contain')),
    text('linksContain', 'links_contain', quoted('Links contain')),
    text('tag', 'tag', (v) => `Tag #${v}`, stripOnce('#'), {
      label: 'Tag',
      placeholder: 'household',
      error: 'Write a tag.',
    }),
    text('link', 'link', (v) => `Link ^${v}`, stripOnce('^'), {
      label: 'Link',
      placeholder: 'invoice-12',
      error: 'Write a link.',
    }),
    flag,
    accountType,
    text(
      'currency',
      'currency',
      (v) => `Currency ${v}`,
      (v) => v,
      {
        label: 'Currency',
        placeholder: 'EUR',
        error: 'Write a currency, such as EUR.',
      },
    ),
    amount,
    docs,
    meta,
    unbalanced,
    sort,
  ] as readonly FilterField<TxnFilters, keyof TxnFilters>[],
  // every filter and the drill-down's label go; the period is All (v0.3's 7.27); the sort stays
  cleared: (current) => ({ period: { preset: 'all' }, sort: current.sort }),
}
