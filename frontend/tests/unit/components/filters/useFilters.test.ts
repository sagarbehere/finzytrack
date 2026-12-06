// [CAP-TXN-DEEPLINK] [CAP-TXN-QUERY] [INV-07] `useFilters` (S0227; A-transactions.md Part B, B.1.6, B.1.11 row
// "`useFilters` and the URL", B.1.13 P8's filter half): the URL is the source of the read's input; the bar's values
// change at once and reach the URL after a 150 ms pause, one history entry per settled change; more typing while the
// text field keeps focus replaces that entry, so one search is one Back step; Back or another link resets the values
// and drops a pending change; a link's unreadable values are named in one toast per arrival; a newer input aborts the
// older read (the invented server sees the abort). Must not pass: a history entry per keystroke; a toast for a valid
// link; a read for an intermediate keystroke; the values of another page's route taken in.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { computed, defineComponent, h, type VNodeChild } from 'vue'
import { createMemoryHistory, createRouter, RouterView, type Router } from 'vue-router'

import { createApi } from '../../../../src/api/client'
import type { ReadParams } from '../../../../src/api/keys'
import { installListBounds, useCursorPages } from '../../../../src/api/pages'
import { createErrorSink } from '../../../../src/app/errors'
import { createListServer, type ListServer } from '../../../../src/app/gallery/listServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import { createAppQueryClient, installQueryClient } from '../../../../src/app/queryClient'
import { historyStep, leftOutText, queryKey } from '../../../../src/components/app/filters/history'
import { provideToday } from '../../../../src/components/app/filters/today'
import { SETTLE_MS, useFilters, type UseFilters } from '../../../../src/components/app/filters/useFilters'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { parseCivilDate, type CivilDate } from '../../../../src/domain/brands'
import { TRANSACTION_FILTERS, type TxnFilters } from '../../../../src/domain/transactionFilters'

const TODAY = parseCivilDate('2026-12-05') as CivilDate
const WS = HARNESS_WORKSPACE
const LIST = '/api/w/{ws}/ops/transactions.list' as const

describe('the history rules (pure)', () => {
  it('push, except more typing in the same focus after its first entry', () => {
    expect(historyStep(false, false)).toBe('push')
    expect(historyStep(false, true)).toBe('push')
    expect(historyStep(true, false)).toBe('push')
    expect(historyStep(true, true)).toBe('replace')
  })
  it('a query’s identity ignores the order of its names', () => {
    expect(queryKey({ a: '1', b: '2' })).toBe(queryKey({ b: '2', a: '1' }))
    expect(queryKey({ a: '1' })).not.toBe(queryKey({ a: '2' }))
    expect(queryKey({ a: '1', b: undefined })).toBe(queryKey({ a: '1' }))
  })
  it('the toast names what was left out', () => {
    expect(leftOutText(['dateFrom'])).toBe('This link had a filter the page could not read: dateFrom. It was left out.')
    expect(leftOutText(['dateFrom', 'flag'])).toBe(
      'This link had filters the page could not read: dateFrom, flag. They were left out.',
    )
  })
})

// --- Mounted, with a memory router ----------------------------------------------------------------------------------
let filters: UseFilters<TxnFilters> | null = null
let server: ListServer | null = null
const mounted: VueWrapper[] = []
const f = (): UseFilters<TxnFilters> => {
  if (filters === null) throw new TypeError('not mounted')
  return filters
}

/** The list reads through the filters' input (P8). */
let readList = false
// One component call site in this file (vue/one-component-per-file).
const component = (setup: () => () => VNodeChild) => defineComponent({ setup })

const Page = component(() => {
  filters = useFilters(TRANSACTION_FILTERS)
  if (readList && server !== null) {
    const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
    const params = computed((): ReadParams<typeof LIST> => ({
      path: { ws: WS },
      query: { ...filters?.input.value, ...filters?.view.value },
    }))
    useCursorPages(api, LIST, params, { key: (b) => b.id })
  }
  return () => h('div')
})
const Other = component(() => () => h('h1', 'Dashboards'))

async function setup(path: string, o: { read?: boolean } = {}): Promise<Router> {
  readList = o.read === true
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/w/:ws/transactions', name: 'transactions', component: Page },
      { path: '/w/:ws/dashboards', name: 'dashboards', component: Other },
      // the app's pages share one component (S0224's Q2): the instance stays when the page changes
      { path: '/w/:ws/accounts', name: 'accounts', component: Page },
    ],
  })
  await router.push(path)
  const client = createAppQueryClient({ gcTimeMs: 60_000, maxQueries: 50, maxListPages: 10 }, createErrorSink())
  mounted.push(
    mount(
      component(() => () => h(RouterView)),
      {
        global: {
          plugins: [
            router,
            (app) => {
              provideToday(app, () => TODAY)
              installQueryClient(app, client)
              installListBounds(app, 3)
            },
          ],
        },
      },
    ),
  )
  await flushPromises()
  return router
}

const settle = async () => {
  vi.advanceTimersByTime(SETTLE_MS)
  await flushPromises()
}
const titles = () => toastEntries.value.map((t) => t.title)

beforeEach(() => {
  dismissAllToasts()
})
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  filters = null
  server = null
  vi.useRealTimers()
  dismissAllToasts()
})

describe('the URL follows the bar after a pause', () => {
  it('opens on the URL’s values; the input is the URL’s', async () => {
    await setup(`/w/${WS}/transactions?search=rent&flag=!`)
    expect(f().values.value.search).toBe('rent')
    expect(f().input.value).toEqual({ text: 'rent', flag: '!', date_to: '2026-12-05' })
    expect(titles()).toEqual([])
  })
  it('a change reaches the URL after 150 ms, as one push; the input follows only then', async () => {
    vi.useFakeTimers()
    const router = await setup(`/w/${WS}/transactions?period=all`)
    const push = vi.spyOn(router, 'push')
    f().set({ currency: 'EUR' })
    expect(f().values.value.currency).toBe('EUR')
    expect(f().input.value).toEqual({}) // not yet
    vi.advanceTimersByTime(SETTLE_MS - 1)
    await flushPromises()
    expect(push).not.toHaveBeenCalled()
    await settle()
    expect(push).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.query).toEqual({ period: 'all', currency: 'EUR' })
    expect(f().input.value).toEqual({ currency: 'EUR' })
  })
  it('must not pass: a history entry per keystroke; one search is one Back step', async () => {
    vi.useFakeTimers()
    const router = await setup(`/w/${WS}/transactions?period=all`)
    const push = vi.spyOn(router, 'push')
    const replace = vi.spyOn(router, 'replace')
    f().set({ search: 'm' }, { typing: true })
    f().set({ search: 'ma' }, { typing: true })
    await settle() // the first pause: a push
    f().set({ search: 'mar' }, { typing: true })
    await settle() // more typing, same focus: a replace
    f().set({ search: 'mark' }, { typing: true })
    await settle()
    expect(push).toHaveBeenCalledTimes(1)
    expect(replace).toHaveBeenCalledTimes(2)
    expect(router.currentRoute.value.query['search']).toBe('mark')
    router.back()
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ period: 'all' })
    expect(f().values.value.search).toBeUndefined()
  })
  it('after the field loses focus, the next typing is a new entry', async () => {
    vi.useFakeTimers()
    const router = await setup(`/w/${WS}/transactions?period=all`)
    const push = vi.spyOn(router, 'push')
    f().set({ search: 'a' }, { typing: true })
    await settle()
    f().endTyping()
    f().set({ search: 'ab' }, { typing: true })
    await settle()
    expect(push).toHaveBeenCalledTimes(2)
  })
  it('a change that leaves the URL as it is navigates nowhere', async () => {
    vi.useFakeTimers()
    const router = await setup(`/w/${WS}/transactions?period=all&currency=EUR`)
    const push = vi.spyOn(router, 'push')
    f().set({ currency: 'USD' })
    f().set({ currency: 'EUR' })
    await settle()
    expect(push).not.toHaveBeenCalled()
  })
  it('keeps parameters the schema does not know, and writes canonical names', async () => {
    vi.useFakeTimers()
    const router = await setup(`/w/${WS}/transactions?year=2024&blocks=50`)
    f().set({ tag: 'trip' })
    await settle()
    expect(router.currentRoute.value.query).toEqual({
      dateFrom: '2024-01-01',
      dateTo: '2024-12-31',
      tag: 'trip',
      blocks: '50',
    })
  })
  it('a chip’s × removes only its filter; Clear removes every filter and the label, keeps the sort, and sets All', async () => {
    vi.useFakeTimers()
    const router = await setup(`/w/${WS}/transactions?period=mtd&tag=a&currency=EUR&from=X&sort=amount`)
    f().remove('tag')
    await settle()
    expect(router.currentRoute.value.query).toEqual({
      period: 'mtd',
      currency: 'EUR',
      from: 'X',
      sort: 'amount',
      dir: 'desc',
    })
    f().clear()
    await settle()
    expect(router.currentRoute.value.query).toEqual({ period: 'all', sort: 'amount', dir: 'desc' })
    expect(f().input.value).toEqual({})
  })
})

describe('arrivals', () => {
  it('Back resets the values from the URL and drops a pending change', async () => {
    vi.useFakeTimers()
    const router = await setup(`/w/${WS}/transactions?period=all`)
    f().set({ currency: 'EUR' })
    await settle()
    f().set({ currency: 'USD' }) // pending
    router.back()
    await flushPromises()
    await settle()
    expect(router.currentRoute.value.query).toEqual({ period: 'all' })
    expect(f().values.value.currency).toBeUndefined()
  })
  it('the same page re-entered with another query (the global search) takes its values', async () => {
    const router = await setup(`/w/${WS}/transactions?period=all&currency=EUR`)
    await router.push(`/w/${WS}/transactions?search=rent`)
    await flushPromises()
    expect(f().values.value.search).toBe('rent')
    expect(f().values.value.currency).toBeUndefined()
  })
  it('one toast names what a link left out, once per arrival; none for a valid link or an unknown name', async () => {
    const router = await setup(`/w/${WS}/transactions?dateFrom=2026-02-30&flag=**&blocks=9`)
    expect(titles()).toEqual(['This link had filters the page could not read: dateFrom, flag. They were left out.'])
    await router.push(`/w/${WS}/transactions?search=x&blocks=9`)
    await flushPromises()
    expect(titles()).toHaveLength(1)
  })
  it('must not pass: a navigation that leaves the query as it was is a new arrival (a second toast, a pending change dropped)', async () => {
    const router = await setup(`/w/${WS}/transactions?dateFrom=2026-02-30&period=all`)
    expect(titles()).toHaveLength(1)
    dismissAllToasts()
    vi.useFakeTimers()
    f().set({ currency: 'EUR' })
    await router.push({ path: `/w/${WS}/transactions`, query: { dateFrom: '2026-02-30', period: 'all' }, force: true })
    await flushPromises()
    expect(titles()).toEqual([])
    await settle()
    expect(router.currentRoute.value.query['currency']).toBe('EUR')
  })
  it('must not pass: the route of the page being left is read as filters', async () => {
    const router = await setup(`/w/${WS}/transactions?period=all&currency=EUR`)
    const page = f()
    await router.push(`/w/${WS}/dashboards?flag=**`)
    await flushPromises()
    expect(titles()).toEqual([])
    expect(page.values.value.currency).toBe('EUR')
  })
  it('V-leave: a change pending when the page is left is never written onto the next page (same instance)', async () => {
    const router = await setup(`/w/${WS}/transactions?period=all`)
    vi.useFakeTimers()
    f().set({ currency: 'EUR' })
    await router.push(`/w/${WS}/accounts`)
    await flushPromises()
    await settle()
    expect(router.currentRoute.value.fullPath).toBe(`/w/${WS}/accounts`)
  })
  it('must not pass: another page drawn by the same component instance reads its query as these filters', async () => {
    const router = await setup(`/w/${WS}/transactions?period=all&currency=EUR`)
    const page = f()
    await router.push(`/w/${WS}/accounts?flag=**&currency=USD`)
    await flushPromises()
    expect(f()).toBe(page) // the same instance
    expect(titles()).toEqual([])
    expect(page.values.value.currency).toBe('EUR')
  })
  it('without a "today" installed, it refuses to read a period (no UTC fallback)', () => {
    const Bare = component(() => {
      useFilters(TRANSACTION_FILTERS)
      return () => h('div')
    })
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: Bare }] })
    expect(() => mount(Bare, { global: { plugins: [router] } })).toThrow(/today/)
  })
})

describe('P8, the filter half: a newer filter aborts the older read', () => {
  it('the older read is aborted, and an intermediate keystroke is never read', async () => {
    server = createListServer({ count: 50, pageSize: 10, delay: 400 })
    await setup(`/w/${WS}/transactions?period=all`, { read: true })
    await vi.waitFor(() => {
      expect(server?.reads.length).toBe(1)
    })
    f().set({ search: 'm' }, { typing: true })
    f().set({ search: 'ma' }, { typing: true })
    f().set({ search: 'mar' }, { typing: true })
    await vi.waitFor(
      () => {
        expect(server?.reads.length).toBe(2)
      },
      { timeout: 2000 },
    )
    expect(server.reads[0]?.aborted).toBe(true)
    expect(server.reads[1]?.query['text']).toBe('mar')
    await new Promise((r) => setTimeout(r, SETTLE_MS * 2))
    expect(server.reads.map((r) => r.query['text'])).toEqual([undefined, 'mar'])
  })
})
