// [EP-33] A run's answer names the question it answers (S2538; `reads.ts`): from the moment the question changes, before
// anything is drawn or asked again, the old answer is no answer. Must not pass: an answer that stands until Vue Query
// has followed the change, so that what is shown depends on which watcher runs first.
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import { ref, type App } from 'vue'

import { installFoundations } from '../../../../src/app/install'
import { createLane } from '../../../../src/features/dashboards/lane'
import { useRun } from '../../../../src/features/dashboards/reads'
import { createDashboardsServer, WS, YEAR_SUMMARY } from './server'

it('the old answer is none at once when the question changes, and is back with its question', async () => {
  const server = createDashboardsServer([YEAR_SUMMARY])
  const year = ref('2026')
  const day = ref('2026-12-14')
  let read: ReturnType<typeof useRun>['answer'] | null = null
  const host = {
    setup() {
      read = useRun(WS, createLane(), day, () => ({ id: 'year-summary', params: { year: year.value } })).answer
      return () => null
    },
  }
  const w = mount(host, {
    global: {
      plugins: [
        (app: App) => {
          installFoundations(app, { api: { baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond } })
        },
      ],
    },
  })
  const shown = () => read?.value?.params.find((p) => p.name === 'year')?.value ?? null
  await flushPromises()
  expect(shown()).toBe(2026)
  year.value = '2025'
  expect(shown()).toBeNull()
  await flushPromises()
  expect(shown()).toBe(2025)
  year.value = '2026'
  await flushPromises()
  expect([shown(), server.runs.length]).toEqual([2026, 2])
  w.unmount()
})
