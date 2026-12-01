// [L9-13] [L8.M-15] The shell's toasts (S0198): one toast host, mounted once in the shell outside the main region; the
// key ⌥T reaches the newest toast (D5a) and the `?` list names it; every toast closes when the open workspace changes
// (a switch's or a quit's screen takes the page), so no toast outlives the workspace it was about; the boot's failed
// read is shown by the boot's screen only, never also as a toast.
import { QueryClient } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { nextTick } from 'vue'
import { createMemoryHistory } from 'vue-router'

import App from '../../../../src/App.vue'
import { installShellApp } from '../../../../src/app/install'
import { dismissAllToasts, showToast, toastEntries } from '../../../../src/components/app/useToasts'
import { readyAnswer } from '../../fixtures/boot'
import { quitAnswers, switchAnswers } from '../../fixtures/switch'

const meta = { request_id: 'r', workspace_id: null, ledger_version: null, config_version: null }
const answer = (data: unknown) => Promise.resolve(new Response(JSON.stringify({ data, meta }), { status: 200 }))

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  dismissAllToasts()
  document.body.innerHTML = ''
})

interface State {
  boot: 'ready' | 'fail'
  switch: 'IDLE' | 'ASSESSING' | 'OPENED'
  quit?: 'IDLE' | 'FINISHING_SAVE'
}

async function mountShell(state: State) {
  const fetch: typeof globalThis.fetch = (input) => {
    const url = input instanceof Request ? input.url : String(input)
    if (url.endsWith('/api/switch')) return answer(switchAnswers[state.switch])
    if (url.endsWith('/api/app/quiesce')) return answer(quitAnswers[state.quit ?? 'IDLE'])
    if (url.endsWith('/api/boot'))
      return state.boot === 'fail' ? Promise.reject(new TypeError('Failed to fetch')) : answer(readyAnswer)
    return Promise.reject(new Error(`unexpected ${url}`))
  }
  const wrapper = mount(App, {
    attachTo: document.body,
    global: {
      plugins: [
        {
          install: (app) => {
            installShellApp(app, {
              api: { baseUrl: 'http://127.0.0.1:1', token: null, fetch },
              history: createMemoryHistory(),
              apple: true,
            })
          },
        },
      ],
    },
  })
  mounted.push(wrapper)
  await wrapper.vm.$router.push('/accounts')
  await flushPromises()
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
