// [CAP-UI-DATE-PRESETS] [CAP-ACCT-FILTERS] The shared period control in board 1's look (S0314; A-accounts.md MR3;
// visual-language §8; A-transactions Δ8): the segments All time, Year to date and This month, then More (Last month,
// Last quarter, Last year, Last 30 days, Last 90 days, Last N days) showing the active one's name; the From and To date
// boxes show the period's dates; a typed date makes a range with no segment pressed; an emptied box is an open side,
// both empty is All time; a date that is not one, or a From after the To, is refused in place and changes nothing.
import { mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { h, nextTick, ref } from 'vue'

import PeriodControl from '../../../../src/components/app/filters/PeriodControl.vue'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { parseCivilDate, type CivilDate } from '../../../../src/domain/brands'
import type { Period } from '../../../../src/domain/dates'

const civil = (s: string): CivilDate => {
  const c = parseCivilDate(s)
  if (c === null) throw new TypeError(s)
  return c
}
const TODAY = civil('2026-12-11')

function mountControl(period: Period): { w: VueWrapper; changes: Period[] } {
  const changes: Period[] = []
  const w = mount(
    {
      setup: () => () =>
        h(TooltipProvider, null, () =>
          h(PeriodControl, { period, today: TODAY, onChange: (p: Period) => changes.push(p) }),
        ),
    },
    { attachTo: document.body },
  )
  return { w, changes }
}
const segments = (w: VueWrapper) =>
  w.findAll('[role="group"][aria-label="Period"] > button').map((b) => b.attributes('aria-label') ?? b.text())
const pressed = (w: VueWrapper) =>
  w
    .findAll('[role="group"][aria-label="Period"] button')
    .filter((b) => b.attributes('aria-pressed') === 'true')
    .map((b) => b.attributes('aria-label') ?? b.text())
const box = (w: VueWrapper, label: 'From' | 'To') => {
  const id = w
    .findAll('label')
    .find((l) => l.text() === label)
    ?.attributes('for')
  return w.get(`input[id="${id ?? ''}"]`)
}
async function type(w: VueWrapper, label: 'From' | 'To', text: string, how: 'leave' | 'enter' = 'leave') {
  const input = box(w, label)
  // typed (an input event), then left (change) or Enter, as in a browser
  ;(input.element as HTMLInputElement).value = text
  await input.trigger('input')
  if (how === 'leave') await input.trigger('change')
  else await input.trigger('keydown', { key: 'Enter' })
  await nextTick()
}

afterEach(() => {
  document.body.innerHTML = ''
})

describe('[CAP-UI-DATE-PRESETS] the segments and More', () => {
  it('reads "Period:", then All time · Year to date · This month · More (board 1)', () => {
    const { w } = mountControl({ preset: 'ytd' })
    expect(w.text()).toContain('Period:')
    expect(segments(w)).toEqual(['All time', 'Year to date', 'This month', 'More periods'])
    expect(pressed(w)).toEqual(['Year to date'])
  })

  it('a period of More’s (Last 90 days, Transactions’ default) shows its name on More, pressed', () => {
    const { w } = mountControl({ preset: { days: 90 } })
    expect(pressed(w)).toEqual(['Last 90 days (more periods)'])
    expect(w.text()).toContain('Last 90 days')
  })

  it('More lists Last month, Last quarter, Last year, Last 30 days, Last 90 days, then Last N days', async () => {
    const { w } = mountControl({ preset: 'all' })
    await w.get('button[aria-label="More periods"]').trigger('click')
    await nextTick()
    const items = [...document.querySelectorAll('[role="dialog"] button')].map((b) => b.textContent.trim())
    expect(items).toEqual(['Last month', 'Last quarter', 'Last year', 'Last 30 days', 'Last 90 days', 'Go'])
  })
})

describe('[CAP-UI-DATE-PRESETS] the From and To boxes', () => {
  it('show the period’s dates: Year to date from 1 January to today; All time both empty', () => {
    const a = mountControl({ preset: 'ytd' })
    expect((box(a.w, 'From').element as HTMLInputElement).value).toBe('2026-01-01')
    expect((box(a.w, 'To').element as HTMLInputElement).value).toBe('2026-12-11')
    const b = mountControl({ preset: 'all' })
    expect((box(b.w, 'From').element as HTMLInputElement).value).toBe('')
    expect((box(b.w, 'To').element as HTMLInputElement).value).toBe('')
    expect(box(b.w, 'From').attributes('placeholder')).toBe('YYYY-MM-DD')
  })

  it('a typed From, on leaving the box, makes a range to the period’s To, no segment pressed', async () => {
    const { w, changes } = mountControl({ preset: 'ytd' })
    await type(w, 'From', '2026-03-01')
    expect(changes).toEqual([{ range: { from: '2026-03-01', to: '2026-12-11' } }])
  })

  it('Enter in To commits it too', async () => {
    const { w, changes } = mountControl({ preset: 'ytd' })
    await type(w, 'To', '2026-06-30', 'enter')
    expect(changes).toEqual([{ range: { from: '2026-01-01', to: '2026-06-30' } }])
  })

  it('a range shows its dates with no segment pressed', () => {
    const { w } = mountControl({ range: { from: civil('2026-03-01'), to: null } })
    expect(pressed(w)).toEqual([])
    expect((box(w, 'From').element as HTMLInputElement).value).toBe('2026-03-01')
    expect((box(w, 'To').element as HTMLInputElement).value).toBe('')
  })

  it('an emptied box is an open side; both empty is All time', async () => {
    const a = mountControl({ preset: 'ytd' })
    await type(a.w, 'To', '')
    expect(a.changes).toEqual([{ range: { from: '2026-01-01', to: null } }])
    const b = mountControl({ range: { from: civil('2026-03-01'), to: null } })
    await type(b.w, 'From', '')
    expect(b.changes).toEqual([{ preset: 'all' }])
  })

  it('the date in force again changes nothing (no emit)', async () => {
    const { w, changes } = mountControl({ preset: 'ytd' })
    await type(w, 'From', '2026-01-01', 'enter')
    expect(changes).toEqual([])
  })

  it('must not pass: text that is not a date is refused in place, nothing emitted', async () => {
    for (const bad of ['2026-02-30', '26-1-1', '01/02/2026', '2026-1-01', 'yesterday']) {
      const { w, changes } = mountControl({ preset: 'ytd' })
      await type(w, 'From', bad)
      expect(changes, bad).toEqual([])
      const alert = w.get('[role="alert"]')
      expect(alert.text()).toBe('Write the date as YYYY-MM-DD, for example 2026-01-31.')
      expect(box(w, 'From').attributes('aria-invalid')).toBe('true')
      expect(box(w, 'From').attributes('aria-describedby')).toBe(alert.attributes('id'))
      expect(box(w, 'To').attributes('aria-invalid')).toBeUndefined()
      document.body.innerHTML = ''
    }
  })

  it('must not pass: a From after the To (or a To before the From) is refused in place', async () => {
    const a = mountControl({ preset: 'ytd' })
    await type(a.w, 'From', '2026-12-12')
    expect(a.changes).toEqual([])
    expect(a.w.get('[role="alert"]').text()).toBe('From must be on or before To.')
    const b = mountControl({ preset: 'ytd' })
    await type(b.w, 'To', '2025-12-31')
    expect(b.changes).toEqual([])
    expect(b.w.get('[role="alert"]').text()).toBe('To must be on or after From.')
  })

  it('a good date after a refused one clears the message', async () => {
    const { w, changes } = mountControl({ preset: 'ytd' })
    await type(w, 'From', 'nope')
    await type(w, 'From', '2026-02-01')
    expect(w.find('[role="alert"]').exists()).toBe(false)
    expect(changes).toEqual([{ range: { from: '2026-02-01', to: '2026-12-11' } }])
  })
})

// S0314 fix round 1 (verifier V1, V4): the boxes against the period in force, with the page applying each change
describe('[CAP-UI-DATE-PRESETS] the boxes always show the period in force', () => {
  function mountLive(initial: Period) {
    const period = ref<Period>(initial)
    const w = mount(
      {
        setup: () => () =>
          h(TooltipProvider, null, () =>
            h(PeriodControl, {
              period: period.value,
              today: TODAY,
              onChange: (p: Period) => {
                period.value = p
              },
            }),
          ),
      },
      { attachTo: document.body },
    )
    return { w, period }
  }
  const shown = (w: VueWrapper) => [
    (box(w, 'From').element as HTMLInputElement).value,
    (box(w, 'To').element as HTMLInputElement).value,
  ]

  it('a refused From stays marked in its box until the next change is applied; then both boxes show what is in force', async () => {
    const { w, period } = mountLive({ range: { from: civil('2026-01-01'), to: civil('2026-03-31') } })
    await type(w, 'From', '2026-05-01') // refused: after the To in force
    expect(shown(w)).toEqual(['2026-05-01', '2026-03-31'])
    expect(box(w, 'From').attributes('aria-invalid')).toBe('true')
    await type(w, 'To', '2026-06-30') // applied
    expect(period.value).toEqual({ range: { from: '2026-01-01', to: '2026-06-30' } })
    expect(shown(w)).toEqual(['2026-01-01', '2026-06-30'])
    expect(box(w, 'From').attributes('aria-invalid')).toBeUndefined()
    expect(w.find('[role="alert"]').exists()).toBe(false)
  })

  it('text that is not a date, then a segment with the same From: the box shows the From in force', async () => {
    const { w, period } = mountLive({ range: { from: civil('2026-01-01'), to: civil('2026-03-31') } })
    await type(w, 'From', '2026-02-30')
    await w
      .findAll('[role="group"][aria-label="Period"] > button')
      .find((b) => b.text() === 'Year to date')
      ?.trigger('click')
    await nextTick()
    await nextTick()
    expect(period.value).toEqual({ preset: 'ytd' })
    expect(shown(w)).toEqual(['2026-01-01', '2026-12-11'])
    expect(w.find('[role="alert"]').exists()).toBe(false)
  })

  it('pressing the segment already in force also puts a refused box back', async () => {
    const { w } = mountLive({ preset: 'ytd' })
    await type(w, 'To', 'nope')
    await w
      .findAll('[role="group"][aria-label="Period"] > button')
      .find((b) => b.text() === 'Year to date')
      ?.trigger('click')
    await nextTick()
    await nextTick()
    expect(shown(w)).toEqual(['2026-01-01', '2026-12-11'])
  })

  it('moving a range forward by From then To works when typed in that order', async () => {
    const { w, period } = mountLive({ range: { from: civil('2026-01-01'), to: civil('2026-03-31') } })
    await type(w, 'To', '2026-06-30')
    await type(w, 'From', '2026-05-01')
    expect(period.value).toEqual({ range: { from: '2026-05-01', to: '2026-06-30' } })
    expect(shown(w)).toEqual(['2026-05-01', '2026-06-30'])
  })
})

describe('[INV-33] BL-1048: More’s list roves as a menu', () => {
  it('Home and End go to the first and the last item; in the days box they are the box’s own', async () => {
    const { w } = mountControl({ preset: 'all' })
    await w.get('button[aria-label="More periods"]').trigger('click')
    await nextTick()
    const items = [...document.querySelectorAll<HTMLElement>('[role="dialog"] button, [role="dialog"] input')]
    const first = items[0]
    const last = items.at(-1)
    const days = document.querySelector<HTMLInputElement>('[role="dialog"] input')
    if (first === undefined || last === undefined || days === null) throw new Error('no items')
    first.focus()
    first.dispatchEvent(new KeyboardEvent('keydown', { key: 'End', bubbles: true, cancelable: true }))
    expect(document.activeElement).toBe(last)
    last.dispatchEvent(new KeyboardEvent('keydown', { key: 'Home', bubbles: true, cancelable: true }))
    expect(document.activeElement).toBe(first)
    days.focus()
    const e = new KeyboardEvent('keydown', { key: 'End', bubbles: true, cancelable: true })
    days.dispatchEvent(e)
    expect(document.activeElement).toBe(days)
    expect(e.defaultPrevented).toBe(false)
  })
})
