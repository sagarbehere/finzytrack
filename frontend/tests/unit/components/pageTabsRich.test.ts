// [L9-07] [INV-33] [EP-31] PageTabs' closable, movable tabs with a menu (S2538; B-boards B.8 item 20, [T4-T19]): off
// unless asked for; × is a press's and no Tab stop; ⇧← ⇧→ and a drag move a tab, and so does the menu, which the ⋯ and
// Shift+F10 open. It only asks. Must not pass: a close or a move done by the component itself; focus lost by a move.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, ref } from 'vue'

import PageTabs from '../../../src/components/app/PageTabs.vue'
import { dropIndex } from '../../../src/components/app/tabDrag'
import { TooltipProvider } from '../../../src/components/ui/tooltip'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

/** Three tabs whose page does what is asked. */
async function rich() {
  const tabs = ref(['One', 'Two', 'Three'].map((label) => ({ id: label.toLowerCase(), label })))
  const active = ref('two')
  const asked: unknown[] = []
  const Page = defineComponent({
    setup: () => () =>
      h(TooltipProvider, null, () =>
        h(
          PageTabs,
          {
            tabs: tabs.value,
            closable: true,
            movable: true,
            modelValue: active.value,
            'onUpdate:modelValue': (v: string) => {
              active.value = v
            },
            onClose: (id: string) => asked.push(['close', id]),
            onMove: (id: string, to: number) => {
              asked.push(['move', id, to])
              const rest = tabs.value.filter((t) => t.id !== id)
              const tab = tabs.value.find((t) => t.id === id)
              if (tab !== undefined) tabs.value = [...rest.slice(0, to), tab, ...rest.slice(to)]
            },
          },
          { default: () => h('p', active.value), after: () => h('button', '+'), actions: () => h('button', 'again') },
        ),
      ),
  })
  mounted.push(mount(Page, { attachTo: document.body }))
  await flushPromises()
  return { asked, active }
}
const tab = (label: string) => {
  const t = [...document.querySelectorAll<HTMLElement>('[role="tab"]')].find((x) => x.textContent.trim() === label)
  if (t === undefined) throw new Error(label)
  return t
}
const order = () => [...document.querySelectorAll('[role="tab"]')].map((t) => t.textContent.trim())
const press = async (el: HTMLElement, key: string, init: KeyboardEventInit = {}) => {
  el.focus()
  el.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init }))
  await flushPromises()
}
const items = () => [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')]

describe('closable, movable tabs', () => {
  it('× asks to close its tab, does not open it, and is no Tab stop nor read aloud', async () => {
    const { asked, active } = await rich()
    const x = tab('Three').parentElement?.querySelector<HTMLElement>('button:not([role="tab"])')
    expect([x?.tabIndex, x?.getAttribute('aria-hidden')]).toEqual([-1, 'true'])
    x?.click()
    await flushPromises()
    expect([asked, active.value, order()]).toEqual([[['close', 'three']], 'two', ['One', 'Two', 'Three']])
  })

  it('⇧← and ⇧→ move the focused tab, focus with it, and stop at the ends; they open nothing', async () => {
    const { asked, active } = await rich()
    await press(tab('Two'), 'ArrowRight', { shiftKey: true })
    expect([order(), document.activeElement, active.value]).toEqual([['One', 'Three', 'Two'], tab('Two'), 'two'])
    await press(tab('Two'), 'ArrowRight', { shiftKey: true })
    await press(tab('One'), 'ArrowLeft', { shiftKey: true })
    expect(asked).toEqual([['move', 'two', 2]])
  })

  it('Shift+F10 opens the focused tab’s menu: what it cannot do is off; Close asks', async () => {
    const { asked } = await rich()
    await press(tab('One'), 'F10', { shiftKey: true })
    expect(items().map((i) => i.textContent.trim())).toEqual(['Move leftShift+←', 'Move rightShift+→', 'Close'])
    expect(items()[0]?.hasAttribute('data-disabled')).toBe(true)
    items()[2]?.click()
    await flushPromises()
    expect(asked).toEqual([['close', 'one']])
  })

  it('the ⋯ opens the shown tab’s menu', async () => {
    const { asked } = await rich()
    document.querySelector<HTMLElement>('button[aria-label="Menu for Two"]')?.click()
    await flushPromises()
    items()[0]?.click()
    await flushPromises()
    expect([asked, order()]).toEqual([[['move', 'two', 0]], ['Two', 'One', 'Three']])
  })

  it('a drag asks once, where it is let go; a press that hardly moves, a finger and a cancel ask nothing', async () => {
    const { asked, active } = await rich()
    const wraps = [...document.querySelectorAll<HTMLElement>('[data-slot="ft-tab"]')]
    wraps.forEach((w, i) => {
      w.getBoundingClientRect = () => new DOMRect(i * 100, 0, 100, 30)
    })
    const drag = async (to: number, end: 'pointerup' | 'pointercancel', pointerType = 'mouse') => {
      const at = (clientX: number) => ({ clientX, pointerId: 1, button: 0, pointerType, bubbles: true })
      tab('One').dispatchEvent(new PointerEvent('pointerdown', at(50)))
      window.dispatchEvent(new PointerEvent('pointermove', at(to)))
      window.dispatchEvent(new PointerEvent(end, at(to)))
      await flushPromises()
    }
    await drag(53, 'pointerup')
    await drag(290, 'pointercancel')
    await drag(290, 'pointerup', 'touch')
    expect(asked).toEqual([])
    await drag(290, 'pointerup')
    // the click a browser sends after the drag is none; a key's press (no `detail`) is one, whichever comes first (F6)
    await drag(10, 'pointerup')
    tab('One').dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }))
    await flushPromises()
    expect([asked, active.value]).toEqual([
      [
        ['move', 'one', 2],
        ['move', 'one', 0],
      ],
      'two',
    ])
    await drag(290, 'pointerup')
    tab('One').click()
    await flushPromises()
    expect(active.value).toBe('one')
  })

  it('a dragged tab passes each tab whose middle the pointer passed', () => {
    const centres = [50, 150, 250]
    expect([0, 140, 160, 260].map((x) => dropIndex(centres, 0, x))).toEqual([0, 0, 1, 2])
    expect([40, 60, 240].map((x) => dropIndex(centres, 2, x))).toEqual([0, 1, 2])
  })
})
