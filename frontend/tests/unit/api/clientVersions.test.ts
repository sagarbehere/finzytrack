// @vitest-environment node
// The API layer feeds every ledger answer's `meta.ledger_version` to the version tracker (BL-0323, S0206; ADR-0037).
// A read that comes back with a lower number than the open has already seen was pinned before the ledger changed
// (a late answer): it is asked once more, and the server's floor (publish.md §3) makes the second answer at least as
// new as what was seen, so the screen never keeps the older data as current. Once only: never a loop.
import { describe, expect, it } from 'vitest'

import { createApi, readQuery } from '../../../src/api/client'
import { createVersionTracker } from '../../../src/api/versions'

const KEY = '0123456789abcdef'
const ver = (n: number) => `${String(n)}/sha256:${'d'.repeat(64)}`
const body = (n: number | null, ws: string | null = KEY) => ({
  data: { total: 0, errors: [] },
  meta: { request_id: 'r', workspace_id: ws, ledger_version: n === null ? null : ver(n), config_version: null },
})

function setup(versions: (number | null)[]) {
  const invalidated: { ws: string; except: readonly unknown[] | null }[] = []
  const tracker = createVersionTracker((ws, except) => {
    invalidated.push({ ws, except })
  })
  tracker.setOpen(KEY)
  invalidated.length = 0 // the open's own invalidation
  let i = 0
  const urls: string[] = []
  const fetch = ((input: Request) => {
    urls.push(input.url)
    const n = versions[Math.min(i, versions.length - 1)] ?? null
    i += 1
    const path = new URL(input.url).pathname
    const answer = path === '/health' ? { data: { status: 'ok' }, meta: body(n, null).meta } : body(n)
    return Promise.resolve(
      new Response(JSON.stringify(answer), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )
  }) as unknown as typeof globalThis.fetch
  const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch, versions: tracker })
  return { api, tracker, invalidated, urls }
}

const errorsPath = '/api/w/{ws}/ops/ledger.errors' as const
const params = { path: { ws: KEY }, query: {} }

describe('[BL-0323] the API layer and the ledger version', () => {
  it('a newer answer of a read invalidates the workspace, leaving that read out', async () => {
    const s = setup([3, 4])
    const q = readQuery(s.api, errorsPath, params)
    await q.queryFn({ signal: new AbortController().signal })
    await q.queryFn({ signal: new AbortController().signal })
    expect(s.invalidated).toEqual([{ ws: KEY, except: q.queryKey }])
  })

  // must-not-pass: a late (lower) answer is not returned as the screen's data while a second ask can do better
  it('asks once more when the answer is older than what the open has seen, and returns the second answer', async () => {
    const s = setup([9, 7, 9])
    await s.api.get(errorsPath, params)
    const answer = await s.api.get(errorsPath, params)
    expect(answer.meta.ledger_version).toBe(ver(9))
    expect(s.urls).toHaveLength(3)
  })

  it('asks once more only: a second late answer is returned as it is (no loop)', async () => {
    const s = setup([9, 7, 6, 5])
    await s.api.get(errorsPath, params)
    const answer = await s.api.get(errorsPath, params)
    expect(answer.meta.ledger_version).toBe(ver(6))
    expect(s.urls).toHaveLength(3)
  })

  it('an app route is not tracked', async () => {
    const s = setup([5])
    await s.api.get('/health', {})
    expect(s.tracker.begin(KEY)).not.toBeNull()
    expect(s.invalidated).toEqual([])
  })

  it('an answer for a workspace that is no longer open is not tracked', async () => {
    const s = setup([3, 9])
    await s.api.get(errorsPath, params)
    s.tracker.setOpen(null)
    s.tracker.setOpen('ffffffffffffffff')
    s.invalidated.length = 0
    await s.api.get(errorsPath, params)
    expect(s.invalidated).toEqual([])
    expect(s.urls).toHaveLength(2)
  })
})

// S1057 (BL-1043): a read of the change log (`x-ft-scope: trail`) pins a ledger read on the server, so its answer's
// version is followed like a ledger read's. Must not pass: a trail read that tells the tracker nothing.
describe('[BL-1043] a read of the change log is followed by its ledger version', () => {
  it('a newer answer of changes.get invalidates the workspace, leaving that read out', async () => {
    const invalidated: { ws: string; except: readonly unknown[] | null }[] = []
    const tracker = createVersionTracker((ws, except) => {
      invalidated.push({ ws, except })
    })
    tracker.setOpen(KEY)
    invalidated.length = 0
    let n = 3
    const fetch = (() => {
      const meta = { request_id: 'r', workspace_id: KEY, ledger_version: ver(n), config_version: null }
      n += 1
      return Promise.resolve(
        new Response(JSON.stringify({ data: { change: null, code: null }, meta }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
    }) as unknown as typeof globalThis.fetch
    const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch, versions: tracker })
    const q = readQuery(api, '/api/w/{ws}/ops/changes.get', { path: { ws: KEY }, query: { change_id: 'c' } })
    expect(q.queryKey[2]).toBe('trail')
    await q.queryFn({ signal: new AbortController().signal })
    await q.queryFn({ signal: new AbortController().signal })
    expect(invalidated).toEqual([{ ws: KEY, except: q.queryKey }])
  })
})
