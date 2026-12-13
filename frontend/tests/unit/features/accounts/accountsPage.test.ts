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
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { AccountsPage } from '../../../../src/features/accounts'

const WS = HARNESS_WORKSPACE
const MINUS = '−'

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

async function page(server: AccountsServer, path = `/w/${WS}/accounts`): Promise<Mounted> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/w/:ws/accounts', name: 'accounts', component: AccountsPage },
      { path: '/w/:ws/transactions', name: 'transactions', component: { render: () => h('h1', 'Transactions') } },
    ],
  })
  let qc: QueryClient | null = null
  const Root = defineComponent({
    setup() {
      qc = useQueryClient()
      provideTablePort({ copy: () => Promise.resolve(true), apple: true })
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
    const { w, server } = await page(createAccountsServer())
    expect(text(w)).toContain('Your accounts and their balances.')
    expect(server.lastBalances()).toMatchObject({ as_of: expect.stringMatching(/^\d{4}-12-\d{2}$/) as unknown })
    expect(text(w)).toMatch(/Balances at the end of \d{4}-\d{2}-\d{2} · Income and expenses from \d{4}-01-01 to/)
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
    expect(rowNamed(w, 'Bank')?.attributes('aria-label')).toBe(
      `Assets:Bank, 16,852.40 EUR (incl. ${MINUS}45.00 EUR pending), incl. 5.00 EUR on Bank itself, 12.40 EUR in 1 closed account`,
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
