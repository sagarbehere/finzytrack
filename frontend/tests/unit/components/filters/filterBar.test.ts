// [CAP-TXN-QUERY] [CAP-UI-DATE-PRESETS] [INV-33] The filter bar (S0227; A-transactions.md Part A "Filter bar", Part B
// B.1.6; board `Main` of the approved mock-up): the period segments and More, the date boxes (S0314), the text field, the
// chips with ×, "+ Filter" and its forms, the "From:" chip; and the drill link (B.1.7): its href through the
// Transactions URL contract, the figure's id recorded before the push, a ⌘-press left to the browser (the drill link's
// tests live here, beside the bar it opens on).
// Must not pass: a segment pressed that the period is not; a chip drawn for a filter the URL lacks; a form that does not
// read adds a filter; a ⌘-press recorded or pushed; the drill link inheriting the page's default 90 days.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, type VNodeChild } from 'vue'
import { createMemoryHistory, createRouter, RouterView, type Router } from 'vue-router'

import AccountCombobox from '../../../../src/components/app/accounts/AccountCombobox.vue'
import AccountFilter from '../../../../src/components/app/filters/AccountFilter.vue'
import DrillLink from '../../../../src/components/app/filters/DrillLink.vue'
import FilterBar from '../../../../src/components/app/filters/FilterBar.vue'
import { provideToday } from '../../../../src/components/app/filters/today'
import { drillQuery } from '../../../../src/components/app/filters/useDrillLink'
import { SETTLE_MS, useFilters, type UseFilters } from '../../../../src/components/app/filters/useFilters'
import { provideReturnFocusPort, type ReturnFocusPort } from '../../../../src/components/app/returnFocus'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { parseCivilDate, type CivilDate } from '../../../../src/domain/brands'
import { filterInput, readFilters } from '../../../../src/domain/filters'
import { TRANSACTION_FILTERS, type TxnFilters } from '../../../../src/domain/transactionFilters'

const TODAY = parseCivilDate('2026-12-05') as CivilDate
const WS = '00112233445566ff'

let filters: UseFilters<TxnFilters> | null = null
const recorded: string[] = []
const mounted: VueWrapper[] = []
const component = (setup: () => () => VNodeChild) => defineComponent({ setup })

const Page = component(() => {
  filters = useFilters(TRANSACTION_FILTERS)
  const f = filters
  // (`as never`: `h` cannot infer a generic component's props)
  return () => h(FilterBar, { filters: f } as never)
})
/** The bar with the page's account slot (a stand-in that sets the account and asks for its chip's focus, as
 * `AccountFilter` does) and the kinds for "Account type" (S0241). */
const KINDS = [
  { value: 'Kind B', label: 'Kind B' },
  { value: 'Kind A', label: 'Kind A' },
]
const PageWithAccounts = component(() => {
  filters = useFilters(TRANSACTION_FILTERS)
  const f = filters
  return () =>
    h(FilterBar, { filters: f, choices: { accountType: KINDS } } as never, {
      account: ({ focusChip }: { focusChip: (id: string) => void }) =>
        h(
          'button',
          {
            type: 'button',
            'aria-label': 'Pick Expenses:Food',
            onClick: () => {
              f.set({ account: { name: 'Expenses:Food', match: 'subtree' } })
              focusChip('account')
            },
          },
          'pick',
        ),
    })
})
// AccountFilter's AccountCombobox is replaced by a stand-in with its props and event (its own tests mount it with the
// accounts read; the bar's tests need no API)
vi.mock('../../../../src/components/app/accounts/AccountCombobox.vue', async () => {
  const { h } = await import('vue')
  return {
    // a plain options object (one `defineComponent` per file, the lint)
    default: {
      name: 'AccountCombobox',
      props: {
        ws: { type: String, required: true },
        modelValue: { type: String, default: null },
        label: { type: String, required: true },
        placeholder: { type: String, default: undefined },
        use: { type: String, required: true },
        openOn: { type: String, default: undefined },
      },
      emits: ['update:modelValue'],
      setup: () => () => h('span', 'account field'),
    },
  }
})

/** The bar with the real account field (`AccountFilter`), over the stand-in combobox above. */
const PageWithAccountField = component(() => {
  filters = useFilters(TRANSACTION_FILTERS)
  const f = filters
  return () =>
    h(FilterBar, { filters: f } as never, {
      account: ({ focusChip }: { focusChip: (id: string) => void }) =>
        h(AccountFilter, { filters: f, ws: WS, focusChip } as never),
    })
})
const Source = component(
  () => () =>
    h(
      DrillLink,
      {
        id: 'drill-spending-rent',
        filters: { account: { name: 'Expenses:Home:Rent', match: 'subtree' } },
        from: 'Spending · Rent',
      },
      () => 'Rent 1,200.00 EUR',
    ),
)

async function setup(path: string): Promise<{ router: Router; w: VueWrapper }> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/w/:ws/transactions', name: 'transactions', component: Page },
      { path: '/w/:ws/accounts-bar', name: 'accounts-bar', component: PageWithAccounts },
      { path: '/w/:ws/account-field', name: 'account-field', component: PageWithAccountField },
      { path: '/w/:ws/dashboards', name: 'dashboards', component: Source },
    ],
  })
  await router.push(path)
  const port: ReturnFocusPort = {
    arrival: { value: null } as ReturnFocusPort['arrival'],
    record: (id) => recorded.push(id),
    clear: () => undefined,
    take: () => false,
  }
  const w = mount(
    component(() => () => h(TooltipProvider, () => h(RouterView))),
    {
      attachTo: document.body,
      global: {
        plugins: [
          router,
          (app) => {
            provideToday(app, () => TODAY)
            provideReturnFocusPort(app, port)
          },
        ],
      },
    },
  )
  mounted.push(w)
  await flushPromises()
  return { router, w }
}
const f = () => {
  if (filters === null) throw new TypeError('not mounted')
  return filters
}
const button = (w: VueWrapper, name: string) => {
  const b = w.findAll('button').find((x) => (x.attributes('aria-label') ?? x.text()) === name)
  if (b === undefined)
    throw new TypeError(
      `no button ${name}: ${w
        .findAll('button')
        .map((x) => x.attributes('aria-label') ?? x.text())
        .join(' | ')}`,
    )
  return b
}
const pressed = (w: VueWrapper) =>
  w
    .findAll('[role="group"][aria-label="Period"] button')
    .filter((b) => b.attributes('aria-pressed') === 'true')
    .map((b) => b.attributes('aria-label') ?? b.text())

/** The From and To boxes' text (S0314: they replace the range text). */
const boxes = (w: VueWrapper) =>
  w.findAll('input:not([type="search"])').flatMap((i) => {
    const id = i.attributes('id')
    const label = w
      .findAll('label')
      .find((l) => l.attributes('for') === id)
      ?.text()
    return label === 'From' || label === 'To' ? [(i.element as HTMLInputElement).value] : []
  })

afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  filters = null
  recorded.splice(0)
  vi.useRealTimers()
  document.body.innerHTML = ''
})

describe('the period control', () => {
  it('opens on Last 90 days (on More) with its dates; a link’s own dates press no segment and show in the boxes', async () => {
    const a = await setup(`/w/${WS}/transactions`)
    expect(pressed(a.w)).toEqual(['Last 90 days (more periods)'])
    expect(boxes(a.w)).toEqual(['2026-09-07', '2026-12-05'])
    a.w.unmount()
    const b = await setup(`/w/${WS}/transactions?dateFrom=2026-01-01&dateTo=2026-03-31`)
    expect(pressed(b.w)).toEqual([])
    expect(boxes(b.w)).toEqual(['2026-01-01', '2026-03-31'])
  })
  it('a segment sets the period; the URL follows after the pause', async () => {
    vi.useFakeTimers()
    const { router, w } = await setup(`/w/${WS}/transactions`)
    await button(w, 'This month').trigger('click')
    expect(pressed(w)).toEqual(['This month'])
    expect(boxes(w)).toEqual(['2026-12-01', '2026-12-05'])
    vi.advanceTimersByTime(SETTLE_MS)
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ period: 'mtd' })
  })
  it('a period of More’s shows its name on More, pressed; All time leaves both boxes empty', async () => {
    const a = await setup(`/w/${WS}/transactions?period=lastQuarter`)
    expect(pressed(a.w)).toEqual(['Last quarter (more periods)'])
    expect(boxes(a.w)).toEqual(['2026-07-01', '2026-09-30'])
    a.w.unmount()
    const b = await setup(`/w/${WS}/transactions?period=last7`)
    expect(pressed(b.w)).toEqual(['Last 7 days (more periods)'])
    b.w.unmount()
    const c = await setup(`/w/${WS}/transactions?period=all`)
    expect(pressed(c.w)).toEqual(['All time'])
    expect(boxes(c.w)).toEqual(['', ''])
  })
})

describe('the text field and the chips', () => {
  it('typing sets the search at once; the URL after the pause', async () => {
    vi.useFakeTimers()
    const { router, w } = await setup(`/w/${WS}/transactions?period=all`)
    const input = w.get('input[type="search"]')
    await input.setValue('rent')
    expect(f().values.value.search).toBe('rent')
    vi.advanceTimersByTime(SETTLE_MS)
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ period: 'all', search: 'rent' })
  })
  it('Enter in the text field asks the page to move on to the table', async () => {
    const { w } = await setup(`/w/${WS}/transactions`)
    await w.get('input[type="search"]').trigger('keydown', { key: 'Enter' })
    expect(w.findComponent(FilterBar).emitted('submit')).toHaveLength(1)
  })
  it('draws one chip per filter of the URL, the From chip first; must not pass: a chip the URL lacks', async () => {
    const { w } = await setup(
      `/w/${WS}/transactions?period=all&tag=household&amountGreaterThan=50.00&from=Spending%20%C2%B7%20Rent`,
    )
    const chips = w.findAll('.bg-chip').map((c) => c.text())
    expect(chips).toEqual(['From: Spending · Rent', 'Tag #household', 'Amount > 50.00 (either sign)'])
  })
  it('× removes only its filter, and focus goes to the next chip’s ×, else to "+ Filter"', async () => {
    vi.useFakeTimers()
    const { router, w } = await setup(`/w/${WS}/transactions?period=all&tag=a&currency=EUR&from=X`)
    await button(w, 'Remove From: X').trigger('click')
    await flushPromises()
    expect(document.activeElement?.getAttribute('aria-label')).toBe('Remove filter: Tag #a')
    vi.advanceTimersByTime(SETTLE_MS)
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ period: 'all', tag: 'a', currency: 'EUR' })
    await button(w, 'Remove filter: Currency EUR').trigger('click')
    await flushPromises()
    expect(document.activeElement?.textContent).toContain('Filter')
  })
})

describe('"+ Filter"', () => {
  it('lists the fields with no value yet; a form that reads adds its filter; one that does not says why', async () => {
    const { w } = await setup(`/w/${WS}/transactions?period=all&tag=a`)
    await button(w, 'Filter').trigger('click')
    await flushPromises()
    const items = [...document.querySelectorAll('[role="dialog"] button')].map((b) => b.textContent.trim())
    expect(items).toEqual(['Link', 'Flag', 'Currency', 'Amount', 'Documents', 'Metadata', 'Unbalanced only'])
    const amount = [...document.querySelectorAll<HTMLButtonElement>('[role="dialog"] button')].find(
      (b) => b.textContent.trim() === 'Amount',
    )
    amount?.click()
    await flushPromises()
    const [min] = [...document.querySelectorAll<HTMLInputElement>('[role="dialog"] input')]
    if (min === undefined) throw new TypeError('no amount box')
    min.value = '-5'
    min.dispatchEvent(new Event('input'))
    document.querySelector<HTMLFormElement>('[role="dialog"] form')?.requestSubmit()
    await flushPromises()
    expect(document.querySelector('[role="dialog"] [role="alert"]')?.textContent).toContain('no sign')
    expect(f().values.value.amount).toBeUndefined()
    min.value = '50'
    min.dispatchEvent(new Event('input'))
    document.querySelector<HTMLFormElement>('[role="dialog"] form')?.requestSubmit()
    await flushPromises()
    expect(f().values.value.amount).toEqual({ min: '50', max: null })
    expect(w.findAll('.bg-chip').map((c) => c.text())).toContain('Amount > 50 (either sign)')
  })
})

describe('the account slot and "Account type" (S0241)', () => {
  it('the slot’s focusChip puts focus on the chip its pick made', async () => {
    const { w } = await setup(`/w/${WS}/accounts-bar?period=all`)
    await button(w, 'Pick Expenses:Food').trigger('click')
    await flushPromises()
    // (the focused ×'s tooltip adds its words to the chip's text)
    const drawn = w.findAll('.bg-chip').map((c) => c.text())
    expect(drawn).toHaveLength(1)
    expect(drawn[0]?.startsWith('Account: Expenses:Food (and sub-accounts)')).toBe(true)
    expect(document.activeElement?.getAttribute('aria-label')).toBe(
      'Remove filter: Account: Expenses:Food (and sub-accounts)',
    )
  })

  it('"+ Filter" offers "Account type" only with the page’s kinds; its form offers exactly those, and adds the chip', async () => {
    const { w } = await setup(`/w/${WS}/accounts-bar?period=all`)
    await button(w, 'Filter').trigger('click')
    await flushPromises()
    const items = [...document.querySelectorAll<HTMLButtonElement>('[role="dialog"] button')]
    expect(items.map((b) => b.textContent.trim())).toEqual([
      'Tag',
      'Link',
      'Flag',
      'Account type',
      'Currency',
      'Amount',
      'Documents',
      'Metadata',
      'Unbalanced only',
    ])
    items.find((b) => b.textContent.trim() === 'Account type')?.click()
    await flushPromises()
    const radios = [...document.querySelectorAll<HTMLInputElement>('[role="dialog"] input[type="radio"]')]
    expect(radios.map((r) => r.value)).toEqual(['Kind B', 'Kind A'])
    // nothing chosen: the form says what to do
    document.querySelector<HTMLFormElement>('[role="dialog"] form')?.requestSubmit()
    await flushPromises()
    expect(document.querySelector('[role="dialog"] [role="alert"]')?.textContent).toContain('Choose an account type.')
    radios[1]?.click()
    document.querySelector<HTMLFormElement>('[role="dialog"] form')?.requestSubmit()
    await flushPromises()
    expect(f().values.value.accountType).toBe('Kind A')
    expect(w.findAll('.bg-chip').map((c) => c.text())).toEqual(['Account type: Kind A'])
    expect(filterInput(TRANSACTION_FILTERS, f().values.value, { today: TODAY })).toMatchObject({
      account_kind: 'Kind A',
    })
  })

  it('AccountFilter: "Any account" for the workspace while no account is set; a pick filters it with its sub-accounts, and the field gives way to the chip', async () => {
    vi.useFakeTimers()
    const { router, w } = await setup(`/w/${WS}/account-field?period=all`)
    const field = w.findComponent(AccountCombobox)
    expect(field.props()).toMatchObject({ ws: WS, modelValue: null, placeholder: 'Any account', use: 'filter' }) // S0245: a filter's field, parents offered
    field.vm.$emit('update:modelValue', 'Expenses:Food')
    await flushPromises()
    expect(f().values.value.account).toEqual({ name: 'Expenses:Food', match: 'subtree' })
    expect(w.findComponent(AccountCombobox).exists()).toBe(false)
    vi.advanceTimersByTime(SETTLE_MS)
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ period: 'all', account: 'Expenses:Food' })
    // the chip's × brings the field back
    await button(w, 'Remove filter: Account: Expenses:Food (and sub-accounts)').trigger('click')
    await flushPromises()
    expect(w.findComponent(AccountCombobox).exists()).toBe(true)
  })

  it('must not pass: "Account type" offered with no kinds (the plain bar gives none)', async () => {
    const { w } = await setup(`/w/${WS}/transactions?period=all`)
    await button(w, 'Filter').trigger('click')
    await flushPromises()
    const items = [...document.querySelectorAll('[role="dialog"] button')].map((b) => b.textContent.trim())
    expect(items).not.toContain('Account type')
  })
})

describe('the drill link (B.1.7)', () => {
  it('its query: the figure’s filters, All unless it gives a period, and the label; the page reads exactly that', () => {
    const q = drillQuery({ account: { name: 'Expenses:Home:Rent', match: 'subtree' } }, 'Spending · Rent')
    expect(q).toEqual({ period: 'all', account: 'Expenses:Home:Rent', from: 'Spending · Rent' })
    // must not pass: the page's default 90 days applied to a drill-down
    expect(q).not.toHaveProperty('dateFrom')
  })
  it('V-drill: a figure range with an open end or no bound selects exactly that, never today or 90 days', () => {
    const since = drillQuery(
      {
        account: { name: 'Assets:Bank', match: 'subtree' },
        period: { range: { from: parseCivilDate('2026-01-01'), to: null } },
      },
      'Net worth · Bank',
    )
    const ctx = { today: TODAY }
    expect(filterInput(TRANSACTION_FILTERS, readFilters(TRANSACTION_FILTERS, since, ctx).values, ctx)).toEqual({
      date_from: '2026-01-01',
      account: 'Assets:Bank',
      account_match: 'subtree',
    })
    const unbounded = drillQuery({ period: { range: { from: null, to: null } } }, 'Net worth')
    expect(readFilters(TRANSACTION_FILTERS, unbounded, ctx).values.period).toEqual({ preset: 'all' })
  })
  it('a press records the figure, then opens Transactions in the same workspace with the chip', async () => {
    const { router, w } = await setup(`/w/${WS}/dashboards`)
    const a = w.get('a')
    expect(a.attributes('href')).toBe(
      `/w/${WS}/transactions?from=Spending+%C2%B7+Rent&period=all&account=Expenses:Home:Rent`,
    )
    expect(a.attributes('tabindex')).toBe('0')
    await a.trigger('click', { button: 0 })
    await flushPromises()
    expect(recorded).toEqual(['drill-spending-rent'])
    expect(router.currentRoute.value.name).toBe('transactions')
    expect(router.currentRoute.value.params['ws']).toBe(WS)
    expect(w.findAll('.bg-chip').map((c) => c.text())).toEqual([
      'From: Spending · Rent',
      'Account: Expenses:Home:Rent (and sub-accounts)',
    ])
  })
  it('must not pass: a ⌘- or Ctrl-press (a new tab) is recorded or pushed here', async () => {
    const { router, w } = await setup(`/w/${WS}/dashboards`)
    await w.get('a').trigger('click', { button: 0, metaKey: true })
    await w.get('a').trigger('click', { button: 0, ctrlKey: true })
    await flushPromises()
    expect(recorded).toEqual([])
    expect(router.currentRoute.value.name).toBe('dashboards')
  })
})
