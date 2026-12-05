// [BL-0420] [INV-15] [INV-33] [CAP-UI-PICKERS] AccountCombobox mounted with the real Reka parts, the real API layer and
// QueryClient over the invented server (S0241; A-transactions.md Part B, B.1.9): the button opens the popup with focus in
// its search box (Enter, ↓, Alt+↓); typing filters and highlights the first match; Enter picks it; Enter with no match
// picks nothing; Esc closes and focus returns to the button; the read's loading and failed states, with Try again; a
// long list draws only some of its options. The browsers' focus paths are `e2e/gallery/accounts.spec.ts`.
// S0245: a filter's field (`use: 'filter'`) offers the parents `accounts.list` answers as "Expenses:Food (and
// sub-accounts)"; a posting's field (`use: 'posting'`) never offers one (INV-15).
// Must not pass: Enter with unmatched text emits a value; a pick that is not one of the options shown is emitted; a
// parent offered, or emitted, in a posting's field.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref } from 'vue'

import { createApi, installApi } from '../../../../src/api/client'
import { createErrorSink } from '../../../../src/app/errors'
import { createListServer, type ListServer } from '../../../../src/app/gallery/listServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import { createAppQueryClient, installQueryClient } from '../../../../src/app/queryClient'
import AccountCombobox from '../../../../src/components/app/accounts/AccountCombobox.vue'
import { Combobox } from '../../../../src/components/ui/combobox'

// happy-dom lays nothing out, so the virtualizer would see a zero-high list and draw nothing: the list is given 300 px
// by 384 px, as a browser draws it (its `max-h-[300px]`).
const sizes = ['offsetHeight', 'offsetWidth', 'clientHeight', 'clientWidth'] as const
const saved = sizes.map((p) => Object.getOwnPropertyDescriptor(HTMLElement.prototype, p))
beforeAll(() => {
  const list = (el: HTMLElement) => el.getAttribute('role') === 'listbox'
  for (const p of sizes)
    Object.defineProperty(HTMLElement.prototype, p, {
      configurable: true,
      get(this: HTMLElement) {
        return list(this) ? (p.endsWith('Height') ? 300 : 384) : 0
      },
    })
})
afterAll(() => {
  sizes.forEach((p, i) => {
    const d = saved[i]
    if (d) Object.defineProperty(HTMLElement.prototype, p, d)
  })
})

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

function setup(server: ListServer, props: Record<string, unknown> = {}) {
  const sink = createErrorSink()
  sink.setOpenWorkspace(HARNESS_WORKSPACE)
  const client = createAppQueryClient({ gcTimeMs: 60_000, maxQueries: 50, maxListPages: 10 }, sink)
  const api = createApi({ baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond })
  const picked: string[] = []
  const held = ref<string | null>(null)
  const w = mount(
    defineComponent({
      setup: () => () =>
        h(AccountCombobox, {
          ws: HARNESS_WORKSPACE,
          modelValue: held.value,
          label: 'Account',
          placeholder: 'Any account',
          use: 'filter',
          'onUpdate:modelValue': (v: string) => picked.push(v),
          ...props,
        }),
    }),
    {
      attachTo: document.body,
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
  return { w, picked, sink, held }
}

const trigger = () => {
  const b = document.querySelector<HTMLButtonElement>('button[aria-label^="Account:"]')
  if (b === null) throw new TypeError('no trigger')
  return b
}
const input = () => document.querySelector<HTMLInputElement>('input[role="combobox"]')
const options = () => [...document.querySelectorAll<HTMLElement>('[role="option"]')]
const key = (el: Element, k: string, init: KeyboardEventInit = {}) =>
  el.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...init }))
const frames = async (n = 4) => {
  for (let i = 0; i < n; i += 1) {
    await new Promise((r) => {
      requestAnimationFrame(() => {
        r(null)
      })
    })
    await flushPromises()
  }
}
async function openWithClick(): Promise<HTMLInputElement> {
  trigger().click()
  await vi.waitUntil(() => input() !== null)
  const box = input()
  if (box === null) throw new TypeError('no search box')
  return box
}
async function typeIn(box: HTMLInputElement, text: string): Promise<void> {
  box.value = text
  box.dispatchEvent(new Event('input', { bubbles: true }))
  await frames()
}

describe('AccountCombobox', () => {
  it('shows the placeholder and names the field; a press opens it with focus in the search box', async () => {
    const server = createListServer({ count: 1 })
    setup(server)
    expect(trigger().textContent.trim()).toBe('Any account')
    expect(trigger().getAttribute('aria-label')).toBe('Account: Any account')
    expect(trigger().tabIndex).toBe(0)
    const box = await openWithClick()
    await vi.waitUntil(() => options().length > 0)
    expect(document.activeElement).toBe(box)
  })

  it('↓ and Alt+↓ on the button open it', async () => {
    const server = createListServer({ count: 1 })
    setup(server)
    key(trigger(), 'ArrowDown')
    await vi.waitUntil(() => input() !== null)
    key(input() as HTMLInputElement, 'Escape')
    await vi.waitUntil(() => input() === null)
    key(trigger(), 'ArrowDown', { altKey: true })
    await vi.waitUntil(() => input() !== null)
  })

  it('typing filters by any part of the name and highlights the first match; Enter picks it', async () => {
    const server = createListServer({ count: 1 })
    const { picked } = setup(server)
    const box = await openWithClick()
    await vi.waitUntil(() => options().length > 0)
    await typeIn(box, 'FOOD:')
    expect(options().map((o) => o.textContent.trim())).toEqual(['Expenses:Food:Bakery', 'Expenses:Food:Groceries'])
    await vi.waitUntil(() => options()[0]?.hasAttribute('data-highlighted') === true)
    key(box, 'Enter')
    await flushPromises()
    expect(picked).toEqual(['Expenses:Food:Bakery'])
  })

  it('must not pass: Enter with unmatched text picks nothing, and the list says so', async () => {
    const server = createListServer({ count: 1 })
    const { picked } = setup(server)
    const box = await openWithClick()
    await vi.waitUntil(() => options().length > 0)
    await typeIn(box, 'food')
    await typeIn(box, 'Expenses:Invented')
    expect(options()).toHaveLength(0)
    expect(document.body.textContent).toContain('No account matches “Expenses:Invented”.')
    key(box, 'Enter')
    await flushPromises()
    expect(picked).toEqual([])
    expect(input()).not.toBeNull()
  })

  it('must not pass: a value that is not one of the options shown is emitted (the typed text, a name gone)', async () => {
    const server = createListServer({ count: 1 })
    const { w, picked } = setup(server)
    const box = await openWithClick()
    await vi.waitUntil(() => options().length > 0)
    await typeIn(box, 'food')
    const root = w.findComponent(Combobox)
    root.vm.$emit('update:modelValue', 'food')
    root.vm.$emit('update:modelValue', 'Assets:Bank:Checking') // declared, but not shown under "food"
    root.vm.$emit('update:modelValue', 'Expenses:Food:Groceries')
    await flushPromises()
    expect(picked).toEqual(['Expenses:Food:Groceries'])
  })

  it('typing again highlights the new first match; no match clears the highlight (fix round 1, F4: M9, M6)', async () => {
    const server = createListServer({ count: 1 })
    setup(server)
    const box = await openWithClick()
    await vi.waitUntil(() => options().length > 0)
    expect(box.getAttribute('aria-activedescendant') ?? '').toBe('')
    await typeIn(box, 'food:g')
    await vi.waitUntil(() => box.getAttribute('aria-activedescendant') === options()[0]?.id)
    expect(options()[0]?.textContent.trim()).toBe('Expenses:Food:Groceries')
    await typeIn(box, 'transport')
    await vi.waitUntil(() => options()[0]?.textContent.trim() === 'Expenses:Transport')
    await vi.waitUntil(() => box.getAttribute('aria-activedescendant') === options()[0]?.id)
    await typeIn(box, 'zzz')
    expect(options()).toHaveLength(0)
    // the search box names no option that is gone
    await vi.waitUntil(() => (box.getAttribute('aria-activedescendant') ?? '') === '')
  })

  it('Try again reads again and puts focus back in the search box; opening after a failure reads again (fix round 1, F1)', async () => {
    const server = createListServer({ count: 1 })
    server.failAccounts(2)
    setup(server)
    const box = await openWithClick()
    await vi.waitUntil(() => document.body.textContent.includes('Could not read the accounts.'))
    const retry = () =>
      [...document.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent.trim() === 'Try again')
    // Tab from the search box is the browser's own (the popup's next control), never taken away from it
    const tab = new KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true })
    box.dispatchEvent(tab)
    expect(tab.defaultPrevented).toBe(false)
    retry()?.focus()
    retry()?.click()
    await flushPromises()
    expect(document.activeElement).toBe(box)
    await vi.waitUntil(
      () => document.body.textContent.includes('Could not read the accounts.') && retry() !== undefined,
    )
    // the second read failed too: close, and opening again reads a third time
    key(box, 'Escape')
    await vi.waitUntil(() => input() === null)
    const reads = server.reads.filter((r) => r.path === 'accounts.list').length
    trigger().click()
    await vi.waitUntil(() => options().length > 0)
    expect(server.reads.filter((r) => r.path === 'accounts.list').length).toBe(reads + 1)
  })

  it('text typed while the accounts load: the first match is highlighted once they arrive (fix round 1, F4: M9)', async () => {
    const server = createListServer({ count: 1 })
    server.accountsTake(200)
    setup(server)
    const box = await openWithClick()
    expect(document.body.textContent).toContain('Loading accounts…')
    await typeIn(box, 'groc')
    await vi.waitUntil(() => options().length > 0, { timeout: 2000 })
    await vi.waitUntil(() => box.getAttribute('aria-activedescendant') === options()[0]?.id)
    expect(options()[0]?.textContent.trim()).toBe('Expenses:Food:Groceries')
  })

  it('marks a closed account in a filter’s list', async () => {
    const server = createListServer({ count: 1 })
    setup(server)
    const box = await openWithClick()
    await vi.waitUntil(() => options().length > 0)
    await typeIn(box, 'old sav')
    expect(options().map((o) => o.textContent.replace(/\s+/g, ' ').replace(' ,', ',').trim())).toEqual([
      'Assets:Old Savings, closed',
    ])
  })

  it('openOn lists only the accounts open then', async () => {
    const server = createListServer({ count: 1 })
    setup(server, { use: 'posting', openOn: '2025-01-01' })
    const box = await openWithClick()
    await vi.waitUntil(() => options().length > 0)
    await typeIn(box, 'savings')
    expect(options()).toHaveLength(0)
  })

  it('Esc closes it and focus returns to the button; nothing is picked', async () => {
    const server = createListServer({ count: 1 })
    const { picked } = setup(server)
    const box = await openWithClick()
    key(box, 'Escape')
    await vi.waitUntil(() => input() === null)
    await flushPromises()
    expect(document.activeElement).toBe(trigger())
    expect(picked).toEqual([])
  })

  it('says it is loading, then that the read failed, with Try again (no toast)', async () => {
    const server = createListServer({ count: 1 })
    server.failAccounts(1)
    server.accountsTake(300)
    const { sink } = setup(server)
    await openWithClick()
    expect(document.body.textContent).toContain('Loading accounts…')
    await vi.waitUntil(() => document.body.textContent.includes('Could not read the accounts.'))
    expect(sink.notices.value).toHaveLength(0)
    const retry = [...document.querySelectorAll<HTMLButtonElement>('button')].find(
      (b) => b.textContent.trim() === 'Try again',
    )
    retry?.click()
    await vi.waitUntil(() => options().length > 0)
  })

  it('a filter’s field offers a parent as “X (and sub-accounts)”; Enter on it picks the parent’s name (S0245)', async () => {
    const server = createListServer({ count: 1 })
    const { picked } = setup(server)
    const box = await openWithClick()
    await vi.waitUntil(() => options().length > 0)
    await typeIn(box, 'FOOD')
    expect(options().map((o) => o.textContent.replace(/\s+/g, ' ').trim())).toEqual([
      'Expenses:Food (and sub-accounts)',
      'Expenses:Food:Bakery',
      'Expenses:Food:Groceries',
    ])
    expect(options()[0]?.textContent).not.toContain('closed')
    await vi.waitUntil(() => options()[0]?.hasAttribute('data-highlighted') === true)
    key(box, 'Enter')
    await flushPromises()
    expect(picked).toEqual(['Expenses:Food'])
  })

  it('must not pass: a posting’s field offers a parent, or emits one the list gives (INV-15; S0245)', async () => {
    const server = createListServer({ count: 1 })
    const { w, picked } = setup(server, { use: 'posting' })
    const box = await openWithClick()
    await vi.waitUntil(() => options().length > 0)
    await typeIn(box, 'Expenses')
    const drawn = options().map((o) => o.textContent.replace(/\s+/g, ' ').trim())
    expect(drawn.length).toBeGreaterThan(0)
    expect(drawn.some((t) => t.includes('sub-accounts') || t === 'Expenses' || t === 'Expenses:Food')).toBe(false)
    expect(document.body.textContent).not.toContain('Includes sub-accounts.')
    const root = w.findComponent(Combobox)
    root.vm.$emit('update:modelValue', 'Expenses')
    root.vm.$emit('update:modelValue', 'Expenses:Food')
    await flushPromises()
    expect(picked).toEqual([])
  })

  it('a long list draws only some of its options (virtualized)', async () => {
    const server = createListServer({ count: 1, accounts: 1000 })
    setup(server)
    await openWithClick()
    await vi.waitUntil(() => options().length > 0)
    expect(options().length).toBeLessThan(100)
    expect(server.accountNames().length).toBeGreaterThan(1000)
  })
})
