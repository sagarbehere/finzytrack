// The design gallery (S0170; design/specs/visual-language.md): one dev-only page that draws the visual language with
// the theme's tokens, for the owner's review in both themes. It shows the shell (sidebar, top bar, page header), the
// accounts table in the board's style (a multi-currency row, neutral balance links), the filters, badges, buttons,
// links and fields; `?theme=dark` and `?theme=light` force a theme for screenshots. Its absence from the production
// build is proved in galleryBuild.test.ts.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'

import { createErrorSink, installErrors } from '../../../src/app/errors'
import { provideTimeZone } from '../../../src/components/app/timeZone'
import GalleryPage from '../../../src/app/gallery/GalleryPage.vue'
import { LOADING_DELAY_MS } from '../../../src/components/app/timing'
import { dismissAllToasts, toastEntries } from '../../../src/components/app/useToasts'

// The gallery is mounted with the app's foundations (main.ts); its forms read the error sink.
function open(search = ''): VueWrapper {
  window.history.replaceState({}, '', `/dev/gallery${search}`)
  const plugin = (app: Parameters<typeof installErrors>[0]) => {
    installErrors(app, createErrorSink())
    provideTimeZone(app, () => 'UTC')
  }
  return mount(GalleryPage, { attachTo: document.body, global: { plugins: [plugin] } })
}

let wrapper: VueWrapper | undefined
afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  document.documentElement.classList.remove('dark')
})

describe('[S0170] the design gallery', () => {
  it('draws the shell: the main navigation, the top bar and the page header', () => {
    wrapper = open()
    const nav = wrapper.get('nav[aria-label="Main"]')
    const items = nav.findAll('a').map((a) => a.text())
    expect(items).toEqual([
      'Dashboards',
      'Import',
      'Transactions',
      'Accounts',
      'Budgets',
      'Investments',
      'AI Assistant',
    ]) // S0221 (S0220 verifier V5): Query left the sidebar (visual-language §5)
    expect(nav.get('a[aria-current="page"]').text()).toBe('Accounts')
    const header = wrapper.get('header')
    for (const label of ['Back', 'Forward', 'Notifications', 'Theme'])
      expect(header.find(`button[aria-label="${label}"]`).exists(), label).toBe(true)
    expect(header.find('input[type="search"][aria-label="Search everything"]').exists()).toBe(true)
    expect(wrapper.get('h1').text()).toBe('Accounts')
  })

  it('draws the table with sentence-case headers, one line per currency and neutral balance links', () => {
    wrapper = open()
    const table = wrapper.get('section[aria-label="Accounts"] table')
    expect(table.findAll('th').map((th) => th.text())).toEqual(['Account', 'Type', 'Currencies', 'Balance'])
    const rows = table.findAll('tbody tr')
    expect(rows.length).toBeGreaterThanOrEqual(9)
    const multi = rows.find((r) => r.findAll('td').at(-1)?.findAll('a').length === 2)
    expect(multi, 'a row with two currencies').toBeDefined()
    const links = multi?.findAll('td').at(-1)?.findAll('a') ?? []
    expect(links.map((a) => a.text().split(' ').at(-1))).toEqual(['INR', 'USD'])
    for (const a of links) {
      expect(a.classes()).toEqual(expect.arrayContaining(['decoration-dotted', 'decoration-link-underline']))
      expect(a.classes()).toContain('hover:text-primary')
    }
    expect(table.get('th:last-child').classes()).toContain('text-right')
    // A parent shows its chevron; a leaf none, in the same column (the coordinator's screenshot finding, S0170).
    const chevrons = (name: string) =>
      rows
        .find((r) => r.find('td').text() === name)
        ?.find('td')
        .findAll('svg').length ?? -1
    expect([chevrons('Assets'), chevrons('Investments'), chevrons('HDFC Savings'), chevrons('Chase Checking')]).toEqual(
      [1, 1, 0, 0],
    )
    // And which way it points (S0170 verifier round 2 V2-2): down on an open parent, right on a closed one.
    const icon = (name: string) =>
      rows
        .find((r) => r.find('td').text() === name)
        ?.find('td svg')
        .classes() ?? []
    expect(icon('Assets')).toContain('lucide-chevron-down')
    expect(icon('Investments')).toContain('lucide-chevron-right')
  })

  it('draws the filters: a segmented period, a filter field, a select and a toggle', () => {
    wrapper = open()
    const period = wrapper.get('[role="group"][aria-label="Period"]')
    const segments = period.findAll('button')
    expect(segments.map((b) => b.text())).toEqual(['All time', 'YTD', 'This month', 'More'])
    expect(segments.filter((b) => b.attributes('aria-pressed') === 'true').map((b) => b.text())).toEqual(['YTD'])
    expect(wrapper.find('input[type="search"][aria-label="Filter accounts"]').exists()).toBe(true)
    expect(
      wrapper
        .get('select')
        .findAll('option')
        .map((o) => o.text()),
    ).toEqual(['All', 'Assets', 'Liabilities', 'Equity', 'Income', 'Expenses'])
    const toggle = wrapper.get('[role="checkbox"]')
    const label = wrapper.get(`label[for="${toggle.attributes('id') ?? 'missing'}"]`)
    expect(label.text()).toBe('Show closed')
  })

  it('draws a badge per account type, every button kind, links and fields', () => {
    wrapper = open()
    const badges = wrapper
      .findAll('section[aria-labelledby="g-badges"] span')
      .map((b) => `${b.text()} ${b.classes().find((c) => c.startsWith('bg-badge-')) ?? 'no tone'}`)
    expect(badges).toEqual([
      'Assets bg-badge-assets',
      'Liabilities bg-badge-liabilities',
      'Equity bg-badge-equity',
      'Income bg-badge-income',
      'Expenses bg-badge-expenses',
    ])
    const variants = wrapper.findAll('button[data-slot="button"]').map((b) => b.attributes('data-variant'))
    for (const v of ['default', 'secondary', 'outline', 'ghost', 'link', 'destructive']) expect(variants).toContain(v)
    const invalid = wrapper.get('input[aria-invalid="true"]')
    const error = wrapper.get(`#${invalid.attributes('aria-describedby') ?? 'missing'}`)
    expect(error.classes()).toContain('text-destructive')
    expect(wrapper.find('a.text-primary').exists()).toBe(true)
  })

  it.each([
    ['?theme=dark', true],
    ['?theme=light', false],
  ])('forces the theme with %s', (search, dark) => {
    document.documentElement.classList.toggle('dark', !dark)
    wrapper = open(search)
    expect(document.documentElement.classList.contains('dark')).toBe(dark)
  })

  it('leaves the theme to the pre-paint script without a parameter', () => {
    document.documentElement.classList.add('dark')
    wrapper = open()
    expect(document.documentElement.classList.contains('dark')).toBe(true)
  })

  it('links to each theme, so a reviewer can switch', () => {
    wrapper = open()
    const hrefs = wrapper.findAll('a').map((a) => a.attributes('href'))
    expect(hrefs).toEqual(expect.arrayContaining(['?theme=light', '?theme=dark']))
  })

  // S0197: the dialogs section, for the owner's review of the new states in both themes.
  it('opens a destructive and a neutral question and a form dialog whose close asks once it is changed', async () => {
    wrapper = open()
    // the gallery's Buttons section has its own Cancel: a label is looked up in the open dialog first
    const press = async (label: string) => {
      const scope = document.querySelector('[role="alertdialog"]') ?? document.querySelector('[role="dialog"]')
      const inScope = [...(scope?.querySelectorAll('button') ?? [])].find((x) => x.textContent.trim() === label)
      const b = inScope ?? [...document.querySelectorAll('button')].find((x) => x.textContent.trim() === label)
      if (!b) throw new Error(`no button ${label}`)
      b.click()
      await flushPromises()
    }
    const question = () => document.querySelector('[role="alertdialog"]')
    const status = () => wrapper?.get('#g-dialogs').element.parentElement?.querySelector('[role="status"]')?.textContent

    await press('Delete 3 transactions…')
    expect(question()?.textContent).toContain('Delete 3 transactions?')
    await press('Cancel')
    expect(status()).toBe('Answer: Cancel.')

    await press('Mark as checked…')
    expect(question()?.textContent).toContain('Mark 2 transactions as checked?')
    await press('Mark as checked')
    expect(status()).toBe('Answer: Mark as checked.')

    await press('Edit budget…')
    const field = document.querySelector<HTMLInputElement>('#g-budget-amount')
    if (!field) throw new Error('no field')
    field.value = '13,000.00'
    field.dispatchEvent(new Event('input'))
    await flushPromises()
    await press('Cancel')
    expect(question()?.textContent).toContain('Discard unsaved changes?')
    await press('Discard')
    expect(document.querySelector('[role="dialog"]')).toBeNull()
  })

  // S0198: the toasts section, for the owner's review of the states the toasts canvas shows, in both themes.
  // S0200 (ADR-0023; the owner's F5c of 2026-12-01: "INR must be grouped in lakhs and crores, USD in million"): the
  // gallery's figures follow the currency's grouping. INR: the last three digits, then pairs; USD: groups of three.
  it('groups each balance by its currency: INR in lakhs and crores, USD in thousands and millions', () => {
    wrapper = open()
    const balances = wrapper.findAll('section[aria-label="Accounts"] tbody td:last-child a').map((a) => a.text())
    const inr = /^[−-]?(\d{1,2}(,\d{2})*,\d{3}|\d{1,3})\.\d{2} INR$/
    const usd = /^[−-]?\d{1,3}(,\d{3})*\.\d{2} USD$/
    expect(balances.filter((b) => b.endsWith('USD')).length).toBeGreaterThan(3)
    expect('12,34.00 INR').not.toMatch(inr) // a grouped number ends in a group of three
    expect('123,456.00 INR').not.toMatch(inr) // thousands grouping is not INR's
    expect('1,23,456.00 INR').toMatch(inr)
    expect('10,78,850.40 USD').not.toMatch(usd)
    for (const b of balances) expect(b, b).toMatch(b.endsWith('INR') ? inr : usd)
  })

  it('draws the forms canvas: tabs, a labelled form with help and the optional mark, and its error after Save', async () => {
    wrapper = open()
    const section = wrapper.get('section[aria-labelledby="g-forms"]')
    expect(section.findAll('[role="tab"]').map((t) => t.text())).toEqual(['Prices', 'Statement', 'Setup & metadata'])
    const labels = section.findAll('[role="tabpanel"] label').map((l) => l.text().replace(/\s+/g, ' ').trim())
    expect(labels.slice(0, 5)).toEqual(['Commodity', 'Date', 'Price', 'Currency', 'Note (optional)'])
    expect(section.text()).toContain('The day of the price. Not after today.')
    const date = section.get('[role="tabpanel"] input[placeholder="YYYY-MM-DD"]')
    expect((date.element as HTMLInputElement).value).toBe('2026-12-05')
    await section.get('[role="tabpanel"] form').trigger('submit')
    await flushPromises()
    expect(document.activeElement).toBe(date.element)
    expect(section.text()).toContain('A price cannot be dated after today.')
    expect(date.attributes('aria-invalid')).toBe('true')
  })

  it('opens the form from a holding: Commodity read-only, Currency disabled with its reason (F7a)', async () => {
    wrapper = open()
    const b = [...document.querySelectorAll('button')].find((x) => x.textContent.trim() === 'Add price from a holding…')
    b?.click()
    await flushPromises()
    const dialog = document.querySelector('[role="dialog"]')
    const inputs = [...(dialog?.querySelectorAll('input') ?? [])]
    expect(inputs[0]?.readOnly).toBe(true)
    expect(inputs[3]?.disabled).toBe(true)
    expect(dialog?.textContent).toContain('Chosen by the commodity.')
  })

  it('puts the icon buttons that test clipping in a clipping card, a scrolling card and a scrolling dialog', () => {
    wrapper = open()
    const section = wrapper.get('section[aria-labelledby="g-tips"]')
    expect(section.find('#g-clipping-card button[aria-label="Copy price"]').exists()).toBe(true)
    expect(section.find('#g-scrolling-card button[aria-label="Copy row"]').exists()).toBe(true)
    expect(section.text()).toContain('Price history…')
  })

  it('raises each toast state: info, success, error, an action, a repeat, five at once, and one over a dialog', async () => {
    wrapper = open()
    const press = async (label: string) => {
      const b = [...document.querySelectorAll('button')].find((x) => x.textContent.trim() === label)
      if (!b) throw new Error(`no button ${label}`)
      b.click()
      await flushPromises()
    }
    const shown = () => toastEntries.value.map((t) => `${t.tone}:${t.title}:${String(t.count)}`)
    expect(wrapper.find('section[aria-labelledby="g-toasts"]').exists()).toBe(true)
    await press('Info')
    await press('Success')
    await press('Error')
    await press('With an action')
    expect(shown()).toEqual([
      'error:Could not load the accounts:1',
      'error:The ledger engine stopped:1',
      'success:Prices updated:1',
      'info:Diagnostics copied:1',
    ])
    expect(toastEntries.value[0]?.action?.label).toBe('Try again')
    dismissAllToasts()
    await press('Repeat')
    await press('Repeat')
    await press('Repeat')
    expect(shown()).toEqual(['error:Could not load the accounts:3'])
    dismissAllToasts()
    await press('Five at once')
    expect(toastEntries.value).toHaveLength(5)
    dismissAllToasts()
    await press('Over a dialog…')
    expect(document.querySelector('[role="dialog"]')).not.toBeNull()
    await new Promise((r) => setTimeout(r, 400))
    await flushPromises()
    expect(shown()).toEqual(['error:Could not save the budget:1'])
    dismissAllToasts()
  })
})

describe("[S0202] [CAP-UI-UNSAVED-GUARD] the gallery's unsaved changes", () => {
  it('asks before a tab switch and each leave once the note is changed, and shows the lost-edits notice', async () => {
    wrapper = open()
    const section = wrapper.get('section[aria-labelledby="g-guards"]')
    expect(section.text()).toContain('Unsaved changes in Home Books were lost.')
    expect(section.text()).toContain('The window was closed or reloaded before they were saved.')
    const status = () => section.get('[role="status"]').text()
    await section
      .findAll('button')
      .find((b) => b.text() === 'Open Budgets')
      ?.trigger('click')
    await flushPromises()
    expect(document.querySelector('[role="alertdialog"]')).toBeNull() // nothing changed yet
    expect(status()).toBe('Left for Budgets.')
    await section.get('[role="tabpanel"] input').setValue('Expenses:Food')
    for (const press of ['Switch to Business', 'General']) {
      const target = section.findAll('button').find((b) => b.text() === press)
      await target?.trigger('click')
      await flushPromises()
      expect(document.querySelector('[role="alertdialog"]')?.textContent).toContain('Discard unsaved changes?')
      const cancel = [...document.querySelectorAll<HTMLElement>('[role="alertdialog"] button')].find(
        (b) => b.textContent.trim() === 'Cancel',
      )
      cancel?.click()
      await flushPromises()
    }
    expect(status()).toBe('Stayed: the edits are kept.')
    expect((section.get('[role="tabpanel"] input').element as HTMLInputElement).value).toBe('Expenses:Food')
  })
})

describe('[L9-14] [BL-0352] the gallery draws the loading, empty and error states (S0203)', () => {
  it('has the states the owner picked, each on a small Accounts page, and the error dialog buttons', async () => {
    wrapper = open()
    await flushPromises()
    const section = wrapper.get('section[aria-labelledby="g-states"]')
    const labels = section.findAll('section > p.uppercase').map((p) => p.text())
    expect(labels).toEqual([
      'Loading',
      'Updating',
      'Empty',
      'First read failed',
      'Update failed',
      'Update failed, no Try again',
      'Error dialog',
    ])
    expect(section.text()).toContain('No accounts match this filter.')
    expect(section.text()).toContain('The ledger engine stopped while working on this.')
    expect(section.text()).toContain('Your ledger files are safe.')
    expect(section.text()).toContain('Could not update the accounts. Showing what was read at')
    await new Promise((done) => setTimeout(done, LOADING_DELAY_MS + 50)) // the bar shows after the one delay (E2a)
    expect(section.find('[role="progressbar"]').attributes('aria-label')).toBe('Updating the accounts')
    expect(section.text()).not.toContain('The ledger could not be read.') // the text specimen gave way to the parts
  })
})
