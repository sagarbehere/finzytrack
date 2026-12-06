// [L9-15] [L8-08] The DataTable's per-table settings (S0225; A-transactions.md Part B, B.1.4 "Per-table settings in
// scoped storage", "Resize", "Column menu"; fixes S.6), pure: the stored value `{v: 1, order, hidden, widths, density}`
// read through a parser against the page's columns (EP-06), and the next value for each act of the column menu and the
// grip. Must-not-pass (B.1.11's row "Column settings"): a width below the minimum kept, an unknown id kept, version 2
// read as 1, the last visible column hidden, a pinned column moved, a duplicate id kept.
import { describe, expect, it } from 'vitest'

import {
  MAX_WIDTH,
  WIDTH_STEP,
  defaultSettings,
  moveColumn,
  parseSettings,
  resizeColumn,
  sameSettings,
  setDensity,
  storedSettings,
  toggleColumn,
  visibleIds,
  widthOf,
  type SettingsColumn,
} from '../../../../src/components/app/table/tableSettings'

// The transaction grid's shape (A-transactions.md Part A; v0.3's 1.14 and 2.x): # pinned, Date and Account always
// shown, Flag and Memo hidden by default.
const COLS: SettingsColumn[] = [
  { id: 'n', width: { initial: 50, min: 40 }, pinned: true, resizable: false },
  { id: 'date', width: { initial: 112, min: 96 }, hideable: false },
  { id: 'flag', width: { initial: 60, min: 30 }, hidden: true },
  { id: 'payee', width: { initial: 150, min: 50 } },
  { id: 'memo', width: { initial: 150, min: 50 }, hidden: true },
  { id: 'account', width: { initial: 180, min: 50 }, hideable: false },
  { id: 'amount', width: { initial: 100, min: 40 } },
]
const col = (id: string): SettingsColumn => {
  const c = COLS.find((x) => x.id === id)
  if (c === undefined) throw new Error(id)
  return c
}
const D = defaultSettings(COLS)

describe('the defaults', () => {
  it('are the page’s order, its default visibility and widths, comfortable', () => {
    expect(D.order).toEqual(['n', 'date', 'flag', 'payee', 'memo', 'account', 'amount'])
    expect(visibleIds(D, COLS)).toEqual(['n', 'date', 'payee', 'account', 'amount'])
    expect(widthOf(D, col('payee'))).toBe(150)
    expect(D.density).toBe('comfortable')
  })
  it('are stored as version 1 with no width the user did not set', () => {
    expect(storedSettings(D)).toEqual({
      v: 1,
      order: D.order,
      hidden: ['flag', 'memo'],
      widths: {},
      density: 'comfortable',
    })
  })
})

describe('reading the stored value (EP-06)', () => {
  it('round-trips what was stored', () => {
    let s = toggleColumn(D, COLS, 'flag') ?? D
    s = moveColumn(s, COLS, 'payee', -1) ?? s
    s = resizeColumn(s, COLS, 'payee', 210) ?? s
    s = setDensity(s, 'compact') ?? s
    const back = parseSettings(JSON.parse(JSON.stringify(storedSettings(s))) as unknown, COLS)
    expect(sameSettings(back, s)).toBe(true)
    expect(back.order).toEqual(['n', 'date', 'payee', 'flag', 'memo', 'account', 'amount'])
  })
  it.each([
    ['nothing stored', undefined],
    ['null', null],
    ['a string', 'compact'],
    ['an array', [1, 2]],
    ['no version', { order: ['amount'], hidden: [], widths: {}, density: 'compact' }],
  ])('%s reads as the defaults', (_what, raw) => {
    expect(sameSettings(parseSettings(raw, COLS), D)).toBe(true)
  })
  it('must not pass: version 2 read as version 1', () => {
    const v2 = { ...storedSettings(setDensity(D, 'compact') ?? D), v: 2 }
    expect(sameSettings(parseSettings(v2, COLS), D)).toBe(true)
  })
  it('must not pass: an unknown column id kept (a column a later release removed)', () => {
    const s = parseSettings(
      { v: 1, order: ['gone', 'amount', 'n'], hidden: ['gone'], widths: { gone: 300 }, density: 'compact' },
      COLS,
    )
    expect(s.order).not.toContain('gone')
    expect(s.hidden).not.toContain('gone')
    expect(Object.keys(s.widths)).not.toContain('gone')
    expect(JSON.stringify(storedSettings(s))).not.toContain('gone')
  })
  it('a column the value does not name (added by a later release) takes its default place and visibility; one it names keeps the value’s', () => {
    const s = parseSettings(
      { v: 1, order: ['n', 'amount', 'date', 'payee'], hidden: [], widths: {}, density: 'comfortable' },
      COLS,
    )
    // flag after date (its default predecessor), memo after payee, account after memo
    expect(s.order).toEqual(['n', 'amount', 'date', 'flag', 'payee', 'memo', 'account'])
    expect(s.hidden).toEqual(['flag', 'memo'])
  })
  it('must not pass: a duplicate id kept', () => {
    const s = parseSettings(
      { v: 1, order: ['payee', 'payee', 'n', 'date'], hidden: [], widths: {}, density: 'comfortable' },
      COLS,
    )
    expect(s.order.filter((id) => id === 'payee')).toHaveLength(1)
    expect(new Set(s.order).size).toBe(COLS.length)
  })
  it('pinned columns stay first, in the page’s order, whatever the stored order says', () => {
    const s = parseSettings(
      { v: 1, order: ['amount', 'date', 'n'], hidden: [], widths: {}, density: 'comfortable' },
      COLS,
    )
    expect(s.order[0]).toBe('n')
  })
  it('must not pass: a width below the minimum kept; it is raised to the minimum', () => {
    const s = parseSettings(
      { v: 1, order: [], hidden: [], widths: { payee: 10, amount: -5 }, density: 'comfortable' },
      COLS,
    )
    expect(widthOf(s, col('payee'))).toBe(50)
    expect(widthOf(s, col('amount'))).toBe(40)
  })
  it('a width is a whole number no wider than the cap; a width that is not a number is dropped', () => {
    const s = parseSettings(
      {
        v: 1,
        order: [],
        hidden: [],
        widths: { payee: 123.6, amount: 1e9, date: 'wide', flag: Number.NaN },
        density: 'x',
      },
      COLS,
    )
    expect(widthOf(s, col('payee'))).toBe(124)
    expect(widthOf(s, col('amount'))).toBe(MAX_WIDTH)
    expect(widthOf(s, col('date'))).toBe(112)
    expect(widthOf(s, col('flag'))).toBe(60)
    expect(s.density).toBe('comfortable')
  })
  it('a column that cannot be hidden is shown even when the value hides it', () => {
    const s = parseSettings(
      { v: 1, order: D.order, hidden: ['date', 'payee'], widths: {}, density: 'comfortable' },
      COLS,
    )
    expect(visibleIds(s, COLS)).toContain('date')
    expect(visibleIds(s, COLS)).not.toContain('payee')
  })
  it('a value that hides every column reads as the default visibility', () => {
    const only: SettingsColumn[] = [
      { id: 'a', width: { initial: 100, min: 50 } },
      { id: 'b', width: { initial: 100, min: 50 } },
    ]
    const s = parseSettings({ v: 1, order: ['a', 'b'], hidden: ['a', 'b'], widths: {}, density: 'comfortable' }, only)
    expect(visibleIds(s, only)).toEqual(['a', 'b'])
  })
  it('fields of the wrong shape read as their defaults, one by one', () => {
    const s = parseSettings({ v: 1, order: 'n,date', hidden: 'flag', widths: [1, 2], density: 'compact' }, COLS)
    expect(s.order).toEqual(D.order)
    expect(s.hidden).toEqual(D.hidden)
    expect(s.widths).toEqual({})
    expect(s.density).toBe('compact')
  })
})

describe('showing and hiding (Space in the menu)', () => {
  it('hides a shown column and shows a hidden one', () => {
    const s = toggleColumn(D, COLS, 'payee')
    expect(s === null ? null : visibleIds(s, COLS)).toEqual(['n', 'date', 'account', 'amount'])
    const t = toggleColumn(D, COLS, 'memo')
    expect(t === null ? null : visibleIds(t, COLS)).toContain('memo')
  })
  it('a column that cannot be hidden: nothing changes', () => {
    expect(toggleColumn(D, COLS, 'date')).toBeNull()
  })
  it('must not pass: the last visible column hidden', () => {
    const two: SettingsColumn[] = [
      { id: 'a', width: { initial: 100, min: 50 } },
      { id: 'b', width: { initial: 100, min: 50 } },
    ]
    const s = toggleColumn(defaultSettings(two), two, 'a')
    expect(s).not.toBeNull()
    if (s !== null) expect(toggleColumn(s, two, 'b')).toBeNull()
  })
  it('an unknown id: nothing changes', () => {
    expect(toggleColumn(D, COLS, 'gone')).toBeNull()
  })
})

describe('reordering (⌥↑ ⌥↓ in the menu)', () => {
  it('moves a column one place among the unpinned columns, hidden ones included', () => {
    const s = moveColumn(D, COLS, 'payee', -1)
    expect(s?.order).toEqual(['n', 'date', 'payee', 'flag', 'memo', 'account', 'amount'])
    const t = moveColumn(D, COLS, 'payee', 1)
    expect(t?.order).toEqual(['n', 'date', 'flag', 'memo', 'payee', 'account', 'amount'])
  })
  it('the first unpinned column up and the last down: nothing changes', () => {
    expect(moveColumn(D, COLS, 'date', -1)).toBeNull()
    expect(moveColumn(D, COLS, 'amount', 1)).toBeNull()
  })
  it('must not pass: a pinned column moved, or an unpinned one moved before a pinned one', () => {
    expect(moveColumn(D, COLS, 'n', 1)).toBeNull()
    expect(moveColumn(D, COLS, 'n', -1)).toBeNull()
    expect(moveColumn(D, COLS, 'date', -1)).toBeNull()
  })
})

describe('widths (the grip, and ⌥← ⌥→ in the menu)', () => {
  it('sets a whole-pixel width between the minimum and the cap', () => {
    expect(widthOf(resizeColumn(D, COLS, 'payee', 199.4) ?? D, col('payee'))).toBe(199)
    expect(widthOf(resizeColumn(D, COLS, 'payee', 3) ?? D, col('payee'))).toBe(50)
    expect(widthOf(resizeColumn(D, COLS, 'payee', 9999) ?? D, col('payee'))).toBe(MAX_WIDTH)
  })
  it('the keyboard step is the sidebar edge’s 16 px', () => {
    expect(WIDTH_STEP).toBe(16)
  })
  it('the same width, or a column that is not resizable: nothing changes', () => {
    expect(resizeColumn(D, COLS, 'payee', 150)).toBeNull()
    expect(resizeColumn(D, COLS, 'n', 90)).toBeNull()
    expect(resizeColumn(D, COLS, 'payee', Number.NaN)).toBeNull()
  })
})

describe('density', () => {
  it('switches, and the same density changes nothing', () => {
    expect(setDensity(D, 'compact')?.density).toBe('compact')
    expect(setDensity(D, 'comfortable')).toBeNull()
  })
})
