// [CAP-DASH-TABS] [CAP-DASH-PICKER] [CAP-DASH-URL] [CAP-DASH-PARAMS] [INV-33] The dashboards page's frame against an
// invented sidecar (S2538, BB1a; B-boards Part A1): the real API layer, QueryClient and router run. Must not pass: a
// run nobody wants any more that is not aborted, for each way it is dropped; two runs of one tab in flight; a card's
// run before the dashboard's answer, or one that ends it; an old run's late answer drawn for new choices; a dashboard
// that throws while it is drawn and leaves a blank page or takes another with it.
import { useQueryClient, type QueryClient } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, type App, type Component } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

import { installFoundations } from '../../../../src/app/install'
import { installPlatform } from '../../../../src/app/shell/platform'
import { injectPageKeys } from '../../../../src/components/app/pageKeys'
import { provideToday } from '../../../../src/components/app/filters/today'
import { provideReadAgain } from '../../../../src/components/app/readAgain'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import type { CivilDate } from '../../../../src/domain/brands'
import { DashboardsPage } from '../../../../src/features/dashboards'
import { createDashboardsServer, MONTH_SUMMARY, TRAVEL, WS, YEAR_SUMMARY } from './server'

/** This computer's day. */
const clock = { day: '2026-12-14' }
/** The card whose drawing throws, by its title; `in`: only for that year. */
const fault = vi.hoisted(() => ({ title: '', in: null as string | null }))
vi.mock('../../../../src/features/dashboards/CardPlace.vue', async (original) => {
  const actual = (await original<{ default: Component }>()).default
  return {
    default: (attrs: { card: { title: string }; given: ReadonlyMap<string, string> }) => {
      if (attrs.card.title === fault.title && (fault.in === null || attrs.given.get('year') === fault.in))
        throw new Error('drawing failed')
      return h(actual, attrs)
    },
  }
})

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  dismissAllToasts()
  localStorage.clear()
  document.body.innerHTML = ''
  fault.title = ''
  fault.in = null
  clock.day = '2026-12-14'
  vi.restoreAllMocks()
})

type Server = ReturnType<typeof createDashboardsServer>
const settle = async () => {
  for (let i = 0; i < 6; i++) await flushPromises()
}
async function page(server: Server, query = '', readAgain = vi.fn()) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/w/:ws/dashboards', name: 'dashboards', component: DashboardsPage },
      { path: '/w/:ws/accounts', name: 'accounts', component: { render: () => h('h1', 'Accounts') } },
    ],
  })
  let client: QueryClient | null = null
  let press: (e: KeyboardEvent) => boolean = () => false
  const Root = defineComponent({
    setup() {
      client = useQueryClient()
      provideReadAgain(readAgain)
      const keys = injectPageKeys()
      press = (e) => keys?.press(e, false) ?? false
      return () => h(TooltipProvider, null, () => [h('main', [h(RouterView)])])
    },
  })
  await router.push(`/w/${WS}/dashboards${query}`)
  const w = mount(Root, {
    attachTo: document.body,
    global: {
      plugins: [
        {
          install(app: App) {
            const f = installFoundations(app, {
              api: { baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond },
            })
            f.versions.setOpen(WS)
            f.errors.setOpenWorkspace(WS)
            installPlatform(app, { apple: false })
            provideToday(app, () => clock.day as CivilDate)
          },
        },
        router,
      ],
    },
  })
  mounted.push(w)
  await settle()
  const reread = async () => {
    await client?.refetchQueries({ type: 'active' })
    await settle()
  }
  return {
    server,
    router,
    readAgain,
    reread,
    press: (e: KeyboardEvent) => press(e),
    query: () => router.currentRoute.value.query,
  }
}
const both = () => createDashboardsServer([MONTH_SUMMARY, TRAVEL, YEAR_SUMMARY])

const all = (selector: string) => [...document.querySelectorAll<HTMLElement>(selector)]
/** An element's words, one space between two elements'. */
const text = (el: Node | null | undefined): string =>
  (el?.nodeType === Node.TEXT_NODE ? (el.textContent ?? '') : [...(el?.childNodes ?? [])].map(text).join(' '))
    .replace(/\s+/g, ' ')
    .trim()
const tabs = () => all('[role="tab"]')
const tab = (name: string) => tabs().find((t) => text(t) === name)
const shownTab = () => text(tabs().find((t) => t.getAttribute('aria-selected') === 'true'))
const h1 = () => text(document.querySelector('h1'))
const nameOf = (el: HTMLElement) =>
  el.getAttribute('aria-label') ??
  (el.getAttribute('aria-labelledby') ?? '')
    .split(' ')
    .map((id) => text(document.getElementById(id)))
    .join(' ')
    .trim()
const named = (start: string) => {
  const found = all('button:not([role="tab"]), input').find((b) => (nameOf(b) || text(b)).startsWith(start))
  if (found === undefined) throw new Error(`no control named ${start}`)
  return found
}
const click = async (el: HTMLElement | undefined) => {
  if (el === undefined) throw new Error('nothing to press')
  el.focus()
  el.click()
  await settle()
}
const press = async (el: Element | null, key: string, init: KeyboardEventInit = {}) => {
  el?.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init }))
  await settle()
}
const options = () => all('[role="option"]')
const option = (name: string) => options().find((o) => text(o).startsWith(name))
/** Chooses `value` in the header's control `name`. */
const choose = async (name: string, value: string) => {
  await click(named(name))
  await click(option(value))
}
/** What the figures were asked with (the check that only asks for the defaults is none of them). */
const asked = (s: Server) =>
  s.runs.filter((r) => !r.body.check_only).map((r) => ({ ...r.body.params, ...(r.body.widget_params ?? {}) }))
const cardText = (title: string) => text(all('section').find((s) => text(s.querySelector('h2')) === title))

describe('[CAP-DASH-TABS] the tabs', () => {
  it('opens v0.3’s defaults that exist, the first one shown, and writes it in the address', async () => {
    const p = await page(both())
    expect(tabs().map(text)).toEqual(['Year Summary', 'Month Summary'])
    expect([shownTab(), h1()]).toEqual(['Year Summary', 'Year Summary'])
    expect(p.query()).toEqual({ tab: 'year-summary' })
  })

  it('each tab keeps its own choices; the address, Back and a later visit follow', async () => {
    const p = await page(both(), '?tab=month-summary&month=3')
    expect(text(named('Month'))).toBe('March')
    await click(tab('Year Summary'))
    expect(p.query()).toEqual({ tab: 'year-summary' })
    await click(tab('Month Summary'))
    expect(p.query()).toEqual({ tab: 'month-summary', month: '3' })
    p.router.back()
    await settle()
    expect(shownTab()).toBe('Year Summary')
    await click(tab('Month Summary'))
    await p.router.push(`/w/${WS}/accounts`)
    await settle()
    await p.router.push(`/w/${WS}/dashboards`)
    await settle()
    expect(p.query()).toEqual({ tab: 'month-summary', month: '3' })
  })

  it('a link to a dashboard that is not open opens it; one that is not there says so and shows the first tab', async () => {
    const p = await page(both(), '?tab=travel')
    expect(tabs().map(text)).toEqual(['Year Summary', 'Month Summary', 'Travel'])
    await p.router.push(`/w/${WS}/dashboards?tab=gone`)
    await settle()
    expect(toastEntries.value.map((t) => t.title)).toEqual(['There is no dashboard "gone" in this workspace.'])
    expect([shownTab(), p.query()]).toEqual(['Year Summary', { tab: 'year-summary' }])
  })

  it('F1: so does an address the page is opened with, and it shows the first tab', async () => {
    await page(both(), '?tab=month-summary')
    mounted.splice(0).forEach((w) => {
      w.unmount()
    })
    const p = await page(both(), '?tab=gone')
    expect(toastEntries.value.map((t) => t.title)).toEqual(['There is no dashboard "gone" in this workspace.'])
    expect(p.query()).toEqual({ tab: 'year-summary' })
  })

  it('a tab whose dashboard has gone is dropped with no message', async () => {
    await page(both(), '?tab=travel')
    mounted.splice(0).forEach((w) => {
      w.unmount()
    })
    await page(createDashboardsServer([YEAR_SUMMARY]))
    expect([tabs().map(text), toastEntries.value.length]).toEqual([['Year Summary'], 0])
  })

  it('[UX4-D12] closing shows the neighbour with focus; with none left, one line and a focused button', async () => {
    const p = await page(both())
    const closeOf = (name: string) =>
      all('[data-slot="ft-tab"]')
        .find((t) => text(t) === name)
        ?.querySelector<HTMLElement>('button:not([role="tab"])') ?? undefined
    await click(closeOf('Year Summary'))
    expect([shownTab(), document.activeElement]).toEqual(['Month Summary', tab('Month Summary')])
    expect(p.query()).toEqual({ tab: 'month-summary' })
    await click(closeOf('Month Summary'))
    expect(text(document.querySelector('main'))).toContain('No dashboard open.')
    expect(text(document.activeElement)).toBe('Open a dashboard…')
    expect(p.query()).toEqual({})
  })

  it('↻ is the shell’s Refresh', async () => {
    const p = await page(both())
    await click(named('Read again'))
    expect(p.readAgain).toHaveBeenCalledOnce()
  })
})

describe('a file with a mistake in it (F4)', () => {
  it('keeps its tab and its choices, says why, and is the dashboard again once mended', async () => {
    const server = both()
    const p = await page(server, '?tab=year-summary&year=2025')
    server.garble('year-summary')
    await p.reread()
    expect(tabs().map(text)).toEqual(['Year Summary', 'Month Summary'])
    expect([h1(), p.query()]).toEqual(['Year Summary', { tab: 'year-summary', year: '2025' }])
    expect(text(document.querySelector('[role="tabpanel"]'))).toContain(
      'This file has no id Finzytrack can read, so it is not shown. Correct dashboards/year-summary.json',
    )
    expect(toastEntries.value).toEqual([])
    // the window closed and opened again meanwhile
    mounted.splice(0).forEach((w) => {
      w.unmount()
    })
    const again = await page(server)
    expect([shownTab(), again.query()]).toEqual(['Year Summary', { tab: 'year-summary', year: '2025' }])
    server.garble('year-summary', false)
    await again.reread()
    expect(text(named('Year'))).toBe('2025')
    expect(cardText('Total Income')).toContain('Ready.')
  })

  it('a dashboard whose file is gone loses its tab, whatever other file cannot be read', async () => {
    const server = both()
    const p = await page(server)
    server.garble('travel')
    server.setDocuments([MONTH_SUMMARY])
    await p.reread()
    expect(tabs().map(text)).toEqual(['Month Summary'])
  })
})

describe('the calendar (F3)', () => {
  const years = async () => {
    await click(named('Year'))
    const shown = options().map(text)[0]
    await press(document.activeElement, 'Escape')
    return shown
  }

  it.each(['focus', 'choice'])(
    'a year that ended while the window stayed open: a %s asks again, and the run names the year',
    async (act) => {
      const server = both()
      const p = await page(server)
      clock.day = '2027-01-01'
      server.setToday('2027-01-01')
      await settle()
      expect(text(named('Year'))).toBe('Current year (2026)') // nobody asked, and no clock does
      if (act === 'focus') {
        window.dispatchEvent(new Event('focus'))
        await settle()
      } else {
        await choose('Year', '2025')
        expect(await years()).toBe('Current year (2027)')
        await choose('Year', 'Current year')
      }
      expect([text(named('Year')), p.query()]).toEqual(['Current year (2027)', { tab: 'year-summary' }])
      expect(asked(server).filter((a) => !('year' in a))).toHaveLength(2)
      await click(named('Previous year'))
      expect(p.query()).toEqual({ tab: 'year-summary', year: '2026' })
    },
  )

  it('the same day again asks nothing; where the run says another day than this computer, the run is right', async () => {
    const server = both()
    await page(server)
    window.dispatchEvent(new Event('focus'))
    await settle()
    expect(server.runs).toHaveLength(1)
    mounted.splice(0).forEach((w) => {
      w.unmount()
    })
    clock.day = '2027-01-01'
    await page(server)
    expect(text(named('Year'))).toBe('Current year (2026)')
    expect(server.runs).toHaveLength(3)
  })
})

describe('[CAP-DASH-PICKER] the picker', () => {
  it('lists every dashboard with its description, marks the open ones, narrows, and opens one with focus on its tab', async () => {
    const server = both()
    server.setSource('travel', 'yours')
    server.setSource('month-summary', 'edited')
    const p = await page(server)
    await click(named('Open a dashboard'))
    expect(options().map(text)).toEqual([
      'Month Summary One month. · edited · Open',
      'Year Summary A year, month by month. · Open',
      'Travel Trips.',
    ])
    const box = document.querySelector<HTMLInputElement>('[role="dialog"] input')
    if (box === null) throw new Error('no search box')
    box.value = 'trip'
    box.dispatchEvent(new Event('input', { bubbles: true }))
    await settle()
    expect(options().map(text)).toEqual(['Travel Trips.'])
    await press(box, 'Enter')
    expect(p.query()).toEqual({ tab: 'travel' })
    expect(document.activeElement).toBe(tab('Travel'))
  })
})

it('two cards with one id stand in their places and take nothing with them @regression-guard', async () => {
  const cards = YEAR_SUMMARY['widgets'] as readonly object[]
  await page(createDashboardsServer([{ ...YEAR_SUMMARY, widgets: [cards[0], { ...cards[0], title: 'Twin' }] }]))
  expect(all('section h2').map(text)).toEqual(['Total Income', 'Twin'])
  await choose('Year', '2025')
  expect(cardText('Twin')).toContain('Ready.')
})

describe('a workspace with nothing to open', () => {
  it('says so, offers Read again and no list', async () => {
    const p = await page(createDashboardsServer([]))
    expect(h1()).toBe('Dashboards')
    expect(text(document.querySelector('main'))).toContain('This workspace has no dashboards yet.')
    expect(all('button').map(text)).toEqual(['Read again'])
    await click(named('Read again'))
    expect(p.readAgain).toHaveBeenCalledOnce()
  })

  it('the list read again: a dashboard put there is shown, and one that went while shown is dropped with no message', async () => {
    const server = createDashboardsServer([])
    const p = await page(server)
    server.setDocuments([YEAR_SUMMARY, MONTH_SUMMARY])
    document.querySelector('h1')?.focus()
    await p.reread()
    expect(document.activeElement).toBe(document.querySelector('h1'))
    expect([shownTab(), p.query()]).toEqual(['Year Summary', { tab: 'year-summary' }])
    server.setDocuments([MONTH_SUMMARY])
    await p.reread()
    expect([tabs().map(text), p.query()]).toEqual([['Month Summary'], { tab: 'month-summary' }])
    expect(toastEntries.value).toEqual([])
  })

  it('a dashboard whose file is broken says why in its own tab, and runs nothing', async () => {
    const server = both()
    server.breakFile('year-summary')
    await page(server)
    expect(text(document.querySelector('[role="tabpanel"]'))).toContain(
      'This dashboard cannot run: its recipe has a mistake. "layout" is missing. To fix it, edit dashboards/year-summary.json',
    )
    expect(server.runs).toEqual([])
    await click(tab('Month Summary'))
    expect(cardText('Expense Treemap')).toContain('Ready.')
  })
})

describe('[CAP-DASH-PARAMS] the parameters', () => {
  it('draws the period first and the Currency last, the defaults in words with today’s values', async () => {
    await page(both())
    const group = document.querySelector('[role="group"]')
    expect(text(group)).toBe('Year Current year (2026) Currency Default currency (USD)')
    await click(named('Year'))
    expect(options().map(text)).toEqual(['Current year (2026)', '2027', '2026', '2025', '2024'])
  })

  it('a choice is one Back step, keeps focus on its control, and the default leaves the address', async () => {
    const p = await page(both())
    await choose('Year', '2025')
    expect(p.query()).toEqual({ tab: 'year-summary', year: '2025' })
    expect(document.activeElement).toBe(named('Year'))
    await choose('Year', 'Current year')
    expect(p.query()).toEqual({ tab: 'year-summary' })
    p.router.back()
    await settle()
    expect(text(named('Year'))).toBe('2025')
  })

  it('‹ › roll the year, pin both, and un-pin on today’s month; the keys do the same', async () => {
    const p = await page(both())
    await click(tab('Month Summary'))
    await click(named('Next month'))
    expect(p.query()).toEqual({ tab: 'month-summary', year: '2027', month: '1' })
    expect(document.activeElement).toBe(named('Next month'))
    const key = new KeyboardEvent('keydown', { key: '[', code: 'BracketLeft', altKey: true, cancelable: true })
    expect(p.press(key)).toBe(false) // its target is the window: no page holds it
    named('Next month').addEventListener('keydown', (e) => p.press(e))
    await press(named('Next month'), '“', { code: 'BracketLeft', altKey: true })
    expect(p.query()).toEqual({ tab: 'month-summary' })
  })

  it('[UX4-D4] at the end of the Year list the arrow keeps focus and does nothing', async () => {
    const p = await page(both(), '?tab=year-summary&year=2027')
    const next = named('Next year')
    expect([next.getAttribute('aria-disabled'), next.hasAttribute('disabled')]).toEqual(['true', false])
    await click(next)
    expect([document.activeElement, p.query()]).toEqual([next, { tab: 'year-summary', year: '2027' }])
  })

  it('[T4-T21] a value the list cannot hold, and a name nobody declares, leave the address in place', async () => {
    const p = await page(both(), '?tab=year-summary&year=1999&nonsense=1&currency=INR')
    expect(p.query()).toEqual({ tab: 'year-summary', currency: 'INR' })
    expect(text(named('Year'))).toBe('Current year (2026)')
  })

  it('F10: a value longer than a run takes leaves the address, and the run is not refused', async () => {
    const p = await page(both(), `?tab=year-summary&year=${'9'.repeat(1001)}`)
    expect(p.query()).toEqual({ tab: 'year-summary' })
    expect(asked(p.server)).toEqual([{}])
  })

  it('F13: a default no run has said is asked for: with its code, or not offered where the ledger has none', async () => {
    const server = both()
    await page(server, '?tab=year-summary&currency=INR')
    await click(named('Currency'))
    expect(options().map(text)).toEqual(['Default currency (USD)', 'USD', 'INR'])
    mounted.splice(0).forEach((w) => {
      w.unmount()
    })
    server.setCurrency(null)
    await page(server, '?tab=year-summary&currency=INR')
    await click(named('Currency'))
    expect(options().map(text)).toEqual(['USD', 'INR'])
  })

  it('BL-2557: offers no converted value', async () => {
    await page(both())
    await click(named('Currency'))
    expect(options().map(text)).toEqual(['Default currency (USD)', 'USD', 'INR'])
  })
})

describe('[CAP-DASH-MULTICURRENCY] [UX4-D5] a card’s own currency', () => {
  it('runs that card alone, shows a chip, and × or a change of the header’s goes back', async () => {
    const p = await page(both())
    await click(named('Menu for Pivot'))
    await click(all('[role="menuitem"]')[0])
    await click(option('INR'))
    expect(p.query()).toEqual({ tab: 'year-summary', 'pivot.currency': 'INR' })
    expect(p.server.runs.at(-1)?.body).toMatchObject({
      widgets: ['pivot'],
      widget_params: { pivot: { currency: 'INR' } },
    })
    expect(cardText('Pivot')).toContain('INR')
    expect(document.activeElement).toBe(named('Menu for Pivot'))
    expect(cardText('Monthly bars')).not.toContain('INR')
    await click(named('Currency INR on this card only'))
    expect(document.activeElement).toBe(named('Menu for Pivot'))
    await press(named('Menu for Pivot'), 'F10', { shiftKey: true })
    expect(all('[role="menuitem"]').map(text)).toEqual(['Currency…'])
    await press(document.activeElement, 'Escape')
    expect(p.query()).toEqual({ tab: 'year-summary' })
    await p.router.push(`/w/${WS}/dashboards?tab=year-summary&pivot.currency=INR`)
    await settle()
    await choose('Currency', 'USD')
    expect(p.query()).toEqual({ tab: 'year-summary', currency: 'USD' })
  })

  it('a card with no such parameter offers no choice; one it cannot take leaves the address', async () => {
    const p = await page(both(), '?tab=year-summary&pivot.currency=XYZ&income.currency=INR')
    expect(p.query()).toEqual({ tab: 'year-summary' })
    expect(
      all('button')
        .filter((b) => nameOf(b).startsWith('Menu for'))
        .map(nameOf),
    ).toEqual(['Menu for Year Summary', 'Menu for Monthly bars', 'Menu for Pivot'])
  })
})

describe('the runs', () => {
  const held = async (query = '') => {
    const server = both()
    server.hold()
    return page(server, query)
  }
  const aborted = (s: Server) => s.runs.map((r) => r.signal.aborted)
  const OWN = '?tab=year-summary&bars.currency=INR&pivot.currency=INR'

  it.each([
    [
      'a parameter',
      (r: Awaited<ReturnType<typeof page>>) => r.router.push({ query: { tab: 'year-summary', year: '2025' } }),
    ],
    [
      'the Currency',
      (r: Awaited<ReturnType<typeof page>>) => r.router.push({ query: { tab: 'year-summary', currency: 'INR' } }),
    ],
  ])('a change of %s aborts the run on its way, and asks the new one', async (_what, change) => {
    const p = await held()
    expect(aborted(p.server)).toEqual([false])
    await change(p)
    await settle()
    expect(aborted(p.server)).toEqual([true, false])
  })

  it('leaving the page aborts it', async () => {
    const p = await held()
    await p.router.push(`/w/${WS}/accounts`)
    await settle()
    expect(aborted(p.server)).toEqual([true])
  })

  it('closing the tab, or showing another, aborts it', async () => {
    const p = await held()
    await click(tab('Month Summary'))
    expect(aborted(p.server)).toEqual([true, false])
    await click(all('[data-slot="ft-tab"]')[1]?.querySelector<HTMLElement>('button:not([role="tab"])') ?? undefined)
    expect(aborted(p.server).slice(0, 2)).toEqual([true, true])
  })

  it('a card’s own run waits for the dashboard’s answer, one at a time, and a new choice of the card ends only its own', async () => {
    const p = await held(OWN)
    expect(asked(p.server)).toEqual([{}])
    p.server.runs[0]?.answer()
    await settle()
    expect(asked(p.server)).toEqual([{}, { bars: { currency: 'INR' } }])
    await p.router.push({ query: { tab: 'year-summary', 'bars.currency': 'USD', 'pivot.currency': 'INR' } })
    await settle()
    expect(aborted(p.server)).toEqual([false, true, false])
    for (let i = 2; i < 4; i++) {
      expect(p.server.runs).toHaveLength(i + 1)
      p.server.runs[i]?.answer()
      await settle()
    }
    expect(asked(p.server).slice(2)).toEqual([{ pivot: { currency: 'INR' } }, { bars: { currency: 'USD' } }])
  })

  it('a card’s choice made while the dashboard’s run is on its way does not abort it', async () => {
    const p = await held()
    await p.router.push({ query: { tab: 'year-summary', 'pivot.currency': 'INR' } })
    await settle()
    expect([aborted(p.server), asked(p.server)]).toEqual([[false], [{}]])
  })

  it('[EP-33] an old run’s late answer is never drawn for the new choices, even when it cannot be aborted', async () => {
    const server = both()
    server.hold()
    server.ignoreAborts()
    const p = await page(server)
    await p.router.push({ query: { tab: 'year-summary', year: '2025' } })
    await settle()
    expect(server.runs).toHaveLength(1) // the old one still holds the tab's one place
    server.runs[0]?.answer()
    await settle()
    expect(cardText('Total Income')).not.toContain('Ready.')
    server.runs[1]?.answer()
    await settle()
    expect(cardText('Total Income')).toContain('Ready.')
    expect(text(named('Year'))).toBe('2025')
  })

  it('a card’s own run is not sent when the dashboard’s failed', async () => {
    const server = both()
    server.failRuns(1)
    await page(server, OWN)
    expect(asked(server)).toEqual([{}])
  })

  it('a run that fails says so in its place, and Try again runs it', async () => {
    const server = both()
    server.failRuns(1)
    await page(server)
    expect(text(document.querySelector('[role="tabpanel"]'))).toContain('Other dashboards are running.')
    expect(h1()).toBe('Year Summary')
    await click(all('button').find((b) => text(b) === 'Try again'))
    expect(cardText('Total Income')).toContain('Ready.')
  })
})

describe('a dashboard that throws while it is drawn', () => {
  const panel = () => text(document.querySelector('[role="tabpanel"]'))
  const SAYS = 'This dashboard could not be drawn.'

  it('at first: it says so in its own tab, and another tab opens and shows its cards', async () => {
    const log = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    fault.title = 'Pivot'
    await page(both())
    expect(panel()).toContain(SAYS)
    expect(log.mock.calls.flat().map(String)).toContain('Error: drawing failed')
    await click(tab('Month Summary'))
    expect(panel()).not.toContain(SAYS)
    expect(cardText('Expense Treemap')).toContain('Ready.')
    await click(named('Open a dashboard'))
    expect(options().length).toBe(3)
  })

  it('F7: Back to choices that draw well draws them', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    Object.assign(fault, { title: 'Pivot', in: '2025' })
    const p = await page(both())
    await choose('Year', '2025')
    expect(panel()).toContain(SAYS)
    p.router.back()
    await settle()
    expect(panel()).not.toContain(SAYS)
    expect(cardText('Pivot')).toContain('Ready.')
  })

  it('on a later change, its tabs still there; Try again draws it once it can be drawn', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    await page(both())
    expect(cardText('Pivot')).toContain('Ready.')
    fault.title = 'Pivot'
    await choose('Year', '2025')
    expect(panel()).toContain(SAYS)
    expect(tabs().map(text)).toEqual(['Year Summary', 'Month Summary'])
    fault.title = ''
    await click(all('button').find((b) => text(b) === 'Try again'))
    expect(cardText('Pivot')).toContain('Ready.')
  })
})
