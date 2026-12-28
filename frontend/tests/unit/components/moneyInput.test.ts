// [CAP-UI-PICKERS] [CAP-UI-MONEY-FORMAT] [INV-06] MoneyInput (BL-0360's money half, S1051; visual-language §9 F5c;
// ADR-0023 and its amendment of 2026-12-01). While the user edits, the box shows exactly what was typed; on leaving
// it or on Enter it reports the exact Money the one parser reads (`parseTypedAmount`), null for an empty box, or the
// text as invalid; when it is not being edited it shows the value through the one formatter, grouped by its currency
// (lakh and crore for INR, NPR, PKR, BDT and LKR, thousands for the rest, a quantity by its price currency), with no
// grouping before a currency is chosen. A new value from the page shows unless the box is being edited. A FormField's
// attributes reach the box.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, ref, type VNodeChild } from 'vue'

import FormField from '../../../src/components/app/FormField.vue'
import MoneyInput from '../../../src/components/app/MoneyInput.vue'
import { parseMoney, type Money } from '../../../src/domain/money'

const MINUS = '−'
const money = (wire: string): Money => {
  const m = parseMoney(wire)
  if (m === null) throw new TypeError(wire)
  return m
}

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})
// One component call site in this file (vue/one-component-per-file).
const attach = (render: () => VNodeChild): VueWrapper => {
  const w = mount(defineComponent({ setup: () => render }), { attachTo: document.body })
  mounted.push(w)
  return w
}

interface Mounted {
  w: VueWrapper
  value: ReturnType<typeof ref<Money | null>>
  currency: ReturnType<typeof ref<string | null>>
  revision: ReturnType<typeof ref<number>>
  commits: (Money | null)[]
  invalids: string[]
  edits: string[]
}
function mountField(start: Money | null, currency: string | null = 'USD', priceCurrency?: string): Mounted {
  const value = ref<Money | null>(start)
  const cur = ref<string | null>(currency)
  const revision = ref<number>(0)
  const commits: (Money | null)[] = []
  const invalids: string[] = []
  const edits: string[] = []
  const w = attach(() =>
    h(MoneyInput, {
      value: value.value ?? null,
      currency: cur.value ?? null,
      priceCurrency: priceCurrency ?? null,
      revision: revision.value,
      label: 'Price',
      onCommit: (v: Money | null) => commits.push(v),
      onInvalid: (t: string) => invalids.push(t),
      onEdit: (t: string) => edits.push(t),
    }),
  )
  return { w, value, currency: cur, revision, commits, invalids, edits }
}
const box = (w: VueWrapper) => w.get('input')
const shown = (w: VueWrapper) => (box(w).element as HTMLInputElement).value
const type = async (w: VueWrapper, text: string) => {
  ;(box(w).element as HTMLInputElement).value = text
  await box(w).trigger('input')
}
const settle = async () => {
  for (let i = 0; i < 4; i++) await nextTick()
}

describe('[INV-06] [CAP-UI-PICKERS] what the box reports', () => {
  it('reports the exact Money on leaving the box, and on Enter, once per entry', async () => {
    const { w, commits } = mountField(null)
    await type(w, '1,234.50')
    // the text stays exactly as typed while it is edited
    expect(shown(w)).toBe('1,234.50')
    await box(w).trigger('change')
    await type(w, ' −7.250 ')
    await box(w).trigger('keydown', { key: 'Enter' })
    // the change a browser may send after Enter reports nothing more
    await box(w).trigger('change')
    expect(commits).toEqual(['1234.50', '-7.250'])
  })

  it('tells the page each text as it is typed (a form checks it live once its error shows, F2)', async () => {
    const { w, edits, commits } = mountField(null)
    await type(w, '1')
    await type(w, '1,')
    await type(w, '1,5')
    expect(edits).toEqual(['1', '1,', '1,5'])
    expect(commits).toEqual([])
  })

  it('reports an empty box as null', async () => {
    const { w, commits } = mountField(money('12.00'))
    await type(w, '  ')
    await box(w).trigger('change')
    expect(commits).toEqual([null])
  })

  it('must not pass: text that is not an amount is reported as invalid and kept in the box, never as a number', async () => {
    const { w, commits, invalids } = mountField(null)
    for (const bad of ['1,5', '1.234,56', '(84.30)', '₹5', '٨٤', '1e5', '1'.repeat(65)]) {
      await type(w, bad)
      await box(w).trigger('change')
      expect(shown(w)).toBe(bad)
    }
    expect(commits).toEqual([])
    expect(invalids).toEqual(['1,5', '1.234,56', '(84.30)', '₹5', '٨٤', '1e5', '1'.repeat(65)])
  })

  it('reports nothing when the box is left unedited, or only typed into without leaving', async () => {
    const { w, commits, invalids } = mountField(money('5'))
    await box(w).trigger('change')
    await type(w, '6')
    expect(commits).toEqual([])
    expect(invalids).toEqual([])
  })

  it('has no maxlength: a pasted long number is never cut into another value', () => {
    const { w } = mountField(null)
    expect(box(w).attributes('maxlength')).toBeUndefined()
  })
})

describe('[CAP-UI-MONEY-FORMAT] [INV-06] what the box shows when it is not being edited', () => {
  it.each([
    ['USD', undefined, '1234567.50', '1,234,567.50'],
    ['EUR', undefined, '-1234.5', `${MINUS}1,234.5`],
    ['INR', undefined, '1234567.50', '12,34,567.50'],
    ['LKR', undefined, '100000', '1,00,000'],
    ['NIFTYBEES', 'INR', '123456.789', '1,23,456.789'],
    ['VTI', 'USD', '123456.789', '123,456.789'],
    [null, undefined, '-1234567.50', `${MINUS}1234567.50`],
  ])('%s (priced in %s): %s shows as %s', (currency, priceCurrency, wire, text) => {
    const { w } = mountField(money(wire), currency, priceCurrency)
    expect(shown(w)).toBe(text)
  })

  it('shows the typed value grouped after leaving, its digits after the point as typed', async () => {
    const m = mountField(null, 'INR')
    await type(m.w, '1234567.500')
    await box(m.w).trigger('change')
    // the page keeps what was reported
    m.value.value = m.commits[0] ?? null
    await settle()
    expect(shown(m.w)).toBe('12,34,567.500')
  })

  it('the shown text reads back to the same value when the user leaves it again', async () => {
    const m = mountField(money('-1234567.5'), 'INR')
    expect(shown(m.w)).toBe(`${MINUS}12,34,567.5`)
    await box(m.w).trigger('input')
    await box(m.w).trigger('change')
    expect(m.commits).toEqual(['-1234567.5'])
  })

  it('regroups when the currency is chosen; while the box is edited the user’s text stays', async () => {
    const m = mountField(money('1234567'), null)
    expect(shown(m.w)).toBe('1234567')
    m.currency.value = 'INR'
    await settle()
    expect(shown(m.w)).toBe('12,34,567')
    await type(m.w, '99999')
    m.currency.value = 'USD'
    await settle()
    expect(shown(m.w)).toBe('99999')
  })

  it('a new value from the page shows; while the box is edited the user’s text stays until it is left', async () => {
    const m = mountField(money('1'))
    m.value.value = money('2000')
    await settle()
    expect(shown(m.w)).toBe('2,000')
    await type(m.w, '3')
    m.value.value = money('4000')
    await settle()
    expect(shown(m.w)).toBe('3')
  })

  it('a refused entry stays until the page bumps revision, then the value in force shows', async () => {
    const m = mountField(money('10'))
    await type(m.w, '1,5')
    await box(m.w).trigger('change')
    expect(shown(m.w)).toBe('1,5')
    m.revision.value = (m.revision.value ?? 0) + 1
    await settle()
    expect(shown(m.w)).toBe('10')
  })

  it('is right-aligned with tabular figures (F5c)', () => {
    const { w } = mountField(null)
    expect(box(w).classes()).toEqual(expect.arrayContaining(['text-right', 'tabular-nums']))
  })
})

describe('[INV-18] [CAP-UI-PICKERS] in a FormField', () => {
  it('the box takes the field’s id, description, invalid and required marks', () => {
    const w = attach(() =>
      h(
        FormField,
        { label: 'Price', id: 'f-price', help: 'The price of one unit.', error: 'Type an amount.' },
        {
          default: ({ attrs }: { attrs: Record<string, unknown> }) =>
            h(MoneyInput, { ...attrs, value: null, currency: 'USD' }),
        },
      ),
    )
    const input = w.get('input')
    expect(input.attributes('id')).toBe('f-price')
    expect(input.attributes('aria-describedby')).toBe('f-price-help f-price-error')
    expect(input.attributes('aria-invalid')).toBe('true')
    expect(input.attributes('aria-required')).toBe('true')
    expect(w.get('label').attributes('for')).toBe('f-price')
  })

  it('a disabled or read-only field’s box is disabled or read-only', () => {
    const w = attach(() =>
      h('div', [
        h(
          FormField,
          { label: 'A', id: 'f-a', disabled: true },
          {
            default: ({ attrs }: { attrs: Record<string, unknown> }) =>
              h(MoneyInput, { ...attrs, value: null, currency: null }),
          },
        ),
        h(
          FormField,
          { label: 'B', id: 'f-b', readonly: true },
          {
            default: ({ attrs }: { attrs: Record<string, unknown> }) =>
              h(MoneyInput, { ...attrs, value: null, currency: null }),
          },
        ),
      ]),
    )
    expect(w.get('#f-a').attributes('disabled')).toBeDefined()
    expect(w.get('#f-b').attributes('readonly')).toBeDefined()
  })

  it('inside a form, Enter reports the entry and is left to the form (F9a); outside one it is taken', async () => {
    const commits: (Money | null)[] = []
    const w = attach(() =>
      h('form', [
        h(MoneyInput, { value: null, currency: 'USD', label: 'In', onCommit: (v: Money | null) => commits.push(v) }),
      ]),
    )
    await type(w, '12')
    const inForm = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })
    box(w).element.dispatchEvent(inForm)
    expect(commits).toEqual(['12'])
    expect(inForm.defaultPrevented).toBe(false)
    const outside = mountField(null)
    await type(outside.w, '13')
    const alone = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })
    box(outside.w).element.dispatchEvent(alone)
    expect(outside.commits).toEqual(['13'])
    expect(alone.defaultPrevented).toBe(true)
  })
})

// S1051 fix round 1 (verifier V1, V2).
describe('[INV-06] [CAP-UI-PICKERS] leaving the box and refused entries (fix round 1)', () => {
  it('must not pass (V1): an edit undone before leaving ends with the box; later values from the page show', async () => {
    const m = mountField(money('1234.50'))
    await type(m.w, '1,234.506')
    await type(m.w, '1,234.50')
    // the browser sends no change: the text is what it was when the box was focused
    await box(m.w).trigger('blur')
    m.value.value = money('5')
    await settle()
    expect(shown(m.w)).toBe('5')
    m.revision.value = (m.revision.value ?? 0) + 1
    m.value.value = money('1234.50')
    await settle()
    expect(shown(m.w)).toBe('1,234.50')
    expect(m.commits).toEqual([])
    expect(m.invalids).toEqual([])
  })

  it('a blur after the change reports nothing more', async () => {
    const m = mountField(null)
    await type(m.w, '7')
    await box(m.w).trigger('change')
    await box(m.w).trigger('blur')
    expect(m.commits).toEqual(['7'])
  })

  it('must not pass (V2): a refused entry stays through a new currency or value, until revision or an edit', async () => {
    const m = mountField(money('10'))
    await type(m.w, '1,5')
    await box(m.w).trigger('change')
    await box(m.w).trigger('blur')
    m.currency.value = 'INR'
    await settle()
    expect(shown(m.w)).toBe('1,5')
    m.value.value = money('20')
    await settle()
    expect(shown(m.w)).toBe('1,5')
    m.revision.value = (m.revision.value ?? 0) + 1
    await settle()
    expect(shown(m.w)).toBe('20')
    // an edit ends the refusal too: the next value from the page shows once the box is left
    await type(m.w, '1,5')
    await box(m.w).trigger('change')
    await type(m.w, '3')
    await box(m.w).trigger('change')
    m.value.value = money('3000')
    await settle()
    expect(shown(m.w)).toBe('3,000')
  })
})
