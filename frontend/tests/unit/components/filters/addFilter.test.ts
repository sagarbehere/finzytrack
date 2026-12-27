// [INV-33] BL-1048 (G2 broad review R-59): "+ Filter"'s list roves as a menu with the one roving helper: ↑ ↓ wrap,
// Home and End go to the first and the last field.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { h, nextTick } from 'vue'

import AddFilter from '../../../../src/components/app/filters/AddFilter.vue'
import type { MenuEntry } from '../../../../src/components/app/filters/types'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'

const entry = (id: string, label: string): MenuEntry => ({
  id,
  menu: { label, inputs: [], build: () => ({ value: id }) },
})
const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

const key = (el: HTMLElement, k: string) => {
  el.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }))
}

describe('[INV-33] BL-1048: + Filter’s list', () => {
  it('Home and End go to the first and the last field; ↓ from the last wraps to the first', async () => {
    const entries = [entry('payee', 'Payee'), entry('tag', 'Tag'), entry('amount', 'Amount')]
    const w = mount(
      { setup: () => () => h(TooltipProvider, null, () => h(AddFilter, { entries })) },
      {
        attachTo: document.body,
      },
    )
    mounted.push(w)
    await w.get('button').trigger('click')
    await nextTick()
    const items = [...document.querySelectorAll<HTMLElement>('[role="dialog"] button')]
    expect(items.map((b) => b.textContent.trim())).toEqual(['Payee', 'Tag', 'Amount'])
    const [first, , last] = items
    if (first === undefined || last === undefined) throw new Error('no items')
    first.focus()
    key(first, 'End')
    expect(document.activeElement).toBe(last)
    key(last, 'Home')
    expect(document.activeElement).toBe(first)
    last.focus()
    key(last, 'ArrowDown')
    expect(document.activeElement).toBe(first)
  })
})
