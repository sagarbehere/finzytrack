// [L9-06] [INV-18] One labelled field (ADR-0035's `Field`; S0200, the owner's picks F1a, F3a, F6a, F7a of 2026-12-01).
// A visible label linked to its control (`for` = `id`), help as one line under the field, the error under the help
// while it stands (F1a: help stays), both read with the control (`aria-describedby`: help first, then the error);
// `aria-invalid` only while an error shows; required fields carry `aria-required` and no mark, an optional field says
// "(optional)" after its label (F3a); read-only and disabled fields are soft and readable, a disabled one with its
// reason as help (F7a). Spec: visual-language §9.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, type VNodeChild } from 'vue'

import Field from '../../../src/components/app/FormField.vue'
import { Input } from '../../../src/components/ui/input'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

type FieldProps = {
  label: string
  id: string
  help?: string
  error?: string | null
  optional?: boolean
  readonly?: boolean
  disabled?: boolean
}

// One component call site in this file (vue/one-component-per-file).
const attach = (render: () => VNodeChild): VueWrapper => {
  const wrapper = mount(defineComponent({ setup: () => render }), { attachTo: document.body })
  mounted.push(wrapper)
  return wrapper
}

/** A Field holding the vendored Input, bound through the slot's `attrs`, as every form binds it. */
const field = (props: FieldProps) =>
  h(Field, props, { default: ({ attrs }: { attrs: Record<string, unknown> }) => h(Input, { ...attrs }) })

const control = (id: string): HTMLInputElement => {
  const el = document.getElementById(id)
  if (!(el instanceof HTMLInputElement)) throw new Error(`no input #${id}`)
  return el
}
const describedText = (el: HTMLElement): string[] =>
  (el.getAttribute('aria-describedby') ?? '')
    .split(' ')
    .filter(Boolean)
    .map((id) => document.getElementById(id)?.textContent.trim() ?? `missing #${id}`)

describe('[L9-06] leaving a field (S1051 V4)', () => {
  it('focus moving into the control’s own popup (`<id>-popup`, drawn elsewhere) does not leave the field', () => {
    const leaves: string[] = []
    attach(() =>
      h('div', [
        h(
          Field,
          { label: 'Date', id: 'f-date', onLeave: () => leaves.push('date') },
          {
            default: ({ attrs }: { attrs: Record<string, unknown> }) => h(Input, { ...attrs }),
          },
        ),
        h('div', { id: 'f-date-popup' }, [h('button', { id: 'in-popup', type: 'button' }, 'Today')]),
        h('button', { id: 'elsewhere', type: 'button' }, 'Other'),
      ]),
    )
    const out = (to: string) =>
      control('f-date').dispatchEvent(
        new FocusEvent('focusout', { bubbles: true, relatedTarget: document.getElementById(to) }),
      )
    out('in-popup')
    expect(leaves).toEqual([])
    out('elsewhere')
    expect(leaves).toEqual(['date'])
  })
})

describe('[L9-06] a field is labelled and described', () => {
  it('links the label to its control', () => {
    attach(() => field({ label: 'Price', id: 'f-price' }))
    const label = document.querySelector('label')
    expect(label?.getAttribute('for')).toBe('f-price')
    expect(label?.textContent.trim()).toBe('Price')
    expect(control('f-price').labels?.[0]).toBe(label)
  })

  it('names the control by the label’s text alone, "(optional)" included (S1051: not by a button the label holds)', () => {
    attach(() =>
      h('div', [field({ label: 'Price', id: 'f-price' }), field({ label: 'Note', id: 'f-note', optional: true })]),
    )
    const named = (id: string) =>
      (control(id).getAttribute('aria-labelledby') ?? '')
        .split(' ')
        .map((ref) => document.getElementById(ref)?.textContent.trim())
    expect(named('f-price')).toEqual(['Price'])
    expect(named('f-note')).toEqual(['Note (optional)'])
  })

  it('reads the help with the control, and no error while none stands', () => {
    attach(() => field({ label: 'Date', id: 'f-date', help: 'The day of the price. Not after today.' }))
    const el = control('f-date')
    expect(describedText(el)).toEqual(['The day of the price. Not after today.'])
    expect(el.getAttribute('aria-invalid')).toBeNull()
  })

  // Must-not-pass (EP-29): an error drawn but not in aria-describedby is never read with its field.
  it('reads the error after the help while it stands, and marks the control invalid (F1a: help stays)', () => {
    attach(() =>
      field({
        label: 'Date',
        id: 'f-date',
        help: 'The day of the price. Not after today.',
        error: 'A price cannot be dated after today.',
      }),
    )
    const el = control('f-date')
    expect(describedText(el)).toEqual([
      'The day of the price. Not after today.',
      'A price cannot be dated after today.',
    ])
    expect(el.getAttribute('aria-invalid')).toBe('true')
    // the error line is drawn in the error colour, under the help
    const lines = [...document.querySelectorAll('p')].map((p) => p.textContent.trim())
    expect(lines).toEqual(['The day of the price. Not after today.', 'A price cannot be dated after today.'])
    expect(document.querySelectorAll('p')[1]?.classList).toContain('text-destructive')
  })

  it('reads an error with no help', () => {
    attach(() => field({ label: 'Price', id: 'f-price', error: 'Enter a price.' }))
    expect(describedText(control('f-price'))).toEqual(['Enter a price.'])
  })

  it('drops the error from the description and the invalid mark when it is gone', async () => {
    const wrapper = mount(Field, {
      props: { label: 'Price', id: 'f-p', error: 'Enter a price.' },
      slots: { default: ({ attrs }: { attrs: Record<string, unknown> }) => h(Input, { ...attrs }) },
      attachTo: document.body,
    })
    mounted.push(wrapper)
    await wrapper.setProps({ error: null })
    const el = control('f-p')
    expect(el.getAttribute('aria-describedby')).toBeNull()
    expect(el.getAttribute('aria-invalid')).toBeNull()
    expect(document.querySelector('.text-destructive')).toBeNull()
  })

  it('gives two fields distinct ids for their help and error', () => {
    attach(() => [
      field({ label: 'Date', id: 'a-date', help: 'h1', error: 'e1' }),
      field({ label: 'Date', id: 'b-date', help: 'h2', error: 'e2' }),
    ])
    expect(describedText(control('a-date'))).toEqual(['h1', 'e1'])
    expect(describedText(control('b-date'))).toEqual(['h2', 'e2'])
  })
})

describe('[L9-06] required and optional (F3a)', () => {
  it('marks nothing on a required field but tells assistive technology it is required', () => {
    attach(() => field({ label: 'Price', id: 'f-price' }))
    expect(document.querySelector('label')?.textContent.trim()).toBe('Price')
    expect(control('f-price').getAttribute('aria-required')).toBe('true')
  })

  it('writes "(optional)" after an optional field\'s label', () => {
    attach(() => field({ label: 'Note', id: 'f-note', optional: true }))
    expect(document.querySelector('label')?.textContent.replace(/\s+/g, ' ').trim()).toBe('Note (optional)')
    expect(control('f-note').getAttribute('aria-required')).toBeNull()
  })
})

describe('[L9-06] read-only and disabled (F7a)', () => {
  it('draws a read-only field soft with full-contrast text, and keeps it in the Tab order', () => {
    attach(() => field({ label: 'Commodity', id: 'f-c', readonly: true }))
    const el = control('f-c')
    expect(el.readOnly).toBe(true)
    expect(el.disabled).toBe(false)
    expect(el.tabIndex).toBe(0)
    expect([...el.classList]).toContain('bg-muted')
    expect([...el.classList]).not.toContain('text-muted-foreground')
  })

  it('draws a disabled field soft with muted text at full opacity, and says why', () => {
    attach(() => field({ label: 'Currency', id: 'f-cur', disabled: true, help: 'Chosen by the commodity.' }))
    const el = control('f-cur')
    expect(el.disabled).toBe(true)
    expect([...el.classList]).toEqual(
      expect.arrayContaining(['bg-muted', 'text-muted-foreground', 'disabled:opacity-100']),
    )
    expect([...el.classList]).not.toContain('disabled:opacity-50')
    expect(describedText(el)).toEqual(['Chosen by the commodity.'])
  })
})

describe('[L9-06] leaving a field', () => {
  it('emits leave when focus moves out of the field, not while it moves inside', () => {
    const left: string[] = []
    attach(() => [
      h(
        Field,
        { label: 'Price', id: 'f-price', onLeave: () => left.push('price') },
        { default: ({ attrs }: { attrs: Record<string, unknown> }) => h(Input, { ...attrs }) },
      ),
      h(Input, { id: 'next', 'aria-label': 'Next' }),
    ])
    control('f-price').focus()
    control('next').focus()
    expect(left).toEqual(['price'])
  })
})
