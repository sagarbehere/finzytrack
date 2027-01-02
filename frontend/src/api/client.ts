// The one API access layer (L2-06; ARCHITECTURE.md §3.1, §4.1; ADR-0038; S0166): every call goes through here, over
// openapi-fetch and the generated types. A call returns the envelope's `{data, meta}`, or throws one AppError
// (src/api/errors.ts); it passes the caller's AbortSignal (ADR-0037); and a workspace call is accepted only from the
// workspace its path named, so an answer from another workspace never reaches a screen (INV-28's client assertion).
// Every request carries the shell token (S0194, BL-0115): the sidecar refuses any other.
// One instance per app (`createApi`, provided by `installApi`), never a module-level client (EP-04).
// Writes (S0195): `post` for the app-scoped POST routes (the switch's open, Stay and Cancel; the quit's begin and Quit
// anyway), each answering its state in the same envelope; a failure is the same one AppError. A press is sent once:
// nothing here retries (ADR-0037, §6.4). What a write changed is refreshed by its caller through the one `afterWrite`
// (S1057, `api/afterWrite.ts`), once the caller knows the outcome. Not yet here: the typed SSE reader (`sse.ts`, with
// the first stream).
// S0206 (BL-0107): every 2xx answer's branded fields are checked (`decode.ts`), or the answer is CLIENT_DECODE.
// S0206 (BL-0323): a GET of a `ledger`-scoped operation (or, since S1057, a `trail`-scoped one: the change log's reads
// pin a ledger read too) feeds its `meta.ledger_version` to the version tracker
// (`versions.ts`, given in the options): a newer one invalidates the workspace's other ledger queries; an older one
// (a late answer, pinned before the ledger changed) is asked once more, and the server's floor (publish.md §3) makes
// the second answer at least as new as what was seen; a second late answer is returned as it is (never a loop).
// S2538: a read that is served as `POST` (the closed list `postReads.ts`) is `postRead`: it takes the caller's signal and
// feeds the version tracker as a `GET` does. `post` takes no signal and is sent once, whatever its path.
import createClient from 'openapi-fetch'
import { inject, type App, type InjectionKey } from 'vue'

import { decodeAnswer } from './decode'
import { clientError, decodeError, decodeSuccess, failureOf, type Meta } from './errors'
import { operations } from './generated/keys.gen'
import type { paths } from './generated/openapi'
import { postReadKey, queryKey, type QueryKey, type ReadParams, type ReadPath } from './keys'
import { isPostRead, type PostReadBody, type PostReadData, type PostReadParams, type PostReadPath } from './postReads'
import type { VersionTracker } from './versions'

export interface ApiOptions {
  /** The backend's origin, e.g. `http://127.0.0.1:52345`. */
  baseUrl: string
  /** The shell token, sent as `X-FT-Token` on every request (S0194; `platform/shellToken.ts`); null sends none. */
  token: string | null
  /** For tests; the platform's fetch otherwise. */
  fetch?: typeof globalThis.fetch
  /** The app's ledger version tracker (BL-0323); without one nothing is tracked. */
  versions?: VersionTracker
}

type ReadData<P extends ReadPath> = paths[P] extends {
  get: { responses: { 200: { content: { 'application/json': { data: infer D } } } } }
}
  ? D
  : never

/** A path of the contract that answers POST. */
export type WritePath = {
  [P in keyof paths]: paths[P] extends { post: { parameters: unknown } } ? P : never
}[keyof paths]
type WriteParams<P extends WritePath> = paths[P] extends { post: { parameters: infer A } } ? A : never
type WriteBody<P extends WritePath> = paths[P] extends {
  post: { requestBody?: { content: { 'application/json': infer B } } }
}
  ? B
  : undefined
type WriteData<P extends WritePath> = paths[P] extends {
  post: { responses: { 200: { content: { 'application/json': { data: infer D } } } } }
}
  ? D
  : never

interface Answer<T> {
  data: T
  meta: Meta
}

export interface Api {
  /** `key`: the query the read fills, if any (left out of the invalidation its own newer answer starts). */
  get<P extends ReadPath>(
    path: P,
    params: ReadParams<P>,
    signal?: AbortSignal,
    key?: QueryKey,
  ): Promise<Answer<ReadData<P>>>
  post<P extends WritePath>(path: P, params: WriteParams<P>, body: WriteBody<P>): Promise<Answer<WriteData<P>>>
  /** A read served as `POST` (`postReads.ts`); it throws for any other path, before anything is sent. */
  postRead<P extends PostReadPath>(
    path: P,
    params: PostReadParams<P>,
    body: PostReadBody<P>,
    signal?: AbortSignal,
    key?: QueryKey,
  ): Promise<Answer<PostReadData<P>>>
}

interface RawResult {
  data?: unknown
  error?: unknown
  response: Response
}
type RawGet = (path: string, init: { params: unknown; signal?: AbortSignal }) => Promise<RawResult>
type RawPost = (path: string, init: { params: unknown; body?: unknown; signal?: AbortSignal }) => Promise<RawResult>

const WORKSPACE_PREFIX = '/api/w/{ws}/'
/** The sidecar admits only requests that carry the shell token in this header (S0194; `app.api.callers`). */
const TOKEN_HEADER = 'X-FT-Token'

function namedWorkspace(params: unknown): unknown {
  if (typeof params !== 'object' || params === null) return undefined
  const path: unknown = (params as { path?: unknown }).path
  return typeof path === 'object' && path !== null ? (path as { ws?: unknown }).ws : undefined
}

export function createApi(options: ApiOptions): Api {
  const client = createClient<paths>({
    baseUrl: options.baseUrl,
    ...(options.token === null ? {} : { headers: { [TOKEN_HEADER]: options.token } }),
    ...(options.fetch === undefined ? {} : { fetch: options.fetch }),
  })
  // The generic GET is typed for one path at a time; this layer checks every answer itself, so it calls it untyped.
  const rawGet = client.GET.bind(client) as unknown as RawGet
  const rawPost = client.POST.bind(client) as unknown as RawPost

  /** The workspace a read of a ledger- or change-log-scoped operation names, if it is one (only those carry a ledger
   * version: a read of the change log pins a ledger read too, S1057). */
  function trackedWorkspace(method: 'get' | 'post', path: string, params: unknown): string | null {
    const table: Readonly<Record<string, Readonly<Partial<Record<string, { scope: string }>>>>> = operations
    const scope = Object.hasOwn(table, path) ? table[path]?.[method]?.scope : undefined
    const ws = namedWorkspace(params)
    return (scope === 'ledger' || scope === 'trail') && typeof ws === 'string' ? ws : null
  }

  const get = (path: string, params: unknown, signal?: AbortSignal, key?: QueryKey): Promise<Answer<unknown>> =>
    tracked(trackedWorkspace('get', path, params), key, () => getOnce(path, params, signal))

  async function postRead(
    path: string,
    params: unknown,
    body: unknown,
    signal?: AbortSignal,
    key?: QueryKey,
  ): Promise<Answer<unknown>> {
    if (!isPostRead(path)) throw new Error(`postRead: POST ${path} is not a read (api/postReads.ts)`)
    return tracked(trackedWorkspace('post', path, params), key, () => postOnce(path, params, body, signal))
  }

  /** A read's answer, judged by the version tracker when the read has a workspace to track. */
  async function tracked(
    ws: string | null,
    key: QueryKey | undefined,
    once: () => Promise<Answer<unknown>>,
  ): Promise<Answer<unknown>> {
    const versions = options.versions
    const ticket = versions === undefined || ws === null ? null : versions.begin(ws)
    const answer = await once()
    if (ticket === null || versions === undefined) return answer
    if (versions.observe(ticket, answer.meta.ledger_version, key ?? null) !== 'older') return answer
    const again = await once()
    versions.observe(ticket, again.meta.ledger_version, key ?? null)
    return again
  }

  async function getOnce(path: string, params: unknown, signal?: AbortSignal): Promise<Answer<unknown>> {
    let result: RawResult
    try {
      result = await rawGet(path, { params, ...(signal === undefined ? {} : { signal }) })
    } catch (thrown) {
      throw failureOf(thrown, signal)
    }
    return answerOf(path, 'get', params, result)
  }

  const post = (path: string, params: unknown, body: unknown): Promise<Answer<unknown>> => postOnce(path, params, body)

  async function postOnce(
    path: string,
    params: unknown,
    body: unknown,
    signal?: AbortSignal,
  ): Promise<Answer<unknown>> {
    let result: RawResult
    try {
      result = await rawPost(path, {
        params,
        ...(body === undefined ? {} : { body }),
        ...(signal === undefined ? {} : { signal }),
      })
    } catch (thrown) {
      throw failureOf(thrown, signal)
    }
    return answerOf(path, 'post', params, result)
  }

  function answerOf(path: string, method: string, params: unknown, result: RawResult): Answer<unknown> {
    const { status, ok } = result.response
    if (!ok) throw decodeError(status, result.error)
    const answer = decodeSuccess(status, result.data)
    if (!decodeAnswer(path, method, answer)) throw clientError('CLIENT_DECODE', status)
    if (path.startsWith(WORKSPACE_PREFIX)) {
      const ws = namedWorkspace(params)
      if (typeof ws !== 'string' || answer.meta.workspace_id !== ws) throw clientError('CLIENT_WRONG_WORKSPACE', status)
    }
    return answer
  }

  return { get: get as Api['get'], post: post as Api['post'], postRead: postRead as Api['postRead'] }
}

/** A read as Vue Query options: its key and its request take the same parameters, and the request the signal. */
export function readQuery<P extends ReadPath>(
  api: Api,
  path: P,
  params: ReadParams<P>,
): { queryKey: QueryKey; queryFn: (context: { signal: AbortSignal }) => Promise<ReadData<P>> } {
  const key = queryKey(path, params)
  return {
    queryKey: key,
    queryFn: async ({ signal }) => (await api.get(path, params, signal, key)).data,
  }
}

/** A read as Vue Query options that keeps the answer's `meta` with its data (S0226): a page that compares generations
 * (the totals footer against the rows, A-transactions.md B.1.3 "One generation, one count") reads `ledger_version`.
 * Its key is the op's generated key marked `answer`, so it never shares an entry with `readQuery`'s data-only one. */
export function readAnswerQuery<P extends ReadPath>(
  api: Api,
  path: P,
  params: ReadParams<P>,
): { queryKey: QueryKey; queryFn: (context: { signal: AbortSignal }) => Promise<Answer<ReadData<P>>> } {
  const key = [...queryKey(path, params), 'answer']
  return {
    queryKey: key,
    queryFn: ({ signal }) => api.get(path, params, signal, key),
  }
}

/** A read served as `POST` as Vue Query options (S2538): its key is its operation's own, from what it asks, and its
 * request takes the signal, so a read nobody wants any more closes its request. `more`: what else the page tells its
 * questions apart by, at the key's end (the day a dashboard is asked on). */
export function postReadQuery<P extends PostReadPath>(
  api: Api,
  path: P,
  params: PostReadParams<P>,
  body: PostReadBody<P>,
  more: QueryKey = [],
): { queryKey: QueryKey; queryFn: (context: { signal: AbortSignal }) => Promise<PostReadData<P>> } {
  const key = [...postReadKey(path, params, body), ...more]
  return {
    queryKey: key,
    queryFn: async ({ signal }) => (await api.postRead(path, params, body, signal, key)).data,
  }
}

const apiKey: InjectionKey<Api> = Symbol('ft-api')

export function installApi(app: App, api: Api): void {
  app.provide(apiKey, api)
}

/** The app's API, inside a component or composable of an app that installed one. */
export function useApi(): Api {
  const api = inject(apiKey)
  if (api === undefined) throw new Error('useApi: no API installed')
  return api
}
