// [L9-13] [L8.M-15] The shell's toasts (S0198): one toast host, mounted once in the shell outside the main region; the
// key ⌥T reaches the newest toast (D5a) and the `?` list names it; every toast closes when the open workspace changes
// (a switch's or a quit's screen takes the page), so no toast outlives the workspace it was about; the boot's failed
// read is shown by the boot's screen only, never also as a toast.
import { QueryClient } from '@tanstack/vue-query'
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { nextTick } from 'vue'

import { dismissAllToasts, showToast, toastEntries } from '../../../../src/components/app/useToasts'
import { quitAnswers, switchAnswers } from '../../fixtures/switch'
import { fakeServer, mountShell as mountOver, routes, unmountAll } from '../switch/shell'

afterEach(() => {
  unmountAll()
  dismissAllToasts()
})

interface State {
  boot: 'ready' | 'fail'
  switch: 'IDLE' | 'ASSESSING' | 'OPENED'
  quit?: 'IDLE' | 'FINISHING_SAVE'
}

/** The Accounts page's reads, which these tests do not look at (S1068: named, so any other unanswered read fails). */
const ACCOUNTS_READS = ['aaaaaaaaaaaaaaaa', 'bbbbbbbbbbbbbbbb'].flatMap((ws) =>
  ['accounts.list', 'accounts.balances', 'reconcile.status'].map((op) => `GET /api/w/${ws}/ops/${op}`),
)

const meta = { request_id: 'r', workspace_id: null, ledger_version: null, config_version: null }
const answer = (data: unknown) => Promise.resolve(new Response(JSON.stringify({ data, meta }), { status: 200 }))

/** The shell on the Accounts page: the boot, the switch and the quit answer `state` as it is at each request; every
 * other route goes to the unit fake server (S1068: its rule that every read is answered). */
async function mountShell(state: State) {
  const server = fakeServer(routes({}), ACCOUNTS_READS)
  const fetch: typeof globalThis.fetch = (input, init) => {
    const url = input instanceof Request ? input.url : String(input)
    if (url.endsWith('/api/switch')) return answer(switchAnswers[state.switch])
    if (url.endsWith('/api/app/quiesce')) return answer(quitAnswers[state.quit ?? 'IDLE'])
    if (url.endsWith('/api/boot') && state.boot === 'fail') return Promise.reject(new TypeError('Failed to fetch'))
    return server.fetch(input, init)
  }
  const wrapper = await mountOver({ ...server, fetch }, '/accounts')
  const client = wrapper.vm.$.appContext.provides['VUE_QUERY_CLIENT'] as QueryClient
  return { wrapper, client }
}

const settle = async () => {
  await flushPromises()
  await nextTick()
  await new Promise((r) => setTimeout(r, 20))
  await flushPromises()
}

describe('[L9-13] the shell mounts one toast host', () => {
  it('outside the main region, beside the sidebar and the page', async () => {
    const { wrapper } = await mountShell({ boot: 'ready', switch: 'IDLE' })
    const regions = document.querySelectorAll('section[aria-live="polite"]')
    expect(regions).toHaveLength(1)
    expect(regions[0]?.closest('main, nav, header')).toBeNull()
    expect(wrapper.find('main').exists()).toBe(true)
  })

  it('⌥T moves focus to the newest toast', async () => {
    await mountShell({ boot: 'ready', switch: 'IDLE' })
    showToast({ tone: 'error', title: 'Could not load the accounts' })
    await settle()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: '†', code: 'KeyT', altKey: true, bubbles: true }))
    await settle()
    expect(document.activeElement?.closest('[data-sonner-toast]')?.textContent).toContain('Could not load the accounts')
  })

  it("a failed boot read is the boot screen's, never also a toast", async () => {
    await mountShell({ boot: 'fail', switch: 'IDLE' })
    await settle()
    expect(document.body.textContent).toContain('Finzytrack could not get an answer from its server.')
    expect(toastEntries.value).toEqual([])
  })
})

describe('[L9-13] toasts end with their workspace', () => {
  it("every toast closes when a switch's screen takes the page", async () => {
    const state: State = { boot: 'ready', switch: 'IDLE' }
    const { client } = await mountShell(state)
    showToast({ tone: 'error', title: 'About the old workspace' })
    await settle()
    expect(toastEntries.value).toHaveLength(1)
    state.switch = 'ASSESSING'
    await client.invalidateQueries()
    await settle()
    expect(document.body.textContent).toContain('Checking')
    expect(toastEntries.value).toEqual([])
  })

  it('every toast closes when a switch ends with another workspace open (no screen in between)', async () => {
    const state: State = { boot: 'ready', switch: 'IDLE' }
    const { client } = await mountShell(state)
    showToast({ tone: 'error', title: 'About Personal' })
    await settle()
    state.switch = 'OPENED' // Business is open now
    await client.invalidateQueries()
    await settle()
    expect(document.querySelector('nav[aria-label="Main"]')?.textContent).toContain('Business')
    expect(toastEntries.value).toEqual([])
  })

  it("every toast closes when the quit's screen takes the page", async () => {
    const state: State = { boot: 'ready', switch: 'IDLE', quit: 'IDLE' }
    const { client } = await mountShell(state)
    showToast({ tone: 'error', title: 'About Personal' })
    await settle()
    state.quit = 'FINISHING_SAVE'
    await client.invalidateQueries()
    await settle()
    expect(toastEntries.value).toEqual([])
  })

  it('a toast raised while the workspace stays open stays @regression-guard', async () => {
    const { client } = await mountShell({ boot: 'ready', switch: 'IDLE' })
    showToast({ tone: 'error', title: 'Still here' })
    await client.invalidateQueries()
    await settle()
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Still here'])
  })
})
