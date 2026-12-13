// The one QueryClient (L2-03; ADR-0037; ARCHITECTURE.md §3.2, §6.4) declares its bound (INV-10: gcTime and a cap
// on cached queries, with eviction), keeps ledger-derived data until an event invalidates it (staleTime: Infinity),
// leaves Retry to the user (no automatic retry), and sends every query or mutation error to the one error path once,
// unless a query asks for its error as state (`meta.errors: 'state'`). A cancelled query is never shown.
import { CancelledError, InfiniteQueryObserver, QueryObserver } from '@tanstack/vue-query'
import { describe, expect, it, vi } from 'vitest'

import { clientError } from '../../../src/api/errors'
import { createErrorSink } from '../../../src/app/errors'
import { createAppQueryClient, DESKTOP_CACHE_BOUNDS } from '../../../src/app/queryClient'

const bounds = { gcTimeMs: 60_000, maxQueries: 3, maxListPages: 10 }

describe('[L2-03][INV-10] the QueryClient declares its bound', () => {
  it('has a finite gcTime, staleTime Infinity and no automatic retry', () => {
    const client = createAppQueryClient(bounds, createErrorSink())
    const q = client.getDefaultOptions().queries
    expect(q?.gcTime).toBe(60_000)
    expect(q?.staleTime).toBe(Infinity)
    expect(q?.retry).toBe(false)
    expect(client.getDefaultOptions().mutations?.retry).toBe(false)
  })

  it('has desktop defaults that are finite', () => {
    expect(Number.isSafeInteger(DESKTOP_CACHE_BOUNDS.gcTimeMs)).toBe(true)
    expect(Number.isSafeInteger(DESKTOP_CACHE_BOUNDS.maxQueries)).toBe(true)
    expect(DESKTOP_CACHE_BOUNDS.maxQueries).toBeGreaterThan(0)
    expect(DESKTOP_CACHE_BOUNDS.maxListPages).toBe(10) // 1,000 transactions at 100 a page (B.1.3)
  })

  // must-not-pass: a client without a bound is refused
  it.each([
    ['an infinite gcTime', { gcTimeMs: Infinity, maxQueries: 3, maxListPages: 10 }],
    ['no cap', { gcTimeMs: 60_000, maxQueries: Infinity, maxListPages: 10 }],
    ['a zero cap', { gcTimeMs: 60_000, maxQueries: 0, maxListPages: 10 }],
    ['a negative gcTime', { gcTimeMs: -1, maxQueries: 3, maxListPages: 10 }],
    ['a fractional cap', { gcTimeMs: 60_000, maxQueries: 2.5, maxListPages: 10 }],
    // S0226: the pages one paged list holds are bounded too (INV-10)
    ['no page bound', { gcTimeMs: 60_000, maxQueries: 3, maxListPages: Infinity }],
    ['a zero page bound', { gcTimeMs: 60_000, maxQueries: 3, maxListPages: 0 }],
  ])('refuses %s', (_label, b) => {
    expect(() => createAppQueryClient(b, createErrorSink())).toThrow()
  })

  it('evicts the oldest unobserved queries above the cap', () => {
    const client = createAppQueryClient(bounds, createErrorSink())
    for (const n of [1, 2, 3, 4, 5]) client.setQueryData(['app', `/q${String(n)}`, null], n)
    const keys = client
      .getQueryCache()
      .getAll()
      .map((q) => q.queryKey[1])
    expect(keys).toEqual(['/q3', '/q4', '/q5'])
  })

  it('never evicts an observed query', () => {
    const client = createAppQueryClient(bounds, createErrorSink())
    client.setQueryData(['app', '/watched', null], 0)
    const observer = new QueryObserver(client, { queryKey: ['app', '/watched', null], queryFn: () => 0 })
    const unsubscribe = observer.subscribe(() => undefined)
    for (const n of [1, 2, 3, 4, 5]) client.setQueryData(['app', `/q${String(n)}`, null], n)
    const keys = client
      .getQueryCache()
      .getAll()
      .map((q) => q.queryKey[1])
    expect(keys).toContain('/watched')
    expect(keys).toHaveLength(3)
    unsubscribe()
  })
  // S0166 verifier F5: a query made by an observer (useQuery's path) is added before its observer subscribes, so
  // with the cap full of observed queries it is the only one without an observer, and must not be the one dropped.
  it('keeps a query just added by an observer when the cap is full of observed queries', () => {
    const client = createAppQueryClient(bounds, createErrorSink())
    const watch = (name: string) =>
      new QueryObserver(client, { queryKey: ['app', name, null], queryFn: () => 0, enabled: false }).subscribe(
        () => undefined,
      )
    const unsubscribe = ['/w1', '/w2', '/w3', '/new'].map(watch)
    const keys = client
      .getQueryCache()
      .getAll()
      .map((q) => q.queryKey[1])
    expect(keys).toEqual(['/w1', '/w2', '/w3', '/new'])
    unsubscribe.forEach((u) => {
      u()
    })
  })
})

describe('[L2-05] query and mutation errors reach the one error path once', () => {
  it('records a failing query once', async () => {
    const sink = createErrorSink()
    const client = createAppQueryClient(bounds, sink)
    const error = clientError('CLIENT_NETWORK')
    await expect(
      client.query({
        queryKey: ['app', '/fails', null],
        queryFn: () => Promise.reject(error),
      }),
    ).rejects.toBe(error)
    // a caller that also presents what it caught adds nothing
    sink.present(error)
    expect(sink.notices.value.map((n) => n.error)).toEqual([error])
  })

  it('records nothing for a query that asks for its error as state', async () => {
    const sink = createErrorSink()
    const client = createAppQueryClient(bounds, sink)
    await expect(
      client.query({
        queryKey: ['app', '/state', null],
        queryFn: () => Promise.reject(clientError('CLIENT_NETWORK')),
        meta: { errors: 'state' },
      }),
    ).rejects.toBeDefined()
    expect(sink.notices.value).toEqual([])
  })

  it('records nothing for a cancelled query', async () => {
    const sink = createErrorSink()
    const client = createAppQueryClient(bounds, sink)
    await expect(
      client.query({ queryKey: ['app', '/cancelled', null], queryFn: () => Promise.reject(new CancelledError()) }),
    ).rejects.toBeDefined()
    await expect(
      client.query({
        queryKey: ['app', '/aborted', null],
        queryFn: () => Promise.reject(clientError('CLIENT_ABORTED')),
      }),
    ).rejects.toBeDefined()
    expect(sink.notices.value).toEqual([])
  })

  it('records a failing mutation once, unless it asks for its error as state', async () => {
    const sink = createErrorSink()
    const client = createAppQueryClient(bounds, sink)
    const error = clientError('CLIENT_NETWORK')
    const run = (meta?: { errors: 'state' }) =>
      client
        .getMutationCache()
        .build(client, { mutationFn: () => Promise.reject(error), ...(meta ? { meta } : {}) })
        .execute(undefined)
    await expect(run()).rejects.toBe(error)
    await expect(run({ errors: 'state' })).rejects.toBe(error)
    expect(sink.notices.value.map((n) => n.error)).toEqual([error])
  })
})

describe('[BL-0352] a query error goes with its workspace and its Retry (S0203)', () => {
  it('an error of a workspace that is not the open one is not recorded (S0198 verifier Q4)', async () => {
    const sink = createErrorSink()
    const client = createAppQueryClient(bounds, sink)
    sink.setOpenWorkspace('ws-new')
    const fail = (ws: string) =>
      client.query({
        queryKey: ['ws', ws, 'ledger', '/x', {}, null],
        queryFn: () => Promise.reject(clientError('CLIENT_NETWORK')),
      })
    await expect(fail('ws-old')).rejects.toBeDefined() // a read of the workspace switched away, failing afterwards
    expect(sink.notices.value).toEqual([])
    await expect(fail('ws-new')).rejects.toBeDefined()
    expect(sink.notices.value).toHaveLength(1)
  })

  it('with no workspace open, no workspace error is recorded; an app error still is', async () => {
    const sink = createErrorSink()
    const client = createAppQueryClient(bounds, sink)
    await expect(
      client.query({
        queryKey: ['ws', 'w', 'ledger', '/x', {}, null],
        queryFn: () => Promise.reject(clientError('CLIENT_NETWORK')),
      }),
    ).rejects.toBeDefined()
    expect(sink.notices.value).toEqual([])
    await expect(
      client.query({ queryKey: ['app', '/x', {}, null], queryFn: () => Promise.reject(clientError('CLIENT_NETWORK')) }),
    ).rejects.toBeDefined()
    expect(sink.notices.value).toHaveLength(1)
  })

  it('Try again reads the failed query once, and the data then shows (§6.7: a retryable toast whose Retry succeeds)', async () => {
    const sink = createErrorSink()
    const client = createAppQueryClient(bounds, sink)
    let calls = 0
    const key = ['app', '/flaky', {}, null]
    const observer = new QueryObserver(client, {
      queryKey: key,
      queryFn: () => {
        calls += 1
        return calls === 1 ? Promise.reject(clientError('CLIENT_NETWORK')) : Promise.resolve('data')
      },
    })
    const off = observer.subscribe(() => undefined)
    await vi.waitFor(() => {
      expect(sink.notices.value).toHaveLength(1)
    })
    const [notice] = sink.notices.value
    expect(notice?.at).toBeGreaterThan(0)
    notice?.retry?.()
    notice?.retry?.() // a second press while the read runs joins it
    await vi.waitFor(() => {
      expect(client.getQueryData(key)).toBe('data')
    })
    expect(calls).toBe(2)
    off()
  })

  it('a non-retryable error carries no Retry', async () => {
    const sink = createErrorSink()
    const client = createAppQueryClient(bounds, sink)
    await expect(
      client.query({
        queryKey: ['app', '/bad', {}, null],
        queryFn: () => Promise.reject(clientError('CLIENT_DECODE')),
      }),
    ).rejects.toBeDefined()
    expect(sink.notices.value[0]?.retry).toBeNull()
  })
})

describe('[BL-0460] a first-page list is not read again on a window refocus (S0263)', () => {
  it('after an invalidation, a refocus reads an ordinary query again and leaves a first-page list alone', async () => {
    const { focusManager } = await import('@tanstack/vue-query')
    const client = createAppQueryClient(bounds, createErrorSink())
    client.mount() // as the app's plugin does: the client follows the window's focus
    const reads = { list: 0, other: 0 }
    const list = new QueryObserver(client, {
      queryKey: ['ws', 'k', 'ledger', 'list'],
      queryFn: () => ++reads.list,
      meta: { refresh: 'first-page' },
    })
    const other = new QueryObserver(client, { queryKey: ['ws', 'k', 'ledger', 'other'], queryFn: () => ++reads.other })
    const offList = list.subscribe(() => undefined)
    const offOther = other.subscribe(() => undefined)
    await vi.waitFor(() => {
      expect(reads).toEqual({ list: 1, other: 1 })
      expect(client.isFetching()).toBe(0)
    })
    // both out of date and not read (as a mark leaves the lists it does not read again: `useMarkReviewed`)
    for (const q of client.getQueryCache().findAll({ queryKey: ['ws'] })) q.invalidate()
    expect(reads).toEqual({ list: 1, other: 1 })
    focusManager.setFocused(false)
    focusManager.setFocused(true)
    await vi.waitFor(() => {
      expect(reads.other).toBe(2)
    })
    // must-not-pass: the first-page list read again (every held page, each a whole-trail scan)
    expect(reads.list).toBe(1)
    focusManager.setFocused(undefined)
    offList()
    offOther()
    client.unmount()
  })
})

describe('[BL-0466] a first-page list whose read failed is read again on a window refocus (S0302)', () => {
  const refocus = async () => {
    const { focusManager } = await import('@tanstack/vue-query')
    focusManager.setFocused(false)
    focusManager.setFocused(true)
    focusManager.setFocused(undefined)
  }

  it('its first read failed: a refocus reads it again, as Try again would', async () => {
    const client = createAppQueryClient(bounds, createErrorSink())
    client.mount()
    let reads = 0
    const list = new QueryObserver(client, {
      queryKey: ['ws', 'k', 'ledger', 'list'],
      queryFn: () => {
        reads += 1
        return reads === 1 ? Promise.reject(clientError('CLIENT_DECODE')) : Promise.resolve(reads)
      },
      meta: { refresh: 'first-page', errors: 'state' },
    })
    const off = list.subscribe(() => undefined)
    await vi.waitFor(() => {
      expect(list.getCurrentResult().status).toBe('error')
    })
    await refocus()
    // must-not-pass: the failed list left alone until Try again, ⌘R or the next ledger version (BL-0460's rule alone)
    await vi.waitFor(() => {
      expect(list.getCurrentResult().data).toBe(2)
    })
    // read once it succeeded: the BL-0460 rule again (no read on the next refocus)
    await refocus()
    await new Promise((r) => setTimeout(r, 20))
    expect(reads).toBe(2)
    off()
    client.unmount()
  })

  // @regression-guard (S0302): the must-not-pass of a loosening that reads every held page again on a refocus
  it('a failed next page is that end’s: a refocus does not read the held pages again', async () => {
    const client = createAppQueryClient(bounds, createErrorSink())
    client.mount()
    let reads = 0
    const list = new InfiniteQueryObserver(client, {
      queryKey: ['ws', 'k', 'ledger', 'paged'],
      queryFn: ({ pageParam }: { pageParam: number }) => {
        reads += 1
        return pageParam === 0 ? Promise.resolve({ at: 0 }) : Promise.reject(clientError('CLIENT_DECODE'))
      },
      initialPageParam: 0,
      getNextPageParam: (_last: unknown, all: unknown[]) => all.length,
      meta: { refresh: 'first-page', errors: 'state' },
    })
    const off = list.subscribe(() => undefined)
    await vi.waitFor(() => {
      expect(list.getCurrentResult().status).toBe('success')
    })
    await list.fetchNextPage()
    expect(list.getCurrentResult().isFetchNextPageError).toBe(true)
    expect(reads).toBe(2)
    await refocus()
    await new Promise((r) => setTimeout(r, 20))
    // must-not-pass: every held page read again on a refocus (each a whole-trail scan; the end has its own Try again)
    expect(reads).toBe(2)
    off()
    client.unmount()
  })
})
