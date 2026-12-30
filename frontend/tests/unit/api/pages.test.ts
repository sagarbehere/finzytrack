// [BL-0396] [INV-10] [L9-15] The paging adapter (A-transactions.md Part B, B.1.3; shared-layer §5 "Paging", SQ2, SQ7;
// S0226): a list read a page at a time over Vue Query's infinite query, through the real API layer and the real
// QueryClient against an invented server (`app/gallery/listServer.ts`, which answers as the sidecar does).
// P8 (a newer input aborts the older read), P9's adapter half (a stale cursor restarts with no error state), P13 (at
// most `maxListPages` pages held after reading far), P14 (one invalidation reads at most `maxListPages` pages, plus at
// most one restart each). Must not pass: a toast or the stale strip for a failed next page; an error state for
// `CURSOR_STALE`; a second restart in one read; a restarted page's row drawn twice; a twin that was not restarted
// dropped; pages of two generations reported as one.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref, type Ref } from 'vue'
import type { QueryClient } from '@tanstack/vue-query'

import { createApi } from '../../../src/api/client'
import { AppError } from '../../../src/api/errors'
import {
  heldGeneration,
  heldItems,
  installListBounds,
  readPage,
  restartCursorOf,
  useCursorPages,
  type CursorPages,
  type HeldPage,
} from '../../../src/api/pages'
import type { ReadParams } from '../../../src/api/keys'
import { createErrorSink } from '../../../src/app/errors'
import { createAppQueryClient, installQueryClient } from '../../../src/app/queryClient'
import { createListServer, type ListServer } from '../../../src/app/gallery/listServer'
import { HARNESS_WORKSPACE } from '../../../src/app/gallery/tableSpecimen'
import { useQueryState } from '../../../src/components/app/useQueryState'
import type { LedgerVersion } from '../../../src/domain/brands'

const LIST = '/api/w/{ws}/ops/transactions.list' as const
type ListParams = ReadParams<typeof LIST>
type Item = { id: string; content_hash: string }

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
})

interface Setup {
  server: ListServer
  pages: CursorPages<Item>
  client: QueryClient
  presented: { readonly value: readonly unknown[] }
  params: Ref<ListParams>
  state: ReturnType<typeof useQueryState<readonly Item[]>>
}

function setup(o: { count?: number; maxPages?: number; delay?: number; refresh?: 'first-page' } = {}): Setup {
  const server = createListServer({ count: o.count ?? 100, pageSize: 10, delay: o.delay ?? 0 })
  const sink = createErrorSink()
  sink.setOpenWorkspace(HARNESS_WORKSPACE) // an error of this workspace would be shown (not dropped as another's)
  const presented = sink.notices
  const client = createAppQueryClient({ gcTimeMs: 60_000, maxQueries: 50, maxListPages: 10 }, sink)
  const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
  const params = ref<ListParams>({ path: { ws: HARNESS_WORKSPACE }, query: {} })
  let pages: CursorPages<Item> | undefined
  let state: Setup['state'] | undefined
  const w = mount(
    defineComponent({
      setup() {
        pages = useCursorPages(api, LIST, params, {
          key: (b) => `${b.id}\u0000${b.content_hash}`,
          ...(o.refresh === undefined ? {} : { refresh: o.refresh }),
        })
        state = useQueryState(pages.query)
        return () => h('div')
      },
    }),
    {
      global: {
        plugins: [
          (app) => {
            installQueryClient(app, client)
            installListBounds(app, o.maxPages ?? 3)
          },
        ],
      },
    },
  )
  mounted.push(w)
  if (pages === undefined || state === undefined) throw new Error('not set up')
  return { server, pages, client, presented, params, state }
}

const ids = (s: Setup) => (s.pages.items.value ?? []).map((b) => b.id)
const range = (from: number, to: number) => Array.from({ length: to - from }, (_, i) => `t${String(from + i)}`)
async function settle(s: Setup): Promise<void> {
  await vi.waitFor(() => {
    expect(s.client.isFetching()).toBe(0)
  })
  await flushPromises()
}
async function next(s: Setup): Promise<void> {
  s.pages.paging.value.loadNext()
  await settle(s)
}

describe('[BL-0396] the paging adapter reads a list a page at a time', () => {
  it('reads the first page with its total and generation; no previous page', async () => {
    const s = setup()
    await settle(s)
    expect(ids(s)).toEqual(range(0, 10))
    expect(s.pages.total.value).toBe(100)
    expect(s.pages.countPage.value?.total).toBe(100) // S0310: the page the counts are read from
    expect(s.pages.ledgerVersion.value).toBe(`1/sha256:${'a'.repeat(64)}`)
    expect(s.pages.paging.value).toMatchObject({ hasNext: true, hasPrevious: false, next: 'idle', previous: 'idle' })
    expect(s.server.reads.map((r) => r.cursor)).toEqual([null])
  })

  it('P13: after reading far, at most maxListPages pages are held, and scrolling back reads the dropped ones again', async () => {
    const s = setup({ maxPages: 3 })
    await settle(s)
    for (let i = 0; i < 9; i++) await next(s)
    expect(ids(s)).toEqual(range(70, 100)) // the last three pages only
    expect(s.pages.paging.value).toMatchObject({ hasNext: false, hasPrevious: true })
    s.pages.paging.value.loadPrevious()
    await settle(s)
    expect(ids(s)).toEqual(range(60, 90)) // the page before came back, the last one left
    expect(s.pages.paging.value.hasNext).toBe(true)
  })

  it('P14: one invalidation reads the held pages once each', async () => {
    const s = setup({ maxPages: 3 })
    await settle(s)
    for (let i = 0; i < 4; i++) await next(s)
    const before = s.server.reads.length
    await s.client.invalidateQueries({ queryKey: ['ws', HARNESS_WORKSPACE, 'ledger'] })
    await settle(s)
    expect(s.server.reads.length - before).toBe(3)
    expect(ids(s)).toEqual(range(20, 50))
  })

  it('P14 with the ledger changed: the held pages read again in the new generation, at most one restart each', async () => {
    const s = setup({ maxPages: 3 })
    await settle(s)
    for (let i = 0; i < 4; i++) await next(s)
    s.server.changeLedger()
    const before = s.server.reads.length
    await s.client.invalidateQueries({ queryKey: ['ws', HARNESS_WORKSPACE, 'ledger'] })
    await settle(s)
    const reads = s.server.reads.length - before
    expect(reads).toBeGreaterThanOrEqual(3)
    expect(reads).toBeLessThanOrEqual(6)
    expect(ids(s)).toEqual(range(20, 50)) // the same place
    expect(s.pages.ledgerVersion.value).toBe(`2/sha256:${'a'.repeat(64)}`)
    expect(s.state.error.value).toBeNull()
  })

  it('P9 (the adapter half): a stale cursor restarts inside the read, with no error state and no toast', async () => {
    const s = setup()
    await settle(s)
    s.server.changeLedger()
    await next(s)
    expect(ids(s)).toEqual(range(0, 20))
    expect(s.state.error.value).toBeNull()
    expect(s.state.stale.value).toBeNull()
    expect(s.pages.paging.value.next).toBe('idle')
    expect(s.presented.value).toEqual([])
    const stale = s.server.reads.filter((r) => r.cursor?.startsWith('1.next.') === true)
    const restart = s.server.reads.filter((r) => r.cursor?.startsWith('2.next.') === true)
    expect(stale.length).toBeGreaterThanOrEqual(1)
    expect(restart.length).toBeGreaterThanOrEqual(1)
  })

  it('pages of two generations are never reported as one: the adapter reads the held pages again', async () => {
    const s = setup()
    await settle(s)
    await next(s)
    s.server.changeLedger()
    s.pages.paging.value.loadNext()
    // while the held pages are of two generations, no generation is reported
    const seen: (LedgerVersion | null)[] = []
    await vi.waitFor(() => {
      seen.push(s.pages.ledgerVersion.value)
      expect(s.client.isFetching()).toBe(0)
      expect(s.pages.ledgerVersion.value).toBe(`2/sha256:${'a'.repeat(64)}`)
    })
    expect(ids(s)).toEqual(range(0, 30))
    // the first two pages were read again in generation 2 (a restart of the first held cursor, or its plain read)
    const again = s.server.reads.slice(3)
    expect(again.some((r) => r.cursor === null)).toBe(true)
  })

  it("[BL-0440] a first-page list with pages of two generations is not read again here: the version tracker's pause reads its first page", async () => {
    const s = setup({ refresh: 'first-page' })
    await settle(s)
    await next(s)
    s.server.changeLedger()
    await next(s)
    const before = s.server.reads.length
    await new Promise((r) => setTimeout(r, 20))
    await settle(s)
    expect(s.server.reads.length).toBe(before)
    // two generations are still never reported as one
    expect(s.pages.ledgerVersion.value).toBeNull()
    // S0310 (BL-0445): a page's own counts come from the page `total` comes from, the newest generation's (here the
    // third, read after the ledger changed), never from an older page. Must not pass: the first page's answer.
    const answers = s.pages.answers.value ?? []
    expect(answers).toHaveLength(3)
    expect(s.pages.countPage.value).toBe(answers[2])
  })

  it('must not pass: a failed next page is an error state, the stale strip or a toast', async () => {
    const s = setup()
    await settle(s)
    s.server.failPages(1)
    await next(s)
    expect(s.pages.paging.value.next).toBe('failed')
    expect(ids(s)).toEqual(range(0, 10)) // the loaded rows stay
    expect(s.state.error.value).toBeNull()
    expect(s.state.stale.value).toBeNull()
    expect(s.state.kind.value).toBe('data')
    expect(s.presented.value).toEqual([])
    // Try again reads it
    await next(s)
    expect(s.pages.paging.value.next).toBe('idle')
    expect(ids(s)).toEqual(range(0, 20))
  })

  it('control: the same failure in a read that does not ask for its errors as state is shown (the checks above are not vacuous)', async () => {
    const s = setup()
    await settle(s)
    await s.client
      .query({
        queryKey: ['ws', HARNESS_WORKSPACE, 'ledger', 'control'],
        queryFn: () => Promise.reject(new Error('x')),
      })
      .catch(() => undefined)
    expect(s.presented.value).toHaveLength(1)
  })

  it('a failed previous page is that end only', async () => {
    const s = setup({ maxPages: 2 })
    await settle(s)
    for (let i = 0; i < 3; i++) await next(s)
    expect(ids(s)).toEqual(range(20, 40))
    s.server.failPages(1)
    s.pages.paging.value.loadPrevious()
    await settle(s)
    expect(s.pages.paging.value).toMatchObject({ previous: 'failed', next: 'idle' })
    expect(s.state.error.value).toBeNull()
    expect(s.presented.value).toEqual([])
  })

  it("must not pass: a second CURSOR_STALE in one read restarts again; it goes to that end's failure", async () => {
    const s = setup()
    await settle(s)
    s.server.changeLedger()
    s.server.alwaysStale(true)
    const before = s.server.reads.length
    await next(s)
    expect(s.server.reads.length - before).toBe(2) // the read and one restart, never a third
    expect(s.pages.paging.value.next).toBe('failed')
    expect(s.presented.value).toEqual([])
  })

  it("a failed re-read of what is shown is the read's (the stale strip), as state: no toast", async () => {
    const s = setup()
    await settle(s)
    await next(s)
    s.server.failPages(1) // the second held page fails when read again
    await s.pages.query.refetch()
    await settle(s)
    expect(s.state.stale.value).not.toBeNull()
    expect(s.pages.paging.value.next).toBe('idle')
    expect(s.presented.value).toEqual([])
  })

  it("[BL-0442] must not pass: a next page asked while the shown pages' re-read has failed (its failure would hide the stale strip)", async () => {
    const s = setup()
    await settle(s)
    await next(s)
    s.server.failPages(1)
    await s.pages.query.refetch()
    await settle(s)
    expect(s.state.stale.value).not.toBeNull()
    const before = s.server.reads.length
    s.pages.paging.value.loadNext() // the table's view is at the end
    await settle(s)
    expect(s.server.reads.length).toBe(before)
    expect(s.state.stale.value).not.toBeNull()
    // Try again in the strip reads the held pages; then the ends work again
    await s.pages.query.refetch()
    await settle(s)
    expect(s.state.stale.value).toBeNull()
    s.pages.paging.value.loadNext()
    await settle(s)
    expect(s.server.reads.length).toBeGreaterThan(before + 2)
  })

  it("[BL-0442] must not pass: a previous page asked while the shown pages' re-read has failed", async () => {
    const s = setup()
    await settle(s)
    for (let i = 0; i < 3; i++) await next(s) // past the bound of 3 held pages: the first ones are dropped
    expect(s.pages.paging.value.hasPrevious).toBe(true)
    s.server.failPages(1)
    await s.pages.query.refetch()
    await settle(s)
    expect(s.state.stale.value).not.toBeNull()
    const before = s.server.reads.length
    s.pages.paging.value.loadPrevious()
    await settle(s)
    expect(s.server.reads.length).toBe(before)
  })

  it("P8: a newer input aborts the older read, which never fills the new input's rows", async () => {
    const s = setup({ delay: 30 })
    await vi.waitFor(() => {
      expect(s.server.reads.length).toBe(1)
    })
    s.params.value = { path: { ws: HARNESS_WORKSPACE }, query: { direction: 'asc' } }
    await settle(s)
    expect(s.server.reads[0]?.aborted).toBe(true)
    expect(s.server.reads.at(-1)?.query['direction']).toBe('asc')
    expect(ids(s)).toEqual(range(90, 100).reverse())
  })

  it('the old rows stay while a new input\'s first page loads ("Updating…")', async () => {
    const s = setup({ delay: 150 })
    await settle(s)
    s.params.value = { path: { ws: HARNESS_WORKSPACE }, query: { direction: 'asc' } }
    await vi.waitFor(
      () => {
        expect(s.server.reads.length).toBe(2)
      },
      { interval: 5 },
    )
    expect(ids(s)).toEqual(range(0, 10)) // the old rows meanwhile
    expect(s.pages.query.isFetching.value).toBe(true)
    await settle(s)
    expect(ids(s)[0]).toBe('t99')
  })

  it('the key is the generated key of the op with its input, marked as pages, under the ledger prefix', async () => {
    const s = setup()
    await settle(s)
    expect(s.pages.queryKey.value.slice(0, 4)).toEqual(['ws', HARNESS_WORKSPACE, 'ledger', LIST])
    expect(s.pages.queryKey.value.at(-1)).toBe('pages')
  })

  it('verifier F1 (V2): pages of two generations whose re-read fails are read again once, not in a loop', async () => {
    const s = setup({ delay: 30 })
    await settle(s)
    await next(s)
    s.server.changeLedger()
    // the restarted page answers; then every cursor read fails (the engine stopped)
    const before = s.server.reads.length
    s.pages.paging.value.loadNext()
    s.server.failPages(0)
    await vi.waitFor(
      () => {
        expect(ids(s)).toHaveLength(30) // the restarted page is held: two generations
      },
      { interval: 1 },
    )
    s.server.failPages(1_000_000)
    await new Promise((r) => setTimeout(r, 500))
    await settle(s)
    // the stale read and its restart, then one re-read of the held pages (the first page, then a failed second)
    expect(s.server.reads.length - before).toBeLessThanOrEqual(6)
    expect(s.state.stale.value).not.toBeNull() // the failure is the read's: the stale strip with its Try again
    expect(s.presented.value).toEqual([])
    // Try again reads once more, and only once
    s.server.failPages(0)
    const again = s.server.reads.length
    s.state.retry()
    await settle(s)
    expect(s.server.reads.length - again).toBeLessThanOrEqual(4)
    expect(s.pages.ledgerVersion.value).toBe(`2/sha256:${'a'.repeat(64)}`)
  })

  it("verifier F3 (V5): while a new input's first page reads, the old rows report no generation", async () => {
    const s = setup({ delay: 150 })
    await settle(s)
    expect(s.pages.ledgerVersion.value).not.toBeNull()
    s.params.value = { path: { ws: HARNESS_WORKSPACE }, query: { direction: 'asc' } }
    await vi.waitFor(
      () => {
        expect(s.server.reads.length).toBe(2)
      },
      { interval: 5 },
    )
    expect(ids(s)[0]).toBe('t0') // the old input's rows, shown meanwhile
    expect(s.pages.ledgerVersion.value).toBeNull() // so the footer says "computing", never the new totals beside them
    await settle(s)
    expect(s.pages.ledgerVersion.value).toBe(`1/sha256:${'a'.repeat(64)}`)
  })

  it('an empty list: no rows, a total of 0, no ends', async () => {
    const s = setup({ count: 0 })
    await settle(s)
    expect(ids(s)).toEqual([])
    expect(s.pages.total.value).toBe(0)
    expect(s.pages.paging.value).toMatchObject({ hasNext: false, hasPrevious: false })
  })
})

describe("[BL-0396] the adapter's pure parts", () => {
  const v1 = `1/sha256:${'a'.repeat(64)}` as LedgerVersion
  const v2 = `2/sha256:${'b'.repeat(64)}` as LedgerVersion
  const page = (items: Item[], o: Partial<HeldPage<Item>> = {}): HeldPage<Item> => ({
    items,
    next_cursor: null,
    prev_cursor: null,
    total: null,
    ledgerVersion: v1,
    restarted: false,
    readAt: 0,
    answer: { items, next_cursor: null, prev_cursor: null, total: null },
    ...o,
  })
  const it2 = (id: string, hash = 'h') => ({ id, content_hash: hash })
  const key = (b: Item) => `${b.id}\u0000${b.content_hash}`

  it('a restarted page drops the rows another held page has (seen twice), and only those', () => {
    const pages = [page([it2('a'), it2('b')]), page([it2('b'), it2('c')], { restarted: true })]
    expect(heldItems(pages, key).map((b) => b.id)).toEqual(['a', 'b', 'c'])
  })

  it('must not pass: a twin (same id, another content) or a twin in pages not restarted is dropped (BL-0059)', () => {
    expect(heldItems([page([it2('a', 'h1'), it2('a', 'h2')])], key)).toHaveLength(2)
    expect(heldItems([page([it2('a')]), page([it2('a')])], key)).toHaveLength(2)
    expect(heldItems([page([it2('a', 'h1')]), page([it2('a', 'h2')], { restarted: true })], key)).toHaveLength(2)
  })

  it('verifier F2 (V1): two identical entries inside one restarted page are both drawn (one answer never repeats a row; BL-0059)', () => {
    const pages = [page([it2('a')]), page([it2('c', 'hc'), it2('c', 'hc'), it2('d')], { restarted: true })]
    expect(heldItems(pages, key).map((b) => b.id)).toEqual(['a', 'c', 'c', 'd'])
  })

  it('a later restarted page drops what an earlier restarted page holds; never its own twins', () => {
    const pages = [
      page([it2('a'), it2('b')], { restarted: true }),
      page([it2('b'), it2('x'), it2('x')], { restarted: true }),
    ]
    expect(heldItems(pages, key).map((b) => b.id)).toEqual(['a', 'b', 'x', 'x'])
  })

  it('one generation, or none', () => {
    expect(heldGeneration([page([]), page([])])).toBe(v1)
    expect(heldGeneration([page([]), page([], { ledgerVersion: v2 })])).toBeNull()
    expect(heldGeneration([page([], { ledgerVersion: null })])).toBeNull()
    expect(heldGeneration([])).toBeNull()
  })

  const failed = (code: 'CURSOR_STALE' | 'CURSOR_MISMATCH', details: unknown) =>
    new AppError({
      code,
      errorClass: code === 'CURSOR_STALE' ? 'conflict' : 'contract_refused',
      message: 'm',
      dataSafe: true,
      nextStep: 'n',
      issues: [],
      retryable: true,
      retryAfterMs: null,
      details,
      correlationId: null,
      status: 409,
      outcome: null, // S1052: no save answers these codes
    })
  const stale = (details: unknown) => failed('CURSOR_STALE', details)
  const answer = {
    data: { items: [it2('x')], next_cursor: 'N', prev_cursor: null, total: 1 },
    meta: { ledger_version: v2 },
  }

  it('readPage restarts a stale cursor once from its restart cursor and marks the page', async () => {
    const seen: (string | null)[] = []
    const held = await readPage((c) => {
      seen.push(c)
      return c === 'old' ? Promise.reject(stale({ restart_cursor: 'new' })) : Promise.resolve(answer)
    }, 'old')
    expect(seen).toEqual(['old', 'new'])
    expect(held).toMatchObject({ restarted: true, ledgerVersion: v2, next_cursor: 'N', total: 1 })
  })

  it('[BL-0443] readPage keeps the time its answer arrived, so each held page has its own read time', async () => {
    vi.useFakeTimers()
    try {
      vi.setSystemTime(new Date('2026-12-07T10:00:00Z'))
      const first = await readPage(() => Promise.resolve(answer), null)
      vi.setSystemTime(new Date('2026-12-07T10:10:00Z'))
      const later = await readPage(() => Promise.resolve(answer), 'N')
      expect(first.readAt).toBe(Date.parse('2026-12-07T10:00:00Z'))
      expect(later.readAt).toBe(Date.parse('2026-12-07T10:10:00Z'))
    } finally {
      vi.useRealTimers()
    }
  })

  it('must not pass: readPage restarts twice, or restarts a CURSOR_MISMATCH or another error', async () => {
    let n = 0
    const twice = readPage(() => {
      n += 1
      return Promise.reject(stale({ restart_cursor: 'again' }))
    }, 'old')
    await expect(twice).rejects.toMatchObject({ code: 'CURSOR_STALE' })
    expect(n).toBe(2)
    const mismatch = failed('CURSOR_MISMATCH', null)
    n = 0
    await expect(
      readPage(() => {
        n += 1
        return Promise.reject(mismatch)
      }, 'x'),
    ).rejects.toBe(mismatch)
    expect(n).toBe(1)
  })

  it('a CURSOR_STALE without a usable restart cursor is an error, not a restart', () => {
    expect(restartCursorOf(stale(null))).toBeNull()
    expect(restartCursorOf(stale({ restart_cursor: '' }))).toBeNull()
    expect(restartCursorOf(stale({ restart_cursor: 4 }))).toBeNull()
    expect(restartCursorOf(new Error('x'))).toBeNull()
    expect(restartCursorOf(stale({ restart_cursor: 'c' }))).toBe('c')
    // only CURSOR_STALE restarts, whatever another error's details carry (mutant restart-any-error)
    expect(restartCursorOf(failed('CURSOR_MISMATCH', { restart_cursor: 'c' }))).toBeNull()
  })

  it('the bound is a positive whole number', () => {
    const app = { provide: () => undefined } as unknown as Parameters<typeof installListBounds>[0]
    for (const bad of [0, 1.5, Number.POSITIVE_INFINITY])
      expect(() => {
        installListBounds(app, bad)
      }).toThrow(/maxListPages/)
    expect(() => {
      installListBounds(app, 1)
    }).not.toThrow()
  })
})
