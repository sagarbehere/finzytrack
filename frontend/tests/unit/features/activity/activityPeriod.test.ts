// [CAP-UI-DATE-PRESETS] [CAP-ACT-PAGE] A typed range on Activity (S0314 fix round 1, verifier V2; S-U2 Part A "Filter
// bar: Period"): the bar's From box under Year to date makes a range that the page reads (its query) and the URL keeps,
// so what Activity lists is the period the bar shows. Must not pass: the bar showing a range while the query is All.
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

import FilterBar from '../../../../src/components/app/filters/FilterBar.vue'
import { provideToday } from '../../../../src/components/app/filters/today'
import { SETTLE_MS, useFilters, type UseFilters } from '../../../../src/components/app/filters/useFilters'
import { provideReturnFocusPort, type ReturnFocusPort } from '../../../../src/components/app/returnFocus'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { parseCivilDate, type CivilDate } from '../../../../src/domain/brands'
import { activityFilters, type ActivityFilters } from '../../../../src/features/activity/activityFilters'

const TODAY = parseCivilDate('2026-12-11') as CivilDate
let filters: UseFilters<ActivityFilters> | null = null
// One component in this file (vue/one-component-per-file): the host is a plain object.
const Page = defineComponent({
  setup() {
    filters = useFilters(activityFilters('Europe/Amsterdam'))
    const f = filters
    return () => h(FilterBar, { filters: f } as never)
  },
})
afterEach(() => {
  document.body.innerHTML = ''
  vi.useRealTimers()
})

it('must not pass: From 2026-03-01 typed under Year to date narrows the query and the URL to 2026-03-01 onwards', async () => {
  vi.useFakeTimers()
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/w/:ws/activity', name: 'activity', component: Page }],
  })
  await router.push('/w/00112233445566ff/activity?period=ytd')
  const port: ReturnFocusPort = {
    arrival: { value: null } as ReturnFocusPort['arrival'],
    record: () => undefined,
    clear: () => undefined,
    take: () => false,
  }
  const w = mount(
    { setup: () => () => h(TooltipProvider, () => h(RouterView)) },
    {
      attachTo: document.body,
      global: {
        plugins: [
          router,
          (app) => {
            provideToday(app, () => TODAY)
            provideReturnFocusPort(app, port)
          },
        ],
      },
    },
  )
  await flushPromises()
  const f = () => {
    if (filters === null) throw new TypeError('not mounted')
    return filters
  }
  expect(f().input.value).toEqual({ since: '2025-12-31T23:00:00Z', until: '2026-12-11T23:00:00Z' })
  const id =
    w
      .findAll('label')
      .find((l) => l.text() === 'From')
      ?.attributes('for') ?? ''
  const box = w.get(`input[id="${id}"]`)
  ;(box.element as HTMLInputElement).value = '2026-03-01'
  await box.trigger('input')
  await box.trigger('change')
  await nextTick()
  vi.advanceTimersByTime(SETTLE_MS + 10)
  await flushPromises()
  expect(f().values.value.period).toEqual({ range: { from: '2026-03-01', to: '2026-12-11' } })
  expect(router.currentRoute.value.query).toEqual({ dateFrom: '2026-03-01', dateTo: '2026-12-11' })
  expect(f().input.value).toEqual({ since: '2026-02-28T23:00:00Z', until: '2026-12-11T23:00:00Z' })
})
