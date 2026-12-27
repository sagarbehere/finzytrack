// [CAP-TXN-GRID] [CAP-TXN-QUERY] [CAP-TXN-DEEPLINK] [CAP-TXN-SELECT] [CAP-TXN-SUMMARY] [INV-33] The Transactions page
// against the invented server (S1045, A-transactions TS11; Part A "Screens and flows", boards 1, 2, 4, 9): the real
// API layer, QueryClient, adapter and DataTable run; only the sidecar is invented (`app/gallery/listServer.ts`).
// - The route draws the page, which opens on Last 90 days (R2-D36) and reads `transactions.list` and
//   `transactions.totals` with the same filters; a link's filters are read (CAP-TXN-DEEPLINK).
// - The grid's default columns, sorting from a header (the server's sort), and the Amount sort's line (R2-D20).
// - The selection line: Space, ⌘A, "Select all N matching" (focus stays on it), Copy (⌘C's button: the TSV of the
//   loaded selected rows, and its toast names what was written), Clear selection (focus back on the row).
// - States: empty with Clear filters (focus to the search), and the footer's totals.
// Must not pass: a page that reads the list without the default period; a selection line that claims rows it does not
// know; Copy writing rows that are not loaded.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, type App } from 'vue'
import { createMemoryHistory, createRouter, RouterView, type Router } from 'vue-router'

import { createListServer, type ListServer } from '../../../../src/app/gallery/listServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import { installFoundations } from '../../../../src/app/install'
import { installPlatform } from '../../../../src/app/shell/platform'
import { provideClipboard } from '../../../../src/components/app/clipboard'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import { parseLedgerVersion } from '../../../../src/domain/brands'
import type { VersionTracker } from '../../../../src/api/versions'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { TransactionsPage } from '../../../../src/features/transactions'

const WS = HARNESS_WORKSPACE

// happy-dom lays nothing out: the table's region is 2000 px high and 1000 px wide, each block 44 px per row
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
  server: ListServer
  router: Router
  copied: string[]
  /** News of the server's ledger version, as any other answer would bring it. */
  news: () => void
}

async function page(server: ListServer, path = `/w/${WS}/transactions`): Promise<Mounted> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/w/:ws/transactions', name: 'transactions', component: TransactionsPage }],
  })
  const copied: string[] = []
  let versions: VersionTracker | null = null
  const Root = defineComponent({
    setup() {
      provideTablePort({ apple: true })
      provideClipboard((text) => {
        copied.push(text)
        return Promise.resolve(true)
      })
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
            versions = f.versions
            installPlatform(app, { apple: true })
          },
        },
        router,
      ],
    },
  })
  mounted.push(w)
  await settle()
  const news = () => {
    const ticket = versions?.begin(WS)
    const version = parseLedgerVersion(`${String(server.generation)}/sha256:${'a'.repeat(64)}`)
    if (ticket) versions?.observe(ticket, version, null)
  }
  return { w, server, router, copied, news }
}

const settle = async () => {
  for (let i = 0; i < 8; i += 1) {
    await flushPromises()
    await new Promise((r) => setTimeout(r, 0))
  }
  await nextTick()
}
/** Past the filters' pause (150 ms), when the read follows a change. */
const settleFilters = async () => {
  await new Promise((r) => setTimeout(r, 200))
  await settle()
}
const text = (w: VueWrapper) => w.text().replace(/\s+/g, ' ')
const lastRead = (server: ListServer, path: 'transactions.list' | 'transactions.totals') =>
  server.reads.filter((r) => r.path === path).at(-1)?.query ?? {}
function key(target: Element, init: KeyboardEventInit): KeyboardEvent {
  const e = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init })
  target.dispatchEvent(e)
  return e
}
const grid = () => document.querySelector('[role="grid"][aria-label="Transactions"]')
const focusedCell = () => {
  const cell = grid()?.querySelector<HTMLElement>('[tabindex="0"]')
  if (!cell) throw new Error('no Tab stop in the grid')
  cell.focus()
  return cell
}
const days = (from: string, to: string) => (Date.parse(to) - Date.parse(from)) / 86_400_000

describe('[CAP-TXN-QUERY] [CAP-TXN-DEEPLINK] the route and its filters', () => {
  it('R2-D36: opens on Last 90 days and reads the list and the totals with the same filters', async () => {
    const { w, server } = await page(createListServer({ count: 250 }))
    expect(w.find('h1').text()).toBe('Transactions')
    const list = lastRead(server, 'transactions.list')
    const totals = lastRead(server, 'transactions.totals')
    expect(list['date_from']).toMatch(/^\d{4}-\d{2}-\d{2}$/)
    expect(days(list['date_from'] ?? '', list['date_to'] ?? '')).toBe(89) // 90 days, today included
    expect(totals['date_from']).toBe(list['date_from'])
    expect(totals['date_to']).toBe(list['date_to'])
    expect(text(w)).toContain('Last 90 days')
    expect(text(w)).toContain('Showing 100 of 250')
  })

  it('reads a link’s filters: account with sub-accounts, the search, the sort', async () => {
    const { server } = await page(
      createListServer({ count: 30 }),
      `/w/${WS}/transactions?account=Expenses&accountMatch=subtree&search=84.30&sort=amount&dir=asc&period=all`,
    )
    const list = lastRead(server, 'transactions.list')
    expect(list).toMatchObject({ account: 'Expenses', account_match: 'subtree', text: '84.30', sort: 'amount' })
    expect(list['direction']).toBe('asc')
    expect(list['date_from']).toBeUndefined()
  })

  it('the search is the server’s: a typed amount reads again after the pause', async () => {
    const { w, server } = await page(createListServer({ count: 30 }))
    const input = w.find('input[type="search"]')
    expect(input.attributes('aria-label')).toBe(
      'Search payee, narration, account, amount, tags, links, memo and metadata',
    )
    await input.setValue('1,234.50')
    await settleFilters()
    expect(lastRead(server, 'transactions.list')['text']).toBe('1,234.50')
    expect(lastRead(server, 'transactions.totals')['text']).toBe('1,234.50')
  })
})

describe('[CAP-TXN-GRID] the grid', () => {
  it('draws the default columns, one row per posting, the transaction spanning its postings', async () => {
    const { w } = await page(createListServer({ count: 30 }))
    const headers = w.findAll('thead th').map((th) => th.text().trim())
    expect(headers.filter((x) => x !== '' && x !== 'Actions')).toEqual([
      '#',
      'Date↓', // the list's sort: newest first
      'Payee',
      'Narration',
      'Account',
      'Amount',
      'Currency',
    ])
    expect(text(w)).toContain('Invented transaction 1')
    expect(text(w)).toContain('Assets:Bank:Checking')
  })

  it('sorts from a header on the server, and says how an Amount sort orders the list (R2-D20)', async () => {
    const { w, server } = await page(createListServer({ count: 30 }))
    expect(text(w)).not.toContain('Sorted by each transaction’s largest amount')
    const amount = w.findAll('thead th').find((th) => th.text().startsWith('Amount'))
    await amount?.trigger('click')
    await settleFilters()
    expect(lastRead(server, 'transactions.list')['sort']).toBe('amount')
    expect(text(w)).toContain(
      'Sorted by each transaction’s largest amount, sign ignored, whatever the currency (100.00 USD and 100.00 INR sort together).',
    )
  })

  it('V6, V5: a first press on Amount sorts largest first; the sort words describe the Amount header', async () => {
    const { w, server } = await page(createListServer({ count: 30 }))
    const amountHeader = () => w.findAll('thead th').find((th) => th.text().startsWith('Amount'))
    expect(amountHeader()?.attributes('aria-describedby')).toBeUndefined()
    await amountHeader()?.trigger('click')
    await settleFilters()
    expect(lastRead(server, 'transactions.list')['direction']).toBe('desc')
    const described = amountHeader()?.attributes('aria-describedby') ?? ''
    expect(document.getElementById(described)?.textContent).toContain('Sorted by each transaction’s largest amount')
    await amountHeader()?.trigger('click')
    await settleFilters()
    expect(lastRead(server, 'transactions.list')['direction']).toBe('asc')
  })
})

describe('[CAP-TXN-SELECT] [INV-33] the selection line', () => {
  it('Space selects, ⌘A selects the loaded rows, “Select all N matching” the whole filter; focus stays on it', async () => {
    const { w } = await page(createListServer({ count: 250 }))
    expect(w.find('[role="group"][aria-label="Selection"]').exists()).toBe(false)
    key(focusedCell(), { key: ' ' })
    await settle()
    expect(text(w)).toContain('1 selected')
    key(focusedCell(), { key: 'a', metaKey: true })
    await settle()
    expect(text(w)).toContain('100 selected')
    const all = w.findAll('button').find((b) => b.text() === 'Select all 250 matching')
    expect(all).toBeDefined()
    ;(all?.element as HTMLElement).focus()
    await all?.trigger('click')
    await settle()
    expect(text(w)).toContain('250 selected (150 not on screen)')
    expect(document.activeElement?.textContent.trim()).toBe('All 250 matching are selected')
    expect(document.activeElement?.getAttribute('aria-disabled')).toBe('true')
  })

  it('Copy writes the loaded selected rows as TSV and its toast names only those (R2-D19)', async () => {
    const { w, copied } = await page(createListServer({ count: 250 }))
    key(focusedCell(), { key: 'a', metaKey: true })
    await settle()
    await w
      .findAll('button')
      .find((b) => b.text() === 'Select all 250 matching')
      ?.trigger('click')
    await settle()
    await w
      .findAll('button')
      .find((b) => b.text().startsWith('Copy'))
      ?.trigger('click')
    await settle()
    expect(copied).toHaveLength(1)
    const lines = (copied[0] ?? '').trimEnd().split('\n')
    expect(lines[0]).toBe('#\tDate\tPayee\tNarration\tAccount\tAmount\tCurrency')
    // 100 loaded transactions, 2 or 3 postings each: never the 150 not loaded
    const numbers = new Set(lines.slice(1).map((l) => l.split('\t')[0]))
    expect(numbers.size).toBe(100)
    expect(lines[1]).toMatch(/^1\t\d{4}-\d{2}-\d{2}\t[^\t]+\tInvented transaction 1\tExpenses:[^\t]+\t\d+\.\d{2}\tEUR$/)
    expect(toastEntries.value.map((t) => t.title)).toContain(
      'Copied 100 of 250 selected transactions (only the loaded rows).',
    )
  })

  it('Clear selection empties it and puts focus back on the table’s row', async () => {
    const { w } = await page(createListServer({ count: 30 }))
    key(focusedCell(), { key: ' ' })
    await settle()
    await w
      .findAll('button')
      .find((b) => b.text().startsWith('Clear selection'))
      ?.trigger('click')
    await settle()
    expect(w.find('[role="group"][aria-label="Selection"]').exists()).toBe(false)
    expect(grid()?.contains(document.activeElement)).toBe(true)
  })

  it('a new filter clears the selection, and the table says so', async () => {
    const { w } = await page(createListServer({ count: 30 }))
    key(focusedCell(), { key: 'a', metaKey: true })
    await settle()
    expect(text(w)).toContain('30 selected')
    await w.find('input[type="search"]').setValue('bakery')
    await settleFilters()
    expect(w.find('[role="group"][aria-label="Selection"]').exists()).toBe(false)
    expect(text(w)).toContain('Selection cleared: the filter changed.')
  })
})

describe('[CAP-TXN-SELECT] fix round 1: the selection over a changing ledger and filter', () => {
  it('V7: a “Select all N matching” made under one filter is cleared by the next', async () => {
    const { w } = await page(createListServer({ count: 250 }))
    key(focusedCell(), { key: ' ' })
    await settle()
    await w
      .findAll('button')
      .find((b) => b.text() === 'Select all 250 matching')
      ?.trigger('click')
    await settle()
    expect(text(w)).toContain('250 selected')
    await w.find('input[type="search"]').setValue('bakery')
    await settleFilters()
    expect(w.find('[role="group"][aria-label="Selection"]').exists()).toBe(false)
    expect(text(w)).toContain('Selection cleared: the filter changed.')
  })

  it('must not pass (V1): a selected transaction deleted elsewhere is let go, never “all matching”', async () => {
    const { w, server, news } = await page(createListServer({ count: 3 }))
    // select the first two of three (the newest is index 0)
    key(focusedCell(), { key: ' ' })
    await settle()
    key(focusedCell(), { key: 'ArrowDown' })
    await settle()
    key(focusedCell(), { key: ' ' })
    await settle()
    expect(text(w)).toContain('2 selected')
    server.deleteTransaction(0)
    news()
    await settle()
    expect(text(w)).toContain('1 selected')
    expect(text(w)).not.toContain('not on screen')
    expect(text(w)).not.toContain('All 2 matching are selected')
    const all = w.findAll('button').find((b) => b.text() === 'Select all 2 matching')
    expect(all?.attributes('aria-disabled')).toBeUndefined()
    expect(text(w)).toContain('Selection updated: the ledger changed.')
  })
})

describe('[CAP-TXN-SUMMARY] states and the footer', () => {
  it('an empty filter says so, and Clear filters goes back to the search field', async () => {
    const { w } = await page(createListServer({ count: 0 }))
    expect(text(w)).toContain('No transactions match these filters.')
    expect(text(w)).toContain('Clear a filter or choose a longer period.')
    await w
      .findAll('button')
      .find((b) => b.text() === 'Clear filters')
      ?.trigger('click')
    await settle()
    expect(document.activeElement).toBe(w.find('input[type="search"]').element)
  })

  it('the footer shows the totals of the whole filter, and the count', async () => {
    const { w } = await page(createListServer({ count: 250 }))
    expect(text(w)).toContain('Totals for all 250 matching transactions, exact:')
    expect(text(w)).toContain('Expenses +9,264.60 EUR')
  })
})
