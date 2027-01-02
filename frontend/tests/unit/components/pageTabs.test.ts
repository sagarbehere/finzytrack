// [L9-07] [INV-33] One tab component (ADR-0035's `PageTabs`; S0200, the owner's picks F10a and F11a of 2026-12-01):
// WAI-ARIA tabs (a `tablist` of `tab`s, each controlling its `tabpanel`); ←/→ (wrapping), Home and End open a tab at
// once (F11a, "automatic" activation), and so does a click; only the open tab is a Tab stop. Controlled: the tab
// changes only when the parent's value does, so a guard can refuse a switch (L9.M-1, batch 4); a bare focus opens
// nothing (focus coming back after a refused switch must not ask again). The focus ring is kept (§14).
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, ref, type Ref, type VNodeChild } from 'vue'

import ConfirmHost from '../../../src/components/app/ConfirmHost.vue'
import PageTabs from '../../../src/components/app/PageTabs.vue'
import { useUnsavedGuard } from '../../../src/components/app/useUnsavedGuard'
import { rulesTabFixture } from '../integrity/rulesTabFixture'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

// One component call site in this file (vue/one-component-per-file).
const attach = (render: () => VNodeChild): void => {
  mounted.push(mount(defineComponent({ setup: () => render }), { attachTo: document.body }))
}

const TABS = [
  { id: 'prices', label: 'Prices' },
  { id: 'statement', label: 'Statement' },
  { id: 'setup', label: 'Setup & metadata' },
]

/** PageTabs under a parent that records every request and takes it only when `accept` is true. */
async function mountTabs(accept = true): Promise<{ active: Ref<string>; asked: string[] }> {
  const active = ref('prices')
  const asked: string[] = []
  attach(() =>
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
  )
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

// [L9.M-1] The unsaved guard on a tab switch (S0202; the owner's answer of 2026-12-01, "Two buttons everywhere"): an
// editor in the open panel that registered `useUnsavedGuard` and holds unsaved edits makes a tab request ask first.
const Editor = rulesTabFixture(useUnsavedGuard) // dirty once typed into
const PageForm = rulesTabFixture(useUnsavedGuard) // the same editor, outside the tabs

/** PageTabs over a guarded editor in the "Prices" panel, beside the one host; `outside`: a dirty editor beside the
 * tabs instead. Every request is recorded and taken. */
async function mountGuarded(outside = false): Promise<{ active: Ref<string>; asked: string[]; mounts: number[] }> {
  const active = ref('prices')
  const asked: string[] = []
  const mounts = [0]
  attach(() => [
    h(ConfirmHost),
    outside ? h(PageForm) : null,
    h(
      PageTabs,
      {
        tabs: TABS,
        modelValue: active.value,
        'onUpdate:modelValue': (v: string) => {
          asked.push(v)
          active.value = v
        },
      },
      () =>
        active.value === 'prices' && !outside
          ? h(Editor, { onVnodeMounted: () => (mounts[0] = (mounts[0] ?? 0) + 1) })
          : h('p', `panel ${active.value}`),
    ),
  ])
  await flushPromises()
  return { active, asked, mounts }
}

async function type(text: string): Promise<void> {
  const area = document.querySelector<HTMLTextAreaElement>('textarea')
  if (!area) throw new Error('no editor')
  area.value = text
  area.dispatchEvent(new Event('input'))
  await flushPromises()
}
const question = () => document.querySelector<HTMLElement>('[role="alertdialog"]')
const press = async (label: string) => {
  const b = [...(question()?.querySelectorAll('button') ?? [])].find((x) => x.textContent.trim() === label)
  if (!b) throw new Error(`no button ${label}`)
  b.click()
  await flushPromises()
  await new Promise((resolve) => window.setTimeout(resolve, 0)) // the dialog gives focus back on a timer
  await flushPromises()
}

describe('[L9.M-1] [CAP-UI-UNSAVED-GUARD] [INV-33] a tab switch with unsaved edits asks first', () => {
  it('Cancel keeps the tab, the same panel and the edit, with focus on the open tab', async () => {
    const { active, asked, mounts } = await mountGuarded()
    await type('rule: rent')
    tab('Statement').focus()
    tab('Statement').click()
    await flushPromises()
    expect(question()?.textContent).toContain('Discard unsaved changes?')
    expect(document.activeElement?.textContent.trim()).toBe('Cancel')
    expect(asked).toEqual([]) // nothing is asked of the parent before the answer
    await press('Cancel')
    expect(asked).toEqual([])
    expect(active.value).toBe('prices')
    expect(mounts[0]).toBe(1) // not remounted
    expect(document.querySelector('textarea')?.value).toBe('rule: rent')
    expect(document.activeElement).toBe(tab('Prices'))
  })

  it('Discard opens the new tab once, with focus on it', async () => {
    const { active, asked } = await mountGuarded()
    await type('rule: rent')
    tab('Statement').click()
    await flushPromises()
    await press('Discard')
    expect(asked).toEqual(['statement'])
    expect(active.value).toBe('statement')
    expect(document.activeElement).toBe(tab('Statement'))
  })

  it('an arrow key asks with Cancel focused; Cancel puts focus back on the open tab', async () => {
    const { active } = await mountGuarded()
    await type('rule: rent')
    tab('Prices').focus()
    await key(tab('Prices'), 'ArrowRight')
    expect(question()).not.toBeNull()
    expect(document.activeElement?.textContent.trim()).toBe('Cancel')
    await press('Cancel')
    expect(active.value).toBe('prices')
    expect(document.activeElement).toBe(tab('Prices'))
  })

  it('one question per press: a second request while it asks is ignored', async () => {
    const { asked } = await mountGuarded()
    await type('rule: rent')
    tab('Statement').click()
    await flushPromises()
    tab('Setup & metadata').click()
    await key(tab('Prices'), 'End')
    expect(document.querySelectorAll('[role="alertdialog"]')).toHaveLength(1)
    await press('Discard')
    expect(asked).toEqual(['statement'])
  })

  it('a clean panel switches at once, asking nothing', async () => {
    const { active } = await mountGuarded()
    tab('Statement').click()
    await flushPromises()
    expect(question()).toBeNull()
    expect(active.value).toBe('statement')
  })

  it('an editor outside the tabs is not asked about: a tab switch does not unmount it', async () => {
    const { active } = await mountGuarded(true)
    await type('rule: rent')
    tab('Statement').click()
    await flushPromises()
    expect(question()).toBeNull()
    expect(active.value).toBe('statement')
  })
})

// S0202 verifier round 1, V1: a guard in a PageTabs nested in another PageTabs' panel is asked by both.
describe('[L9.M-1] [CAP-UI-UNSAVED-GUARD] nested tabs', () => {
  it('a dirty editor in an inner tab panel makes the outer tab switch ask too (R-nested)', async () => {
    const outer = ref('a')
    const inner = ref('x')
    attach(() => [
      h(ConfirmHost),
      h(
        PageTabs,
        {
          tabs: [
            { id: 'a', label: 'Outer A' },
            { id: 'b', label: 'Outer B' },
          ],
          modelValue: outer.value,
          'onUpdate:modelValue': (v: string) => (outer.value = v),
        },
        () =>
          outer.value === 'a'
            ? h(
                PageTabs,
                {
                  tabs: [
                    { id: 'x', label: 'Inner X' },
                    { id: 'y', label: 'Inner Y' },
                  ],
                  modelValue: inner.value,
                  'onUpdate:modelValue': (v: string) => (inner.value = v),
                },
                () => (inner.value === 'x' ? h(Editor) : h('p', 'y')),
              )
            : h('p', 'outer b'),
      ),
    ])
    await flushPromises()
    await type('rule: rent')
    tab('Outer B').click()
    await flushPromises()
    expect(question()).not.toBeNull()
    await press('Cancel')
    expect(outer.value).toBe('a')
    expect(document.querySelector('textarea')?.value).toBe('rule: rent')
    tab('Inner Y').click()
    await flushPromises()
    expect(question()).not.toBeNull() // the inner switch asks as before
    await press('Discard')
    expect(inner.value).toBe('y')
    tab('Outer B').click() // the editor has gone with its tab: nothing to ask about
    await flushPromises()
    expect(question()).toBeNull()
    expect(outer.value).toBe('b')
  })
})

describe('[S2538] plain tabs stay plain', () => {
  it('take no Shift+F10 nor ⇧→, start no drag, and draw no ×, no ⋯ and no menu', async () => {
    const { active, asked } = await mountTabs()
    for (const k of ['F10', 'ArrowRight', 'ArrowLeft']) {
      const e = new KeyboardEvent('keydown', { key: k, shiftKey: true, bubbles: true, cancelable: true })
      tab('Prices').dispatchEvent(e)
      expect(e.defaultPrevented, k).toBe(false)
    }
    const at = (clientX: number) => ({ clientX, pointerId: 1, button: 0, pointerType: 'mouse', bubbles: true })
    tab('Prices').dispatchEvent(new PointerEvent('pointerdown', at(5)))
    window.dispatchEvent(new PointerEvent('pointermove', at(500)))
    await flushPromises()
    expect(document.querySelector('[data-slot="ft-tab"].opacity-50')).toBeNull()
    window.dispatchEvent(new PointerEvent('pointerup', at(500)))
    await flushPromises()
    expect(document.querySelectorAll('button:not([role="tab"]), [role="menu"]')).toHaveLength(0)
    expect([active.value, asked]).toEqual(['prices', []])
  })
})
