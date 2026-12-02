// The edge's decoders (ADR-0038: "a generated decode.gen.ts lifts wire values to domain values at the edge";
// ARCHITECTURE.md §4.1; BL-0107, S0206). `generated/decode.gen.ts` names every `x-ft-type` field of the envelope's
// `meta` and of each operation's `data`; `decodeAnswer` checks each of them with its brand's one check
// (`domain/brands.ts`) on every 2xx answer, before anything else reads it: a value that does not pass (a malformed
// `ledger_version`, a workspace id that is not a registry key, ledger text that is not text, a missing field, a list
// that is not one) makes the whole answer CLIENT_DECODE, so a screen never holds an unchecked branded value. The
// values themselves are passed on unchanged: today's brands are strings (Money and dates, which become other
// values, come with their first fields; BL-0367 also holds ADR-0038's unknown-key check of closed objects).
import { BRANDS, type BrandName } from '../domain/brands'
import { dataBrands, metaBrands } from './generated/decode.gen'

interface BrandField {
  readonly brand: BrandName
  /** Property names from the value's root; `*` is each item of a list. */
  readonly path: readonly string[]
  /** The steps of `path` whose value may be null (then nothing under it is checked); -1 is the value itself. */
  readonly nullAt: readonly number[]
}
export type BrandFields = readonly BrandField[]

const META: BrandFields = metaBrands
const DATA: Readonly<Record<string, Readonly<Partial<Record<string, BrandFields>>>>> = dataBrands

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)

function checkAt(field: BrandField, value: unknown, step: number): boolean {
  if (value === null) return field.nullAt.includes(step - 1)
  if (step === field.path.length) return typeof value === 'string' && BRANDS[field.brand](value) !== null
  const name = field.path[step]
  if (name === '*') return Array.isArray(value) && value.every((item: unknown) => checkAt(field, item, step + 1))
  if (!isRecord(value) || name === undefined || !Object.hasOwn(value, name)) return false
  return checkAt(field, value[name], step + 1)
}

/** Whether every field of `fields` in `value` passes its brand's check. */
export function checkBrands(fields: BrandFields, value: unknown): boolean {
  return fields.every((field) => checkAt(field, value, 0))
}

/** Whether a 2xx answer's `data` (of `method` `path`) and `meta` carry only well-formed branded values. */
export function decodeAnswer(path: string, method: string, answer: { data: unknown; meta: unknown }): boolean {
  const fields = Object.hasOwn(DATA, path) ? DATA[path]?.[method] : undefined
  return checkBrands(META, answer.meta) && (fields === undefined || checkBrands(fields, answer.data))
}
