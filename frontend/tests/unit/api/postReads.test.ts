// @vitest-environment node
// [L2-06] A read served as `POST` (S2538; `src/api/postReads.ts`): it takes the caller's signal, as a `GET` does, so a
// dashboard's run the page no longer wants closes its request; its key is its operation's own, from what it asks; the
// version tracker reads its answer. Must not pass: a `POST` that may change something aborted or asked twice; a path
// that is no read let through `postRead`; a listed path the contract does not call a query.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

import { createApi, postReadQuery } from '../../../src/api/client'
import { AppError } from '../../../src/api/errors'
import { postReadKey } from '../../../src/api/keys'
import { POST_READS } from '../../../src/api/postReads'
import { createVersionTracker } from '../../../src/api/versions'

const KEY = '0123456789abcdef'
const RUN = '/api/w/{ws}/ops/dashboards.run' as const
const params = { path: { ws: KEY } }
const ask = { id: 'year', params: { year: '2026' }, check_only: false }
const ver = (n: number) => `${String(n)}/sha256:${'d'.repeat(64)}`
const ran = { today: '2026-12-14', kinds: [], option_lists: [], params: [], widgets: [], issues: [], issues_total: 0 }
const answer = (data: unknown, version: string | null = null) =>
  new Response(
    JSON.stringify({
      data,
      meta: { request_id: 'r', workspace_id: KEY, ledger_version: version, config_version: null },
    }),
    { status: 200, headers: { 'Content-Type': 'application/json' } },
  )

/** An API over a fetch that gives `answers` in turn, and hangs until its signal when they run out. */
function setup(answers: (() => Response)[] = []) {
  const seen: Request[] = []
  const versions = createVersionTracker(() => undefined)
  versions.setOpen(KEY)
  const fetch = ((request: Request) => {
    seen.push(request)
    const next = answers.shift()
    if (next !== undefined) return Promise.resolve(next())
    return new Promise<Response>((_resolve, reject) => {
      request.signal.addEventListener('abort', () => {
        reject(new DOMException('The operation was aborted.', 'AbortError'))
      })
    })
  }) as unknown as typeof globalThis.fetch
  return { api: createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch, versions }), seen }
}
const failure = (p: Promise<unknown>): Promise<unknown> =>
  p.then(
    () => null,
    (e: unknown) => e,
  )

describe('a read served as POST', () => {
  it('posts what it asks and unwraps the answer', async () => {
    const s = setup([() => answer(ran)])
    const q = postReadQuery(s.api, RUN, params, ask)
    expect(await q.queryFn({ signal: new AbortController().signal })).toEqual(ran)
    expect([s.seen[0]?.method, s.seen[0]?.url]).toEqual(['POST', `http://127.0.0.1:9/api/w/${KEY}/ops/dashboards.run`])
    expect(await s.seen[0]?.json()).toEqual(ask)
  })

  it('aborted, it closes its request and ends as CLIENT_ABORTED', async () => {
    const s = setup()
    const controller = new AbortController()
    const call = failure(postReadQuery(s.api, RUN, params, ask).queryFn({ signal: controller.signal }))
    await Promise.resolve()
    expect(s.seen[0]?.signal.aborted).toBe(false)
    controller.abort()
    const e = await call
    expect(e).toBeInstanceOf(AppError)
    expect((e as AppError).code).toBe('CLIENT_ABORTED')
    expect(s.seen[0]?.signal.aborted).toBe(true)
  })

  it('has its operation’s own key: another question is another key, the same one the same', () => {
    expect(postReadKey(RUN, params, ask)).toEqual(['ws', KEY, 'ledger', RUN, {}, ask])
    expect(postReadKey(RUN, params, { ...ask, params: { year: '2025' } })).not.toEqual(postReadKey(RUN, params, ask))
    expect(() => postReadKey('/api/w/{ws}/ops/dashboards.list' as typeof RUN, params, ask)).toThrow(
      'no declared scope for POST',
    )
  })

  it('an answer older than the ledger seen is asked once more, as a GET’s is', async () => {
    const s = setup([() => answer(ran, ver(9)), () => answer(ran, ver(7)), () => answer(ran, ver(9))])
    await s.api.postRead(RUN, params, ask)
    expect((await s.api.postRead(RUN, params, ask)).meta.ledger_version).toBe(ver(9))
    expect(s.seen).toHaveLength(3)
  })
})

describe('a POST that may change something', () => {
  const STAGE = '/api/w/{ws}/ops/transactions.drafts.stage'

  it('never goes through postRead, whatever the types were told: nothing is sent', async () => {
    const s = setup()
    const e = await failure(s.api.postRead(STAGE as typeof RUN, params, ask, new AbortController().signal))
    expect(String(e)).toContain('is not a read')
    expect(s.seen).toEqual([])
  })

  it('post takes no signal, even one handed to it, and is sent once when its answer is old', async () => {
    const aborted = AbortSignal.abort()
    const s = setup([() => answer(ran, ver(9)), () => answer(ran, ver(7))])
    await s.api.postRead(RUN, params, ask)
    const loose = s.api as unknown as { post(...args: unknown[]): Promise<{ meta: { ledger_version: string } }> }
    expect((await loose.post(STAGE, params, {}, aborted)).meta.ledger_version).toBe(ver(7))
    expect(s.seen).toHaveLength(2)
    expect(s.seen[1]?.signal.aborted).toBe(false)
  })
})

interface Operation {
  readonly path: string
  readonly method: string
  readonly kind: string
}
it('[INV-22] every listed path is a query of the contract (a propose or a stage is none)', () => {
  const file = fileURLToPath(new URL('../../../../contracts/operations.json', import.meta.url))
  const { operations } = JSON.parse(readFileSync(file, 'utf8')) as { operations: readonly Operation[] }
  const queries = operations.filter((o) => o.method === 'POST' && o.kind === 'query').map((o) => o.path)
  expect(POST_READS.filter((p) => !queries.includes(p))).toEqual([])
  expect(queries).not.toContain(STAGED)
})
const STAGED = '/api/w/{ws}/ops/transactions.propose_edit'
