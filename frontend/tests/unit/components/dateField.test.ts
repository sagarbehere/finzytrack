// [CAP-UI-DATE-PRESETS] [INV-07] DateField (BL-0360's date half, S0314; visual-language §9 F4c; ADR-0023): ISO text
// only, reported when the user leaves the box or presses Enter; an empty box is null; text that is not a date is
// reported as such; a new value from the page shows unless the box is being edited; the calendar opens on the value's
// month, else on the page's today (never the system clock), and its Today and a pick fill the box.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { h, nextTick, ref } from 'vue'

import DateField from '../../../src/components/app/DateField.vue'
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

  it('a new value from the page shows; while the box is being edited the user’s text stays', async () => {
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
