// [INV-07] [CAP-UI-DATE-PRESETS] Civil dates and the period presets (S0227; A-transactions.md Part B, B.1.6; ADR-0023):
// "today" is the plain date of an instant in a time zone (Temporal), never UTC's; each preset is a pure function of
// that civil date; the "to date" periods end today, as v0.3's (owner, 2026-12-05). Hand-checked at month, quarter and
// year ends and on a leap day. Must not pass: a UTC "today"; a "to date" period past today;
// "Last N days" covering N+1 days (v0.3's off-by-one, CAP-UI-DATE-PRESETS).
import { describe, expect, it } from 'vitest'

import { parseCivilDate, type CivilDate } from '../../../src/domain/brands'
import {
  formatPreset,
  intersectRanges,
  localClock,
  localMinute,
  parsePreset,
  presetRange,
  rangeInstants,
  todayIn,
  yearQuarterRange,
  type Preset,
} from '../../../src/domain/dates'

function d(s: string): CivilDate {
  const c = parseCivilDate(s)
  if (c === null) throw new TypeError(s)
  return c
}

describe('todayIn: the civil date of an instant in a zone (INV-07)', () => {
  // 2026-12-31T23:30:00Z
  const lateUtc = Date.UTC(2026, 11, 31, 23, 30)
  it('is the zone’s own date, not UTC’s', () => {
    expect(todayIn('Asia/Kolkata', lateUtc)).toBe('2027-01-01') // 05:00 the next day
    expect(todayIn('America/New_York', lateUtc)).toBe('2026-12-31') // 18:30
    expect(todayIn('UTC', lateUtc)).toBe('2026-12-31')
  })
  it('must not pass: a "today" taken from UTC where the zone is already on the next day', () => {
    // 2026-03-01T00:15 in Berlin is 2026-02-28T23:15Z
    const instant = Date.UTC(2026, 1, 28, 23, 15)
    expect(todayIn('Europe/Berlin', instant)).toBe('2026-03-01')
    expect(todayIn('Europe/Berlin', instant)).not.toBe('2026-02-28')
  })
  it('refuses a time zone it does not know', () => {
    expect(() => todayIn('Not/AZone', lateUtc)).toThrow()
  })
})

describe('presetRange: each preset from a civil "today"', () => {
  const cases: [Preset, string, string | null, string | null][] = [
    ['all', '2026-12-05', null, null],
    // year and month to date end today, as v0.3 (owner, 2026-12-05: "Up to today, as v0.3 (Recommended)")
    ['ytd', '2026-12-05', '2026-01-01', '2026-12-05'],
    ['ytd', '2026-01-01', '2026-01-01', '2026-01-01'],
    ['mtd', '2026-12-05', '2026-12-01', '2026-12-05'],
    ['mtd', '2028-02-29', '2028-02-01', '2028-02-29'],
    ['mtd', '2026-02-10', '2026-02-01', '2026-02-10'],
    ['lastMonth', '2026-12-05', '2026-11-01', '2026-11-30'],
    ['lastMonth', '2027-01-31', '2026-12-01', '2026-12-31'],
    ['lastMonth', '2028-03-31', '2028-02-01', '2028-02-29'],
    ['lastQuarter', '2026-12-05', '2026-07-01', '2026-09-30'],
    ['lastQuarter', '2026-01-01', '2025-10-01', '2025-12-31'],
    ['lastQuarter', '2026-04-01', '2026-01-01', '2026-03-31'],
    ['lastQuarter', '2026-06-30', '2026-01-01', '2026-03-31'],
    ['lastYear', '2026-12-05', '2025-01-01', '2025-12-31'],
    [{ days: 90 }, '2026-12-05', '2026-09-07', '2026-12-05'],
    [{ days: 30 }, '2026-03-01', '2026-01-31', '2026-03-01'],
    [{ days: 1 }, '2026-12-05', '2026-12-05', '2026-12-05'],
    [{ days: 29 }, '2028-03-01', '2028-02-02', '2028-03-01'],
  ]
  for (const [preset, today, from, to] of cases)
    it(`${JSON.stringify(preset)} on ${today}: ${String(from)} to ${String(to)}`, () => {
      expect(presetRange(preset, d(today))).toEqual({ from, to })
    })
  it('must not pass: a "to date" period that runs past today (entries dated later show only under All)', () => {
    expect(presetRange('ytd', d('2026-12-05')).to).toBe('2026-12-05')
    expect(presetRange('mtd', d('2026-12-05')).to).toBe('2026-12-05')
  })
  it('must not pass: "Last N days" covering N+1 days (v0.3 gave today−N to today)', () => {
    const r = presetRange({ days: 90 }, d('2026-12-05'))
    expect(r.from).not.toBe('2026-09-06')
  })
})

describe('the preset names in the URL', () => {
  it('round trip', () => {
    for (const p of ['all', 'ytd', 'mtd', 'lastMonth', 'lastQuarter', 'lastYear'] as const)
      expect(parsePreset(formatPreset(p))).toEqual(p)
    expect(formatPreset({ days: 90 })).toBe('last90')
    expect(parsePreset('last90')).toEqual({ days: 90 })
    expect(parsePreset('last1')).toEqual({ days: 1 })
    expect(parsePreset('last9999')).toEqual({ days: 9999 })
  })
  it('refuses what is not a preset', () => {
    for (const s of [
      '',
      'last0',
      'last10000',
      'last-3',
      'last3.5',
      'last 3',
      'last03',
      'Year',
      'year',
      'month',
      'YTD',
      'last',
      'lastN',
    ])
      expect(parsePreset(s), s).toBeNull()
  })
})

describe('v0.3’s year and quarter links', () => {
  it('a year, or one quarter of it', () => {
    expect(yearQuarterRange(2024, null)).toEqual({ from: '2024-01-01', to: '2024-12-31' })
    expect(yearQuarterRange(2024, 1)).toEqual({ from: '2024-01-01', to: '2024-03-31' })
    expect(yearQuarterRange(2024, 2)).toEqual({ from: '2024-04-01', to: '2024-06-30' })
    expect(yearQuarterRange(2024, 3)).toEqual({ from: '2024-07-01', to: '2024-09-30' })
    expect(yearQuarterRange(2024, 4)).toEqual({ from: '2024-10-01', to: '2024-12-31' })
  })
  it('two ranges meet where both hold; none when they do not overlap', () => {
    const y = { from: d('2024-01-01'), to: d('2024-12-31') }
    expect(intersectRanges(y, { from: d('2024-06-15'), to: null })).toEqual({ from: '2024-06-15', to: '2024-12-31' })
    expect(intersectRanges({ from: null, to: null }, y)).toEqual(y)
    expect(intersectRanges(y, { from: d('2025-01-01'), to: null })).toBeNull()
  })
})

// S0252 (S-U2 Part A "Filter bar"): the Activity page turns the chosen days, in the computer's zone, into the trail's
// instants; and shows a change's instant to the minute in that zone (ADR-0023).
describe("rangeInstants: civil days to the trail's instants (S0252)", () => {
  it("a day runs from its start in the zone to the next day's start, as UTC instants", () => {
    const r = rangeInstants({ from: d('2026-12-01'), to: d('2026-12-31') }, 'Europe/Berlin')
    expect(r).toEqual({ since: '2026-11-30T23:00:00Z', until: '2026-12-31T23:00:00Z' })
  })
  it('must not pass: a UTC day (the zone east of UTC starts its day hours earlier)', () => {
    const r = rangeInstants({ from: d('2026-12-02'), to: d('2026-12-02') }, 'Asia/Kolkata')
    expect(r).toEqual({ since: '2026-12-01T18:30:00Z', until: '2026-12-02T18:30:00Z' })
    expect(r.since).not.toBe('2026-12-02T00:00:00Z')
  })
  it('a day across a DST change keeps its own hours (23 in spring, 25 in autumn)', () => {
    // Berlin: 2026-03-29 is 23 hours long, 2026-10-25 is 25
    expect(rangeInstants({ from: d('2026-03-29'), to: d('2026-03-29') }, 'Europe/Berlin')).toEqual({
      since: '2026-03-28T23:00:00Z',
      until: '2026-03-29T22:00:00Z',
    })
    expect(rangeInstants({ from: d('2026-10-25'), to: d('2026-10-25') }, 'Europe/Berlin')).toEqual({
      since: '2026-10-24T22:00:00Z',
      until: '2026-10-25T23:00:00Z',
    })
  })
  it('a zone that skips midnight starts the day at its first time', () => {
    // America/Santiago: 2026-09-06 begins at 01:00 (00:00 does not exist)
    expect(rangeInstants({ from: d('2026-09-06'), to: null }, 'America/Santiago').since).toBe('2026-09-06T04:00:00Z')
  })
  it('an open side is null', () => {
    expect(rangeInstants({ from: null, to: null }, 'UTC')).toEqual({ since: null, until: null })
    expect(rangeInstants({ from: null, to: d('2026-12-31') }, 'UTC')).toEqual({
      since: null,
      until: '2027-01-01T00:00:00Z',
    })
  })
})

describe('localMinute: an instant as the app shows a time (S0252)', () => {
  it("the zone's date and time to the minute", () => {
    expect(localMinute('2026-12-02T13:32:59.999999Z', 'Europe/Berlin')).toBe('2026-12-02 14:32')
    expect(localMinute('2026-12-31T23:30:00+00:00', 'Asia/Kolkata')).toBe('2027-01-01 05:00')
  })
  it('is null for a text that is no instant', () => {
    expect(localMinute('2026-12-02T13:32', 'UTC')).toBeNull()
    expect(localMinute('soon', 'UTC')).toBeNull()
  })
})

describe('[INV-07] BL-1048: localClock, the time of day in the app’s one format', () => {
  it('writes the hour and minute in the given zone, Latin digits, 24 hours', () => {
    // 2026-12-01T14:32:00Z
    expect(localClock(1_796_135_520_000, 'UTC')).toBe('14:32')
    expect(localClock(1_796_135_520_000, 'Asia/Tokyo')).toBe('23:32')
    expect(localClock(1_796_135_520_000, 'America/Los_Angeles')).toBe('06:32')
    // and the same as localMinute's time for the same instant
    expect(localMinute('2026-12-01T14:32:00Z', 'Asia/Kolkata')).toBe(
      `2026-12-01 ${localClock(1_796_135_520_000, 'Asia/Kolkata')}`,
    )
  })
})
