// @vitest-environment node
// The wire's branded values (ADR-0038; ARCHITECTURE.md §4.1; BL-0107, S0206): a `LedgerVersion` is `<N>/<digest>`
// (mirror publish.md §3, §8: N in decimal from 1, no leading zero, at most 12 digits; the digest `sha256:` and 64
// lower-case hex digits), a `WorkspaceKey` the registry's 16 lower-case hex digits; `UntrustedText` is any string,
// branded so it is never markup (INV-09). A value that does not parse is refused (null), never guessed at.
import { describe, expect, it } from 'vitest'

import {
  BRANDS,
  generationOf,
  parseCivilDate,
  parseLedgerVersion,
  parseUntrustedText,
  parseWorkspaceKey,
} from '../../../src/domain/brands'

const HEX = 'a'.repeat(64)

describe('[BL-0107] LedgerVersion', () => {
  it.each([
    [`1/sha256:${HEX}`, 1],
    [`42/sha256:${'0123456789abcdef'.repeat(4)}`, 42],
    [`999999999999/sha256:${HEX}`, 999_999_999_999],
  ])('accepts %s with its generation', (wire, n) => {
    const v = parseLedgerVersion(wire)
    expect(v).toBe(wire)
    expect(v === null ? null : generationOf(v)).toBe(n)
  })

  // must-not-pass: each malformed version is refused, never read as some number
  it.each([
    ['no digest', '42'],
    ['an empty number', `/sha256:${HEX}`],
    ['a leading zero', `042/sha256:${HEX}`],
    ['zero', `0/sha256:${HEX}`],
    ['13 digits', `1000000000000/sha256:${HEX}`],
    ['a sign', `+4/sha256:${HEX}`],
    ['a short digest', `42/sha256:${'a'.repeat(63)}`],
    ['a long digest', `42/sha256:${'a'.repeat(65)}`],
    ['upper-case hex', `42/sha256:${'A'.repeat(64)}`],
    ['another hash name', `42/sha1:${HEX}`],
    ['a trailing newline', `42/sha256:${HEX}\n`],
    ['spaces', ` 42/sha256:${HEX}`],
    ['a non-ASCII digit', `٤٢/sha256:${HEX}`],
    ['the empty text', ''],
  ])('refuses %s', (_label, wire) => {
    expect(parseLedgerVersion(wire)).toBeNull()
  })
})

describe('[BL-0107] WorkspaceKey', () => {
  it('accepts the registry form', () => {
    expect(parseWorkspaceKey('0123456789abcdef')).toBe('0123456789abcdef')
  })

  // must-not-pass
  const KEY = '0123456789abcdef'
  // built from KEY, so no long hex literal sits in the file (the privacy scan's entropy rule, S0206)
  it.each(['ws-a', KEY.slice(1), `${KEY}0`, KEY.toUpperCase(), `${KEY.slice(1)}g`, ''])('refuses %j', (wire) => {
    expect(parseWorkspaceKey(wire)).toBeNull()
  })
})

describe('[BL-0107] [INV-09] UntrustedText', () => {
  it('accepts any string, markup included, as text', () => {
    expect(parseUntrustedText('<b>x</b>')).toBe('<b>x</b>')
    expect(parseUntrustedText('')).toBe('')
  })
})

describe('[S0231] [INV-07] CivilDate', () => {
  it.each(['2026-12-03', '2024-02-29', '2000-02-29', '0001-01-01'])('accepts %s', (wire) => {
    expect(parseCivilDate(wire)).toBe(wire)
  })

  // must-not-pass: a day its month lacks, a time, a zone, another layout
  it.each([
    '2026-02-29',
    '1900-02-29',
    '2026-04-31',
    '2026-13-01',
    '2026-00-10',
    '2026-01-00',
    '2026-1-5',
    '2026-12-03T00:00',
    '2026-12-03Z',
    '03.12.2026',
    '',
  ])('refuses %j', (wire) => {
    expect(parseCivilDate(wire)).toBeNull()
  })
})

// S0222 (A-transactions.md Part B, B.1.8): a `CivilDate` is a calendar date `YYYY-MM-DD` with no time or zone (INV-07),
// a real one (S0231's input check is the same), kept as the text the server wrote.
describe('[BL-0226] [INV-07] CivilDate (S0222: year 0 too, as Python refuses it)', () => {
  it.each(['2026-12-03', '2024-02-29', '2000-02-29', '1999-12-31', '0001-01-01', '2026-04-30'])(
    'accepts %s',
    (wire) => {
      expect(parseCivilDate(wire)).toBe(wire)
    },
  )

  // must-not-pass
  it.each([
    ['a day past the month', '2026-02-29'],
    ['a century that is not a leap year', '1900-02-29'],
    ['the 31st of a 30-day month', '2026-04-31'],
    ['month 13', '2026-13-01'],
    ['month 0', '2026-00-10'],
    ['day 0', '2026-01-00'],
    ['one-digit month', '2026-1-01'],
    ['a time', '2026-12-03T00:00:00'],
    ['a slash', '2026/12/03'],
    ['year 0', '0000-01-01'],
    ['the empty text', ''],
  ])('refuses %s', (_label, wire) => {
    expect(parseCivilDate(wire)).toBeNull()
  })
})

describe('[BL-0107] the brands the contract may name', () => {
  it('are the five, each with its check', () => {
    expect(Object.keys(BRANDS).sort()).toEqual(['CivilDate', 'LedgerVersion', 'Money', 'UntrustedText', 'WorkspaceKey'])
    expect(BRANDS.CivilDate('2026-12-03')).toBe('2026-12-03')
    expect(BRANDS.CivilDate('2026-02-30')).toBeNull()
  })
})
