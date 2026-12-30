// The version events reach the one QueryClient (BL-0323, S0206; ADR-0037: "Invalidation is driven by events"): when
// an answer names a newer ledger version, every ledger query of that workspace is invalidated once: those on screen
// are read again (joining a read already running, never cancelling it), the others are read when next shown; the
// query that brought the news is not read again; app queries and another workspace's queries are left alone.
import { InfiniteQueryObserver, QueryObserver } from '@tanstack/vue-query'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { createApi, readQuery } from '../../../src/api/client'
import { createErrorSink } from '../../../src/app/errors'
import { createLedgerVersions } from '../../../src/app/ledgerVersions'
import { nowMs } from '../../../src/platform/clock'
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

// S1057 (BL-1043; ADR-0037 amendment of 2026-12-29): the change log's reads (`x-ft-scope: trail`) follow the ledger
// version too: a save writes the ledger and its record in the log, and the new version tells both. Must not pass: a
// newer version that leaves the log's reads as they were; the config's, the app's or another workspace's reads touched.
describe('[BL-1043] a newer ledger version reads the change log again too', () => {
  it('invalidates the workspace’s trail reads with its ledger reads, and nothing else', async () => {
    const s = setup()
    const errors = readQuery(s.api, '/api/w/{ws}/ops/ledger.errors', { path: { ws: A }, query: { limit: 1 } })
    s.watch(errors)
    await settle()
    const trail = ['ws', A, 'trail', '/api/w/{ws}/ops/changes.get', {}, { change_id: 'x' }]
    const config = ['ws', A, 'config', '/api/w/{ws}/ops/x', {}, null]
    const otherTrail = ['ws', B, 'trail', '/api/w/{ws}/ops/changes.get', {}, null]
    for (const key of [trail, config, otherTrail]) s.client.setQueryData(key, { kept: true })
    s.next.set('/api/w/aaaaaaaaaaaaaaaa/ops/ledger.errors?limit=1', 2)
    await s.client.refetchQueries({ queryKey: errors.queryKey, exact: true })
    await settle()
    expect(s.client.getQueryState(trail)?.isInvalidated).toBe(true)
    expect(s.client.getQueryState(config)?.isInvalidated).toBe(false)
    expect(s.client.getQueryState(otherTrail)?.isInvalidated).toBe(false)
  })

  it('a new open of a workspace marks its trail reads of an earlier open stale', () => {
    const s = setup()
    const key = ['ws', A, 'trail', '/api/w/{ws}/ops/changes.get', {}, null]
    s.client.setQueryData(key, { kept: true })
    s.versions.setOpen(B)
    s.versions.setOpen(A)
    expect(s.client.getQueryState(key)?.isInvalidated).toBe(true)
  })
})

// S0252 (S-U2 B.4, technical review T6): a list that declares `meta: { refresh: 'first-page' }` (the Activity list, whose
// every read scans the whole trail) is not read at each new version: after a 1 s trailing pause with no further change,
// only its first page is read again, and its later pages are dropped (read again on scroll). Every other ledger query
// is still read at once. Must not pass: one read per change of a burst; the later pages read again.
describe('[CAP-ACT-PAGE] a first-page list waits for the burst to end, then reads its first page only', () => {
  // Pages as the paging adapter holds them: each with the generation it was read in (`ledgerVersion`). `gen` is the
  // ledger's generation now; `hold` keeps the next read open until released; `failing` makes the reads fail.
  function pagedList(s: ReturnType<typeof setup>, gen = 1) {
    const reads: (string | null)[] = []
    const ctl = { gen, gate: null as Promise<void> | null, failing: false }
    // the Activity list reads the change log: its scope is `trail` since S1057 (BL-1043), and the version moves it too
    const key = ['ws', A, 'trail', '/api/w/{ws}/ops/changes.list', {}, {}, 'pages']
    const o = new InfiniteQueryObserver(s.client, {
      queryKey: key,
      queryFn: async ({ pageParam }: { pageParam: string | null }) => {
        reads.push(pageParam)
        const gen = ctl.gen
        if (ctl.gate !== null) await ctl.gate
        if (ctl.failing) throw new Error('the read failed')
        const n = pageParam === null ? 0 : Number(pageParam)
        // each page keeps its own read time, as the paging adapter's `HeldPage.readAt` (S0257, BL-0443)
        return { items: [n], next: n < 4 ? String(n + 1) : null, ledgerVersion: ver(gen), readAt: nowMs() }
      },
      initialPageParam: null as string | null,
      getNextPageParam: (last: { next: string | null }) => last.next ?? undefined,
      retry: false,
      meta: { refresh: 'first-page' },
    })
    unsubscribe.push(o.subscribe(() => undefined))
    const hold = () => {
      let open!: () => void
      ctl.gate = new Promise<void>((r) => {
        open = r
      })
      return () => {
        ctl.gate = null
        open()
      }
    }
    return { o, reads, key, ctl, hold }
  }
  const pagesOf = (s: ReturnType<typeof setup>, key: readonly unknown[]) =>
    s.client.getQueryData<{ pages: unknown[] }>(key)?.pages.length
  const gensOf = (s: ReturnType<typeof setup>, key: readonly unknown[]) =>
    s.client.getQueryData<{ pages: { ledgerVersion: string }[] }>(key)?.pages.map((p) => p.ledgerVersion)
  const ticketOf = (s: ReturnType<typeof setup>) => {
    const t = s.versions.begin(A)
    if (t === null) throw new Error('no ticket')
    return t
  }

  afterEach(() => {
    vi.useRealTimers()
  })

  it('a burst of 20 new versions gives one read, of the first page, 1 s after the last', async () => {
    vi.useFakeTimers()
    const s = setup()
    const list = pagedList(s)
    const other = readQuery(s.api, '/api/w/{ws}/ops/ledger.errors', { path: { ws: A }, query: { limit: 1 } })
    s.watch(other)
    await vi.advanceTimersByTimeAsync(0)
    await list.o.fetchNextPage()
    await list.o.fetchNextPage()
    expect(pagesOf(s, list.key)).toBe(3)
    list.reads.splice(0)
    const ticket = ticketOf(s)
    s.versions.observe(ticket, ver(1) as never, null)
    for (let n = 2; n <= 21; n += 1) {
      await vi.advanceTimersByTimeAsync(300)
      s.versions.observe(ticket, ver(n) as never, null)
    }
    // the other ledger query was read at each new version; the list not yet
    expect(s.counts.get('/api/w/aaaaaaaaaaaaaaaa/ops/ledger.errors?limit=1')).toBeGreaterThan(1)
    expect(list.reads).toEqual([])
    await vi.advanceTimersByTimeAsync(999)
    expect(list.reads).toEqual([])
    await vi.advanceTimersByTimeAsync(1)
    await vi.advanceTimersByTimeAsync(0)
    expect(list.reads).toEqual([null])
    expect(pagesOf(s, list.key)).toBe(1)
  })

  // S0252 verifier F6, then S0255 (BL-0440 F1): whether the list is read again is told by its pages, never by which
  // query brought the news: a list whose every held page is of the newest version is current.
  // @regression-guard (S0255): S0252's F6 test, now on the pages' generation (the base passed it by the bringer)
  it('the list that brought the only news of the pause, by its first page, is not read again', async () => {
    vi.useFakeTimers()
    const s = setup()
    const list = pagedList(s, 2) // the list's own read brought version 2
    await vi.advanceTimersByTimeAsync(0)
    list.reads.splice(0)
    const ticket = ticketOf(s)
    s.versions.observe(ticket, ver(1) as never, null)
    s.versions.observe(ticket, ver(2) as never, list.key)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(0)
    expect(list.reads).toEqual([])
  })

  it('the list is read when another query brought a later news of the same pause', async () => {
    vi.useFakeTimers()
    const s = setup()
    const list = pagedList(s)
    const other = readQuery(s.api, '/api/w/{ws}/ops/ledger.errors', { path: { ws: A }, query: { limit: 1 } })
    await vi.advanceTimersByTimeAsync(0)
    list.reads.splice(0)
    const ticket = ticketOf(s)
    s.versions.observe(ticket, ver(1) as never, null)
    s.versions.observe(ticket, ver(2) as never, other.queryKey)
    s.versions.observe(ticket, ver(3) as never, list.key)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(0)
    expect(list.reads).toEqual([null])
  })

  it('[BL-0440] must not pass: a list that brought the news by a next page is left out (its first page is older)', async () => {
    vi.useFakeTimers()
    const s = setup()
    const list = pagedList(s)
    await vi.advanceTimersByTimeAsync(0)
    await list.o.fetchNextPage()
    const ticket = ticketOf(s)
    s.versions.observe(ticket, ver(1) as never, null)
    // the person scrolls: the next page is read in generation 2 and brings the news
    list.ctl.gen = 2
    await list.o.fetchNextPage()
    s.versions.observe(ticket, ver(2) as never, list.key)
    list.reads.splice(0)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(0)
    expect(list.reads).toEqual([null])
    expect(gensOf(s, list.key)).toEqual([ver(2)])
  })

  it('[BL-0440] R1: the pause ends while a next page is read: once that read ends, the first page alone is read', async () => {
    vi.useFakeTimers()
    const s = setup()
    const list = pagedList(s)
    await vi.advanceTimersByTimeAsync(0)
    await list.o.fetchNextPage()
    const ticket = ticketOf(s)
    s.versions.observe(ticket, ver(1) as never, null)
    list.ctl.gen = 2
    s.versions.observe(ticket, ver(2) as never, null) // another query brought the news
    list.reads.splice(0)
    const release = list.hold()
    const scrolled = list.o.fetchNextPage()
    await vi.advanceTimersByTimeAsync(1000)
    expect(list.reads).toEqual(['2'])
    release()
    await scrolled
    await vi.advanceTimersByTimeAsync(0)
    expect(list.reads).toEqual(['2', null])
    expect(gensOf(s, list.key)).toEqual([ver(2)])
  })

  // @regression-guard (S0255): a Neighbour of the wait for a read under way; the base joined this read and so passed
  it('[BL-0440] the pause ends while every held page is read again (Try again): no further read when they come back current', async () => {
    vi.useFakeTimers()
    const s = setup()
    const list = pagedList(s)
    await vi.advanceTimersByTimeAsync(0)
    await list.o.fetchNextPage()
    const ticket = ticketOf(s)
    s.versions.observe(ticket, ver(1) as never, null)
    list.ctl.gen = 2
    s.versions.observe(ticket, ver(2) as never, null)
    list.reads.splice(0)
    const release = list.hold()
    const again = list.o.refetch()
    await vi.advanceTimersByTimeAsync(1000)
    release()
    await again
    await vi.advanceTimersByTimeAsync(0)
    expect(list.reads).toEqual([null, '1'])
    expect(gensOf(s, list.key)).toEqual([ver(2), ver(2)])
  })

  // @regression-guard (S0255): a Neighbour of the wait (a newer pause while it waits); the base passed it by joining
  it('[BL-0440] a newer version while the list is waited for: the newer pause decides, with one read', async () => {
    vi.useFakeTimers()
    const s = setup()
    const list = pagedList(s)
    await vi.advanceTimersByTimeAsync(0)
    await list.o.fetchNextPage()
    const ticket = ticketOf(s)
    s.versions.observe(ticket, ver(1) as never, null)
    list.ctl.gen = 2
    s.versions.observe(ticket, ver(2) as never, null)
    list.reads.splice(0)
    const release = list.hold()
    const scrolled = list.o.fetchNextPage()
    await vi.advanceTimersByTimeAsync(1000)
    list.ctl.gen = 3
    s.versions.observe(ticket, ver(3) as never, null)
    release()
    await scrolled
    await vi.advanceTimersByTimeAsync(0)
    expect(list.reads).toEqual(['2'])
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(0)
    expect(list.reads).toEqual(['2', null])
    expect(gensOf(s, list.key)).toEqual([ver(3)])
  })

  it('[BL-0440] R2: a cut list whose read fails says when it was read, not when it was cut', async () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-12-07T10:00:00Z'))
    const s = setup()
    const list = pagedList(s)
    await vi.advanceTimersByTimeAsync(0)
    await list.o.fetchNextPage()
    const readAt = s.client.getQueryState(list.key)?.dataUpdatedAt
    await vi.advanceTimersByTimeAsync(10 * 60 * 1000)
    const ticket = ticketOf(s)
    s.versions.observe(ticket, ver(1) as never, null)
    list.ctl.failing = true
    s.versions.observe(ticket, ver(2) as never, null)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(0)
    const state = s.client.getQueryState(list.key)
    expect(state?.status).toBe('error')
    expect(pagesOf(s, list.key)).toBe(1)
    expect(state?.dataUpdatedAt).toBe(readAt)
  })

  it('[BL-0443] a cut list whose read fails names its first page’s read time, not its last page’s', async () => {
    // the S0255 verifier's repro: the first page read at 10:00, the next at 10:10; the cut keeps the first page alone,
    // so a failed re-read's stale strip must say 10:00
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-12-07T10:00:00Z'))
    const s = setup()
    const list = pagedList(s)
    await vi.advanceTimersByTimeAsync(0)
    const firstReadAt = s.client.getQueryState(list.key)?.dataUpdatedAt
    await vi.advanceTimersByTimeAsync(10 * 60 * 1000)
    await list.o.fetchNextPage()
    expect(s.client.getQueryState(list.key)?.dataUpdatedAt).not.toBe(firstReadAt)
    const ticket = ticketOf(s)
    s.versions.observe(ticket, ver(1) as never, null)
    list.ctl.failing = true
    s.versions.observe(ticket, ver(2) as never, null)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(0)
    const state = s.client.getQueryState(list.key)
    expect(state?.status).toBe('error')
    expect(pagesOf(s, list.key)).toBe(1)
    expect(state?.dataUpdatedAt).toBe(firstReadAt)
  })

  it('a list not on screen is trimmed to its first page and read when shown again', async () => {
    vi.useFakeTimers()
    const s = setup()
    const list = pagedList(s)
    await vi.advanceTimersByTimeAsync(0)
    await list.o.fetchNextPage()
    unsubscribe.splice(0).forEach((u) => {
      u()
    })
    list.reads.splice(0)
    const ticket = s.versions.begin(A)
    if (ticket === null) throw new Error('no ticket')
    s.versions.observe(ticket, ver(1) as never, null)
    s.versions.observe(ticket, ver(2) as never, null)
    await vi.advanceTimersByTimeAsync(1000)
    expect(list.reads).toEqual([])
    expect(pagesOf(s, list.key)).toBe(1)
    expect(s.client.getQueryState(list.key)?.isInvalidated).toBe(true)
  })

  it('a new open of the workspace trims and reads it at once (nothing is shown from an earlier open)', async () => {
    vi.useFakeTimers()
    const s = setup()
    const list = pagedList(s)
    await vi.advanceTimersByTimeAsync(0)
    await list.o.fetchNextPage()
    list.reads.splice(0)
    s.versions.setOpen(B)
    s.versions.setOpen(A)
    await vi.advanceTimersByTimeAsync(0)
    expect(list.reads).toEqual([null])
    expect(pagesOf(s, list.key)).toBe(1)
  })
})
