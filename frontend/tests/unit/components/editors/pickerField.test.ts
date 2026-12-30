// [INV-15] [INV-33] [CAP-UI-PICKERS] A commodity field of a form (S1058, A-transactions TS16, fix round 1 F3): the
// Currency cell's picker opened in place of a button. Enter or a press opens it; a typed character opens it with that
// character; Enter, Tab and a press on an option pick (Tab also moves on); Esc and a press elsewhere keep the value
// the field had. Must not pass: a typed code kept as a commodity; Esc or a press elsewhere changing the value.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, ref } from 'vue'

import { createApi, installApi } from '../../../../src/api/client'
import { createErrorSink } from '../../../../src/app/errors'
import { createListServer } from '../../../../src/app/gallery/listServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import { createAppQueryClient, installQueryClient } from '../../../../src/app/queryClient'
import PickerField from '../../../../src/components/app/editors/PickerField.vue'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

function setup(start: string | null = 'USD') {
  const server = createListServer({ count: 0, delay: 0, accounts: 0 })
  const sink = createErrorSink()
  sink.setOpenWorkspace(HARNESS_WORKSPACE)
  const client = createAppQueryClient({ gcTimeMs: 60_000, maxQueries: 50, maxListPages: 10 }, sink)
  const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
  const changes: string[] = []
  const moves: string[] = []
  const value = ref<string | null>(start)
  const Host = defineComponent({
    setup() {
      provideTablePort({ apple: true })
      return () =>
        h('div', [
          h(PickerField, {
            ws: HARNESS_WORKSPACE,
            label: 'Commodity',
            value: value.value,
            id: 'f-commodity',
            onChange: (v: string) => {
              changes.push(v)
              value.value = v
            },
            onMove: (d: string) => moves.push(d),
          }),
          h('button', { id: 'elsewhere' }, 'Elsewhere'),
        ])
    },
  })
  const w = mount(Host, {
    attachTo: document.body,
    global: {
      plugins: [
        (app) => {
          installQueryClient(app, client)
          installApi(app, api)
        },
      ],
    },
  })
  mounted.push(w)
  return { changes, moves }
}
const settle = async () => {
  await flushPromises()
  for (let i = 0; i < 4; i++) await nextTick()
  await new Promise((r) => setTimeout(r, 0))
  await flushPromises()
}
function key(target: Element | null, k: string, init: KeyboardEventInit = {}): void {
  target?.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...init }))
}
const field = () => document.querySelector<HTMLButtonElement>('#f-commodity')
const box = () => document.querySelector<HTMLInputElement>('input[role="combobox"]')
function type(text: string): void {
  const el = box()
  if (el === null) throw new TypeError('no list open')
  el.value = text
  el.dispatchEvent(new Event('input', { bubbles: true }))
}

describe('PickerField', () => {
  it('closed: a button naming the field and its value', async () => {
    setup()
    await settle()
    expect(field()?.getAttribute('aria-label')).toBe('Commodity: USD')
    expect(field()?.getAttribute('aria-haspopup')).toBe('listbox')
    expect(box()).toBeNull()
  })
  it('a press opens the list with the value selected; typing and Enter pick; focus back on the field', async () => {
    const { changes } = setup()
    await settle()
    field()?.click()
    await settle()
    expect(box()?.value).toBe('USD')
    type('vt')
    await settle()
    key(box(), 'Enter')
    await settle()
    expect(changes).toEqual(['VTI'])
    expect(document.activeElement).toBe(field())
    expect(field()?.getAttribute('aria-label')).toBe('Commodity: VTI')
  })
  it('a typed character opens the list with it', async () => {
    setup()
    await settle()
    field()?.focus()
    key(field(), 'j')
    await settle()
    expect(box()?.value).toBe('j')
  })
  it('Tab picks the highlighted option and asks the form to move on; Shift+Tab to move back', async () => {
    const { changes, moves } = setup()
    await settle()
    field()?.click()
    await settle()
    type('gb')
    await settle()
    key(box(), 'Tab')
    await settle()
    expect(changes).toEqual(['GBP'])
    expect(moves).toEqual(['next'])
    field()?.click()
    await settle()
    key(box(), 'Tab', { shiftKey: true })
    await settle()
    expect(moves).toEqual(['next', 'previous'])
  })
  it('must not pass: Esc, or a press elsewhere, changes the value', async () => {
    const { changes } = setup()
    await settle()
    field()?.click()
    await settle()
    type('eu')
    await settle()
    key(box(), 'Escape')
    await settle()
    expect(changes).toEqual([])
    expect(document.activeElement).toBe(field())
    field()?.click()
    await settle()
    type('eu')
    await settle()
    document.querySelector<HTMLButtonElement>('#elsewhere')?.focus()
    box()?.dispatchEvent(new FocusEvent('blur'))
    await settle()
    expect(changes).toEqual([])
  })
  it('must not pass: typed text that matches nothing becomes a commodity (INV-15)', async () => {
    const { changes } = setup()
    await settle()
    field()?.click()
    await settle()
    type('ZZZ')
    await settle()
    key(box(), 'Enter')
    await settle()
    expect(changes).toEqual([])
    expect(box()).not.toBeNull()
  })
  it('a field with no value says None', async () => {
    setup(null)
    await settle()
    expect(field()?.getAttribute('aria-label')).toBe('Commodity: none')
    expect(field()?.textContent.trim()).toBe('None')
  })
})
