// [INV-07] [INV-33] [CAP-TXN-INLINE-EDIT] [CAP-UI-PICKERS] The Date cell's editor (S1073, A-transactions TS19b, BL-1155;
// Part A "Editing", "Date": "the own DateField: ISO text, typed or picked from a calendar that drops down from the
// calendar icon or Alt+↓ and closes on a pick"; B.2.3 "Editors in cells": `date`; board 3). It keeps the cell editor's
// contract (`table/CellEditor.vue`): Enter, Tab and Shift+Tab keep the text and move, Esc cancels, a press elsewhere
// keeps; the text is handed back as typed (the page's `edits.ts` reads it). Must not pass: a key or a pick inside the
// calendar ending the edit; the calendar's Today read from the system clock.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, ref } from 'vue'

import { provideToday } from '../../../../src/components/app/filters/today'
import { providePopupLayer } from '../../../../src/components/app/popupLayer'
import DateCellEditor from '../../../../src/components/app/editors/DateCellEditor.vue'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import type { EditorExit } from '../../../../src/components/app/table/gridKeys'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { parseCivilDate, type CivilDate } from '../../../../src/domain/brands'

// an invented today far from the test machine's clock (INV-07)
const TODAY = parseCivilDate('2031-07-15') as CivilDate

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

/** `layer`: the calendar drawn in a popup layer outside the cell, as the app's landmarks give one (`PopupLayer`), else
 * in place. */
function editor(start: string, selectAll: boolean, layer = false) {
  const ended: [EditorExit | 'blur', string][] = []
  const Host = defineComponent({
    setup() {
      provideTablePort({ apple: true })
      const popups = ref<HTMLElement | null>(null)
      if (layer) providePopupLayer(popups)
      return () =>
        h('div', [
          h('div', { ref: popups, 'data-slot': 'ft-popups' }),
          h('p', { id: 'blank' }, 'not focusable'),
          h(TooltipProvider, null, () =>
            h(DateCellEditor, {
              start,
              selectAll,
              label: 'Date',
              done: (how: EditorExit | 'blur', value: string) => ended.push([how, value]),
            }),
          ),
          h('button', { id: 'elsewhere' }, 'elsewhere'),
        ])
    },
  })
  const w = mount(Host, {
    attachTo: document.body,
    global: {
      plugins: [
        (app) => {
          provideToday(app, () => TODAY)
        },
      ],
    },
  })
  mounted.push(w)
  return { w, ended }
}
const box = () => document.querySelector<HTMLInputElement>('input[aria-label="Date"]') as HTMLInputElement
const settle = async () => {
  for (let i = 0; i < 4; i++) await nextTick()
  await new Promise((r) => setTimeout(r, 0))
}
function key(target: Element, k: string, init: KeyboardEventInit = {}): void {
  target.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...init }))
}
function type(text: string): void {
  box().value = text
  box().dispatchEvent(new Event('input', { bubbles: true }))
}
const calendar = () => document.querySelector('[role="dialog"]')

describe('[CAP-TXN-INLINE-EDIT] the Date cell’s editor', () => {
  it('Enter or F2 starts with the cell’s date, selected, in a focused box with the calendar button', async () => {
    editor('2026-01-05', true)
    await settle()
    expect(box().value).toBe('2026-01-05')
    expect(document.activeElement).toBe(box())
    expect([box().selectionStart, box().selectionEnd]).toEqual([0, 10])
    expect(document.querySelector('button[aria-label="Choose a date for Date"]')).not.toBeNull()
  })

  it('a typed character starts it with that character, the caret after it', async () => {
    editor('2', false)
    await settle()
    expect(box().value).toBe('2')
    expect([box().selectionStart, box().selectionEnd]).toEqual([1, 1])
  })

  it.each([
    ['Enter', {}, 'down'],
    ['Tab', {}, 'right'],
    ['Tab', { shiftKey: true }, 'left'],
  ] as const)('%s keeps the typed text and moves (%o)', async (k, init, how) => {
    const { ended } = editor('2026-01-05', true)
    await settle()
    type('2026-12-24')
    key(box(), k, init)
    await settle()
    expect(ended).toEqual([[how, '2026-12-24']])
  })

  it('Esc cancels', async () => {
    const { ended } = editor('2026-01-05', true)
    await settle()
    type('2026-12-24')
    key(box(), 'Escape')
    await settle()
    expect(ended.map(([how]) => how)).toEqual(['cancel'])
  })

  it('text that is not a date is handed back as typed (the page says why; never parsed here)', async () => {
    const { ended } = editor('2026-01-05', true)
    await settle()
    type('24/12/2026')
    key(box(), 'Enter')
    await settle()
    expect(ended).toEqual([['down', '24/12/2026']])
  })

  it('Alt+↓ opens the calendar on the date’s month; a pick fills the box and the edit goes on; Enter then keeps', async () => {
    const { ended } = editor('2026-03-14', true)
    await settle()
    key(box(), 'ArrowDown', { altKey: true })
    await settle()
    expect(calendar()?.textContent).toContain('March 2026')
    const day = [...document.querySelectorAll<HTMLElement>('[role="dialog"] [data-reka-calendar-cell-trigger]')].find(
      (d) => d.textContent.trim() === '20' && !d.hasAttribute('data-outside-view'),
    )
    // must not pass: a key or a press inside the calendar ends the edit (Enter on a day is the calendar's, not an exit)
    if (day !== undefined) key(day, 'Enter')
    day?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    day?.click()
    await settle()
    expect(ended).toEqual([])
    expect(box().value).toBe('2026-03-20')
    key(box(), 'Enter')
    await settle()
    expect(ended).toEqual([['down', '2026-03-20']])
  })

  it('Esc in the calendar closes the calendar only: the edit goes on (must not pass: it cancels the edit)', async () => {
    const { ended } = editor('2026-03-14', true)
    await settle()
    type('2026-03-15')
    key(box(), 'ArrowDown', { altKey: true })
    await settle()
    const day = document.querySelector<HTMLElement>('[role="dialog"] [data-reka-calendar-cell-trigger]')
    if (day !== null) key(day, 'Escape')
    await settle()
    expect(ended).toEqual([])
    key(box(), 'Enter')
    await settle()
    expect(ended).toEqual([['down', '2026-03-15']])
  })

  it('the calendar’s Today is the app’s today, never the system clock (INV-07)', async () => {
    const { ended } = editor('', true)
    await settle()
    key(box(), 'ArrowDown', { altKey: true })
    await settle()
    expect(calendar()?.textContent).toContain('July 2031')
    ;[...document.querySelectorAll<HTMLElement>('[role="dialog"] button')]
      .find((b) => b.textContent.trim() === 'Today')
      ?.click()
    await settle()
    expect(box().value).toBe('2031-07-15')
    expect(ended).toEqual([])
  })

  it('the calendar drawn in the landmark’s popup layer, outside the cell, is still inside the editor', async () => {
    const { ended } = editor('2026-03-14', true, true)
    await settle()
    key(box(), 'ArrowDown', { altKey: true })
    await settle()
    const layer = document.querySelector('[data-slot="ft-popups"]')
    expect(layer?.querySelector('[role="dialog"]')).not.toBeNull()
    const day = [...(layer?.querySelectorAll<HTMLElement>('[data-reka-calendar-cell-trigger]') ?? [])].find(
      (d) => d.textContent.trim() === '20' && !d.hasAttribute('data-outside-view'),
    )
    // must not pass: focus or a press in the calendar's popup ending the edit
    day?.focus()
    day?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    day?.click()
    await settle()
    expect(ended).toEqual([])
    expect(box().value).toBe('2026-03-20')
  })

  it('a press on the calendar’s padding (its popover, outside the inner box) keeps the edit going (V3)', async () => {
    const { ended } = editor('2026-03-14', true, true)
    await settle()
    key(box(), 'ArrowDown', { altKey: true })
    await settle()
    const pane = document.querySelector<HTMLElement>('[data-slot="ft-popups"] [role="dialog"]')
    expect(pane).not.toBeNull()
    pane?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    await settle()
    expect(ended).toEqual([])
  })

  it('a press on something that takes no focus keeps the text too', async () => {
    const { ended } = editor('2026-01-05', true)
    await settle()
    type('2026-12-24')
    document.getElementById('blank')?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    await settle()
    expect(ended).toEqual([['blur', '2026-12-24']])
  })

  it('a press elsewhere keeps the text (as the text editor’s)', async () => {
    const { ended } = editor('2026-01-05', true)
    await settle()
    type('2026-12-24')
    const other = document.getElementById('elsewhere') as HTMLElement
    other.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    other.focus()
    await settle()
    expect(ended).toEqual([['blur', '2026-12-24']])
  })
})
