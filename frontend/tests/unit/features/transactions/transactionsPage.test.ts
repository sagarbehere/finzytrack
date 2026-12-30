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
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, type App } from 'vue'
import { createMemoryHistory, createRouter, createWebHistory, RouterView, type Router } from 'vue-router'

import { createListServer, inventedKeyDigest, type ListServer } from '../../../../src/app/gallery/listServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import { installFoundations } from '../../../../src/app/install'
import { installReturnFocus } from '../../../../src/app/returnFocus'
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
  for (const r of webRouters.splice(0)) r.options.history.destroy()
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

/** Routers made on the window's history (`web`), destroyed after each test so none hears a later test's popstate. */
const webRouters: Router[] = []

async function page(server: ListServer, path = `/w/${WS}/transactions`, web = false): Promise<Mounted> {
  const router = createRouter({
    history: web ? createWebHistory() : createMemoryHistory(),
    routes: [
      { path: '/w/:ws/transactions', name: 'transactions', component: TransactionsPage },
      // S1046: Show Activity's target (its own page is tested in features/activity)
      { path: '/w/:ws/activity', name: 'activity', component: { render: () => h('p', 'Activity') } },
    ],
  })
  if (web) webRouters.push(router)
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
            // Back from Activity returns focus to the row (the app's own port, as `app/install.ts` installs it)
            if (web) installReturnFocus(app, router)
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
/** The row (`tbody`) whose transaction is the invented one numbered `n` ("Invented transaction n"). */
const rowOf = (n: number) =>
  [...(grid()?.querySelectorAll('tbody') ?? [])].find((b) =>
    [...b.querySelectorAll('td')].some((td) => td.textContent.trim() === `Invented transaction ${String(n)}`),
  ) ?? null
/** The transaction of the row that holds focus ("Invented transaction n"), or null. */
const focusedRow = () => {
  const body = document.activeElement?.closest('tbody')
  const m = /Invented transaction (\d+)/.exec(body?.textContent ?? '')
  return m === null ? null : Number(m[1])
}
/** ⌥ + `letter`, by its place: on a Mac ⌥U and ⌥H type a dead key or another character. */
const alt = (letter: string): KeyboardEventInit => ({ key: 'Dead', code: `Key${letter.toUpperCase()}`, altKey: true })
const toasts = () => toastEntries.value.map((t) => t.title)
/** Past a slow server's first read (its `delay`). */
const firstRead = async () => {
  await new Promise((r) => setTimeout(r, 150))
  await settle()
}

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
      'Status',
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
    expect(lines[0]).toBe('Status\t#\tDate\tPayee\tNarration\tAccount\tAmount\tCurrency')
    // 100 loaded transactions, 2 or 3 postings each: never the 150 not loaded
    const numbers = new Set(lines.slice(1).map((l) => l.split('\t')[1]))
    expect(numbers.size).toBe(100)
    expect(lines[1]).toMatch(
      /^\t1\t\d{4}-\d{2}-\d{2}\t[^\t]+\tInvented transaction 1\tExpenses:[^\t]+\t\d+\.\d{2}\tEUR$/,
    )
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

  it('the footer shows the totals of the whole filter, and the count (R2-D35’s words, no “+” on a total)', async () => {
    const { w } = await page(createListServer({ count: 250 }))
    expect(text(w)).toContain('All lines of these transactions, by account type:')
    expect(text(w)).toContain('Expenses 9,264.60 EUR')
    expect(text(w)).toContain('250 transactions')
    expect(text(w)).not.toContain('+9,264.60')
  })
})

// --- S1046, A-transactions TS12: the page, reading 2 -------------------------------------------------------------------

describe('[CAP-TXN-STATUS] [INV-18] the Status column (problems first; A-J21, A-J17, R2-D26)', () => {
  // transaction i is row i+1 ("Invented transaction i+1"); flag `!` on i % 9 === 4 (rows 5, 14, 23)
  const server = () => createListServer({ count: 30, unbalanced: [1], documents: { 2: 2, 4: 1 } })
  const imgs = (n: number) =>
    [...(rowOf(n)?.querySelectorAll('[role="img"]') ?? [])].map((e) => e.getAttribute('aria-label'))

  it('draws each row’s statuses as icons named by their words, problems first; a plain row has none', async () => {
    await page(server())
    expect(imgs(2)).toEqual(['Unbalanced: the postings miss zero by 0.10 EUR (Beancount allows 0.005 EUR)'])
    expect(imgs(3)).toEqual(['2 documents'])
    expect(imgs(5)).toEqual(['Pending (flag !)', '1 document'])
    expect(imgs(1)).toEqual([])
    // the count is drawn beside the paperclip (board 1)
    expect(rowOf(3)?.querySelector('.ft-status')?.textContent.trim()).toBe('2')
  })

  it('the Status column comes first after the checkbox, and the legend names the kinds, never “possible duplicate”', async () => {
    const { w } = await page(server())
    const headers = w.findAll('thead th').map((th) => th.text().trim())
    expect(headers.slice(0, 4)).toEqual(['', 'Status', '#', 'Date↓'])
    const legend = w.find('[aria-label="What the status icons mean"]')
    expect(legend.findAll(':scope > span').map((e) => e.text().replace(/\s+/g, ' '))).toEqual([
      'Status column, problems first:',
      'unbalanced',
      '! pending',
      'documents',
      'changed in your draft', // S1067 (TS19a)
    ])
    expect(text(w)).not.toMatch(/duplicate/i)
    // board 1's hint at the line's end (verifier F6): the pinned columns and the key list's keys, for the platform
    expect(text(w)).toContain('Checkbox, Status and # stay put when you scroll sideways · ? ⌘/ all keys')
  })

  it('R2-D26: the focused row shows its status words on screen, with ⌥U’s words on an unbalanced row (board 9)', async () => {
    await page(server())
    const tip = () => document.querySelector<HTMLElement>('[data-slot="ft-status-words"]')
    key(focusedCell(), { key: 'ArrowDown' })
    await settle()
    expect(focusedRow()).toBe(2)
    const lines = () => [...(tip()?.querySelectorAll('p') ?? [])].map((p) => p.textContent.replace(/\s+/g, ' ').trim())
    expect(lines()).toEqual([
      'Unbalanced: the postings miss zero by 0.10 EUR (Beancount allows 0.005 EUR)',
      '⌥U next unbalanced',
    ])
    key(focusedCell(), { key: 'ArrowDown' })
    await settle()
    expect(lines()).toEqual(['2 documents'])
    // must not pass: a row with no status shows no words
    key(focusedCell(), { key: 'ArrowUp' })
    key(focusedCell(), { key: 'ArrowUp' })
    key(focusedCell(), { key: 'ArrowUp' })
    await settle()
    expect(focusedRow()).toBe(1)
    expect(tip()).toBeNull()
  })

  it('R2-D42, J-D8: amounts in the grid and the footer are neutral; “1 unbalanced” is red', async () => {
    const { w } = await page(server())
    expect(grid()?.outerHTML).not.toMatch(/text-amount/)
    for (const r of w.findAll('.ft-totals-root')) expect(r.html()).not.toMatch(/text-amount|text-destructive/)
    expect(w.get('.ft-totals-unbalanced').classes()).toContain('text-amount-negative')
  })
})

describe('[CAP-TXN-STATUS] [CAP-TXN-KEYBOARD] [INV-33] ⌥U, the next unbalanced transaction (R2-T24)', () => {
  it('moves focus to the next unbalanced loaded row below, then says there is none', async () => {
    // (transaction 5's narration is the long one, so the second is 6: row 7)
    const server = createListServer({ count: 30, unbalanced: [1, 6] })
    await page(server)
    key(focusedCell(), alt('u'))
    await settle()
    expect(focusedRow()).toBe(2)
    key(focusedCell(), alt('u'))
    await settle()
    expect(focusedRow()).toBe(7)
    // the list holds all 30: no page is left to read, so the server has said there is no more
    const reads = server.reads.length
    key(focusedCell(), alt('u'))
    await settle()
    expect(focusedRow()).toBe(7)
    expect(toasts()).toContain('No more unbalanced transactions below.')
    expect(server.reads.length).toBe(reads)
  })

  it('past the loaded rows it reads the next pages until it finds one, and focuses it', async () => {
    const server = createListServer({ count: 450, unbalanced: [330] })
    await page(server)
    key(focusedCell(), alt('u'))
    for (let i = 0; i < 6; i++) await settle()
    expect(focusedRow()).toBe(331)
    expect(server.reads.filter((r) => r.path === 'transactions.list' && r.cursor !== null).length).toBe(3)
    expect(toasts()).not.toContain('No more unbalanced transactions below.')
  })

  it('reads to the end of the list and only then says there is none', async () => {
    const server = createListServer({ count: 250, unbalanced: [] })
    await page(server)
    key(focusedCell(), alt('u'))
    for (let i = 0; i < 6; i++) await settle()
    expect(server.reads.filter((r) => r.path === 'transactions.list' && r.cursor !== null).length).toBe(2)
    expect(toasts()).toContain('No more unbalanced transactions below.')
    expect(focusedRow()).toBe(1)
  })

  it('must not pass: a page that fails to load never ends in “no more”; the search stops and says why', async () => {
    const server = createListServer({ count: 250, unbalanced: [] })
    await page(server)
    server.failPages(5)
    key(focusedCell(), alt('u'))
    for (let i = 0; i < 6; i++) await settle()
    expect(toasts()).toContain('Could not load more, so the search stopped.')
    expect(toasts()).not.toContain('No more unbalanced transactions below.')
  })

  it('“Searching… Esc stops”: Esc stops the search, says so, and does not also clear the selection', async () => {
    const server = createListServer({ count: 450, unbalanced: [], delay: 40 })
    const { w } = await page(server)
    await firstRead()
    key(focusedCell(), { key: ' ' })
    await settle()
    expect(text(w)).toContain('1 selected')
    key(focusedCell(), alt('u'))
    await new Promise((r) => setTimeout(r, 10))
    await nextTick()
    expect(text(w)).toContain('Searching… Esc stops')
    expect(w.findAll('button').some((b) => b.text() === 'Stop')).toBe(true)
    key(document.activeElement ?? document.body, { key: 'Escape' })
    for (let i = 0; i < 4; i++) await settle()
    await new Promise((r) => setTimeout(r, 150))
    await settle()
    expect(text(w)).not.toContain('Searching…')
    expect(text(w)).toContain('Search stopped.')
    expect(text(w)).toContain('1 selected')
    expect(toasts()).not.toContain('No more unbalanced transactions below.')
  })

  it('the Stop button stops it too (the key’s visible button, INV-33)', async () => {
    const server = createListServer({ count: 450, unbalanced: [], delay: 40 })
    const { w } = await page(server)
    await firstRead()
    key(focusedCell(), alt('u'))
    await new Promise((r) => setTimeout(r, 10))
    await nextTick()
    await w
      .findAll('button')
      .find((b) => b.text() === 'Stop')
      ?.trigger('click')
    await new Promise((r) => setTimeout(r, 150))
    await settle()
    expect(text(w)).toContain('Search stopped.')
    expect(toasts()).not.toContain('No more unbalanced transactions below.')
  })

  it('a new filter stops the search: never “no more” about a list it did not finish', async () => {
    const server = createListServer({ count: 450, unbalanced: [], delay: 40 })
    const { w } = await page(server)
    await firstRead()
    key(focusedCell(), alt('u'))
    await new Promise((r) => setTimeout(r, 10))
    await w.find('input[type="search"]').setValue('bakery')
    await new Promise((r) => setTimeout(r, 400))
    await settle()
    expect(text(w)).not.toContain('Searching…')
    expect(toasts()).not.toContain('No more unbalanced transactions below.')
  })

  it('must not pass (verifier F1): a ledger change while it reads on stops the search, never “no more”', async () => {
    const server = createListServer({ count: 450, unbalanced: [], delay: 40 })
    const { w, news } = await page(server)
    await firstRead()
    key(focusedCell(), alt('u'))
    await new Promise((r) => setTimeout(r, 10))
    await nextTick()
    expect(text(w)).toContain('Searching… Esc stops')
    server.changeLedger()
    news()
    for (let i = 0; i < 10; i++) {
      await new Promise((r) => setTimeout(r, 60))
      await settle()
    }
    expect(text(w)).not.toContain('Searching…')
    expect(toasts()).not.toContain('No more unbalanced transactions below.')
    expect(text(w)).toContain('The list changed, so the search stopped.')
  })
})

describe('[CAP-TXN-KEYBOARD] [INV-33] Show Activity: ⌥H and the row’s ⋯ menu', () => {
  it('⌥H opens Activity filtered to the focused transaction (its key digest and a label)', async () => {
    const { router } = await page(createListServer({ count: 30 }))
    key(focusedCell(), { key: 'ArrowDown' })
    key(focusedCell(), alt('h'))
    await settle()
    expect(router.currentRoute.value.name).toBe('activity')
    expect(router.currentRoute.value.params['ws']).toBe(WS)
    expect(router.currentRoute.value.query['entry']).toBe(inventedKeyDigest(1))
    expect(String(router.currentRoute.value.query['entryLabel'])).toMatch(/^.+, \d{4}-\d{2}-\d{2}$/)
  })

  it('Shift+F10 opens the row’s ⋯ menu with “Show Activity” and its key; choosing it opens Activity', async () => {
    const { router } = await page(createListServer({ count: 30 }))
    key(focusedCell(), { key: 'F10', shiftKey: true })
    await settle()
    const item = [...document.querySelectorAll('[role="menuitem"]')].find((e) =>
      e.textContent.includes('Show Activity'),
    )
    expect(item?.textContent).toContain('⌥H')
    ;(item as HTMLElement).click()
    await settle()
    expect(router.currentRoute.value.query['entry']).toBe(inventedKeyDigest(0))
  })

  it('⌘[ (the shell’s Back) from Activity after ⌥H puts focus back on the same row (verifier F5)', async () => {
    const { router } = await page(createListServer({ count: 30 }), `/w/${WS}/transactions`, true)
    key(focusedCell(), { key: 'ArrowDown' })
    await settle()
    key(focusedCell(), { key: 'ArrowDown' })
    await settle()
    expect(focusedRow()).toBe(3)
    key(focusedCell(), alt('h'))
    await settle()
    expect(router.currentRoute.value.name).toBe('activity')
    const arrived = new Promise<void>((resolve) => {
      const stop = router.afterEach(() => {
        stop()
        resolve()
      })
      setTimeout(resolve, 1000)
    })
    router.back() // what the shell's ⌘[ runs (`app/shell/keymap.ts` 'back')
    await arrived
    for (let i = 0; i < 4; i++) await settle()
    expect(router.currentRoute.value.name).toBe('transactions')
    // must not pass: focus on the heading or the first row instead of the row ⌥H left
    expect(focusedRow()).toBe(3)
  })

  it('must not pass: a transaction with no key digest (a pad’s) offers no Activity link and says so, no cause guessed', async () => {
    const { router } = await page(createListServer({ count: 30, noKey: [0] }))
    key(focusedCell(), alt('h'))
    await settle()
    expect(router.currentRoute.value.name).toBe('transactions')
    expect(toasts()).toContain('Activity cannot show this transaction’s changes: it has no key to find them by.')
    expect(toasts().join(' ')).not.toMatch(/pad|plugin|Beancount made/)
    key(focusedCell(), { key: 'F10', shiftKey: true })
    await settle()
    const item = [...document.querySelectorAll('[role="menuitem"]')].find((e) =>
      e.textContent.includes('Show Activity'),
    )
    expect(item?.getAttribute('aria-disabled')).toBe('true')
    expect(item?.textContent).toContain('it has no key to find them by')
  })

  it('R2-D1: the ⋯ button names Shift+F10 as its key, never “.”', async () => {
    await page(createListServer({ count: 30 }))
    const button = rowOf(1)?.querySelector('.ft-row-actions button')
    expect(button?.getAttribute('aria-label')).toMatch(/\(⇧F10\)$/)
  })
})

describe('[CAP-TXN-SUMMARY] the plainer footer (R2-D35)', () => {
  it('“N unbalanced” adds the Unbalanced only chip; the list and the totals read it', async () => {
    const { w, server, router } = await page(createListServer({ count: 250 }))
    const link = w.findAll('button').find((b) => b.text() === '1 unbalanced')
    expect(link).toBeDefined()
    await link?.trigger('click')
    await settleFilters()
    expect(router.currentRoute.value.query['unbalanced']).toBe('true')
    expect(lastRead(server, 'transactions.list')['unbalanced']).toBe('true')
    expect(lastRead(server, 'transactions.totals')['unbalanced']).toBe('true')
    expect(text(w)).toContain('Unbalanced only')
  })

  it('with an account filtered, its headline and the help line first', async () => {
    const { w } = await page(
      createListServer({ count: 30 }),
      `/w/${WS}/transactions?account=Expenses&accountMatch=subtree`,
    )
    expect(text(w)).toMatch(/Expenses and sub-accounts: [\d,.]+ EUR/)
    expect(text(w)).toContain(
      'Only this account’s lines, in every transaction these filters find (not only the rows on screen).',
    )
  })
})

describe('[CAP-TXN-DEEPLINK] history: only a settled filter or sort change is a Back step (R2-D31)', () => {
  it('a sort is one entry; selecting, moving, ⌥U, the column menu and the ⋯ menu add none', async () => {
    const { w, router } = await page(createListServer({ count: 250, unbalanced: [150] }))
    const push = vi.spyOn(router, 'push')
    const replace = vi.spyOn(router, 'replace')
    key(focusedCell(), { key: ' ' })
    key(focusedCell(), { key: 'ArrowDown' })
    key(focusedCell(), { key: 'a', metaKey: true })
    key(focusedCell(), alt('u'))
    for (let i = 0; i < 6; i++) await settle()
    expect(focusedRow()).toBe(151)
    key(focusedCell(), { key: 'F10', shiftKey: true })
    await settle()
    key(document.activeElement ?? document.body, { key: 'Escape' })
    await settle()
    // the column menu: opened, a column widened by its stepper (← →), closed (verifier F5)
    const columns = w.findAll('button').find((b) => b.text().startsWith('Columns'))?.element as HTMLElement
    columns.focus()
    key(columns, { key: 'Enter' })
    await settle()
    const payee = [...document.querySelectorAll<HTMLElement>('[role="menu"] [role^="menuitem"]')].find((e) =>
      e.textContent.trim().startsWith('Payee'),
    )
    expect(payee).toBeDefined()
    payee?.focus()
    key(payee as HTMLElement, { key: 'ArrowRight' })
    await settle()
    expect(text(w)).toMatch(/Payee, \d+ pixels/)
    key(document.activeElement ?? document.body, { key: 'Escape' })
    await settle()
    expect(push).not.toHaveBeenCalled()
    expect(replace).not.toHaveBeenCalled()
    await w
      .findAll('thead th')
      .find((th) => th.text().startsWith('Payee'))
      ?.trigger('click')
    await settleFilters()
    expect(push).toHaveBeenCalledTimes(1)
  })
})
