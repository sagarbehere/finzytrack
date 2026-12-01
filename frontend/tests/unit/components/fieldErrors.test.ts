// [L9-06] [INV-33] One form's errors (ADR-0035's `useFieldErrors`; S0200, the owner's picks of 2026-12-01: F2 "Refined
// F2b (Recommended)", F8a, F9a). F2 refined: a field is checked when the user leaves it if it has content; an empty
// required field is flagged only on Save; once an error shows it updates live. F8a: a failed Save moves focus to the
// first field with an error. F9a: Enter in a one-line field saves. Server answers (ARCHITECTURE.md §6.4): located
// issues mark their fields only for the current attempt and only while the field still holds the value sent.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, reactive } from 'vue'

import { useFieldErrors } from '../../../src/components/app/useFieldErrors'

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  document.body.innerHTML = ''
})

const TODAY = '2026-12-01' // an invented fixed "today": no clock is read
type Values = { commodity: string; date: string; price: string; note: string }
const FIELDS = ['commodity', 'date', 'price', 'note'] as const
type Name = (typeof FIELDS)[number]

function validate(v: Values): Partial<Record<Name, string | null>> {
  return {
    commodity: v.commodity === '' ? 'Enter a commodity.' : null,
    date: v.date === '' ? 'Enter a date.' : v.date > TODAY ? 'A price cannot be dated after today.' : null,
    price: v.price === '' ? 'Enter a price.' : null,
  }
}

/** A plain form over the composable: one <input> per field (raw elements are fine in tests), bound by id. */
function mountForm(initial: Partial<Values> = {}, paths?: Partial<Record<Name, string>>) {
  const values = reactive<Values>({ commodity: 'ACME', date: '', price: '', note: '', ...initial })
  let form: ReturnType<typeof useFieldErrors<Name, Values>> | undefined
  let other: ReturnType<typeof useFieldErrors<Name, Values>> | undefined
  let submitted = 0
  const wrapper = mount(
    defineComponent({
      setup() {
        const f = useFieldErrors({ fields: FIELDS, values: () => values, validate, ...(paths ? { paths } : {}) })
        form = f
        other = useFieldErrors({ fields: FIELDS, values: () => values, validate }) // a second form on the same page
        return () =>
          h(
            'form',
            {
              novalidate: true,
              onSubmit: (e: Event) => {
                e.preventDefault()
                submitted++
              },
              onKeydown: f.onEnter,
            },
            [
              ...FIELDS.map((name) =>
                h(name === 'note' ? 'textarea' : 'input', {
                  id: f.id(name),
                  'aria-label': name,
                  value: values[name],
                  onInput: (e: Event) => (values[name] = (e.target as HTMLInputElement).value),
                  onBlur: () => {
                    f.leave(name)
                  },
                }),
              ),
              h('output', { id: 'errors' }, FIELDS.map((n) => `${n}=${f.error(n) ?? ''}`).join(';')),
            ],
          )
      },
    }),
    { attachTo: document.body },
  )
  mounted.push(wrapper)
  if (!form || !other) throw new Error('no form')
  return { values, form, other, submitted: () => submitted }
}

const el = (id: string): HTMLInputElement => {
  const found = document.getElementById(id)
  if (!(found instanceof HTMLInputElement) && !(found instanceof HTMLTextAreaElement)) throw new Error(`no #${id}`)
  return found as HTMLInputElement
}

describe('[L9-06] when checks run (F2 refined)', () => {
  it('says nothing while the user types, and checks a field when the user leaves it with content', async () => {
    const { values, form } = mountForm()
    values.date = '2026-12-05'
    await nextTick()
    expect(form.error('date')).toBeNull() // still typing
    form.leave('date')
    await nextTick()
    expect(form.error('date')).toBe('A price cannot be dated after today.')
  })

  it('does not flag an empty required field when the user leaves it; Save does', async () => {
    const { form } = mountForm()
    form.leave('price')
    await nextTick()
    expect(form.error('price')).toBeNull()
    expect(form.submit()).toBeNull()
    await nextTick()
    expect(form.error('price')).toBe('Enter a price.')
    expect(form.error('date')).toBe('Enter a date.')
    expect(form.error('note')).toBeNull() // optional, no rule
  })

  it('updates a shown error live until it is fixed; then the field waits to be left again', async () => {
    const { values, form } = mountForm({ date: '2026-12-05' })
    form.leave('date')
    await nextTick()
    expect(form.error('date')).toBe('A price cannot be dated after today.')
    values.date = '' // still showing an error: it follows the value
    await nextTick()
    expect(form.error('date')).toBe('Enter a date.')
    values.date = '2026-11-30'
    await nextTick()
    expect(form.error('date')).toBeNull()
    values.date = '2026-12-09' // fixed once, now typing again: nothing until the field is left (S0200 verifier V1)
    await nextTick()
    expect(form.error('date')).toBeNull()
    form.leave('date')
    await nextTick()
    expect(form.error('date')).toBe('A price cannot be dated after today.')
  })

  // S0200 verifier V1: "live" is only for a field that shows an error, never for one left valid (F2c was rejected).
  it('shows nothing while a field left valid is typed into again, until it is left again', async () => {
    const { values, form } = mountForm({ date: '2026-11-30' })
    form.leave('date')
    await nextTick()
    expect(form.error('date')).toBeNull()
    values.date = '2026-12-0'
    await nextTick()
    expect(form.error('date')).toBeNull()
  })

  it('does not flag a field left valid and then emptied before Save; Save does', async () => {
    const { values, form } = mountForm({ date: '2026-11-30', price: '1' })
    form.leave('date')
    values.date = ''
    await nextTick()
    expect(form.error('date')).toBeNull()
    form.leave('date') // left empty: still nothing
    await nextTick()
    expect(form.error('date')).toBeNull()
    expect(form.submit()).toBeNull()
    await nextTick()
    expect(form.error('date')).toBe('Enter a date.')
  })

  it('checks a field left with only spaces as having no content', async () => {
    const { values, form } = mountForm()
    values.price = '   '
    form.leave('price')
    await nextTick()
    expect(form.error('price')).toBeNull()
  })
})

describe('[L9-06][INV-33] Save (F8a)', () => {
  it('refuses a Save with an error and moves focus to the first field in error, in reading order', async () => {
    const { form } = mountForm({ commodity: 'ACME', date: '2026-12-05', price: '' })
    el(form.id('note')).focus()
    expect(form.submit()).toBeNull()
    await flushPromises()
    expect(document.activeElement?.id).toBe(form.id('date'))
  })

  it('returns an attempt with the values sent when every check passes', () => {
    const { form } = mountForm({ date: '2026-11-30', price: '1234.50' })
    const attempt = form.submit()
    expect(attempt?.values).toEqual({ commodity: 'ACME', date: '2026-11-30', price: '1234.50', note: '' })
  })

  it('gives a field its own id, distinct per form on one page', () => {
    const { form, other } = mountForm()
    expect(form.id('date')).not.toBe(other.id('date'))
    expect(document.getElementById(form.id('date'))).not.toBeNull()
  })
})

const issues = (...pairs: [string, string][]) => pairs.map(([path, message]) => ({ path, message }))

describe('[L9-06] located server issues', () => {
  it('marks the field an issue names, focuses it, and places the whole answer', async () => {
    const { form } = mountForm({ date: '2026-11-30', price: '1234.50' })
    const attempt = form.submit()
    if (!attempt) throw new Error('refused')
    expect(form.target(attempt).place(issues(['/price', 'A price must be above zero.']))).toBe(true)
    await flushPromises()
    expect(form.error('price')).toBe('A price must be above zero.')
    expect(document.activeElement?.id).toBe(form.id('price'))
  })

  it('drops a server issue as soon as its field is edited; the client check runs on the new value', async () => {
    const { values, form } = mountForm({ date: '2026-11-30', price: '1234.50' })
    const attempt = form.submit()
    if (!attempt) throw new Error('refused')
    form.target(attempt).place(issues(['/price', 'A price must be above zero.']))
    values.price = ''
    await nextTick()
    expect(form.error('price')).toBeNull() // the server's answer is gone; empty is flagged on Save
    values.price = '99'
    await nextTick()
    expect(form.error('price')).toBeNull()
    values.price = '1234.50' // the very value the server refused, typed again: its answer is still true of it
    await nextTick()
    expect(form.error('price')).toBe('A price must be above zero.')
  })

  it('does not place an issue no field claims, nor one for a field edited since it was sent', () => {
    const { values, form } = mountForm({ date: '2026-11-30', price: '1234.50' })
    const attempt = form.submit()
    if (!attempt) throw new Error('refused')
    expect(form.target(attempt).place(issues(['/postings/1/amount', 'x']))).toBe(false)
    values.price = '99'
    expect(form.target(attempt).place(issues(['/price', 'A price must be above zero.']))).toBe(false)
    expect(form.error('price')).toBeNull()
    expect(form.target(attempt).place([])).toBe(false) // no issue: nothing to place, the caller toasts
  })

  // S0200 verifier V6: a new Save starts from no server error; its own answer will say what still stands.
  it('clears the marks of the last answer when the user saves again', () => {
    const { form } = mountForm({ date: '2026-11-30', price: '1234.50' })
    const first = form.submit()
    if (!first) throw new Error('refused')
    form.target(first).place(issues(['/price', 'A price must be above zero.']))
    expect(form.error('price')).toBe('A price must be above zero.')
    expect(form.submit()).not.toBeNull()
    expect(form.error('price')).toBeNull()
  })

  // S0200 verifier V2: no message of the answer is lost; two on one field are shown together, in the server's order.
  it('shows two issues on one field together', () => {
    const { form } = mountForm({ date: '2026-11-30', price: '1234.50' })
    const attempt = form.submit()
    if (!attempt) throw new Error('refused')
    expect(form.target(attempt).place(issues(['/price', 'Too many digits.'], ['/price', 'Must be above zero.']))).toBe(
      true,
    )
    expect(form.error('price')).toBe('Too many digits. Must be above zero.')
  })

  it('marks nothing for an answer to an older attempt', () => {
    const { form } = mountForm({ date: '2026-11-30', price: '1234.50' })
    const first = form.submit()
    const second = form.submit()
    if (!first || !second) throw new Error('refused')
    expect(form.target(first).place(issues(['/price', 'old']))).toBe(false)
    expect(form.error('price')).toBeNull()
    expect(form.target(second).place(issues(['/price', 'new']))).toBe(true)
    expect(form.error('price')).toBe('new')
  })

  it('marks nothing after the form was reset (opened again), and reset clears every error', async () => {
    const { values, form } = mountForm({ date: '2026-11-30', price: '1234.50' })
    const attempt = form.submit()
    if (!attempt) throw new Error('refused')
    form.reset()
    expect(form.target(attempt).place(issues(['/price', 'late']))).toBe(false)
    values.date = '2026-12-05'
    await nextTick()
    expect(form.error('date')).toBeNull() // reset forgot that the field was checked
  })

  it('marks nothing after the form is gone', () => {
    const { form } = mountForm({ date: '2026-11-30', price: '1234.50' })
    const attempt = form.submit()
    if (!attempt) throw new Error('refused')
    for (const w of mounted.splice(0)) w.unmount()
    expect(form.target(attempt).place(issues(['/price', 'late']))).toBe(false)
  })

  it('uses a path the caller gives instead of /<name>', () => {
    const { form } = mountForm({ date: '2026-11-30', price: '1' }, { price: '/amount/number' })
    const attempt = form.submit()
    if (!attempt) throw new Error('refused')
    expect(form.target(attempt).place(issues(['/price', 'x']))).toBe(false)
    expect(form.target(attempt).place(issues(['/amount/number', 'Too many digits.']))).toBe(true)
    expect(form.error('price')).toBe('Too many digits.')
  })
})

describe('[L9-06][INV-33] Enter saves from a one-line field (F9a)', () => {
  const enter = (target: HTMLElement, init: KeyboardEventInit = {}) => {
    const event = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true, ...init })
    target.dispatchEvent(event)
    return event
  }

  it('submits the form from a one-line field', () => {
    const { form, submitted } = mountForm()
    const event = enter(el(form.id('price')))
    expect(submitted()).toBe(1)
    expect(event.defaultPrevented).toBe(true)
  })

  it('does not submit from a multi-line field, while composing text, or when a list already took the key', () => {
    const { form, submitted } = mountForm()
    enter(el(form.id('note')))
    enter(el(form.id('price')), { isComposing: true })
    const taken = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })
    taken.preventDefault()
    el(form.id('price')).dispatchEvent(taken)
    expect(submitted()).toBe(0)
  })

  it('does not submit from a checkbox or a button in the form (not a one-line field)', () => {
    const { submitted } = mountForm()
    const form = document.querySelector('form')
    for (const type of ['checkbox', 'radio', 'button']) {
      const input = document.createElement('input')
      input.type = type
      form?.append(input)
      enter(input)
    }
    expect(submitted()).toBe(0)
  })

  it('does not submit on the Enter that ends an IME composition in WebKit (key code 229, isComposing false)', () => {
    const { form, submitted } = mountForm()
    const event = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })
    Object.defineProperty(event, 'keyCode', { value: 229 })
    el(form.id('price')).dispatchEvent(event)
    expect(submitted()).toBe(0)
  })

  // S0200 verifier V4: the browser's own Enter does not submit while the submit button is disabled (a save in flight).
  it("does not submit while the form's submit button is disabled, and submits through it when enabled", () => {
    const { form, submitted } = mountForm()
    const save = document.createElement('button')
    save.type = 'submit'
    save.disabled = true
    document.querySelector('form')?.append(save)
    const event = enter(el(form.id('price')))
    expect(submitted()).toBe(0)
    expect(event.defaultPrevented).toBe(true) // and no native submission either
    save.disabled = false
    enter(el(form.id('price')))
    expect(submitted()).toBe(1)
  })

  it('ignores other keys', () => {
    const { form, submitted } = mountForm()
    el(form.id('price')).dispatchEvent(new KeyboardEvent('keydown', { key: 'a', bubbles: true }))
    expect(submitted()).toBe(0)
  })
})
