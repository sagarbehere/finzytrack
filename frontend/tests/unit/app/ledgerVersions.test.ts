// The version events reach the one QueryClient (BL-0323, S0206; ADR-0037: "Invalidation is driven by events"): when
// an answer names a newer ledger version, every ledger query of that workspace is invalidated once: those on screen
// are read again (joining a read already running, never cancelling it), the others are read when next shown; the
// query that brought the news is not read again; app queries and another workspace's queries are left alone.
import { QueryObserver } from '@tanstack/vue-query'
import { afterEach, describe, expect, it } from 'vitest'

import { createApi, readQuery } from '../../../src/api/client'
import { createErrorSink } from '../../../src/app/errors'
import { createLedgerVersions } from '../../../src/app/ledgerVersions'
import { createAppQueryClient, DESKTOP_CACHE_BOUNDS } from '../../../src/app/queryClient'

const A = 'aaaaaaaaaaaaaaaa'
const B = 'bbbbbbbbbbbbbbbb'
const ver = (n: number) => `${String(n)}/sha256:${'e'.repeat(64)}`

const unsubscribe: (() => void)[] = []
afterEach(() => {
  for (const u of unsubscribe.splice(0)) u()
})

function setup() {
  const client = createAppQueryClient(DESKTOP_CACHE_BOUNDS, createErrorSink())
  const versions = createLedgerVersions(client)
  versions.setOpen(A)
  const counts = new Map<string, number>()
  const next = new Map<string, number>()
  const hold = new Set<string>()
  const aborted: string[] = []
  const fetch = ((input: Request) => {
    const url = new URL(input.url)
    const ws = /\/api\/w\/([^/]+)\//.exec(url.pathname)?.[1] ?? null
    const k = `${url.pathname}${url.search}`
    counts.set(k, (counts.get(k) ?? 0) + 1)
    const n = next.get(k) ?? 1
    const meta = {
      request_id: 'r',
      workspace_id: ws,
      ledger_version: ws === null ? null : ver(n),
      config_version: null,
    }
    const data = ws === null ? { status: 'ok' } : { total: 0, errors: [] }
    if (hold.has(k))
      return new Promise<Response>((_resolve, reject) => {
        input.signal.addEventListener('abort', () => {
          aborted.push(k)
          reject(new DOMException('aborted', 'AbortError'))
        })
      })
    return Promise.resolve(
      new Response(JSON.stringify({ data, meta }), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )
  }) as unknown as typeof globalThis.fetch
  const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch, versions })
  const watch = (q: { queryKey: readonly unknown[]; queryFn: (c: { signal: AbortSignal }) => Promise<unknown> }) => {
    const o = new QueryObserver(client, { ...q, queryKey: [...q.queryKey] })
    unsubscribe.push(o.subscribe(() => undefined))
    return o
  }
  return { client, api, counts, next, watch, versions, hold, aborted }
}

const settle = async () => {
  for (let i = 0; i < 10; i += 1) await new Promise((r) => setTimeout(r, 0))
}

describe('[BL-0323] [CAP-DATA-EXTERNAL-EDIT] a newer ledger version reads the workspace again', () => {
  it('reads every other ledger query of the workspace once, and not the one that brought it', async () => {
    const s = setup()
    const one = readQuery(s.api, '/api/w/{ws}/ops/ledger.errors', { path: { ws: A }, query: { limit: 1 } })
    const two = readQuery(s.api, '/api/w/{ws}/ops/ledger.errors', { path: { ws: A }, query: { limit: 2 } })
    s.watch(one)
    s.watch(two)
    await settle()
    expect([...s.counts.values()]).toEqual([1, 1])
    // the ledger changed on disk; the next read of `two` brings version 2
    s.next.set('/api/w/aaaaaaaaaaaaaaaa/ops/ledger.errors?limit=2', 2)
    s.next.set('/api/w/aaaaaaaaaaaaaaaa/ops/ledger.errors?limit=1', 2)
    await s.client.refetchQueries({ queryKey: two.queryKey, exact: true })
    await settle()
    expect(s.counts.get('/api/w/aaaaaaaaaaaaaaaa/ops/ledger.errors?limit=1')).toBe(2) // read again by the event
    expect(s.counts.get('/api/w/aaaaaaaaaaaaaaaa/ops/ledger.errors?limit=2')).toBe(2) // only its own refetch
  })

  // must-not-pass (INV-28): another workspace's and the app's queries are not touched
  it('leaves app queries and other workspaces alone', async () => {
    const s = setup()
    const health = readQuery(s.api, '/health', {})
    s.watch(health)
    const errorsA = readQuery(s.api, '/api/w/{ws}/ops/ledger.errors', { path: { ws: A }, query: {} })
    s.watch(errorsA)
    await settle()
    const healthBefore = s.counts.get('/health')
    s.client.setQueryData(['ws', B, 'ledger', 'x', {}, null], { kept: true })
    s.next.set('/api/w/aaaaaaaaaaaaaaaa/ops/ledger.errors', 3)
    await s.client.refetchQueries({ queryKey: errorsA.queryKey, exact: true })
    await settle()
    expect(s.counts.get('/health')).toBe(healthBefore)
    expect(s.client.getQueryState(['ws', B, 'ledger', 'x', {}, null])?.isInvalidated).toBe(false)
  })

  // must-not-pass: A's answers from before a switch shown as current after A→B→A (staleTime is Infinity)
  it('a new open of a workspace marks what the cache holds of it from an earlier open stale', () => {
    const s = setup()
    const key = ['ws', A, 'ledger', '/api/w/{ws}/ops/ledger.errors', {}, null]
    s.client.setQueryData(key, { total: 0, errors: [] })
    expect(s.client.getQueryState(key)?.isInvalidated).toBe(false)
    s.versions.setOpen(null)
    s.versions.setOpen(B)
    expect(s.client.getQueryState(key)?.isInvalidated).toBe(false)
    s.versions.setOpen(A)
    expect(s.client.getQueryState(key)?.isInvalidated).toBe(true)
  })

  // must-not-pass (mutant `cancel-running-reads`): the event cancels a read already running and sends it again
  it('joins a read already running, never cancelling it', async () => {
    const s = setup()
    const one = readQuery(s.api, '/api/w/{ws}/ops/ledger.errors', { path: { ws: A }, query: { limit: 1 } })
    const two = readQuery(s.api, '/api/w/{ws}/ops/ledger.errors', { path: { ws: A }, query: { limit: 2 } })
    s.watch(one)
    s.watch(two)
    await settle()
    s.hold.add('/api/w/aaaaaaaaaaaaaaaa/ops/ledger.errors?limit=1')
    void s.client.refetchQueries({ queryKey: one.queryKey, exact: true })
    await settle()
    s.next.set('/api/w/aaaaaaaaaaaaaaaa/ops/ledger.errors?limit=2', 2)
    await s.client.refetchQueries({ queryKey: two.queryKey, exact: true })
    await settle()
    expect(s.counts.get('/api/w/aaaaaaaaaaaaaaaa/ops/ledger.errors?limit=1')).toBe(2) // the held read, not sent again
    expect(s.aborted).toEqual([])
  })
})
