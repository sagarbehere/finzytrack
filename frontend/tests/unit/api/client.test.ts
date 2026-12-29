// @vitest-environment node
// The one API access layer (L2-06; ARCHITECTURE.md §3.1, §4.1; ADR-0038): a call unwraps the envelope, turns every
// failure into one AppError (L2-05), passes the caller's AbortSignal (ADR-0037: a switch aborts its queries), and a
// workspace call is accepted only from the workspace its path named (INV-28's `meta.workspace_id` client assertion,
// BL-0028, BL-0107). The fetch is a stub: no server runs.
import { describe, expect, it } from 'vitest'
import { createApp } from 'vue'

import { createApi, installApi, readAnswerQuery, readQuery, useApi } from '../../../src/api/client'
import { AppError } from '../../../src/api/errors'
import { queryKey } from '../../../src/api/keys'

const base = 'http://127.0.0.1:9'
const meta = (workspace_id: string | null) => ({
  request_id: 'req-1',
  workspace_id,
  ledger_version: null,
  config_version: null,
})
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

function stub(answer: (request: Request) => Response | Promise<Response>) {
  const seen: Request[] = []
  const fetch = async (input: Request) => {
    seen.push(input)
    return answer(input)
  }
  return { fetch: fetch as unknown as typeof globalThis.fetch, seen }
}

// Only /health exists in the contract today; a workspace path is reached through the untyped call.
type LooseGet = (path: string, params: unknown, signal?: AbortSignal) => Promise<{ data: unknown; meta: unknown }>
const looseGet =
  (api: ReturnType<typeof createApi>): LooseGet =>
  (path, params, signal) =>
    api.get(path as '/health', params as Record<string, never>, signal)

async function caught(p: Promise<unknown>): Promise<AppError> {
  const e: unknown = await p.then(
    () => undefined,
    (thrown: unknown) => thrown,
  )
  expect(e).toBeInstanceOf(AppError)
  return e as AppError
}

describe('[L2-06] a call through the API layer', () => {
  it('S0194: carries the shell token on every request, as the X-FT-Token header', async () => {
    const s = stub(() => json(200, { data: { status: 'ok', version: '0.4.0' }, meta: meta(null) }))
    const api = createApi({ baseUrl: base, token: 'T'.repeat(43), fetch: s.fetch })
    await api.get('/health', {})
    await api.get('/health', {})
    expect(s.seen.map((r) => r.headers.get('X-FT-Token'))).toEqual(['T'.repeat(43), 'T'.repeat(43)])
    expect(s.seen[0]?.url).not.toContain('T'.repeat(43)) // never in a URL
  })

  it('S0194: sends no token header when it has none (the sidecar refuses the request)', async () => {
    const s = stub(() => json(200, { data: { status: 'ok', version: '0.4.0' }, meta: meta(null) }))
    await createApi({ baseUrl: base, token: null, fetch: s.fetch }).get('/health', {})
    expect(s.seen[0]?.headers.has('X-FT-Token')).toBe(false)
  })

  it('unwraps data and returns meta', async () => {
    const s = stub(() => json(200, { data: { status: 'ok', version: '0.4.0' }, meta: meta(null) }))
    const answer = await createApi({ baseUrl: base, token: null, fetch: s.fetch }).get('/health', {})
    expect(answer).toEqual({ data: { status: 'ok', version: '0.4.0' }, meta: meta(null) })
    expect(s.seen[0]?.url).toBe(`${base}/health`)
    expect(s.seen[0]?.method).toBe('GET')
  })

  it('throws the decoded AppError of an error answer', async () => {
    const body = {
      error: {
        code: 'ROUTE_NOT_FOUND',
        class: 'not_found',
        message: 'This address does not exist in this version of Finzytrack.',
        data_safe: true,
        next_step: 'Quit Finzytrack and open it again.',
        issues: [],
        retryable: false,
        retry_after_ms: null,
        details: null,
        correlation_id: 'req-1',
        outcome: null, // S1052: the server's outcome for the code
      },
      meta: meta(null),
    }
    const s = stub(() => json(404, body))
    const e = await caught(createApi({ baseUrl: base, token: null, fetch: s.fetch }).get('/health', {}))
    expect(e.code).toBe('ROUTE_NOT_FOUND')
    expect(e.message).toBe('This address does not exist in this version of Finzytrack.')
    expect(e.status).toBe(404)
  })

  it.each([
    ['an HTML error page', () => new Response('<html>Bad gateway</html>', { status: 502 })],
    ['a 2xx that is not JSON', () => new Response('ok', { status: 200 })],
    ['a 2xx without the envelope', () => json(200, { status: 'ok' })],
  ])('throws CLIENT_DECODE for %s', async (_label, answer) => {
    const e = await caught(createApi({ baseUrl: base, token: null, fetch: stub(answer).fetch }).get('/health', {}))
    expect(e.code).toBe('CLIENT_DECODE')
  })

  it('throws CLIENT_NETWORK when no answer came', async () => {
    const s = stub(() => Promise.reject(new TypeError('Load failed')))
    expect((await caught(createApi({ baseUrl: base, token: null, fetch: s.fetch }).get('/health', {}))).code).toBe(
      'CLIENT_NETWORK',
    )
  })

  it("passes the caller's signal, and an aborted call is CLIENT_ABORTED", async () => {
    const controller = new AbortController()
    const s = stub(
      (request) =>
        new Promise<Response>((_resolve, reject) => {
          request.signal.addEventListener('abort', () => {
            reject(new DOMException('The operation was aborted.', 'AbortError'))
          })
        }),
    )
    const call = createApi({ baseUrl: base, token: null, fetch: s.fetch }).get('/health', {}, controller.signal)
    controller.abort()
    expect((await caught(call)).code).toBe('CLIENT_ABORTED')
    expect(s.seen[0]?.signal.aborted).toBe(true)
  })
})

describe('[L2-06] a write through the API layer (S0195)', () => {
  const idle = {
    phase: 'IDLE',
    target: null,
    previous: null,
    text: null,
    job: null,
    stay: false,
    end: null,
    notices: [],
  }

  it('posts its JSON body to the path with its parameter, with the shell token, and unwraps the answer', async () => {
    const s = stub(() => json(200, { data: idle, meta: meta(null) }))
    const api = createApi({ baseUrl: base, token: 'T'.repeat(43), fetch: s.fetch })
    const answer = await api.post('/api/workspaces/{key}/open', { path: { key: 'k1' } }, { retry: true })
    expect(answer.data).toEqual(idle)
    const sent = s.seen[0]
    expect([sent?.method, sent?.url, sent?.headers.get('X-FT-Token')]).toEqual([
      'POST',
      `${base}/api/workspaces/k1/open`,
      'T'.repeat(43),
    ])
    expect(await sent?.json()).toEqual({ retry: true })
  })

  it('sends no body to a route that takes none', async () => {
    const s = stub(() => json(200, { data: idle, meta: meta(null) }))
    await createApi({ baseUrl: base, token: null, fetch: s.fetch }).post('/api/switch/stay', {}, undefined)
    expect([s.seen[0]?.method, await s.seen[0]?.text()]).toEqual(['POST', ''])
  })

  it('throws the one AppError of a refused write, and CLIENT_NETWORK when no answer came', async () => {
    const error = {
      code: 'OPEN_UNDER_WAY',
      class: 'conflict',
      message: 'm',
      data_safe: true,
      next_step: 'n',
      issues: [],
      retryable: false,
      retry_after_ms: null,
      details: null,
      correlation_id: 'c',
      outcome: null, // S1052: the server's outcome for the code
    }
    const refused = stub(() => json(409, { error, meta: meta(null) }))
    const api = createApi({ baseUrl: base, token: null, fetch: refused.fetch })
    const e = await caught(api.post('/api/switch/cancel', {}, undefined))
    expect([e.code, e.message, e.nextStep, e.status]).toEqual(['OPEN_UNDER_WAY', 'm', 'n', 409])
    const down = stub(() => Promise.reject(new TypeError('Load failed')))
    const facts = { saving: true, waiting: 0, recovering: false, making: 0 }
    const call = createApi({ baseUrl: base, token: null, fetch: down.fetch }).post('/api/app/quiesce/anyway', {}, facts)
    expect((await caught(call)).code).toBe('CLIENT_NETWORK')
  })
})

describe('[INV-28] a workspace call is accepted only from the workspace it named', () => {
  const path = '/api/w/{ws}/accounts'
  // Workspace ids are registry keys (16 lower-case hex digits): since S0206 the decoder refuses any other (BL-0107).
  const WS_A = 'aaaaaaaaaaaaaaaa'
  const WS_B = 'bbbbbbbbbbbbbbbb'

  it('accepts the answer of the named workspace', async () => {
    const s = stub(() => json(200, { data: [], meta: meta(WS_A) }))
    const get = looseGet(createApi({ baseUrl: base, token: null, fetch: s.fetch }))
    expect(await get(path, { path: { ws: WS_A } })).toEqual({ data: [], meta: meta(WS_A) })
    expect(s.seen[0]?.url).toBe(`${base}/api/w/${WS_A}/accounts`)
  })

  // must-not-pass
  it.each([
    ['another workspace', WS_B],
    ['no workspace', null],
  ])('refuses the answer of %s as CLIENT_WRONG_WORKSPACE', async (_label, served) => {
    const s = stub(() => json(200, { data: [], meta: meta(served) }))
    const get = looseGet(createApi({ baseUrl: base, token: null, fetch: s.fetch }))
    const e = await caught(get(path, { path: { ws: WS_A } }))
    expect(e.code).toBe('CLIENT_WRONG_WORKSPACE')
  })
})

describe('[L2-03] a read query', () => {
  it('uses the same parameters for its key and its request, and consumes the signal', async () => {
    const s = stub(() => json(200, { data: { status: 'ok', version: '0.4.0' }, meta: meta(null) }))
    const q = readQuery(createApi({ baseUrl: base, token: null, fetch: s.fetch }), '/health', {})
    expect(q.queryKey).toEqual(queryKey('/health', {}))
    const controller = new AbortController()
    expect(await q.queryFn({ signal: controller.signal })).toEqual({ status: 'ok', version: '0.4.0' })
    // S0166 verifier F3: the request follows the query's own signal (Vue Query aborts it on a switch)
    expect(s.seen[0]?.signal.aborted).toBe(false)
    controller.abort()
    expect(s.seen[0]?.signal.aborted).toBe(true)
  })

  it('S0226: readAnswerQuery keeps the meta (the generation) with the data, under its own key', async () => {
    const m = { ...meta(null), ledger_version: `7/sha256:${'c'.repeat(64)}` }
    const s = stub(() => json(200, { data: { status: 'ok', version: '0.4.0' }, meta: m }))
    const q = readAnswerQuery(createApi({ baseUrl: base, token: null, fetch: s.fetch }), '/health', {})
    expect(q.queryKey).toEqual([...queryKey('/health', {}), 'answer']) // never readQuery's entry
    const controller = new AbortController()
    expect(await q.queryFn({ signal: controller.signal })).toEqual({
      data: { status: 'ok', version: '0.4.0' },
      meta: m,
    })
    controller.abort()
    expect(s.seen[0]?.signal.aborted).toBe(true)
  })
})

const Root = {}

describe('[L2-06] one API per app', () => {
  it('is what the code of that app reads', () => {
    const app = createApp(Root)
    const api = createApi({ baseUrl: base, token: null })
    installApi(app, api)
    expect(app.runWithContext(() => useApi())).toBe(api)
  })

  it('is refused when none is installed', () => {
    expect(() => createApp(Root).runWithContext(() => useApi())).toThrow('no API installed')
  })
})
