// [L9-07] [INV-33] One tab component (ADR-0035's `PageTabs`; S0200, the owner's picks F10a and F11a of 2026-12-01):
// WAI-ARIA tabs (a `tablist` of `tab`s, each controlling its `tabpanel`); ←/→ (wrapping), Home and End open a tab at
// once (F11a, "automatic" activation), and so does a click; only the open tab is a Tab stop. Controlled: the tab
// changes only when the parent's value does, so a guard can refuse a switch (L9.M-1, batch 4); a bare focus opens
// nothing (focus coming back after a refused switch must not ask again). The focus ring is kept (§14).
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, ref, type Ref } from 'vue'

import PageTabs from '../../../src/components/app/PageTabs.vue'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

const TABS = [
  { id: 'prices', label: 'Prices' },
  { id: 'statement', label: 'Statement' },
  { id: 'setup', label: 'Setup & metadata' },
]

/** PageTabs under a parent that records every request and takes it only when `accept` is true. */
async function mountTabs(accept = true): Promise<{ active: Ref<string>; asked: string[] }> {
  const active = ref('prices')
  const asked: string[] = []
  const wrapper = mount(
    defineComponent({
      setup: () => () =>
        h(
          PageTabs,
          {
            tabs: TABS,
            label: 'Commodity',
            modelValue: active.value,
            'onUpdate:modelValue': (v: string) => {
              asked.push(v)
              if (accept) active.value = v
            },
          },
          () => h('p', { id: 'panel-text' }, `panel ${active.value}`),
        ),
    }),
    { attachTo: document.body },
  )
  mounted.push(wrapper)
  await flushPromises()
  return { active, asked }
}

const tabs = () => [...document.querySelectorAll<HTMLElement>('[role="tab"]')]
const tab = (label: string): HTMLElement => {
  const found = tabs().find((t) => t.textContent.trim() === label)
  if (!found) throw new Error(`no tab ${label}`)
  return found
}
const key = async (target: Element, k: string) => {
  target.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }))
  await flushPromises()
}

describe('[L9-07] tab semantics', () => {
  it('draws a named tablist of tabs, the open one selected and controlling the panel', async () => {
    await mountTabs()
    const list = document.querySelector('[role="tablist"]')
    expect(list?.getAttribute('aria-label')).toBe('Commodity')
    expect(tabs().map((t) => t.textContent.trim())).toEqual(['Prices', 'Statement', 'Setup & metadata'])
    expect(tabs().map((t) => t.getAttribute('aria-selected'))).toEqual(['true', 'false', 'false'])
    const panel = document.querySelector('[role="tabpanel"]')
    expect(panel?.textContent).toContain('panel prices')
    expect(tab('Prices').getAttribute('aria-controls')).toBe(panel?.id)
    expect(panel?.getAttribute('aria-labelledby')).toBe(tab('Prices').id)
  })

  it('enters the list on the open tab: the list is one Tab stop, the tabs are reached by the arrow keys', async () => {
    await mountTabs()
    const list = document.querySelector<HTMLElement>('[role="tablist"]')
    expect(tabs().map((t) => t.tabIndex)).toEqual([-1, -1, -1])
    expect(list?.tabIndex).toBe(0)
    list?.focus()
    await flushPromises()
    expect(document.activeElement).toBe(tab('Prices'))
  })

  it("keeps the app's focus ring on a tab (visual-language §14), never a removed outline alone", async () => {
    await mountTabs()
    expect([...tab('Statement').classList]).toEqual(
      expect.arrayContaining(['focus-visible:ring-ring/50', 'focus-visible:ring-3']),
    )
  })

  it('draws the open tab with the underline look (F10a)', async () => {
    await mountTabs()
    expect([...tab('Prices').classList]).toEqual(
      expect.arrayContaining(['data-[state=active]:border-primary', 'data-[state=active]:text-foreground']),
    )
    expect(tab('Prices').getAttribute('data-state')).toBe('active')
  })
})

describe('[L9-07][INV-33] opening a tab (F11a)', () => {
  it('opens the next tab with →, wrapping at the end, and the previous with ←', async () => {
    const { active } = await mountTabs()
    await key(tab('Prices'), 'ArrowRight')
    expect(active.value).toBe('statement')
    expect(document.activeElement).toBe(tab('Statement'))
    await key(tab('Statement'), 'ArrowRight')
    await key(tab('Setup & metadata'), 'ArrowRight')
    expect(active.value).toBe('prices')
    await key(tab('Prices'), 'ArrowLeft')
    expect(active.value).toBe('setup')
    expect(document.querySelector('[role="tabpanel"]')?.textContent).toContain('panel setup')
  })

  it('opens the first with Home and the last with End', async () => {
    const { active } = await mountTabs()
    await key(tab('Prices'), 'End')
    expect(active.value).toBe('setup')
    await key(tab('Setup & metadata'), 'Home')
    expect(active.value).toBe('prices')
  })

  // S0200 verifier V3: Reka moves no focus for a modified key, and Alt+←/→ is the shell's back and forward.
  it.each(['shiftKey', 'altKey', 'ctrlKey', 'metaKey'])(
    'opens nothing on an arrow, Home or End with %s',
    async (mod) => {
      const { asked } = await mountTabs()
      for (const k of ['ArrowRight', 'ArrowLeft', 'Home', 'End'])
        tab('Prices').dispatchEvent(
          new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, [mod]: true }),
        )
      await flushPromises()
      expect(asked).toEqual([])
    },
  )

  it('opens a tab on a click', async () => {
    const { active } = await mountTabs()
    tab('Statement').click()
    await flushPromises()
    expect(active.value).toBe('statement')
  })

  it('asks once per click or key, never twice for one press', async () => {
    const { asked } = await mountTabs(false)
    tab('Statement').dispatchEvent(new MouseEvent('mousedown', { bubbles: true, button: 0 }))
    tab('Statement').click()
    await flushPromises()
    expect(asked).toEqual(['statement'])
  })

  it('changes nothing until the parent takes the request (a guard may refuse)', async () => {
    const { active, asked } = await mountTabs(false)
    tab('Statement').click()
    await key(tab('Prices'), 'End')
    expect(asked).toEqual(['statement', 'setup'])
    expect(active.value).toBe('prices')
    expect(tab('Prices').getAttribute('aria-selected')).toBe('true')
    expect(document.querySelector('[role="tabpanel"]')?.textContent).toContain('panel prices')
  })

  it('opens nothing on a bare focus (focus coming back after a refused switch)', async () => {
    const { asked } = await mountTabs(false)
    tab('Statement').focus()
    await flushPromises()
    expect(asked).toEqual([])
  })

  it('does not ask for the tab that is already open', async () => {
    const { asked } = await mountTabs()
    tab('Prices').click()
    await flushPromises()
    expect(asked).toEqual([])
  })
})
