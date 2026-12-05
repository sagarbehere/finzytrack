// The operations' query limits (S0227 fix round 1, verifier V6): what the contract declares each query parameter
// accepts (`generated/limits.gen.ts`, from contracts/openapi.json), so a page leaves out a value the operation would
// refuse instead of sending it (`useFilters`' `limits`).
import type { InputLimits } from '../domain/filters'
import { queryLimits } from './generated/limits.gen'

/** The query limits of a GET operation, by its path. */
export function queryLimitsOf(path: keyof typeof queryLimits): InputLimits {
  return queryLimits[path]
}
