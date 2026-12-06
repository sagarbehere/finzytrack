// [BL-0420] [INV-10] [INV-15] [CAP-UI-PICKERS] The accounts catalog (S0241; A-transactions.md Part B, B.1.9, B.1.17 Q3):
// every page of `accounts.list` read in one query function, one cache entry under the op's generated ledger-scoped
// key, read again when ledger data is invalidated; a stale page (the ledger changed between pages) restarts the read
// from the first page, at most twice, so every account comes from one generation; the error is the query's state,
// never a toast. Through the real API layer and QueryClient against the invented server (`app/gallery/listServer.ts`).
// S0245: the parents `accounts.list` answers (`declared: false`, no dates) are kept as the server orders them.
// Must not pass: pages of two generations returned as one; a key built by hand; a third stale page answered.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'

import { createApi, installApi } from '../../../src/api/client'
import { AppError } from '../../../src/api/errors'
import { queryKey } from '../../../src/api/keys'
import type { AccountItem } from '../../../src/api/schemas'
import { createErrorSink } from '../../../src/app/errors'
import { createListServer, type ListServer } from '../../../src/app/gallery/listServer'
import { HARNESS_WORKSPACE } from '../../../src/app/gallery/tableSpecimen'
import { createAppQueryClient, installQueryClient } from '../../../src/app/queryClient'
import { accountKinds, accountsQuery, useAccounts, ACCOUNTS_PAGE } from '../../../src/catalog/accounts'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
})

const reads = (server: ListServer) => server.reads.filter((r) => r.path === 'accounts.list')

describe('accountsQuery', () => {
  it('reads every page in one query function and returns the accounts in the server’s order', async () => {
    const server = createListServer({ count: 1, accounts: 25, accountsPageSize: 10 })
    const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
    const q = accountsQuery(api, HARNESS_WORKSPACE)
    const items = await q.queryFn({ signal: new AbortController().signal })
    const all = server.accountNames()
    expect(items.map((a) => a.name)).toEqual(all)
    // pages of 10 over the invented list: every page read, one after the other, the first with no cursor
    const r = reads(server)
    expect(r.length).toBe(Math.ceil(all.length / 10))
    expect(r[0]?.cursor).toBeNull()
    expect(r.slice(1).every((x) => x.cursor !== null)).toBe(true)
  })

  it('keeps the parents the server answers (declared false, no dates), decoded, in the server’s order (S0245)', async () => {
    const server = createListServer({ count: 1 })
    const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
    const items = await accountsQuery(api, HARNESS_WORKSPACE).queryFn({ signal: new AbortController().signal })
    const food = items.find((a) => a.name === 'Expenses:Food')
    expect(food).toMatchObject({ declared: false, open_date: null, close_date: null, account_kind: 'Expenses' })
    expect(items.find((a) => a.name === 'Expenses:Food:Bakery')).toMatchObject({
      declared: true,
      open_date: '2020-01-01',
    })
    expect(items.filter((a) => !a.declared).map((a) => a.name)).toContain('Expenses')
  })

  it('uses the generated ledger-scoped key of the op, with the page size it asks for (never one built by hand)', () => {
    const server = createListServer({ count: 1 })
    const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
    const q = accountsQuery(api, HARNESS_WORKSPACE)
    expect(q.queryKey).toEqual(
      queryKey('/api/w/{ws}/ops/accounts.list', { path: { ws: HARNESS_WORKSPACE }, query: { limit: ACCOUNTS_PAGE } }),
    )
    expect(q.queryKey.slice(0, 3)).toEqual(['ws', HARNESS_WORKSPACE, 'ledger'])
    expect(q.meta).toEqual({ errors: 'state' })
    expect(ACCOUNTS_PAGE).toBe(1000) // the contract's maximum: a ledger of hundreds of accounts is one read
  })

  it('restarts from the first page when the ledger changed between pages, so one generation is returned', async () => {
    const server = createListServer({ count: 1, accounts: 25, accountsPageSize: 10 })
    const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
    server.staleAccountPages(1) // the next page read finds the ledger changed
    const items = await accountsQuery(api, HARNESS_WORKSPACE).queryFn({ signal: new AbortController().signal })
    expect(items.map((a) => a.name)).toEqual(server.accountNames())
    const r = reads(server)
    // page 1, page 2 (stale), then page 1 again with no cursor, and on to the end
    expect(r[1]?.cursor).not.toBeNull()
    expect(r[2]?.cursor).toBeNull()
    // every page after the restart was read in the new generation (the server refuses a cursor of another one)
    expect(r.length).toBe(2 + Math.ceil(server.accountNames().length / 10))
  })

  it('restarts at most twice; a third stale page is the read’s error (never pages of two generations)', async () => {
    const server = createListServer({ count: 1, accounts: 25, accountsPageSize: 10 })
    const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
    server.staleAccountPages(3)
    const read = accountsQuery(api, HARNESS_WORKSPACE).queryFn({ signal: new AbortController().signal })
    await expect(read).rejects.toBeInstanceOf(AppError)
    await expect(read).rejects.toMatchObject({ code: 'CURSOR_STALE' })
    expect(reads(server).filter((r) => r.cursor === null)).toHaveLength(3)
  })

  it('passes its signal to every page read', async () => {
    const server = createListServer({ count: 1, accounts: 25, accountsPageSize: 10, delay: 5 })
    const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
    const abort = new AbortController()
    const read = accountsQuery(api, HARNESS_WORKSPACE).queryFn({ signal: abort.signal })
    abort.abort()
    await expect(read).rejects.toBeDefined()
    expect(reads(server).at(-1)?.aborted).toBe(true)
  })
})

describe('useAccounts', () => {
  async function mountWith(server: ListServer) {
    const sink = createErrorSink()
    sink.setOpenWorkspace(HARNESS_WORKSPACE)
    const client = createAppQueryClient({ gcTimeMs: 60_000, maxQueries: 50, maxListPages: 10 }, sink)
    const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
    let accounts: ReturnType<typeof useAccounts> | undefined
    const w = mount(
      defineComponent({
        setup() {
          accounts = useAccounts(() => HARNESS_WORKSPACE)
          return () => h('div')
        },
      }),
      {
        global: {
          plugins: [
            (app) => {
              installQueryClient(app, client)
              installApi(app, api)
            },
          ],
        },
      },
    )
    mounted.push(w)
    const a = accounts as NonNullable<typeof accounts>
    await vi.waitUntil(() => !a.isPending.value)
    return { client, sink, accounts: a }
  }

  it('holds one cache entry for every page, and reads again when the workspace’s ledger data is invalidated', async () => {
    const server = createListServer({ count: 1, accounts: 25, accountsPageSize: 10 })
    const { client, accounts } = await mountWith(server)
    expect(accounts.data.value?.map((a) => a.name)).toEqual(server.accountNames())
    expect(client.getQueryCache().findAll({ queryKey: ['ws', HARNESS_WORKSPACE, 'ledger'] })).toHaveLength(1)
    const before = reads(server).length
    await client.invalidateQueries({ queryKey: ['ws', HARNESS_WORKSPACE, 'ledger'] })
    await vi.waitUntil(() => !accounts.isFetching.value)
    expect(reads(server).length).toBeGreaterThan(before)
  })

  it('keeps a failed read as its state: no toast, no error dialog', async () => {
    const server = createListServer({ count: 1 })
    server.failAccounts(1)
    const { sink, accounts } = await mountWith(server)
    expect(accounts.isError.value).toBe(true)
    expect(sink.notices.value).toHaveLength(0)
  })
})

describe('accountKinds', () => {
  const item = (name: string, kind: string | null): AccountItem =>
    ({ name, account_kind: kind, open_date: '2020-01-01', close_date: null }) as unknown as AccountItem

  it('gives the kinds in the order the list first gives them, each once, nulls left out', () => {
    const kinds = accountKinds([
      item('B:x', 'Kind B'),
      item('A:y', 'Kind A'),
      item('B:z', 'Kind B'),
      item('N:q', null),
      item('C:r', 'Kind C'),
    ])
    expect(kinds).toEqual(['Kind B', 'Kind A', 'Kind C'])
  })

  it('a parent has its root’s kind, so parents among the accounts change neither the kinds nor their order (S0245)', () => {
    const parent = (name: string, kind: string | null): AccountItem =>
      ({ name, account_kind: kind, declared: false, open_date: null, close_date: null }) as unknown as AccountItem
    const declared = [item('B:x', 'Kind B'), item('A:y', 'Kind A'), item('N:q', null)]
    const mixed = [
      parent('B', 'Kind B'),
      declared[0],
      parent('A', 'Kind A'),
      declared[1],
      parent('N', null),
      declared[2],
    ]
    expect(accountKinds(mixed as AccountItem[])).toEqual(accountKinds(declared))
  })

  it('gives none for no accounts', () => {
    expect(accountKinds([])).toEqual([])
  })
})
