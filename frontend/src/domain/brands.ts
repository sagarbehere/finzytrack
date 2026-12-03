// The wire's branded values (ADR-0038: "schema annotations (`x-ft-type`) map to TS brands"; EP-21; ARCHITECTURE.md
// §4.1; BL-0107, S0206). A brand is a string the edge has checked: code cannot pass a plain string where a brand is
// asked for. The generated types (`api/generated/openapi.ts`, openapi-typescript's `transform`) write the same
// structural brand, `string & { readonly __ftBrand: '<name>' }`, so the generated file needs no import of ours and
// the two are one type. Each `parse…` is the one check of its brand (the API layer runs it on every answer through
// `decode.gen.ts`); a value that does not parse is null, never guessed at.
// - `LedgerVersion`: `<N>/<digest>` (mirror publish.md §3, §8): N in decimal from 1, no leading zero, at most 12
//   digits (`publish.MAX_NUMBER`); the digest `sha256:` and 64 lower-case hex digits (`ledger_set.digest`).
//   Versions are ordered by N (`generationOf`), never by their text.
// - `WorkspaceKey`: the registry's key, 16 lower-case hex digits (`format.registry.KEY_PATTERN`).
// - `UntrustedText`: ledger text (a message, a file name); any string, rendered as text and never as markup (INV-09).
// - `Money` (S0222; `domain/money.ts`, its one home of `number-parsing`): an exact decimal in plain notation.
// - `CivilDate`: a calendar date `YYYY-MM-DD` with no time or zone (INV-07), a real day of its month (S0231), year 1
//   to 9999 as Python's `date.fromisoformat` (S0222).

import { parseMoney } from './money'

type Brand<Name extends string> = string & { readonly __ftBrand: Name }

export type LedgerVersion = Brand<'LedgerVersion'>
export type WorkspaceKey = Brand<'WorkspaceKey'>
export type UntrustedText = Brand<'UntrustedText'>
export type CivilDate = Brand<'CivilDate'>

/** The brands the contract may name in `x-ft-type`, each with its check. */
export const BRANDS = {
  LedgerVersion: parseLedgerVersion,
  WorkspaceKey: parseWorkspaceKey,
  UntrustedText: parseUntrustedText,
  Money: parseMoney,
  CivilDate: parseCivilDate,
} as const
export type BrandName = keyof typeof BRANDS

const LEDGER_VERSION = /^([1-9][0-9]{0,11})\/sha256:[0-9a-f]{64}$/
const WORKSPACE_KEY = /^[0-9a-f]{16}$/

export function parseLedgerVersion(wire: string): LedgerVersion | null {
  return LEDGER_VERSION.test(wire) ? (wire as LedgerVersion) : null
}

export function parseWorkspaceKey(wire: string): WorkspaceKey | null {
  return WORKSPACE_KEY.test(wire) ? (wire as WorkspaceKey) : null
}

export function parseUntrustedText(wire: string): UntrustedText {
  return wire as UntrustedText
}

const CIVIL_DATE = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/

export function parseCivilDate(wire: string): CivilDate | null {
  const m = CIVIL_DATE.exec(wire)
  if (m === null) return null
  const [year, month, day] = [Number(m[1]), Number(m[2]), Number(m[3])]
  const leap = (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1]
  return year >= 1 && days !== undefined && day >= 1 && day <= days ? (wire as CivilDate) : null
}

/** The generation number N of a version: what orders versions (publish.md §8). At most 12 digits, so exact. */
export function generationOf(version: LedgerVersion): number {
  return Number(version.slice(0, version.indexOf('/')))
}
