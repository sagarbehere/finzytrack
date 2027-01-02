// Query keys (ADR-0037; ARCHITECTURE.md §3.2; L2-03, S0166). A key is built from the operation's declared scope
// (`x-ft-scope`, generated into keys.gen.ts from the contract), never by hand:
//   app scope:           ['app', path, pathParams, query]
//   ledger/config/trail scope: ['ws', ws, scope, path, otherPathParams, query] (`trail`: the change log, S1057)
// Every path and query parameter the request sends is in its key, so two such requests that may answer differently
// never share an entry (`staleTime: Infinity` would keep the wrong answer; S0166 verifier F1). Stated limit (S0166
// round 2, V2-1): header and cookie parameters are not in the key; no GET declares one today, and the first that
// does must add them here.
// `ws` is the same `{ws}` path parameter the request sends (ADR-0018: no global "current workspace"), so two
// workspaces never share a key below ['ws'] and a switch never shows another workspace's data (INV-28); and every
// key of one workspace and scope shares the prefix ['ws', ws, scope], which the event invalidation will use.
import type { paths } from './generated/openapi'
import { operations } from './generated/keys.gen'
import type { PostReadBody, PostReadParams, PostReadPath } from './postReads'

type Scope = 'app' | 'ledger' | 'config' | 'trail'
type OperationTable = Readonly<Record<string, Readonly<Partial<Record<string, { scope: Scope }>>>>>

interface KeyParams {
  path?: Readonly<Record<string, unknown>>
  query?: Readonly<Record<string, unknown>>
}

/** A path of the contract that answers GET. */
export type ReadPath = {
  [P in keyof paths]: paths[P] extends { get: { parameters: unknown } } ? P : never
}[keyof paths]
export type ReadParams<P extends ReadPath> = paths[P] extends { get: { parameters: infer A } } ? A : never

export type QueryKey = readonly unknown[]

/** The key of a read of `path` with `params`, by the scope `table` declares. Fails closed on an undeclared path. A
 * `POST` read (S2538) has its body where a `GET` has its query: both are what the read asks. */
export function keyFor(table: OperationTable, path: string, params: KeyParams, post?: { body: unknown }): QueryKey {
  const method = post === undefined ? 'get' : 'post'
  const scope = Object.hasOwn(table, path) ? table[path]?.[method]?.scope : undefined
  if (scope === undefined) throw new Error(`no declared scope for ${method.toUpperCase()} ${path}`)
  const query = post === undefined ? (params.query ?? null) : post.body
  if (scope === 'app') return ['app', path, params.path ?? {}, query]
  const { ws, ...rest } = params.path ?? {}
  if (typeof ws !== 'string' || ws === '')
    throw new Error(`${method.toUpperCase()} ${path} is workspace-scoped and needs its ws`)
  return ['ws', ws, scope, path, rest, query]
}

/** The query key of a GET of the contract. */
export function queryKey<P extends ReadPath>(path: P, params: ReadParams<P>): QueryKey {
  return keyFor(operations, path, params as KeyParams)
}

/** The query key of a `POST` read (`postReads.ts`): what it asks, its body, is in it. */
export function postReadKey<P extends PostReadPath>(
  path: P,
  params: PostReadParams<P>,
  body: PostReadBody<P>,
): QueryKey {
  return keyFor(operations, path, params, { body })
}
