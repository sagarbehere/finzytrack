// @vitest-environment node
// [CAP-DASH-URL] [CAP-DASH-PARAMS] [CAP-DASH-TABS] The dashboards page's pure parts (S2538): the address's two ways
// agree, whatever a parameter is called; a broken recipe is read as far as it goes; the header's words, bounds and ‹ ›
// come from what the runs said; the kept tabs; the tab's lane. Must not pass: a name read as the tab or as a card's; the
// default's words different from the backend's; a step past the list's end; two turns of a lane at once.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import type { DashboardRun } from '../../../../src/api/schemas'
import {
  MAX_VALUE,
  plainQuery,
  readChoices,
  sameQuery,
  tabOf,
  withoutTab,
  withTab,
  writeChoices,
} from '../../../../src/features/dashboards/address'
import {
  choicesOf,
  drawnParams,
  GENERATOR_WORDS,
  hear,
  inBounds,
  NOTHING_TOLD,
  shownText,
  stepOf,
} from '../../../../src/features/dashboards/controls'
import { createLane } from '../../../../src/features/dashboards/lane'
import { readRecipe, type Recipe } from '../../../../src/features/dashboards/recipe'
import { close, existing, move, readTabs, resumed, show } from '../../../../src/features/dashboards/tabs'
import { filled } from '../../../../src/features/dashboards/words'

const recipe = (doc: object): Recipe => {
  const read = readRecipe(JSON.stringify({ widgets: [], ...doc }))
  if (read === null) throw new Error('no recipe')
  return read
}
const select = (name: string, more: object = {}) => ({ name, type: 'select', ...more })

describe('[CAP-DASH-URL] the address', () => {
  const odd = recipe({
    params: [select('tab'), select('a.b'), select('.c'), select('year')],
    widgets: [{ id: 'a', area: '1', params: [select('b'), select('tab')] }],
  })

  it('keeps each choice apart, for parameters named `tab` or with a point too', () => {
    const query = { '.tab': '1', '.a.b': '2', '..c': '3', year: '4', 'a.b': '5', 'a.tab': '6' }
    const choices = readChoices(query, odd)
    expect([...choices.params]).toEqual([
      ['tab', '1'],
      ['a.b', '2'],
      ['.c', '3'],
      ['year', '4'],
    ])
    expect([...(choices.cards.get('a') ?? [])]).toEqual([
      ['b', '5'],
      ['tab', '6'],
    ])
    expect(writeChoices(choices)).toEqual(query)
    expect(tabOf(withTab('x', query))).toBe('x')
    expect(sameQuery(withoutTab(withTab('x', query)), query)).toBe(true)
  })

  it('takes the first of a name given twice, and no name of ours that is not declared', () => {
    expect(plainQuery({ tab: ['a', 'b'], year: null, x: '1' })).toEqual({ tab: 'a', x: '1' })
    expect(writeChoices(readChoices({ nope: '1', 'zz.b': '2', toString: '3' }, odd))).toEqual({})
  })
})

it('the longest value is the one a run takes', () => {
  const file = fileURLToPath(new URL('../../../../../contracts/openapi.json', import.meta.url))
  const { components } = JSON.parse(readFileSync(file, 'utf8')) as {
    components: { schemas: { RunInput: { properties: { params: { additionalProperties: { anyOf: object[] } } } } } }
  }
  const [value] = components.schemas.RunInput.properties.params.additionalProperties.anyOf
  expect(value).toMatchObject({ type: 'string', maxLength: MAX_VALUE })
})

describe('the recipe', () => {
  it.each([null, '', '[]', '{"widgets": 3}', 'null'])('%s is none', (text) => {
    expect(readRecipe(text)).toBeNull()
  })

  it('reads a broken file as far as it goes: a card that is none keeps its place, one no area places has none', () => {
    const r = recipe({
      params: [null, { name: 'x' }, select('year')],
      period: { year: 'year', month: 'gone' },
      widgets: [null, { id: 'a', title: 'A' }, { id: 'b', area: '1', title: 7, params: 'no' }],
    })
    expect(r.params.map((p) => p.name)).toEqual(['year'])
    expect(r.period).toBeNull()
    expect(r.cards.map((c) => [c.id, c.title])).toEqual([
      [null, 'A card without a name'],
      ['b', 'b'],
    ])
  })
})

const NONE = new Map<string, string>()
const gen = (name: string) => ({ default: { $gen: name } })
const MONTHLY = recipe({
  params: [
    select('currency', { optionsFrom: 'currencies', ...gen('defaultCurrency') }),
    select('mode'),
    select('m', { options: [], ...gen('currentMonth') }),
    select('y', { optionsFrom: 'years', ...gen('currentYear') }),
    select('secret', { hidden: true }),
    select('only', { showWhen: { param: 'mode', equals: 'b' } }),
  ],
  period: { year: 'y', month: 'm' },
})
const param = (r: Recipe, name: string) => {
  const p = r.params.find((x) => x.name === name)
  if (p === undefined) throw new Error(name)
  return p
}
const ran = (params: object[]): DashboardRun =>
  ({
    today: '2026-12-14',
    option_lists: [
      { options: [2027, 2026, 2025].map((y) => ({ value: y, label: String(y) })), cut: false },
      { options: [{ value: 12, label: 'December' }], cut: false },
    ],
    params,
    widgets: [],
    issues: [],
    issues_total: 0,
    kinds: [],
  }) as unknown as DashboardRun
const said = (name: string, value: unknown, options: number | null, label: string | null = null) => ({
  name,
  value,
  options,
  generated: label === null ? null : { gen: 'g', label },
  rejected: false,
})

describe('[CAP-DASH-PARAMS] the header', () => {
  const pinned = new Map([
    ['y', '2025'],
    ['m', '12'],
    ['currency', 'INR'],
  ])
  const told = hear(
    NOTHING_TOLD,
    ran([said('y', 2025, 0), said('m', 12, 1), said('currency', 'INR', null), said('mode', 'a', null)]),
    pinned,
  )

  it('draws the period first and the Currency last, without what is hidden or not asked for now', () => {
    expect(drawnParams(MONTHLY, pinned, told).map((p) => p.name)).toEqual(['m', 'y', 'mode', 'currency'])
    expect(drawnParams(MONTHLY, new Map([['mode', 'b']]), told).map((p) => p.name)).toContain('only')
  })

  it('a default no run has shown: today’s year and month from the run’s today; the currency not until it is said', () => {
    const first = (name: string) => choicesOf(param(MONTHLY, name), pinned, told)[0]
    expect(first('y')).toEqual({ value: null, label: 'Current year (2026)' })
    expect(first('m')).toEqual({ value: null, label: 'Current month (December)' })
    expect(first('currency')).toBeUndefined()
  })

  it('a ledger with no default currency asks for one and offers no default', () => {
    const none = hear(NOTHING_TOLD, ran([said('currency', null, null)]), NONE)
    expect(shownText(param(MONTHLY, 'currency'), NONE, none)).toBe('Choose…')
    expect(choicesOf(param(MONTHLY, 'currency'), NONE, none)).toEqual([])
  })

  it('the default’s words are the backend’s', () => {
    const file = fileURLToPath(new URL('../../../../../backend/src/app/recipes/core/params.py', import.meta.url))
    const source = readFileSync(file, 'utf8')
    for (const [name, words] of Object.entries(GENERATOR_WORDS)) expect(source).toContain(`("${name}", "${words}"),`)
  })

  it.each([
    [{ y: '2025', m: '12' }, 1, { y: '2026', m: '1' }],
    [{ y: '2026', m: '1' }, -1, { y: '2025', m: '12' }],
    [{ y: '2026', m: '11' }, 1, { y: null, m: null }],
    [{ y: '2027', m: '12' }, 1, null],
    [{ y: '2025', m: '1' }, -1, null],
    [{ y: 'soon', m: '1' }, -1, null],
    [{ y: '2026', m: '13' }, -1, null],
  ] as const)('a step from %o by %i gives %o', (from, by, to) => {
    const changes = stepOf(MONTHLY, new Map(Object.entries(from)), told, by)
    expect(changes === null ? null : Object.fromEntries(changes)).toEqual(to)
  })

  it('a year whose default is not the current one is pinned on today’s year too', () => {
    const plain = recipe({ params: [select('y', { optionsFrom: 'years', default: 2025 })], period: { year: 'y' } })
    expect(stepOf(plain, new Map([['y', '2025']]), told, 1)?.get('y')).toBe('2026')
  })

  it('bounds: days by the calendar, numbers as numbers, another parameter’s value before the recipe’s own', () => {
    const r = recipe({
      params: [
        { name: 'from', type: 'date' },
        { name: 'to', type: 'date', minParam: 'from', min: '2000-01-01' },
        { name: 'n', type: 'number', min: 2, max: 10 },
      ],
    })
    const given = new Map([['from', '2026-02-01']])
    expect(inBounds(param(r, 'to'), '2026-01-31', given, NOTHING_TOLD)).toBe(false)
    expect(inBounds(param(r, 'to'), '2026-01-31', NONE, NOTHING_TOLD)).toBe(true)
    expect(['1', '2', '10', '11'].map((v) => inBounds(param(r, 'n'), v, NONE, NOTHING_TOLD))).toEqual([
      false,
      true,
      true,
      false,
    ])
  })
})

describe('[CAP-DASH-TABS] the kept tabs', () => {
  const ids = (t: { open: readonly { id: string }[] }) => t.open.map((x) => x.id)

  it('a record that cannot be read gives the defaults; a part that cannot is left out', () => {
    for (const bad of [undefined, null, 3, 'x', {}, { open: 'x' }])
      expect(ids(readTabs(bad))).toEqual(['financial-overview', 'year-summary', 'month-summary'])
    const read = readTabs({ open: [null, { id: 3 }, { id: 'a', query: { x: '1', y: 2 } }, { id: 'a' }], shown: 7 })
    expect(read).toEqual({ open: [{ id: 'a', query: { x: '1' } }], shown: null })
    expect(readTabs({ open: [], shown: null }).open).toEqual([]) // the person closed them all
  })

  it('shows, closes (the right neighbour, else the left), moves and resumes', () => {
    let t = readTabs({ open: ['a', 'b', 'c'].map((id) => ({ id })), shown: 'b' })
    expect(resumed(t)?.id).toBe('b')
    expect(close(t, 'b').shown).toBe('c')
    expect(close(close(t, 'c'), 'b').shown).toBe('a')
    expect(close(t, 'a').shown).toBe('b')
    t = move(t, 'a', 2)
    expect(ids(t)).toEqual(['b', 'c', 'a'])
    expect(ids(move(t, 'a', 0))).toEqual(['a', 'b', 'c'])
    expect(show(t, 'd', { x: '1' })).toMatchObject({ shown: 'd' })
    expect(resumed(existing(t, (tab) => tab.id !== 'b'))?.id).toBe('c')
  })
})

describe('the lane', () => {
  it('gives one turn at a time, in order; one dropped while it waits never begins', async () => {
    const lane = createLane()
    const log: string[] = []
    const ends: (() => void)[] = []
    const work = (name: string) => () => {
      log.push(name)
      return new Promise<string>((resolve) => {
        ends.push(() => {
          resolve(name)
        })
      })
    }
    const live = new AbortController().signal
    const dropped = new AbortController()
    const a = lane.run(live, work('a'))
    const b = lane.run(dropped.signal, work('b')).catch((e: unknown) => (e as { code: string }).code)
    const c = lane.run(live, () => Promise.reject(new Error('c failed'))).catch(String)
    const d = lane.run(live, work('d'))
    await Promise.resolve()
    expect(log).toEqual(['a'])
    dropped.abort()
    expect(await b).toBe('CLIENT_ABORTED')
    ends[0]?.()
    expect([await a, await c]).toEqual(['a', 'Error: c failed'])
    for (let i = 0; i < 9 && log.length < 2; i++) await Promise.resolve()
    ends[1]?.()
    expect(await d).toBe('d')
    expect(log).toEqual(['a', 'd'])
  })
})

it('an issue’s words: each hole once, a value that looks like a hole as it is', () => {
  expect(filled('"{key}" and {n} of {what}', { key: '{n}', n: 3 })).toBe('"{n}" and 3 of {what}')
})
