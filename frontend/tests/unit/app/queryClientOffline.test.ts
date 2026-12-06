// BL-0364 (S0204; S0203 verifier V2-3): the app's QueryClient never pauses a read or a write for the OS's network
// state. The sidecar is on localhost, so "offline" says nothing about whether it answers; with Vue Query's default
// `networkMode: 'online'` a query made while the OS reports offline sits `paused` with no fetch, no data and no error
// (a page shows an empty card for ever) and the boot's poll stops. Here the OS reports offline and both still run.
import { onlineManager, useMutation, useQuery } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, type App } from 'vue'

import { createApi, installApi } from '../../../src/api/client'
import { useBoot } from '../../../src/app/boot/useBoot'
import { BOOT_POLL_MS } from '../../../src/app/boot/view'
import { createErrorSink } from '../../../src/app/errors'
import { createAppQueryClient, installQueryClient } from '../../../src/app/queryClient'
import { recoveringAnswer } from '../fixtures/boot'

const bounds = { gcTimeMs: 60_000, maxQueries: 50, maxListPages: 10 }
const meta = { request_id: 'r', workspace_id: null, ledger_version: null, config_version: null }

/** Mounts one component whose setup runs `setup`, in an app that `install` prepares. */
function host(setup: () => void, install: (app: App) => void) {
  return mount(
    defineComponent({
      setup() {
        setup()
        return () => h('div')
      },
    }),
    { global: { plugins: [{ install }] } },
  )
}

afterEach(() => {
  onlineManager.setOnline(true)
  vi.useRealTimers()
})

describe('[BL-0364] reads and writes run while the OS reports offline', () => {
  it('declares networkMode always for queries and mutations', () => {
    const client = createAppQueryClient(bounds, createErrorSink())
    expect(client.getDefaultOptions().queries?.networkMode).toBe('always')
    expect(client.getDefaultOptions().mutations?.networkMode).toBe('always')
  })

  // must-not-pass: with the default mode the read below is paused and never fetches
  it('a page read fetches and shows its data', async () => {
    onlineManager.setOnline(false)
    const client = createAppQueryClient(bounds, createErrorSink())
    let fetched = 0
    let query: { fetchStatus: { value: string }; data: { value: string[] | undefined } } | undefined
    host(
      () => {
        query = useQuery({
          queryKey: ['ws', 'a', 'ledger', '/api/w/{ws}/ops/ledger.errors', null],
          queryFn: () => {
            fetched += 1
            return Promise.resolve(['x'])
          },
        })
      },
      (app) => {
        installQueryClient(app, client)
      },
    )
    await flushPromises()
    expect(fetched).toBe(1)
    expect(query?.fetchStatus.value).toBe('idle')
    expect(query?.data.value).toEqual(['x'])
  })

  it('a write runs', async () => {
    onlineManager.setOnline(false)
    const client = createAppQueryClient(bounds, createErrorSink())
    let ran = 0
    let mutation: { mutate: () => void; isPaused: { value: boolean }; data: { value: number | undefined } } | undefined
    host(
      () => {
        mutation = useMutation({
          mutationFn: () => {
            ran += 1
            return Promise.resolve(1)
          },
        })
      },
      (app) => {
        installQueryClient(app, client)
      },
    )
    mutation?.mutate()
    await flushPromises()
    expect(ran).toBe(1)
    expect(mutation?.isPaused.value).toBe(false)
    expect(mutation?.data.value).toBe(1)
  })

  it("the boot's poll keeps asking while the boot recovers", async () => {
    vi.useFakeTimers()
    onlineManager.setOnline(false)
    const client = createAppQueryClient(bounds, createErrorSink())
    let asked = 0
    const fetch = (() => {
      asked += 1
      return Promise.resolve(
        new Response(JSON.stringify({ data: recoveringAnswer, meta }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
    }) as unknown as typeof globalThis.fetch
    const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch })
    host(
      () => {
        useBoot()
      },
      (app) => {
        installQueryClient(app, client)
        installApi(app, api)
      },
    )
    await vi.advanceTimersByTimeAsync(BOOT_POLL_MS * 3 + 10)
    expect(asked).toBeGreaterThanOrEqual(3)
  })
})
