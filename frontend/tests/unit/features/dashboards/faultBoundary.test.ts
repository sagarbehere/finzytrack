// [S2538] What a dashboard's boundary takes and what it lets by (F8): a press's error drew nothing wrong, so the
// dashboard stays and the error goes on, in the shipped build too, where Vue names the place by a number. The numbers
// are Vue's own: this asks its shipped build. Must not pass: a press's error swallowed; a drawing's let through.
import { flushPromises, mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import type * as VueRuntime from 'vue'
import { h, ref } from 'vue'

import FaultBoundary from '../../../../src/features/dashboards/FaultBoundary.vue'
import { ofAPress } from '../../../../src/features/dashboards/press'

it('a press’s error keeps what is drawn and reaches the app; a drawing’s does neither', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => undefined)
  const reached: string[] = []
  const broken = ref(false)
  const inside = {
    render: () => {
      if (broken.value) throw new Error('drawn')
      return h(
        'button',
        {
          onClick: () => {
            throw new Error('pressed')
          },
        },
        'Press',
      )
    },
  }
  const w = mount(FaultBoundary, {
    props: { of: [1] },
    slots: { default: () => h(inside) },
    global: { config: { errorHandler: (e) => void reached.push(String(e)) } },
  })
  w.find('button').element.click()
  await flushPromises()
  expect([reached, w.text()]).toEqual([['Error: pressed'], 'Press'])
  broken.value = true
  await flushPromises()
  expect(reached).toEqual(['Error: pressed'])
  expect(w.text()).toContain('This dashboard could not be drawn.')
  w.unmount()
})

it('tells a press from the rest by what Vue’s shipped build says', async () => {
  // a path the types do not know: the shipped build has none of its own
  const shipped: string = 'vue/dist/vue.runtime.esm-browser.prod.js'
  const vue = (await import(/* @vite-ignore */ shipped)) as typeof VueRuntime
  const said = new Map<string, string>()
  const fail = (what: string) => () => {
    throw new Error(what)
  }
  const Child = {
    emits: ['told'],
    setup: (_: unknown, { emit }: { emit: (e: 'told') => void }) => {
      const n = vue.ref(0)
      vue.watch(n, fail('watcher'))
      vue.onMounted(fail('mounted'))
      return () =>
        vue.h('button', {
          onClick: () => {
            n.value += 1
            emit('told')
            throw new Error('native')
          },
        })
    },
  }
  const Draws = { render: fail('render') }
  const host = document.createElement('div')
  const app = vue.createApp({
    setup() {
      vue.onErrorCaptured((e: Error, _i, info) => {
        said.set(e.message, info)
        return false
      })
      return () => [vue.h(Child, { onTold: fail('component') }), vue.h(Draws)]
    },
  })
  app.mount(host)
  host.querySelector('button')?.click()
  await vue.nextTick()
  expect(Object.fromEntries([...said].map(([what, info]) => [what, ofAPress(info)]))).toEqual({
    native: true,
    component: true,
    render: false,
    mounted: false,
    watcher: false,
  })
  expect([...said.values()].filter((info) => !info.startsWith('https://'))).toEqual([]) // the shipped build's words
  app.unmount()
})
