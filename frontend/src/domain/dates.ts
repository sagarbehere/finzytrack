// Civil dates and the period presets (S0227; A-transactions.md Part B, B.1.6; ADR-0023; INV-07; CAP-UI-DATE-PRESETS).
// "Today" is the plain date of an instant in a time zone (`todayIn`), computed by Temporal; the instant comes from the
// app's one clock (`platform/clock.ts`) and the zone from the system (`platform/timeZone.ts`), both handed in, so this
// file reads no clock. Every preset is a pure function of that civil date:
// - `ytd` and `mtd` run from the first day of this year or month **to today**, as v0.3's YTD and This Month (owner,
//   2026-12-05: "Up to today, as v0.3 (Recommended)"; inventory 7.13): entries dated after today show only under All
//   or a custom range;
// - `{ days: N }` is the N days ending today, today included (CAP-UI-DATE-PRESETS: "Last N Days covers N days"; v0.3
//   gave today−N to today, N+1 days);
// - `lastMonth`, `lastQuarter`, `lastYear` are the previous calendar month, quarter and year (v0.3's).
import { Temporal } from 'temporal-polyfill'

import { parseCivilDate, type CivilDate } from './brands'

/** A period preset: its name in the URL is `formatPreset`'s. */
export type Preset = 'all' | 'ytd' | 'mtd' | 'lastMonth' | 'lastQuarter' | 'lastYear' | { readonly days: number }

/** A range of civil dates, both ends included; null: no bound on that side. */
export interface DateRange {
  readonly from: CivilDate | null
  readonly to: CivilDate | null
}

/** A period: a preset (resolved against today when it is read) or a fixed range. */
export type Period = { readonly preset: Preset } | { readonly range: DateRange }

/** The dates a period stands for today. */
export function periodRange(period: Period, today: CivilDate): DateRange {
  return 'preset' in period ? presetRange(period.preset, today) : period.range
}

/** The longest "Last N days" (v0.3's box took 1-9999). */
export const MAX_DAYS = 9999

function civil(date: Temporal.PlainDate): CivilDate {
  const c = parseCivilDate(date.toString())
  if (c === null) throw new RangeError(`not a civil date: ${date.toString()}`)
  return c
}

function plain(date: CivilDate): Temporal.PlainDate {
  return Temporal.PlainDate.from(date)
}

/** The civil date at `epochMs` in `timeZone` (an IANA name); throws for a zone Temporal does not know. */
export function todayIn(timeZone: string, epochMs: number): CivilDate {
  return civil(Temporal.Instant.fromEpochMilliseconds(epochMs).toZonedDateTimeISO(timeZone).toPlainDate())
}

const monthStart = (d: Temporal.PlainDate) => d.with({ day: 1 })
const monthEnd = (d: Temporal.PlainDate) => d.with({ day: d.daysInMonth })
const quarterStart = (d: Temporal.PlainDate) => d.with({ month: Math.floor((d.month - 1) / 3) * 3 + 1, day: 1 })

/** The dates of `preset` when today is `today`. */
export function presetRange(preset: Preset, today: CivilDate): DateRange {
  const t = plain(today)
  const range = (from: Temporal.PlainDate, to: Temporal.PlainDate): DateRange => ({ from: civil(from), to: civil(to) })
  if (typeof preset === 'object') return range(t.subtract({ days: preset.days - 1 }), t)
  switch (preset) {
    case 'all':
      return { from: null, to: null }
    case 'ytd':
      return range(t.with({ month: 1, day: 1 }), t)
    case 'mtd':
      return range(monthStart(t), t)
    case 'lastMonth': {
      const m = monthStart(t).subtract({ months: 1 })
      return range(m, monthEnd(m))
    }
    case 'lastQuarter': {
      const q = quarterStart(t).subtract({ months: 3 })
      return range(q, monthEnd(q.add({ months: 2 })))
    }
    case 'lastYear':
      return range(t.with({ year: t.year - 1, month: 1, day: 1 }), t.with({ year: t.year - 1, month: 12, day: 31 }))
  }
}

const NAMED = ['all', 'ytd', 'mtd', 'lastMonth', 'lastQuarter', 'lastYear'] as const

/** A preset's name in the URL: `all`, `ytd`, `mtd`, `lastMonth`, `lastQuarter`, `lastYear`, `last<N>`. */
export function formatPreset(preset: Preset): string {
  return typeof preset === 'object' ? `last${String(preset.days)}` : preset
}

/** The preset a URL name stands for, or null. */
export function parsePreset(raw: string): Preset | null {
  const named = NAMED.find((n) => n === raw)
  if (named !== undefined) return named
  const m = /^last([1-9][0-9]{0,3})$/.exec(raw)
  if (m === null) return null
  return { days: Number(m[1]) }
}

/** Whether two presets are the same. */
export function samePreset(a: Preset, b: Preset): boolean {
  return formatPreset(a) === formatPreset(b)
}

/** v0.3's `year` (and `quarter`, 1-4) link: that whole year, or that quarter of it (the link reader ends it today, as
 * v0.3 did by meeting it with a `dateTo` of today). */
export function yearQuarterRange(year: number, quarter: 1 | 2 | 3 | 4 | null): DateRange {
  const start = Temporal.PlainDate.from({ year, month: quarter === null ? 1 : (quarter - 1) * 3 + 1, day: 1 })
  const end = quarter === null ? start.with({ month: 12, day: 31 }) : monthEnd(start.add({ months: 2 }))
  return { from: civil(start), to: civil(end) }
}

/** -1, 0 or 1 as `a` is before, on or after `b`. */
export function compareDates(a: CivilDate, b: CivilDate): number {
  return Temporal.PlainDate.compare(plain(a), plain(b))
}

/** The day before `date` (S0300: a balance check written on a date confirms the end of the day before, JA-7); null
 * when there is none (the calendar's first day, 0001-01-01: fix round 1, F4). */
export function dayBefore(date: CivilDate): CivilDate | null {
  return parseCivilDate(plain(date).subtract({ days: 1 }).toString())
}

/** The dates both ranges hold, or null when they do not overlap. */
export function intersectRanges(a: DateRange, b: DateRange): DateRange | null {
  const later = (x: CivilDate | null, y: CivilDate | null) =>
    x === null ? y : y === null || compareDates(x, y) >= 0 ? x : y
  const earlier = (x: CivilDate | null, y: CivilDate | null) =>
    x === null ? y : y === null || compareDates(x, y) <= 0 ? x : y
  const from = later(a.from, b.from)
  const to = earlier(a.to, b.to)
  return from !== null && to !== null && compareDates(from, to) > 0 ? null : { from, to }
}

/** The instants a range of civil days covers in `timeZone` (S0252; S-U2 Part A "Filter bar": "the window turns the chosen
 * days, in the computer's time zone, into the trail's instants"): `since` the first day's start (inclusive), `until` the
 * start of the day after the last (exclusive), each as a UTC instant (`…Z`); null on an open side. A day's start is
 * Temporal's (a zone that skips midnight starts the day at the first time it has), so a day across a DST change keeps
 * its 23 or 25 hours. Throws for a time zone Temporal does not know. */
export function rangeInstants(range: DateRange, timeZone: string): { since: string | null; until: string | null } {
  const start = (d: Temporal.PlainDate) => d.toZonedDateTime({ timeZone }).toInstant().toString()
  return {
    since: range.from === null ? null : start(plain(range.from)),
    until: range.to === null ? null : start(plain(range.to).add({ days: 1 })),
  }
}

/** An instant as the app shows a time (ADR-0023; S-U2 Part A "Dates and times"): `2026-12-02 14:32` in `timeZone`; null
 * for a text that is not an instant with an offset. */
export function localMinute(instant: string, timeZone: string): string | null {
  let at: Temporal.Instant
  try {
    at = Temporal.Instant.from(instant)
  } catch {
    return null
  }
  const t = at.toZonedDateTimeISO(timeZone)
  return `${t.toPlainDate().toString()} ${hourMinute(t)}`
}

/** An instant's time of day as the app shows it when the day goes without saying (BL-1048, G2 broad review R-61: one
 * time format, `localMinute`'s, never the computer's locale): `14:32` in `timeZone`, for `epochMs` (ms since the
 * epoch; S0203: a stale page's "Showing what was read at 14:32"). Reads no clock (INV-07). */
export function localClock(epochMs: number, timeZone: string): string {
  return hourMinute(Temporal.Instant.fromEpochMilliseconds(epochMs).toZonedDateTimeISO(timeZone))
}

/** Whether Temporal knows `timeZone` (an IANA name such as `Europe/Berlin`, or `UTC`): `localClock` and `localMinute`
 * throw for one it does not (S1041 verifier V4). */
export function knownTimeZone(timeZone: string): boolean {
  try {
    Temporal.Instant.fromEpochMilliseconds(0).toZonedDateTimeISO(timeZone)
    return true
  } catch {
    return false
  }
}

const two = (n: number) => String(n).padStart(2, '0')
const hourMinute = (t: Temporal.ZonedDateTime) => `${two(t.hour)}:${two(t.minute)}`
