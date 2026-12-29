// The one refresh after a write (S1057, BL-1043; owner, 2026-12-29: "Declared scope + afterWrite (Rec.)"; ADR-0037
// amendment of 2026-12-29). Each write declares in the contract what it changes (`x-ft-writes`), and `afterWrite`
// refreshes exactly that, read from the generated table, never from a route's name:
// - `ledger` (a save): the ledger's version is asked once (`workspace.version`); the version tracker then reads the
//   workspace's ledger and change-log screens again by its own rules (the save's answer names the version before it);
// - `trail` (Mark as reviewed, Set aside): every read of the workspace's change log is out of date; reads still running
//   are cancelled first, and those on screen read again (with `keepPagedLists`, a paged list on screen is left
//   unless it was reading: the one-mark rule of S0257);
// - `config`: a workspace's config reads are read again; an app write's answer is the new state, which the caller
//   shows, so nothing is read;
// - `none`: nothing.
// Must not pass: a write whose declared scope has no rule; another workspace's, the app's or another scope's reads
// touched; a ledger write that invalidates the ledger reads itself (they would read the generation before the save).
import { InfiniteQueryObserver, QueryObserver, type QueryClient } from '@tanstack/vue-query'
import { afterEach, describe, expect, it } from 'vitest'

import { createAfterWrite, writesOf } from '../../../src/api/afterWrite'
import { createApi } from '../../../src/api/client'
import { operations } from '../../../src/api/generated/keys.gen'
import { createErrorSink } from '../../../src/app/errors'
import { createLedgerVersions } from '../../../src/app/ledgerVersions'
import { createAppQueryClient, DESKTOP_CACHE_BOUNDS } from '../../../src/app/queryClient'

const A = 'aaaaaaaaaaaaaaaa'
const B = 'bbbbbbbbbbbbbbbb'
const ver = (n: number) => `${String(n)}/sha256:${'e'.repeat(64)}`
const LIST = '/api/w/{ws}/ops/changes.list'
const ERRORS = '/api/w/{ws}/ops/ledger.errors'

const unsubscribe: (() => void)[] = []
afterEach(() => {
  for (const u of unsubscribe.splice(0)) u()
})

const settle = async () => {
  for (let i = 0; i < 10; i += 1) await new Promise((r) => setTimeout(r, 0))
}

function setup() {
  const client: QueryClient = createAppQueryClient(DESKTOP_CACHE_BOUNDS, createErrorSink())
  const versions = createLedgerVersions(client)
  versions.setOpen(A)
  const sent: string[] = []
  const fetch = ((input: Request) => {
    const url = new URL(input.url)
    sent.push(`${input.method} ${url.pathname}`)
    const ws = /\/api\/w\/([^/]+)\//.exec(url.pathname)?.[1] ?? null
    const meta = {
      request_id: 'r',
      workspace_id: ws,
      ledger_version: ws === null ? null : ver(1),
      config_version: null,
    }
    return Promise.resolve(
      new Response(JSON.stringify({ data: { version: ver(1) }, meta }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
  }) as unknown as typeof globalThis.fetch
  const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch, versions })
  const afterWrite = createAfterWrite(api, client)
  const reads = new Map<string, number>()
  const holding = new Set<string>()
  /** An observed read of `key` (on screen), counting its reads; one named in `holding` stays open until aborted. */
  const watch = (name: string, key: readonly unknown[]) => {
    const o = new QueryObserver(client, {
      queryKey: [...key],
      queryFn: async ({ signal }) => {
        reads.set(name, (reads.get(name) ?? 0) + 1)
        if (holding.has(name))
          await new Promise<void>((_resolve, reject) => {
            signal.addEventListener('abort', () => {
              reject(new DOMException('aborted', 'AbortError'))
            })
          })
        return { name }
      },
      retry: false,
    })
    unsubscribe.push(o.subscribe(() => undefined))
    return o
  }
  const paged = (name: string, key: readonly unknown[]) => {
    const o = new InfiniteQueryObserver(client, {
      queryKey: [...key, 'pages'],
      queryFn: () => {
        reads.set(name, (reads.get(name) ?? 0) + 1)
        return Promise.resolve({ items: [] as number[] })
      },
      initialPageParam: null as string | null,
      getNextPageParam: () => undefined,
      retry: false,
    })
    unsubscribe.push(o.subscribe(() => undefined))
    return o
  }
  return { client, afterWrite, sent, reads, watch, paged, holding }
}

/** One read on screen of each kind of key the refresh must tell apart. */
async function screens(s: ReturnType<typeof setup>) {
  s.watch('ledger', ['ws', A, 'ledger', ERRORS, {}, null])
  s.watch('trail', ['ws', A, 'trail', LIST, {}, { flagged: true }])
  s.watch('trail-get', ['ws', A, 'trail', '/api/w/{ws}/ops/changes.get', {}, { change_id: 'x' }])
  s.watch('config', ['ws', A, 'config', '/api/w/{ws}/ops/x', {}, null])
  s.watch('other-ws', ['ws', B, 'trail', LIST, {}, null])
  s.watch('app', ['app', '/api/ops/agents.get', {}, null])
  await settle()
  s.sent.length = 0
  for (const k of s.reads.keys()) s.reads.set(k, 0)
}

const readAgain = (s: ReturnType<typeof setup>) => [...s.reads.entries()].filter(([, n]) => n > 0).map(([k]) => k)

type Table = Readonly<Record<string, Readonly<Partial<Record<string, { scope: string; writes: string }>>>>>
const posts = Object.entries(operations as Table).flatMap(([path, methods]) =>
  methods['post'] === undefined ? [] : [{ path, ...methods['post'] }],
)

describe('[BL-1043] every write the contract declares has its refresh', () => {
  it('the contract declares only writes afterWrite knows', () => {
    expect(new Set(posts.map((p) => p.writes))).toEqual(new Set(['ledger', 'config', 'trail', 'none']))
  })

  it.each(posts.filter((p) => p.writes !== 'none'))('$path ($writes) refreshes what it declares', async (p) => {
    const s = setup()
    await screens(s)
    const ws = p.path.startsWith('/api/w/{ws}/') ? A : null
    await s.afterWrite(p.path as never, ws)
    await settle()
    switch (p.writes) {
      case 'ledger':
        expect(s.sent).toEqual([`GET /api/w/${A}/ops/workspace.version`])
        expect(readAgain(s)).toEqual([]) // the version did not move: nothing is read by hand
        return
      case 'trail':
        expect(s.sent).toEqual([])
        expect(readAgain(s).sort()).toEqual(['trail', 'trail-get'])
        expect(s.reads.get('trail')).toBe(1)
        return
      case 'config':
        expect(s.sent).toEqual([])
        expect(readAgain(s)).toEqual(ws === null ? [] : ['config'])
        return
      default:
        throw new Error(`no rule for ${p.writes}`)
    }
  })

  it('a write declared none refreshes nothing', async () => {
    const s = setup()
    await screens(s)
    await s.afterWrite('/api/w/{ws}/ops/transactions.propose_edit', A)
    await settle()
    expect(s.sent).toEqual([])
    expect(readAgain(s)).toEqual([])
  })

  it('reads the declaration from the contract, and refuses a path it does not declare', () => {
    expect(writesOf('/api/w/{ws}/ops/changes.apply')).toBe('ledger')
    expect(writesOf('/api/w/{ws}/ops/changes.mark_reviewed')).toBe('trail')
    expect(writesOf('/api/w/{ws}/ops/changes.set_aside_damaged')).toBe('trail')
    expect(writesOf('/api/ops/agents.allow')).toBe('config')
    expect(() => writesOf('/api/w/{ws}/ops/nothing.here' as never)).toThrow(/declares no POST/)
  })

  it('a workspace write needs its workspace', async () => {
    const s = setup()
    await expect(s.afterWrite('/api/w/{ws}/ops/changes.apply', null)).rejects.toThrow(/workspace/)
  })
})

describe('[CAP-ACT-REVIEWED] a change-log write reads the log again', () => {
  it('cancels a read still running and reads it again (it may have seen the log before the write)', async () => {
    const s = setup()
    s.holding.add('trail')
    s.watch('trail', ['ws', A, 'trail', LIST, {}, null])
    await settle()
    expect(s.reads.get('trail')).toBe(1) // the first read is held open
    s.holding.delete('trail')
    await s.afterWrite('/api/w/{ws}/ops/changes.mark_reviewed', A)
    await settle()
    expect(s.reads.get('trail')).toBe(2)
  })

  it('keepPagedLists: a paged list on screen is left, a single read is read again', async () => {
    const s = setup()
    s.paged('list', ['ws', A, 'trail', LIST, {}, {}])
    s.watch('band', ['ws', A, 'trail', LIST, {}, { flagged: true }])
    await settle()
    await s.afterWrite('/api/w/{ws}/ops/changes.mark_reviewed', A, { keepPagedLists: true })
    await settle()
    expect(s.reads.get('list')).toBe(1)
    expect(s.reads.get('band')).toBe(2)
    expect(s.client.getQueryState(['ws', A, 'trail', LIST, {}, {}, 'pages'])?.isInvalidated).toBe(true)
  })

  it('without it, the paged list on screen is read again too, and the call ends once the reads answered', async () => {
    const s = setup()
    s.paged('list', ['ws', A, 'trail', LIST, {}, {}])
    await settle()
    await s.afterWrite('/api/w/{ws}/ops/changes.set_aside_damaged', A)
    expect(s.reads.get('list')).toBe(2)
  })
})
