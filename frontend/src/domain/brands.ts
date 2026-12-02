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

type Brand<Name extends string> = string & { readonly __ftBrand: Name }

export type LedgerVersion = Brand<'LedgerVersion'>
export type WorkspaceKey = Brand<'WorkspaceKey'>
export type UntrustedText = Brand<'UntrustedText'>

/** The brands the contract may name in `x-ft-type`, each with its check. */
export const BRANDS = {
  LedgerVersion: parseLedgerVersion,
  WorkspaceKey: parseWorkspaceKey,
  UntrustedText: parseUntrustedText,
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

/** The generation number N of a version: what orders versions (publish.md §8). At most 12 digits, so exact. */
export function generationOf(version: LedgerVersion): number {
  return Number(version.slice(0, version.indexOf('/')))
}
