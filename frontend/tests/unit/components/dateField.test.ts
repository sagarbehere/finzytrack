// [CAP-UI-DATE-PRESETS] [INV-07] DateField (BL-0360's date half, S0314; visual-language §9 F4c; ADR-0023): ISO text
// only, reported when the user leaves the box or presses Enter; an empty box is null; text that is not a date is
// reported as such; a new value from the page shows unless the box holds the user's own text; the calendar opens on the value's
// month, else on the page's today (never the system clock), and its Today and a pick fill the box.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { h, nextTick, ref } from 'vue'

import DateField from '../../../src/components/app/DateField.vue'
import FormField from '../../../src/components/app/FormField.vue'
import { TooltipProvider } from '../../../src/components/ui/tooltip'
import { parseCivilDate, type CivilDate } from '../../../src/domain/brands'

const civil = (s: string): CivilDate => {
  const c = parseCivilDate(s)
  if (c === null) throw new TypeError(s)
  return c
}
// an invented today far from the test machine's clock: the calendar must start here (INV-07)
const TODAY = civil('2031-07-15')

interface Mounted {
  w: VueWrapper
  value: ReturnType<typeof ref<CivilDate | null>>
  commits: (CivilDate | null)[]
  invalids: string[]
}
function mountField(start: CivilDate | null): Mounted {
  const value = ref<CivilDate | null>(start)
  const commits: (CivilDate | null)[] = []
  const invalids: string[] = []
  const w = mount(
    {
      setup: () => () =>
        h(TooltipProvider, null, () =>
          h(DateField, {
            value: value.value ?? null,
            label: 'From',
            today: TODAY,
            onCommit: (v: CivilDate | null) => commits.push(v),
            onInvalid: (t: string) => invalids.push(t),
          }),
        ),
    },
    { attachTo: document.body },
  )
  return { w, value, commits, invalids }
}
const input = (w: VueWrapper) => w.get('input')
const settle = async () => {
  for (let i = 0; i < 4; i++) await nextTick()
}

afterEach(() => {
  document.body.innerHTML = ''
})

describe('[CAP-UI-DATE-PRESETS] the text', () => {
  it('is labelled by its visible label and shows the value as ISO text', () => {
    const { w } = mountField(civil('2026-01-01'))
    const id = w.get('label').attributes('for')
    expect(input(w).attributes('id')).toBe(id)
    expect(w.get('label').text()).toBe('From')
    expect((input(w).element as HTMLInputElement).value).toBe('2026-01-01')
  })

  it('reports a typed ISO date on leaving the box, and on Enter', async () => {
    const { w, commits } = mountField(null)
    await input(w).setValue('2026-02-28')
    await input(w).trigger('change')
    // typed, then Enter (no change event before it, as in a browser)
    ;(input(w).element as HTMLInputElement).value = ' 2024-02-29 '
    await input(w).trigger('input')
    await input(w).trigger('keydown', { key: 'Enter' })
    // the change a browser may send after Enter reports nothing more
    await input(w).trigger('change')
    expect(commits).toEqual(['2026-02-28', '2024-02-29'])
  })

  it('reports an empty box as null', async () => {
    const { w, commits } = mountField(civil('2026-01-01'))
    await input(w).setValue('')
    await input(w).trigger('change')
    expect(commits).toEqual([null])
  })

  it('must not pass: a date that does not exist or is not ISO is reported as invalid, never as a date', async () => {
    const { w, commits, invalids } = mountField(null)
    for (const bad of ['2026-02-30', '2025-02-29', '26-01-01', '01/02/2026', '2026-1-1', '2026-13-01', 'today']) {
      await input(w).setValue(bad)
      await input(w).trigger('change')
    }
    expect(commits).toEqual([])
    expect(invalids).toHaveLength(7)
  })

  it('a new value from the page shows; while the box holds the user’s text it stays', async () => {
    const m = mountField(civil('2026-01-01'))
    m.value.value = civil('2026-03-01')
    await settle()
    expect((input(m.w).element as HTMLInputElement).value).toBe('2026-03-01')
    await input(m.w).setValue('2026-0')
    await input(m.w).trigger('input')
    m.value.value = civil('2026-05-01')
    await settle()
    expect((input(m.w).element as HTMLInputElement).value).toBe('2026-0')
  })
})

describe('[CAP-UI-DATE-PRESETS] [INV-07] the calendar', () => {
  const openCalendar = async (w: VueWrapper) => {
    await w.get('button[aria-label="Choose a date for From"]').trigger('click')
    await settle()
  }
  const heading = () => document.querySelector('[role="dialog"] [data-reka-calendar-heading], [role="dialog"] div')

  it('opens on the value’s month', async () => {
    const { w } = mountField(civil('2026-03-14'))
    await openCalendar(w)
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain('March 2026')
    expect(heading()).not.toBeNull()
  })

  it('opens on the page’s today when the box is empty, never the computer’s clock', async () => {
    const { w } = mountField(null)
    await openCalendar(w)
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain('July 2031')
  })

  it('Today fills the box with the page’s today and reports it', async () => {
    const { w, commits } = mountField(null)
    await openCalendar(w)
    const today = [...document.querySelectorAll<HTMLButtonElement>('[role="dialog"] button')].find(
      (b) => b.textContent.trim() === 'Today',
    )
    today?.click()
    await settle()
    expect(commits).toEqual(['2031-07-15'])
    expect((input(w).element as HTMLInputElement).value).toBe('2031-07-15')
    expect(document.querySelector('[role="dialog"]')).toBeNull()
  })

  it('S1073 round 1 (V2): after a pick by the mouse, focus goes back to the box, never on to the calendar button', async () => {
    const { w } = mountField(civil('2026-03-14'))
    const button = w.get('button[aria-label="Choose a date for From"]').element as HTMLElement
    await openCalendar(w)
    let focused: unknown[] = []
    const spy = vi.spyOn(HTMLElement.prototype, 'focus')
    try {
      const day = [...document.querySelectorAll<HTMLElement>('[role="dialog"] [data-reka-calendar-cell-trigger]')].find(
        (d) => d.textContent.trim() === '20' && !d.hasAttribute('data-outside-view'),
      )
      day?.click()
      await settle()
      await new Promise((r) => setTimeout(r, 50))
      focused = [...spy.mock.contexts]
    } finally {
      spy.mockRestore()
    }
    // must not pass: the popover's own close putting focus on its button
    expect(focused).not.toContain(button)
    expect(document.activeElement).toBe(input(w).element)
  })

  it('a day picked in the grid fills the box and reports it', async () => {
    const { w, commits } = mountField(civil('2026-03-14'))
    await openCalendar(w)
    const day = [...document.querySelectorAll<HTMLElement>('[role="dialog"] [data-reka-calendar-cell-trigger]')].find(
      (d) => d.textContent.trim() === '20' && !d.hasAttribute('data-outside-view'),
    )
    day?.click()
    await settle()
    expect(commits).toEqual(['2026-03-20'])
  })
})

// S1051 (BL-0360; A-transactions.md "Editing", "Date", board 3): Alt+↓ opens the calendar from the box; a pasted
// over-long date is refused, never cut by the browser into another date; the field works inside a FormField (the
// form's label above, its id and description on the box) and, inside a form, leaves Enter to the form (F9a).
describe('[CAP-UI-PICKERS] [INV-33] the box (S1051)', () => {
  it('Alt+↓ in the box opens the calendar on the value’s month', async () => {
    const { w } = mountField(civil('2026-03-14'))
    await input(w).trigger('keydown', { key: 'ArrowDown', altKey: true })
    await settle()
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain('March 2026')
  })

  it('↓ alone and Alt with another key do not open it', async () => {
    const { w } = mountField(civil('2026-03-14'))
    await input(w).trigger('keydown', { key: 'ArrowDown' })
    await input(w).trigger('keydown', { key: 'ArrowUp', altKey: true })
    await settle()
    expect(document.querySelector('[role="dialog"]')).toBeNull()
  })

  it('tells the page each text as it is typed (a form checks it live once its error shows, F2)', async () => {
    const edits: string[] = []
    const w = mount(
      {
        setup: () => () =>
          h(TooltipProvider, null, () =>
            h(DateField, { value: null, label: 'Date', today: TODAY, onEdit: (t: string) => edits.push(t) }),
          ),
      },
      { attachTo: document.body },
    )
    await input(w).setValue('2026-1')
    await input(w).setValue('2026-11-30')
    expect(edits).toEqual(['2026-1', '2026-11-30'])
  })

  it('must not pass: a pasted over-long date is refused, never cut into another date', async () => {
    const { w, commits, invalids } = mountField(null)
    expect(input(w).attributes('maxlength')).toBeUndefined()
    await input(w).setValue('2026-01-015')
    await input(w).trigger('change')
    expect(commits).toEqual([])
    expect(invalids).toEqual(['2026-01-015'])
  })

  it('in a FormField the box takes the field’s id and description, and draws no label inside', () => {
    const w = mount(
      {
        setup: () => () =>
          h(TooltipProvider, null, () =>
            h(
              FormField,
              { label: 'Date', id: 'f-date', help: 'The day of the price.' },
              {
                default: ({ attrs }: { attrs: Record<string, unknown> }) =>
                  h(DateField, { ...attrs, value: null, label: 'Date', inlineLabel: false, today: TODAY }),
              },
            ),
          ),
      },
      { attachTo: document.body },
    )
    const box = w.get('input')
    expect(box.attributes('id')).toBe('f-date')
    expect(box.attributes('aria-describedby')).toBe('f-date-help')
    expect(box.attributes('aria-required')).toBe('true')
    // named by the label's text alone, not also by the calendar button the label holds
    expect(box.attributes('aria-labelledby')).toBe('f-date-label')
    expect(document.getElementById('f-date-label')?.textContent).toBe('Date')
    expect(w.findAll('label')).toHaveLength(1)
    expect(w.get('label').attributes('for')).toBe('f-date')
    expect(w.find('button[aria-label="Choose a date for Date"]').exists()).toBe(true)
  })

  it('inside a form, Enter reports the date and is left to the form (F9a); outside one it is taken', async () => {
    const commits: (CivilDate | null)[] = []
    const w = mount(
      {
        setup: () => () =>
          h(TooltipProvider, null, () =>
            h('form', [
              h(DateField, {
                value: null,
                label: 'Date',
                today: TODAY,
                onCommit: (v: CivilDate | null) => commits.push(v),
              }),
            ]),
          ),
      },
      { attachTo: document.body },
    )
    ;(input(w).element as HTMLInputElement).value = '2026-04-01'
    await input(w).trigger('input')
    const inForm = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })
    input(w).element.dispatchEvent(inForm)
    expect(commits).toEqual(['2026-04-01'])
    expect(inForm.defaultPrevented).toBe(false)
    const outside = mountField(null)
    ;(input(outside.w).element as HTMLInputElement).value = '2026-04-02'
    await input(outside.w).trigger('input')
    const alone = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })
    input(outside.w).element.dispatchEvent(alone)
    expect(outside.commits).toEqual(['2026-04-02'])
    expect(alone.defaultPrevented).toBe(true)
  })
})

// S1051 fix round 1 (verifier V1, V2, V5).
describe('[CAP-UI-PICKERS] [INV-33] leaving the box, refused entries and the calendar’s words (fix round 1)', () => {
  it('must not pass (V1): an edit undone before leaving ends with the box; later values from the page show', async () => {
    const m = mountField(civil('2026-01-01'))
    ;(input(m.w).element as HTMLInputElement).value = '2026-01-011'
    await input(m.w).trigger('input')
    ;(input(m.w).element as HTMLInputElement).value = '2026-01-01'
    await input(m.w).trigger('input')
    await input(m.w).trigger('blur')
    m.value.value = civil('2026-05-05')
    await settle()
    expect((input(m.w).element as HTMLInputElement).value).toBe('2026-05-05')
    expect(m.commits).toEqual([])
    expect(m.invalids).toEqual([])
  })

  it('must not pass (V2): a refused entry stays through a new value from the page until revision', async () => {
    const value = ref<CivilDate | null>(civil('2026-01-01'))
    const revision = ref(0)
    const w = mount(
      {
        setup: () => () =>
          h(TooltipProvider, null, () =>
            h(DateField, { value: value.value, label: 'From', today: TODAY, revision: revision.value }),
          ),
      },
      { attachTo: document.body },
    )
    await input(w).setValue('2026-02-30')
    await input(w).trigger('change')
    await input(w).trigger('blur')
    value.value = civil('2026-03-03')
    await settle()
    expect((input(w).element as HTMLInputElement).value).toBe('2026-02-30')
    revision.value += 1
    await settle()
    expect((input(w).element as HTMLInputElement).value).toBe('2026-03-03')
  })

  it('the calendar says how it opens and closes, Today first and the keys after it (board 3, V5)', async () => {
    const { w } = mountField(civil('2026-03-14'))
    await w.get('button[aria-label="Choose a date for From"]').trigger('click')
    await settle()
    const dialog = document.querySelector('[role="dialog"]')
    expect(dialog?.textContent).toContain(
      'Opens from the calendar icon or Alt+↓; closes when you pick. You can also just type the date.',
    )
    const footer = [...(dialog?.querySelectorAll('button, span') ?? [])].map((e) => e.textContent.trim())
    expect(footer.indexOf('Today')).toBeGreaterThanOrEqual(0)
    expect(footer.indexOf('arrows · Enter')).toBeGreaterThan(footer.indexOf('Today'))
    const help = dialog?.getAttribute('aria-describedby') ?? ''
    expect(document.getElementById(help)?.textContent).toContain('Alt+↓')
  })
})

// S1051 fix round 2 (verifier M1, L1): the box owns its text; the page replaces it only when the box is clean.
describe('[CAP-UI-PICKERS] a refused entry edited and put back (fix round 2)', () => {
  it('must not pass (M1): a refused entry edited and put back before leaving (no change) is kept', async () => {
    const m = mountField(civil('2026-01-01'))
    await input(m.w).setValue('2026-02-30')
    await input(m.w).trigger('change')
    ;(input(m.w).element as HTMLInputElement).value = '2026-02-301'
    await input(m.w).trigger('input')
    ;(input(m.w).element as HTMLInputElement).value = '2026-02-30'
    await input(m.w).trigger('input')
    await input(m.w).trigger('blur')
    m.value.value = civil('2026-04-04')
    await settle()
    expect((input(m.w).element as HTMLInputElement).value).toBe('2026-02-30')
    expect(m.invalids).toEqual(['2026-02-30'])
  })

  it('a pick replaces a refused entry and is clean: the next value from the page shows', async () => {
    const m = mountField(civil('2026-03-14'))
    await input(m.w).setValue('nope')
    await input(m.w).trigger('change')
    await m.w.get('button[aria-label="Choose a date for From"]').trigger('click')
    await settle()
    const day = [...document.querySelectorAll<HTMLElement>('[role="dialog"] [data-reka-calendar-cell-trigger]')].find(
      (d) => d.textContent.trim() === '20' && !d.hasAttribute('data-outside-view'),
    )
    day?.click()
    await settle()
    expect(m.commits).toEqual(['2026-03-20'])
    m.value.value = civil('2026-06-06')
    await settle()
    expect((input(m.w).element as HTMLInputElement).value).toBe('2026-06-06')
  })
})

// S1051 round 3 (verifier V3-1, V3-5): an emptied box is clean; Enter on a clean box reports the date in force.
describe('[CAP-UI-PICKERS] round 3', () => {
  it('must not pass (V3-1, D3): an emptied box read as null is clean; a later value from the page shows', async () => {
    const m = mountField(civil('2031-01-01'))
    await input(m.w).setValue('')
    await input(m.w).trigger('change')
    expect(m.commits).toEqual([null])
    m.value.value = null
    await settle()
    m.value.value = civil('2031-02-02')
    await settle()
    expect((input(m.w).element as HTMLInputElement).value).toBe('2031-02-02')
  })

  it('must not pass (V3-5): Enter on a clean box reports the date in force', async () => {
    const m = mountField(civil('2026-05-05'))
    await input(m.w).trigger('keydown', { key: 'Enter' })
    expect(m.commits).toEqual(['2026-05-05'])
  })
})
