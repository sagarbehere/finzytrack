// [CAP-ACCT-TREE] [CAP-ACCT-FILTERS] [CAP-ACCT-PERIOD-BAL] [CAP-ACCT-DRILL] [INV-02] The Accounts page against the
// invented server (S0329; A-accounts.md Part A §1 "The Accounts page", "States", Flow 1; boards 1 and 11): the real API
// layer, QueryClient and version tracker run; only the sidecar is invented (`app/gallery/accountsServer.ts`, board 1's
// household). Each state shows its own words: the header line and its help, the tree and its cells (Bank's
// "incl. 5.00 EUR on Bank itself, 12.40 EUR in 1 closed account", Checking's pending part, Brokerage's "+2 more", the
// paperclip), "Show closed accounts (N)", the search and its three empty states, balances that fail alone, the list's
// error, Enter's drill. Must not pass: a read's error shown as a toast; the tree lost when only the balances fail; a
// closed account drawn while hidden.
import { useQueryClient, type QueryClient } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, type App } from 'vue'
import { createMemoryHistory, createRouter, RouterView, type Router } from 'vue-router'

import { createAccountsServer, type AccountsServer } from '../../../../src/app/gallery/accountsServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import { installFoundations } from '../../../../src/app/install'
import { installPlatform } from '../../../../src/app/shell/platform'
import { provideToday } from '../../../../src/components/app/filters/today'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import { LOADING_DELAY_MS } from '../../../../src/components/app/timing'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { parseCivilDate, type CivilDate } from '../../../../src/domain/brands'
import { readFilters } from '../../../../src/domain/filters'
import { AccountsPage } from '../../../../src/features/accounts'
import { activityFilters } from '../../../../src/features/activity/activityFilters'

const WS = HARNESS_WORKSPACE
const MINUS = '−'
const FIXED_DAY = parseCivilDate('2027-02-03') as CivilDate
/** The verb the marker's words use, kept out of `fails:` literals (the switched-off-test check reads those as a vitest option). */
const FAILS = 'fails'

// happy-dom lays nothing out: the table's region is 600 px high and 1000 px wide, each block 44 px per row
const sizes = ['clientHeight', 'clientWidth', 'offsetHeight', 'offsetWidth'] as const
const saved = sizes.map((p) => Object.getOwnPropertyDescriptor(HTMLElement.prototype, p))
beforeAll(() => {
  const region = (el: HTMLElement) => el.getAttribute('role') === 'region'
  const def = (p: (typeof sizes)[number], get: (el: HTMLElement) => number) => {
    Object.defineProperty(HTMLElement.prototype, p, {
      configurable: true,
      get(this: HTMLElement) {
        return get(this)
      },
    })
  }
  def('clientHeight', (el) => (region(el) ? 2000 : 0))
  def('clientWidth', (el) => (region(el) ? 1000 : 0))
  def('offsetWidth', (el) => (region(el) ? 1000 : 0))
  def('offsetHeight', (el) =>
    el.tagName === 'TBODY' ? el.querySelectorAll('tr').length * 44 : el.tagName === 'THEAD' ? 40 : 0,
  )
})
afterAll(() => {
  sizes.forEach((p, i) => {
    const d = saved[i]
    if (d) Object.defineProperty(HTMLElement.prototype, p, d)
  })
})

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  dismissAllToasts()
  localStorage.clear()
})

interface Mounted {
  w: VueWrapper
  server: AccountsServer
  router: Router
  client: () => QueryClient
}

/** `today`: the page's day; the system's by default. */
async function page(server: AccountsServer, path = `/w/${WS}/accounts`, today?: CivilDate): Promise<Mounted> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/w/:ws/accounts', name: 'accounts', component: AccountsPage },
      { path: '/w/:ws/transactions', name: 'transactions', component: { render: () => h('h1', 'Transactions') } },
      { path: '/w/:ws/activity', name: 'activity', component: { render: () => h('h1', 'Activity') } },
    ],
  })
  let qc: QueryClient | null = null
  const Root = defineComponent({
    setup() {
      qc = useQueryClient()
      provideTablePort({ apple: true })
      return () => h(TooltipProvider, null, () => [h('main', [h(RouterView)])])
    },
  })
  await router.push(path)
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
            if (today !== undefined) provideToday(app, () => today)
            installPlatform(app, { apple: true })
          },
        },
        router,
      ],
    },
  })
  mounted.push(w)
  await settle()
  const client = () => {
    if (qc === null) throw new Error('no client')
    return qc
  }
  return { w, server, router, client }
}

/** Past the filters' pause (`SETTLE_MS`, 150 ms), when the URL follows a change. */
const settleUrl = async () => {
  await new Promise((r) => setTimeout(r, 200))
  await settle()
}
const settle = async () => {
  for (let i = 0; i < 8; i += 1) {
    await flushPromises()
    await new Promise((r) => setTimeout(r, 0))
  }
  await nextTick()
}
const text = (w: VueWrapper) => w.text().replace(/\s+/g, ' ')
/** The drawn rows' names, as the Account cell shows them. */
const rowsOf = (w: VueWrapper) => w.findAll('tbody tr[aria-level]').map((r) => r.find('.ft-account span').text())
const rowNamed = (w: VueWrapper, segment: string) =>
  w.findAll('tbody tr[aria-level]').find((r) => r.find('.ft-account span').text() === segment)

describe('[CAP-ACCT-TREE] the page and its tree (board 1)', () => {
  it('draws the header line, the roots in the kinds’ order expanded one level, and each cell’s words', async () => {
    const { w, server } = await page(createAccountsServer(), undefined, FIXED_DAY)
    expect(text(w)).toContain('Your accounts and their balances.')
    // the balances of this year stand at today (a fixed day: the system's made the test fail outside December)
    expect(server.lastBalances()).toMatchObject({ as_of: '2027-02-03' })
    expect(text(w)).toContain('Balances at the end of 2027-02-03 · Income and expenses from 2027-01-01 to')
    const levels = w.findAll('tbody tr[aria-level]').map((r) => r.attributes('aria-level'))
    expect(new Set(levels)).toEqual(new Set(['1', '2']))
    const first = rowsOf(w)
    expect(first.filter((s) => ['Assets', 'Liabilities', 'Equity', 'Income', 'Expenses'].includes(s))).toEqual([
      'Assets',
      'Liabilities',
      'Equity',
      'Income',
      'Expenses',
    ])
    const bank = rowNamed(w, 'Bank')
    expect(bank?.text()).toContain('16,852.40 EUR')
    expect(bank?.text()).toContain('incl. 5.00 EUR on Bank itself, 12.40 EUR in 1 closed account')
    const brokerage = rowNamed(w, 'Brokerage')
    expect(brokerage?.text()).toContain('40.00 USD')
    expect(brokerage?.text()).toContain('25 VOO')
    expect(brokerage?.text()).toContain('+2 more')
    const india = rowNamed(w, 'India')
    expect(india?.text()).toContain('22,93,687.30 INR')
    expect(text(w)).not.toContain('OldSavings')
  })

  it('shows Checking’s pending part and paperclip once its branch is open', async () => {
    const { w } = await page(createAccountsServer())
    await w.find('tbody tr[aria-level] .ft-tree-toggle').trigger('click') // Assets: closed by its chevron…
    await settle()
    // …and opened again; then Bank opened by → on its row
    await w.find('tbody tr[aria-level] .ft-tree-toggle').trigger('click')
    await settle()
    const bank = rowNamed(w, 'Bank')
    await bank?.find('.ft-tree-toggle').trigger('click')
    await settle()
    const checking = rowNamed(w, 'Checking')
    expect(checking?.text()).toContain(`6,835.00 EUR · incl. ${MINUS}45.00 EUR pending`)
    expect(checking?.text()).toContain('2 documents')
  })

  it('opens the help on a press: why the totals do not add to zero (Q22), never on hover', async () => {
    const { w } = await page(createAccountsServer())
    const help = w.find('button[aria-label="About these balances"]')
    await help.trigger('mouseenter')
    await settle()
    expect(document.body.textContent).not.toContain('The totals do not add to zero')
    await help.trigger('click')
    await settle()
    expect(document.body.textContent).toContain('The totals do not add to zero')
  })

  it('opens the "incl." list on a press: the own postings, the closed account with its date, Show closed', async () => {
    const { w, router } = await page(createAccountsServer())
    await rowNamed(w, 'Bank')?.find('.ft-incl').trigger('click')
    await settle()
    const body = document.body.textContent.replace(/\s+/g, ' ')
    expect(body).toContain('Counted in Bank but not on its rows')
    expect(body).toContain('Posted on Bank itself')
    expect(body).toContain('Assets:Bank:OldSavings · closed 2025-06-30')
    const show = [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === 'Show closed accounts')
    show?.click()
    await settleUrl()
    expect(router.currentRoute.value.query['closed']).toBe('shown')
  })
})

describe('[INV-33] [INV-18] the "incl." words by keyboard and in the row’s name (S0329 fix round 1, V2, V6)', () => {
  /** Press a key on the tree's active cell. */
  const press = async (w: VueWrapper, init: KeyboardEventInit) => {
    await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', init)
    await settle()
  }
  const ALT_I = { key: 'ˆ', code: 'KeyI', altKey: true }

  it('the row’s accessible name carries its balance and the "incl." words', async () => {
    const { w } = await page(createAccountsServer())
    // S0337: collapsed, Bank also says what fails under it (its marker, "Check fails · Checking")
    expect(rowNamed(w, 'Bank')?.attributes('aria-label')).toBe(
      `Assets:Bank, 16,852.40 EUR (incl. ${MINUS}45.00 EUR pending), incl. 5.00 EUR on Bank itself, 12.40 EUR in 1 closed account, Check fails · Checking: A check fails on Assets:Bank:Checking.`,
    )
    expect(rowNamed(w, 'Cash')?.attributes('aria-label')).toBe('Assets:Cash, 50.00 EUR')
  })

  it('a closed row’s accessible name says it is closed, with its date (S0329 r2, V2-2 M1)', async () => {
    const { w } = await page(createAccountsServer(), `/w/${WS}/accounts?closed=shown`)
    await rowNamed(w, 'Bank')?.find('.ft-tree-toggle').trigger('click')
    await settle()
    expect(rowNamed(w, 'OldSavings')?.attributes('aria-label')).toBe(
      'Assets:Bank:OldSavings, closed 2025-06-30, 12.40 EUR',
    )
  })

  it('an open list closes when its row’s words leave, and does not come back with them (S0329 r2, V2-2 M2)', async () => {
    // the ledger changes under an open list (another window saves): a re-read where Bank holds nothing beyond its rows
    const inner = createAccountsServer()
    let plain = false
    const respond = async (req: Request): Promise<Response> => {
      const res = await (inner.respond as unknown as (r: Request) => Promise<Response>)(req)
      if (!plain || !req.url.includes('accounts.balances')) return res
      const body = (await res.json()) as { data: { items: Record<string, unknown>[] } }
      body.data.items = body.data.items.map((i) => ({
        ...i,
        in_closed: null,
        commodities: (i['commodities'] as Record<string, unknown>[]).map((c) => ({ ...c, own_units: null })),
      }))
      return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }
    const { w, client } = await page({ ...inner, respond: respond as unknown as typeof globalThis.fetch })
    const reread = async () => {
      await client().invalidateQueries({ queryKey: ['ws', WS] })
      await settle()
      await settle()
    }
    const listOpen = () => document.body.textContent.includes('Counted in Bank but not on its rows')
    await rowNamed(w, 'Bank')?.find('[role="gridcell"]').trigger('click')
    await settle()
    await press(w, ALT_I)
    expect(listOpen()).toBe(true)
    plain = true
    await reread() // the words leave, and the list with them
    expect(rowNamed(w, 'Bank')?.find('.ft-incl').exists()).toBe(false)
    expect(listOpen()).toBe(false)
    plain = false
    await reread() // the words come back; the list stays shut
    expect(rowNamed(w, 'Bank')?.find('.ft-incl').exists()).toBe(true)
    expect(listOpen()).toBe(false)
  })

  it('⌥I on a row opens its "incl." list; on a row with no words it opens nothing', async () => {
    const { w } = await page(createAccountsServer())
    await rowNamed(w, 'Cash')?.find('[role="gridcell"]').trigger('click')
    await settle()
    await press(w, ALT_I)
    expect(document.body.textContent).not.toContain('but not on its rows')
    await rowNamed(w, 'Bank')?.find('[role="gridcell"]').trigger('click')
    await settle()
    await press(w, ALT_I)
    const body = document.body.textContent.replace(/\s+/g, ' ')
    expect(body).toContain('Counted in Bank but not on its rows')
    expect(body).toContain('Assets:Bank:OldSavings · closed 2025-06-30')
  })

  it('the words show they can be pressed without a hover: underlined at rest, with their key named', async () => {
    const { w } = await page(createAccountsServer())
    const words = rowNamed(w, 'Bank')?.find('.ft-incl')
    expect(words?.classes()).toContain('underline')
    expect(words?.attributes('aria-keyshortcuts')).toBe('Alt+I')
  })
})

describe('[CAP-ACCT-FILTERS] "Show closed accounts" and the search (MR2-6, MR3-1, MR3-11)', () => {
  it('counts the closed accounts and shows them with their date; the note leaves (they are rows now)', async () => {
    const { w, router } = await page(createAccountsServer(), `/w/${WS}/accounts?closed=shown`)
    expect(text(w)).toContain('Show closed accounts (1)')
    await rowNamed(w, 'Bank')?.find('.ft-tree-toggle').trigger('click')
    await settle()
    expect(rowNamed(w, 'OldSavings')?.text()).toContain('Closed 2025-06-30')
    expect(rowNamed(w, 'Bank')?.text()).toContain('incl. 5.00 EUR on Bank itself')
    expect(rowNamed(w, 'Bank')?.text()).not.toContain('closed account')
    expect(router.currentRoute.value.query['closed']).toBe('shown')
  })

  it('a search draws the matches with their ancestors, found by a bank id too', async () => {
    const { w } = await page(createAccountsServer(), `/w/${WS}/accounts?search=de12`)
    expect(rowsOf(w)).toEqual(['Assets', 'Bank', 'Checking'])
  })

  it('a search that finds only a hidden closed account says so, and "Show it" shows it', async () => {
    const { w, router } = await page(createAccountsServer(), `/w/${WS}/accounts?search=oldsav`)
    expect(text(w)).toContain('No open account matches.')
    expect(text(w)).toContain('1 closed account does.')
    const show = w.findAll('button').find((b) => b.text() === 'Show it')
    await show?.trigger('click')
    await settleUrl()
    expect(router.currentRoute.value.query['closed']).toBe('shown')
    expect(rowsOf(w)).toEqual(['Assets', 'Bank', 'OldSavings'])
  })

  it('a search that finds nothing says so with Clear, which empties it', async () => {
    const { w, router } = await page(createAccountsServer(), `/w/${WS}/accounts?search=zzz`)
    expect(text(w)).toContain('No accounts match.')
    await w
      .findAll('button')
      .find((b) => b.text() === 'Clear')
      ?.trigger('click')
    await settleUrl()
    expect(router.currentRoute.value.query['search']).toBeUndefined()
    expect(rowsOf(w).length).toBeGreaterThan(5)
  })

  it('says a closed sum of zero as accounts still holding money (S0324 RT F4)', async () => {
    const { w } = await page(createAccountsServer({ case: 'zero' }))
    // Card's own part is its figure (its two closed accounts cancel out): both are said
    expect(rowNamed(w, 'Card')?.text()).toContain(
      `incl. ${MINUS}1,212.65 EUR on Card itself, 2 closed accounts still holding money`,
    )
    expect(rowNamed(w, 'Card')?.text()).not.toContain('0.00 EUR in')
  })
})

describe('[CAP-ACCT-TREE] the states (board 11)', () => {
  it('balances that fail alone keep the tree and say so with Try again; no toast', async () => {
    const server = createAccountsServer()
    server.failBalances(4)
    const { w } = await page(server)
    expect(text(w)).toContain('Could not read the balances.')
    expect(rowNamed(w, 'Bank')).toBeDefined()
    expect(rowNamed(w, 'Bank')?.text()).not.toContain('EUR')
    expect(toastEntries.value).toEqual([])
    server.failBalances(0)
    await w
      .findAll('button')
      .find((b) => b.text() === 'Try again')
      ?.trigger('click')
    await settle()
    expect(text(w)).not.toContain('Could not read the balances.')
    expect(rowNamed(w, 'Bank')?.text()).toContain('16,852.40 EUR')
  })

  it('the list failing is the page’s error with Try again, never a toast', async () => {
    const server = createAccountsServer()
    server.failList(4)
    const { w } = await page(server)
    expect(text(w)).toContain("Finzytrack could not read this workspace's data just now.")
    expect(toastEntries.value).toEqual([])
  })

  // @regression-guard (S0329 fix round 1, V3): the shared strip (QueryState, E6a) was built; this pins it on Accounts
  it('a re-read that fails keeps the rows under the strip with the time read; never a toast (V3)', async () => {
    const server = createAccountsServer()
    const { w, client } = await page(server)
    server.failList(4)
    // ⌘R's path: the ledger queries on screen read again
    await client().invalidateQueries({ queryKey: ['ws', WS] })
    await settle()
    await settle()
    expect(text(w)).toMatch(/Could not update the accounts\. Showing what was read at \d{1,2}:\d{2}/)
    expect(rowNamed(w, 'Bank')?.text()).toContain('16,852.40 EUR')
    expect(toastEntries.value).toEqual([])
  })

  it('an empty ledger says so', async () => {
    const { w } = await page(createAccountsServer({ case: 'empty' }))
    expect(text(w)).toContain('No accounts yet.')
  })
})

describe('[CAP-ACCT-DRILL] Enter shows the row’s transactions (Flow 1)', () => {
  it('a balance: the account and its sub-accounts up to the as-of day', async () => {
    const { w, router } = await page(createAccountsServer())
    const liabilities = rowNamed(w, 'Liabilities')
    await liabilities?.find('[role="gridcell"]').trigger('click')
    await settle()
    await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key: 'Enter' })
    await settle()
    const q = router.currentRoute.value
    expect(q.name).toBe('transactions')
    expect(q.query['account']).toBe('Liabilities')
    expect(q.query['dateFrom']).toBeUndefined()
    expect(q.query['dateTo']).toMatch(/^\d{4}-\d{2}-\d{2}$/)
    expect(q.query['from']).toBe('Accounts')
  })
  it('a total over the period: the period’s transactions', async () => {
    const { w, router } = await page(createAccountsServer())
    await rowNamed(w, 'Expenses')?.find('[role="gridcell"]').trigger('click')
    await settle()
    await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key: 'Enter' })
    await settle()
    expect(router.currentRoute.value.query['dateFrom']).toMatch(/^\d{4}-01-01$/)
  })
})

describe('[CAP-RECON-THROUGH] [INV-33] [INV-18] the reconciliation marker (S0337, A-accounts UI1b; board 1)', () => {
  const press = async (w: VueWrapper, init: KeyboardEventInit) => {
    await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', init)
    await settle()
  }
  /** A pointer press on a row: a pointerdown, then the click (the table's selection). */
  const pointTo = async (w: VueWrapper, segment: string) => {
    const cell = rowNamed(w, segment)?.find('[role="gridcell"]')
    cell?.element.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    await cell?.trigger('click')
    await settle()
  }
  const expand = async (w: VueWrapper, segment: string) => {
    await rowNamed(w, segment)?.find('.ft-tree-toggle').trigger('click')
    await settle()
  }
  const markerOf = (w: VueWrapper, segment: string) => rowNamed(w, segment)?.find('.ft-marker')
  const body = () => document.body.textContent.replace(/\s+/g, ' ')
  const detail = () => document.querySelector('.ft-marker-detail')?.textContent.replace(/\s+/g, ' ') ?? null
  const ALT = (key: string, code: string) => ({ key, code, altKey: true })

  it('each Assets and Liabilities row with a check or bank ids carries its marker; others none; read at the period’s end', async () => {
    const { w, server } = await page(createAccountsServer())
    expect(server.lastMarks()?.['as_of']).toBe(server.lastBalances()?.['as_of'])
    await expand(w, 'Bank')
    await expand(w, 'India')
    expect(markerOf(w, 'Checking')?.attributes('aria-label')).toBe('Check fails')
    expect(markerOf(w, 'Checking')?.text()).toBe('Check fails')
    expect(markerOf(w, 'Brokerage')?.attributes('aria-label')).toBe('Not reconciled yet')
    expect(markerOf(w, 'Brokerage')?.text()).toBe('') // ✓ and ○ are an icon alone (calm rows stay quiet)
    expect(markerOf(w, 'FD')?.attributes('aria-label')).toBe('Not reconciled yet')
    expect(markerOf(w, 'Card')?.attributes('aria-label')).toBe('Reconciled')
    const savings = w.findAll('tbody tr[aria-level]').filter((r) => r.find('.ft-account span').text() === 'Savings')
    expect(savings.map((r) => r.find('.ft-marker').attributes('aria-label'))).toEqual(['Reconciled', 'Reconciled'])
    for (const none of ['Assets', 'Bank', 'Cash', 'Liabilities', 'Equity', 'Adjustments', 'Income', 'Expenses'])
      expect(markerOf(w, none)?.exists() ?? false, none).toBe(false)
  })

  it('a collapsed parent says what fails under it, never a calm state; expanded, it shows its own (none)', async () => {
    const { w } = await page(createAccountsServer())
    expect(markerOf(w, 'Bank')?.text()).toBe('Check fails · Checking')
    expect(markerOf(w, 'India')?.exists() ?? false).toBe(false) // ✓ and ○ under it: nothing on the collapsed row
    await expand(w, 'Bank')
    expect(markerOf(w, 'Bank')?.exists() ?? false).toBe(false)
  })

  it('a press on the marker opens its detail (and does not open the row); a hover opens nothing', async () => {
    const { w, router } = await page(createAccountsServer())
    await expand(w, 'Bank')
    await markerOf(w, 'Checking')?.trigger('mouseenter')
    await settle()
    expect(detail()).toBeNull()
    await markerOf(w, 'Checking')?.trigger('click')
    await settle()
    expect(detail()).toContain(
      `The check at the end of 2026-11-30 ${FAILS}: to agree, your ledger needs +157.00 EUR. Last agreed at the end of 2026-10-31.`,
    )
    expect(router.currentRoute.value.name).toBe('accounts')
    expect(document.querySelector('.ft-marker-detail')?.getAttribute('role')).toBe('dialog')
    await markerOf(w, 'Card')?.trigger('click')
    await settle()
    expect(detail()).toContain('Reconciled through 2026-11-30 · 4 not yet checked since')
    expect(detail()).not.toMatch(/\d transactions? since/)
    await markerOf(w, 'Brokerage')?.trigger('click')
    await settle()
    expect(detail()).toContain('USD: reconciled through 2026-11-30 · 0 not yet checked since')
    expect(detail()).toContain('VTI: no check')
    expect(detail()).toContain('ZEN-MULTIASSET-G: no check')
  })

  it('keyboard focus on a marked row shows its detail; a pointer press on the row does not', async () => {
    const { w } = await page(createAccountsServer())
    await pointTo(w, 'Card')
    expect(detail()).toBeNull()
    await pointTo(w, 'Liabilities')
    await press(w, { key: 'ArrowDown' })
    expect(detail()).toContain('Reconciled through 2026-11-30 · 4 not yet checked since')
    expect(document.activeElement?.closest('tr')?.getAttribute('aria-label')).toMatch(/^Liabilities:Card, /)
    // no dialog: the shell's keys (?, ⌘1-⌘8) still work while it shows (an open dialog holds them)
    expect(document.querySelector('[role="dialog"]')).toBeNull()
    await press(w, { key: 'ArrowDown' }) // Equity: no marker, the detail goes
    expect(detail()).toBeNull()
  })

  it('Esc closes a pressed detail and gives focus back to the row, which does not show it again', async () => {
    const { w } = await page(createAccountsServer())
    await expand(w, 'Bank')
    const m = markerOf(w, 'Checking')
    m?.element.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    await m?.trigger('click')
    await settle()
    expect(detail()).toContain('fails')
    document.activeElement?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await settle()
    expect(detail()).toBeNull()
    // the row takes focus back (the browsers' flow checks where focus lands); it does not show the detail again
    rowNamed(w, 'Checking')
      ?.find('[role="gridcell"]')
      .element.dispatchEvent(new FocusEvent('focusin', { bubbles: true }))
    await settle()
    expect(detail()).toBeNull()
  })

  it('the row’s accessible name carries the marker’s words', async () => {
    const { w } = await page(createAccountsServer())
    expect(rowNamed(w, 'Card')?.attributes('aria-label')).toBe(
      `Liabilities:Card, ${MINUS}1,212.65 EUR, Reconciled: Reconciled through 2026-11-30 · 4 not yet checked since`,
    )
  })

  it('⌥J opens Bank and goes to Checking, showing its detail; again: no other account needs you', async () => {
    const { w } = await page(createAccountsServer())
    await pointTo(w, 'Assets')
    await press(w, ALT('∆', 'KeyJ'))
    await settle()
    expect(rowNamed(w, 'Checking')).toBeDefined()
    expect(document.activeElement?.closest('tr')?.getAttribute('aria-label')).toMatch(/^Assets:Bank:Checking, /)
    expect(detail()).toContain('The check at the end of 2026-11-30 fails')
    await press(w, ALT('∆', 'KeyJ'))
    expect(toastEntries.value.map((t) => t.title)).toContain('No other account needs you.')
    // Esc closes the detail, and focus back on the row does not show it again
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await settle()
    expect(detail()).toBeNull()
  })

  it('the ⋯ menu offers Show Transactions, Details and Show Activity; ⌥H shows Activity for the account and its sub-accounts', async () => {
    const { w, router } = await page(createAccountsServer())
    await pointTo(w, 'Card')
    await press(w, { key: 'F10', shiftKey: true })
    const items = [...document.querySelectorAll('[role="menuitem"]')].map((i) => i.textContent.replace(/\s+/g, ' '))
    expect(items.map((i) => i.replace(/[⌥⌘].*$|Enter$/, '').trim())).toEqual([
      'Show Transactions',
      'Details', // S2007
      'Show Activity',
    ])
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await settle()
    await pointTo(w, 'Card')
    await press(w, ALT('˙', 'KeyH'))
    const q = router.currentRoute.value
    expect(q.name).toBe('activity')
    const read = readFilters(activityFilters('UTC'), q.query as Record<string, string>, {
      today: '2026-12-11' as never,
    })
    expect(read.values).toMatchObject({ account: { name: 'Liabilities:Card', match: 'subtree' } })
  })

  it('"+2 more" lists every commodity in its units, with a search and sortable columns, by a press or ⌥E', async () => {
    const { w } = await page(createAccountsServer())
    await rowNamed(w, 'Brokerage')?.find('.ft-more').trigger('click')
    await settle()
    const list = () => document.querySelector('.ft-more-list')?.textContent.replace(/\s+/g, ' ') ?? ''
    const lines = () =>
      [...document.querySelectorAll('.ft-more-list tbody tr')].map((r) =>
        [...r.querySelectorAll('td')].map((c) => c.textContent.trim()),
      )
    expect(list()).toContain('Assets:Brokerage')
    expect(lines()).toEqual([
      ['USD', '40.00'],
      ['VOO', '25'],
      ['VTI', '10'],
      ['ZEN-MULTIASSET-G', '12.345'],
    ])
    // parity 6.1-6.5: its search field has focus; a search, a sort on Balance, a search with no match
    const search = document.querySelector<HTMLInputElement>('.ft-more-search')
    expect(document.activeElement).toBe(search)
    if (search === null) throw new Error('no search field')
    search.value = 'v'
    search.dispatchEvent(new Event('input', { bubbles: true }))
    await settle()
    expect(lines()).toEqual([
      ['VOO', '25'],
      ['VTI', '10'],
    ])
    search.value = 'zzz'
    search.dispatchEvent(new Event('input', { bubbles: true }))
    await settle()
    expect(list()).toContain('No commodity matches.')
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await settle()
    expect(list()).toBe('')
    await pointTo(w, 'Brokerage')
    await press(w, ALT('´', 'KeyE'))
    expect(lines().at(-1)).toEqual(['ZEN-MULTIASSET-G', '12.345'])
  })

  it('marks that fail alone keep the tree and its figures and say so with Try again; no toast', async () => {
    const server = createAccountsServer()
    server.failMarks(4)
    const { w } = await page(server)
    expect(text(w)).toContain('Could not read the reconciliation status.')
    expect(rowNamed(w, 'Card')?.text()).toContain('1,212.65 EUR')
    expect(markerOf(w, 'Card')?.exists() ?? false).toBe(false)
    expect(toastEntries.value).toEqual([])
    server.failMarks(0)
    await w
      .findAll('button')
      .find((b) => b.text() === 'Try again')
      ?.trigger('click')
    await settle()
    expect(text(w)).not.toContain('Could not read the reconciliation status.')
    expect(markerOf(w, 'Card')?.attributes('aria-label')).toBe('Reconciled')
  })

  it('a past period reads the marks at its end, and the detail says so', async () => {
    const { w, server } = await page(createAccountsServer(), `/w/${WS}/accounts?dateFrom=2026-01-01&dateTo=2026-06-30`)
    expect(server.lastMarks()?.['as_of']).toBe('2026-06-30')
    await markerOf(w, 'Card')?.trigger('click')
    await settle()
    expect(detail()).toContain('As at the end of 2026-06-30.')
    expect(body()).toContain('Reconciled through 2026-11-30') // the invented server's marks are the same at any date
  })

  // S0337 fix round 1, V2 (the verifier's repro): the collapsed Bank's detail says when, too
  it('a past period: the collapsed parent’s detail says the date it is read at', async () => {
    const { w } = await page(createAccountsServer(), `/w/${WS}/accounts?dateFrom=2026-01-01&dateTo=2026-06-30`)
    await markerOf(w, 'Bank')?.trigger('click')
    await settle()
    expect(detail()).toContain('A check fails on Assets:Bank:Checking.')
    expect(detail()).toContain('As at the end of 2026-06-30.')
  })

  // S0337 fix round 1, V3 (a false outcome; the verifier's repro): with nothing known, ⌥J never says all is well
  it('must not pass: with the marks unread, ⌥J does not say no other account needs you; it says they could not be read', async () => {
    const server = createAccountsServer()
    server.failMarks(4)
    const { w } = await page(server)
    expect(text(w)).toContain('Could not read the reconciliation status.')
    await pointTo(w, 'Assets')
    await press(w, ALT('∆', 'KeyJ'))
    await settle()
    const titles = toastEntries.value.map((t) => t.title)
    expect(titles).not.toContain('No other account needs you.')
    expect(titles).toContain('Could not read the reconciliation status.')
  })
  it('must not pass: while the marks are still being read, ⌥J does not say no other account needs you', async () => {
    const { w } = await page(createAccountsServer({ marksDelay: 60_000 }))
    expect(markerOf(w, 'Card')?.exists() ?? false).toBe(false) // not read yet
    await pointTo(w, 'Assets')
    await press(w, ALT('∆', 'KeyJ'))
    await settle()
    const titles = toastEntries.value.map((t) => t.title)
    expect(titles).not.toContain('No other account needs you.')
    expect(titles).toContain('The reconciliation status is still being read.')
  })
})

// S0337 fix round 1, BL-0633 (UI1a against boards 1 and 11, the board check): the states' words are the design's
// (A-accounts.md §1 "States", MR3-30; board 11)
describe('[CAP-ACCT-TREE] the states say the design’s words (BL-0633)', () => {
  it('loading: "Reading your accounts…"', async () => {
    const { w } = await page(createAccountsServer({ delay: 60_000 }))
    await new Promise((r) => setTimeout(r, LOADING_DELAY_MS + 50))
    await settle()
    expect(document.body.textContent).toContain('Reading your accounts…')
    expect(document.body.textContent).not.toContain('Loading accounts…')
    // shown, as board 11 draws it, not only to a screen reader
    const said = [...document.querySelectorAll('[role="status"]')].find((e) => e.textContent.includes('Reading'))
    expect(said?.classList.contains('sr-only')).toBe(false)
    expect(w.find('[role="region"]').attributes('aria-busy')).toBe('true')
  })
  it('an empty ledger: "No accounts yet. Open your first account."', async () => {
    const { w } = await page(createAccountsServer({ case: 'empty' }))
    expect(text(w)).toContain('No accounts yet.')
    expect(text(w)).toContain('Open your first account.')
  })
  it('a search with no match: "No accounts match. Clear the search." with Clear', async () => {
    const { w } = await page(createAccountsServer(), `/w/${WS}/accounts?search=zzz`)
    expect(text(w)).toContain('No accounts match.')
    expect(text(w)).toContain('Clear the search.')
    expect(text(w)).not.toContain('to see every account')
  })
})

describe('[CAP-ACCT-DRAWER] [INV-02] [INV-33] the details panel (S2007, A-accounts UI1c; board 2)', () => {
  const press = async (w: VueWrapper, init: KeyboardEventInit) => {
    await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', init)
    await settle()
  }
  const pointTo = async (w: VueWrapper, segment: string) => {
    const cell = rowNamed(w, segment)?.find('[role="gridcell"]')
    cell?.element.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    await cell?.trigger('click')
    await settle()
  }
  const expand = async (w: VueWrapper, segment: string) => {
    await rowNamed(w, segment)?.find('.ft-tree-toggle').trigger('click')
    await settle()
  }
  const ALT_O = { key: 'ø', code: 'KeyO', altKey: true }
  const panel = (w: VueWrapper) => w.find('section[aria-labelledby]')
  /** The panel's text, each text node apart (labels and values are separate elements). */
  const panelText = (w: VueWrapper) => {
    if (!panel(w).exists()) return null
    const walker = document.createTreeWalker(panel(w).element, NodeFilter.SHOW_TEXT)
    const parts: string[] = []
    for (let n = walker.nextNode(); n !== null; n = walker.nextNode()) parts.push(n.textContent ?? '')
    return parts.join(' ').replace(/\s+/g, ' ').trim()
  }
  /** Past the panel's pause (150 ms) and its reads. */
  const follow = async () => {
    await new Promise((r) => setTimeout(r, 200))
    await settle()
    await settle()
  }

  it('⌥O on Checking opens board 2’s panel: balance, count, reconciliation, checks, details, notes, documents, links', async () => {
    const { w, server } = await page(createAccountsServer())
    await expand(w, 'Bank')
    await pointTo(w, 'Checking')
    expect(panel(w).exists()).toBe(false)
    await press(w, ALT_O)
    await settle()
    const t = panelText(w) ?? ''
    expect(panel(w).find('h2').text()).toBe('Assets:Bank:Checking')
    expect(t).toContain('Assets · open since 2019-01-01')
    expect(t).toMatch(
      /Balance at the end of \d{4}-\d{2}-\d{2} \(EUR\) Balance 6,835\.00 Cleared 6,880\.00 Pending −45\.00/,
    )
    expect(t).toContain('298 transactions, 2019-01-02 to 2026-11-29')
    expect(t).toContain(`Reconciliation (EUR) ✕ The check at the end of 2026-11-30 ${FAILS}`)
    expect(t).toContain(
      'Your check says 6,992.00 To agree, your ledger needs +157.00 Last agreed at the end of 2026-10-31',
    )
    // I2, must not pass: the ledger's figure is never worked out from the check and its difference
    expect(t).not.toContain('Your ledger has')
    expect(t).toContain('Balance checks (EUR)')
    expect(t).toContain('End of 2026-11-30 6,992.00 needs +157.00')
    expect(t).toContain('End of 2026-10-31 padded 12.00 from Equity:Adjustments 5,000.00 agrees')
    expect(t).toContain('Show all 14')
    expect(t).toContain('Allowed currencies EUR Booking method The ledger’s default (STRICT)')
    // I3, must not pass: a bank key grouped by its name; every key the vocabulary does not recognise is as written
    expect(t).toContain('Other details description Main household account. account_number …7731')
    expect(t).not.toContain('Bank details')
    expect(t).toContain('2026-11-02 Card replaced; the new card ends 4410.')
    expect(t).toContain('checking-2026-11.pdf')
    expect(t).toContain('2026-09-30.checking-2026-09.pdf · found in the documents folder')
    expect(t).toContain('Show Transactions · Show Activity')
    // the actions a write needs are disabled, each with its reason
    for (const label of ['Add balance check…', 'Add note…', 'Attach file…', 'Find the difference: Reconcile…']) {
      const b = panel(w)
        .findAll('button')
        .find((x) => x.text() === label)
      expect(b?.attributes('disabled'), label).toBeDefined()
    }
    expect(t).toContain('Not available yet.')
    for (const name of ['Edit Details', 'Edit Other details'])
      expect(panel(w).find(`button[aria-label="${name}"]`).attributes('disabled'), name).toBeDefined()
    // the count is what Show Transactions lists: the account and its sub-accounts up to the as-of day
    const count = server.reads.filter((r) => r.path === 'transactions.list')
    expect(count.map((r) => r.query['direction']).sort()).toEqual(['asc', 'desc'])
    for (const r of count) {
      expect(r.query).toMatchObject({ account: 'Assets:Bank:Checking', account_match: 'subtree', limit: '1' })
      expect(r.query['date_to']).toBe(server.lastBalances()?.['as_of'])
      expect(r.query['date_from']).toBeUndefined()
    }
    // focus stays on the row
    expect(document.activeElement?.closest('tr')?.getAttribute('aria-label')).toMatch(/^Assets:Bank:Checking, /)
  })

  it('Show all lists every check read; the panel follows the focused row after its pause; ⌥O closes it', async () => {
    const { w } = await page(createAccountsServer())
    await expand(w, 'Bank')
    await pointTo(w, 'Checking')
    await press(w, ALT_O)
    const all = panel(w)
      .findAll('button')
      .find((b) => b.text() === 'Show all 14')
    await all?.trigger('click')
    await settle()
    expect((panelText(w) ?? '').match(/End of \d{4}-\d{2}-\d{2}/g)).toHaveLength(14)
    await press(w, { key: 'ArrowDown' })
    expect(panel(w).find('h2').text()).toBe('Assets:Bank:Checking') // not before the pause
    await follow()
    expect(panel(w).find('h2').text()).toBe('Assets:Bank:Savings')
    expect(panelText(w)).not.toContain('Show all 14')
    await press(w, ALT_O)
    expect(panel(w).exists()).toBe(false)
  })

  it('opens from the ⋯ menu’s Details; nothing follows while it is closed', async () => {
    const { w, server } = await page(createAccountsServer())
    await pointTo(w, 'Cash')
    await follow()
    expect(server.reads.some((r) => r.path === 'accounts.get')).toBe(false)
    await press(w, { key: 'F10', shiftKey: true })
    const details = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find((i) =>
      i.textContent.startsWith('Details'),
    )
    details?.click()
    await settle()
    await settle()
    expect(panel(w).find('h2').text()).toBe('Assets:Cash')
    expect(panelText(w)).toContain('12 transactions, 2026-01-05 to 2026-12-10')
    // no check and no bank ids: no Reconciliation; the checks section offers its add
    expect(panelText(w)).not.toContain('Reconciliation')
    expect(panelText(w)).toContain('Balance checks Add balance check…')
    expect(panelText(w)).toContain('No other details.')
  })

  it('a fixed deposit: Never reconciled, the investment keys with the vocabulary’s labels (board 2)', async () => {
    const { w } = await page(createAccountsServer())
    await expand(w, 'India')
    await pointTo(w, 'FD')
    await press(w, ALT_O)
    await settle()
    const t = panelText(w) ?? ''
    expect(t).toContain('Balance at the end of')
    expect(t).toContain('(INR) Balance 1,50,000.00')
    expect(t).toContain('Reconciliation ○ Never reconciled')
    expect(t).toContain(
      'Investment details Account type CD or fixed deposit Interest rate 7.10% Matures on 2027-03-31 Interest income account Income:Interest:FD',
    )
    await press(w, { key: 'ArrowDown' })
    await follow()
    const s = panelText(w) ?? ''
    expect(s).toContain('Account type fd (not one of Finzytrack’s values)')
    expect(s).toContain('Matures on 2027-03-31 (not used for this account)')
  })

  it('a parent says its own postings and its hidden closed accounts, with Show closed accounts (MR2-7)', async () => {
    const { w, router } = await page(createAccountsServer())
    await pointTo(w, 'Bank')
    await press(w, ALT_O)
    await settle()
    const t = panelText(w) ?? ''
    expect(t).toContain('Includes 5.00 EUR posted to Assets:Bank itself.')
    expect(t).toContain('Includes 12.40 EUR in 1 closed account: Assets:Bank:OldSavings.')
    await panel(w)
      .findAll('button')
      .find((b) => b.text() === 'Show closed accounts')
      ?.trigger('click')
    await settleUrl()
    expect(router.currentRoute.value.query['closed']).toBe('shown')
    expect(panelText(w)).not.toContain('closed account:')
  })

  it('the account’s read failing alone keeps the tree and says so in the panel, with Try again', async () => {
    const server = createAccountsServer()
    const { w } = await page(server)
    server.failDetail(5)
    await pointTo(w, 'Cash')
    await press(w, ALT_O)
    await settle()
    await settle()
    expect(panelText(w)).toContain('Could not read this account.')
    expect(rowNamed(w, 'Cash')).toBeDefined()
    expect(toastEntries.value).toEqual([])
    server.failDetail(0)
    await panel(w)
      .findAll('button')
      .find((b) => b.text() === 'Try again')
      ?.trigger('click')
    await settle()
    await settle()
    expect(panelText(w)).toContain('No other details.')
  })

  it('Esc in the panel gives focus back to its row and keeps it open; ⌥O in it closes it', async () => {
    const { w } = await page(createAccountsServer())
    await pointTo(w, 'Cash')
    await press(w, ALT_O)
    await settle()
    const link = panel(w)
      .findAll('button')
      .find((b) => b.text() === 'Show Activity')
    ;(link?.element as HTMLElement).focus()
    await link?.trigger('keydown', { key: 'Escape' })
    await settle()
    expect(panel(w).exists()).toBe(true)
    expect(document.activeElement?.closest('tr')?.getAttribute('aria-label')).toMatch(/^Assets:Cash, /)
    await link?.trigger('keydown', ALT_O)
    await settle()
    expect(panel(w).exists()).toBe(false)
  })

  // --- S2007 fix round 1 (verifier round 1: V1-V6; the verifier's repros A1b-A4 adopted) ---------------------------
  it('V1: balances failing alone: the panel says so with Try again, never "Nothing in this period"; no count', async () => {
    const server = createAccountsServer()
    server.failBalances(100)
    const { w } = await page(server)
    await settleUrl()
    await pointTo(w, 'Assets')
    await press(w, ALT_O)
    await settle()
    await settle()
    const t = panelText(w) ?? ''
    expect(t).toContain('Could not read the balances. Try again')
    expect(t).not.toContain('Nothing')
    expect(t).not.toContain('transactions,')
    expect(server.reads.some((r) => r.path === 'transactions.list')).toBe(false)
    server.failBalances(0)
    await panel(w)
      .findAll('button')
      .find((b) => b.text() === 'Try again')
      ?.trigger('click')
    await settle()
    await settle()
    expect(panelText(w)).toMatch(/Balance 16,902\.40 EUR/)
  })

  it('V1, V2: balances and marks still being read: the panel says so, never nothing', async () => {
    const { w } = await page(createAccountsServer({ balancesDelay: 5000, marksDelay: 5000 }))
    await pointTo(w, 'Assets')
    await expand(w, 'Bank')
    await pointTo(w, 'Checking')
    await press(w, ALT_O)
    await settle()
    const t = panelText(w) ?? ''
    expect(t).toContain('Reading the balances…')
    expect(t).toContain('Reconciliation Reading the reconciliation status…')
    expect(t).not.toContain('Nothing')
    expect(t).not.toContain('Never reconciled')
  })

  it('V2: the reconciliation status failing: the section says so with Try again, never Never reconciled (A3)', async () => {
    const server = createAccountsServer()
    server.failMarks(100)
    const { w } = await page(server)
    await settleUrl()
    await expand(w, 'India')
    await pointTo(w, 'FD')
    await press(w, ALT_O)
    await settle()
    await settle()
    const t = panelText(w) ?? ''
    expect(t).toContain('Reconciliation Could not read the reconciliation status. Try again')
    expect(t).not.toContain('Never reconciled')
    server.failMarks(0)
    await panel(w)
      .findAll('button')
      .find((b) => b.text() === 'Try again')
      ?.trigger('click')
    await settle()
    await settle()
    expect(panelText(w)).toContain('Reconciliation ○ Never reconciled')
  })

  it('V3: a period total’s count is the period’s: date_from is the period’s start', async () => {
    const { w, server } = await page(createAccountsServer())
    await pointTo(w, 'Expenses')
    await press(w, ALT_O)
    await settle()
    const count = server.reads.filter((r) => r.path === 'transactions.list')
    expect(count).toHaveLength(2)
    for (const r of count) {
      expect(r.query).toMatchObject({ account: 'Expenses', account_match: 'subtree' })
      expect(r.query['date_from']).toBe(server.lastBalances()?.['period_from'])
      expect(r.query['date_from']).toMatch(/^\d{4}-01-01$/)
    }
    expect(panelText(w)).toMatch(/Total from \d{4}-01-01 to/)
  })

  it('V4: × on a panel whose row is no longer drawn gives focus to the tree, never the body (A2)', async () => {
    const { w } = await page(createAccountsServer())
    await expand(w, 'Bank')
    await pointTo(w, 'Checking')
    await press(w, ALT_O)
    const collapse = w.findAll('button').find((b) => b.text() === 'Collapse all')
    await collapse?.trigger('click')
    await settle()
    expect(rowNamed(w, 'Checking')).toBeUndefined()
    const x = panel(w).find('button[aria-label="Close the details panel"]')
    ;(x.element as HTMLElement).focus()
    await x.trigger('click')
    await settle()
    expect(panel(w).exists()).toBe(false)
    expect(document.activeElement).not.toBe(document.body)
    expect((w.element as HTMLElement).contains(document.activeElement)).toBe(true)
  })

  it('V4: Show closed accounts pressed from the keyboard keeps focus in the panel (A4)', async () => {
    const { w } = await page(createAccountsServer())
    await pointTo(w, 'Bank')
    await press(w, ALT_O)
    const b = panel(w)
      .findAll('button')
      .find((x) => x.text() === 'Show closed accounts')
    ;(b?.element as HTMLElement).focus()
    await b?.trigger('click')
    await settleUrl()
    expect(document.activeElement).not.toBe(document.body)
    expect(panel(w).element.contains(document.activeElement)).toBe(true)
  })

  it('V5: the count failing alone says so', async () => {
    const server = createAccountsServer()
    const { w } = await page(server)
    server.failSpan(10)
    await pointTo(w, 'Cash')
    await press(w, ALT_O)
    await settle()
    await settle()
    expect(panelText(w)).toContain('Could not count the transactions.')
    expect(panelText(w)).toContain('Balance 50.00')
  })

  it('V6: board 2’s last agreed date names its pad', async () => {
    const { w } = await page(createAccountsServer())
    await expand(w, 'Bank')
    await pointTo(w, 'Checking')
    await press(w, ALT_O)
    await settle()
    expect(panelText(w)).toContain('Last agreed at the end of 2026-10-31, with a pad of 12.00')
  })

  // --- S2007 round 2 (confirming check: V8, V9; the verifier's B1, B2 adopted) ------------------------------------
  it('V8, V9: a newer period read: the older figure is never worded under the new heading; the heading keeps the basis', async () => {
    const server = createAccountsServer({ balancesDelay: 300 })
    const { w, router } = await page(server)
    await new Promise((r) => setTimeout(r, 400))
    await settle()
    await pointTo(w, 'Expenses')
    await press(w, ALT_O)
    await new Promise((r) => setTimeout(r, 400))
    await settle()
    expect(panelText(w)).toContain('Total 22,662.35')
    await router.push(`/w/${WS}/accounts?dateFrom=2026-01-01&dateTo=2026-06-30`)
    await settle()
    const during = panelText(w) ?? ''
    expect(during).toContain('Total from 2026-01-01 to 2026-06-30 Reading the balances…')
    expect(during).not.toContain('22,662.35')
    expect(during).not.toContain('transactions,')
    await new Promise((r) => setTimeout(r, 400))
    await settle()
    expect(panelText(w)).toContain('Total from 2026-01-01 to 2026-06-30 (EUR) Total 22,662.35')
  })

  it('V8: a newer period’s read failing: the panel says so, not the older figure (B2)', async () => {
    const server = createAccountsServer()
    const { w, router } = await page(server)
    await pointTo(w, 'Expenses')
    await press(w, ALT_O)
    await settle()
    server.failBalances(100)
    await router.push(`/w/${WS}/accounts?dateFrom=2026-01-01&dateTo=2026-06-30`)
    await settle()
    await settle()
    const t = panelText(w) ?? ''
    expect(t).toContain('Total from 2026-01-01 to 2026-06-30 Could not read the balances.')
    expect(t).not.toContain('22,662.35')
  })

  it('the × closes the panel and gives focus back to its row', async () => {
    const { w } = await page(createAccountsServer())
    await pointTo(w, 'Cash')
    await press(w, ALT_O)
    await panel(w).find('button[aria-label="Close the details panel"]').trigger('click')
    await settle()
    expect(panel(w).exists()).toBe(false)
    expect(document.activeElement?.closest('tr')?.getAttribute('aria-label')).toMatch(/^Assets:Cash, /)
  })
})
