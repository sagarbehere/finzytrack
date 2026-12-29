// [CAP-ACT-PAGE] [INV-16] [INV-22] The Activity page against the invented server (S0252; S-U2 Part A "The Activity page"
// "States", board 7, 8; B.5 rows "Activity list" and "Set aside"): the real API layer, paging adapter, QueryClient and
// version tracker run; only the sidecar is invented (`app/gallery/activityServer.ts`). Each state shows its own words:
// a filled list (who, status markers, the review pill, the outside row and its details on Enter), the set-aside line,
// "No changes yet.", the filtered empty state, `TRAIL_UNREADABLE`, the damaged card with "Set aside damaged records…"
// (it asks first, focus on Cancel; Cancel sends nothing; Set aside sends one request, says the server's count, and reads
// the list again; a refusal goes to the error path and the list still reads again), and the stale strip.
// Must not pass: a set-aside sent without the confirm; "Set aside" offered while the list reads; a list read's error
// shown as a toast.
import { QueryObserver, useQueryClient, type QueryClient } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, type App } from 'vue'
import { createMemoryHistory, createRouter, RouterView, type Router } from 'vue-router'

import { queryKey } from '../../../../src/api/keys'
import { installFoundations } from '../../../../src/app/install'
import { createActivityServer, type ActivityServer } from '../../../../src/app/gallery/activityServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import { installPlatform } from '../../../../src/app/shell/platform'
import ConfirmHost from '../../../../src/components/app/ConfirmHost.vue'
import { provideClipboard } from '../../../../src/components/app/clipboard'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { ActivityPage } from '../../../../src/features/activity'

const WS = HARNESS_WORKSPACE
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

/** A stage call's body without its `request_id`, which must be a lower-case UUID (S0307 fix round 1, F9). */
function withoutRequestId(body: unknown): Record<string, unknown> {
  const { request_id: id, ...rest } = (body ?? {}) as Readonly<Record<string, unknown>>
  expect(id).toMatch(UUID)
  return rest
}

// happy-dom lays nothing out: the table's region is 600 px high and 1000 px wide (the table, not the cards), and each
// block 44 px per row, as in the DataTable's own tests
const sizes = ['clientHeight', 'clientWidth', 'offsetHeight', 'offsetWidth'] as const
const saved = sizes.map((p) => Object.getOwnPropertyDescriptor(HTMLElement.prototype, p))
let width = 1000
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
  def('clientHeight', (el) => (region(el) ? 600 : 0))
  def('clientWidth', (el) => (region(el) ? width : 0))
  def('offsetWidth', (el) => (region(el) ? width : 0))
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
  vi.useRealTimers() // S0305: a test that set the system time (Date only) gives it back
  for (const w of mounted.splice(0)) w.unmount()
  dismissAllToasts()
  width = 1000
  copied.length = 0
})

interface Mounted {
  w: VueWrapper
  server: ActivityServer
  router: Router
  errors: { notices: { value: readonly unknown[] } }
  client: () => QueryClient
}

/** What ⌘C put on the clipboard, in order. */
const copied: string[] = []

async function page(server: ActivityServer, path = `/w/${WS}/activity`): Promise<Mounted> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/w/:ws/activity',
        name: 'activity',
        component: ActivityPage,
        meta: { description: 'Every change Finzytrack saved, newest first' },
      },
      // S0257 fix round 1: another page, to leave Activity and come back
      { path: '/w/:ws/other', name: 'other', component: { render: () => h('h1', 'Other') } },
    ],
  })
  let sink: { notices: { value: readonly unknown[] } } = { notices: { value: [] } }
  let qc: QueryClient | null = null
  const Root = defineComponent({
    setup() {
      qc = useQueryClient()
      provideTablePort({ apple: true })
      provideClipboard((t) => {
        copied.push(t)
        return Promise.resolve(true)
      })
      return () => h(TooltipProvider, null, () => [h('main', [h(RouterView)]), h(ConfirmHost)])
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
              // a zone this machine is not in: times are the app's zone's (BL-1048)
              ports: { timeZone: () => 'Asia/Tokyo' },
            })
            f.versions.setOpen(WS)
            f.errors.setOpenWorkspace(WS)
            sink = f.errors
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
  return { w, server, router, errors: sink, client }
}

const settle = async () => {
  for (let i = 0; i < 6; i += 1) {
    await flushPromises()
    await new Promise((r) => setTimeout(r, 0))
  }
  await nextTick()
}
const text = (w: VueWrapper) => w.text().replace(/\s+/g, ' ')
const bodyText = () => document.body.textContent.replace(/\s+/g, ' ')
const listReads = (s: ActivityServer) => s.reads.filter((r) => r.path === 'changes.list')

/** Requests held until the test lets each go, never a clock (S0305, BL-0484; S0278's `holdBandReads`, for any
 * request): a held list read answers the trail as it was when it was asked; a held mark is made when it is let go; a
 * held request whose signal aborts (Vue Query's cancel) fails at once, as a real fetch does, and leaves the queue.
 * Nothing is held until `hold` says what to hold. */
function holdReads(server: ActivityServer) {
  const respond = server.respond as unknown as (input: Request) => Promise<Response>
  interface Held {
    path: string
    query: Readonly<Record<string, string>>
    go: () => void
  }
  const held: Held[] = []
  let asked = 0
  let pick: (path: string, query: URLSearchParams) => boolean = () => false
  const fetch = (async (input: Request) => {
    const u = new URL(input.url)
    const path = u.pathname.slice(u.pathname.lastIndexOf('/') + 1)
    // S1027 (UX-11): Mark all's count of the changes it leaves (one flagged row) is not the list's read: never held
    const count =
      path === 'changes.list' && u.searchParams.get('flagged') === 'true' && u.searchParams.get('limit') === '1'
    if (count || !pick(path, u.searchParams)) return respond(input)
    asked += 1
    const gate = new Promise<void>((resolve, reject) => {
      // a request let go no longer listens for its abort (S0305 fix round 1, verifier F1: a later abort would take
      // another request out of the queue)
      const abort = () => {
        const at = held.indexOf(entry)
        if (at < 0) return
        held.splice(at, 1)
        reject(new DOMException('The read was aborted.', 'AbortError'))
      }
      const entry: Held = {
        path,
        query: Object.fromEntries(u.searchParams),
        go: () => {
          input.signal.removeEventListener('abort', abort)
          resolve()
        },
      }
      held.push(entry)
      if (input.signal.aborted) abort()
      else input.signal.addEventListener('abort', abort, { once: true })
    })
    if (path === 'changes.mark_reviewed') {
      await gate
      return respond(input)
    }
    const answer = await respond(input)
    await gate
    return answer
  }) as unknown as typeof globalThis.fetch
  return {
    server: { ...server, respond: fetch },
    /** From now on, the requests `p` picks (by the operation's name and query) are held. */
    hold: (p: (path: string, query: URLSearchParams) => boolean) => {
      pick = p
    },
    /** The requests waiting now, oldest first. */
    held: () => held.map(({ path, query }) => ({ path, query })),
    /** How many requests were held since `hold` (those let go or aborted included). */
    asked: () => asked,
    /** Every waiting request goes on, and nothing more is held. */
    releaseAll: () => {
      pick = () => false
      for (const h of held.splice(0)) h.go()
    },
  }
}

describe('a filled list (board 1)', () => {
  it('[BL-1048] each change’s time is in the app’s time zone, never the computer’s', async () => {
    const { w } = await page(createActivityServer({ count: 12 }))
    // c0 was saved at 2026-11-28T23:59:00Z: 08:59 the next day in Tokyo (UTC+9)
    expect(text(w)).toContain('2026-11-29 08:59')
    expect(text(w)).not.toContain('2026-11-28 23:59')
  })
  it('draws each change: who, its markers, the review pill, the outside row; and the Who field’s names', async () => {
    const { w } = await page(createActivityServer({ count: 12 }))
    const t = text(w)
    expect(w.get('h1').text()).toBe('Activity')
    expect(t).toContain('Every change Finzytrack saved, newest first')
    expect(t).toContain('Claude Desktop')
    expect(t).toContain('Breaks balance')
    expect(t).toContain('Breaks a reconciled balance') // spoken
    expect(t).toContain('Cannot tell')
    expect(t).toContain('Not saved')
    expect(t).toContain('Not reviewed')
    expect(t).toContain('Review mark unreadable')
    expect(t).toContain('Import my November card statement')
    expect(t).toContain('Outside change, no Undo')
    expect(t).toContain('main.beancount was changed outside Finzytrack after the change of')
    expect(t).toContain('+3 more') // two pills drawn, one more answered, two the server did not answer
    // no text field on this page (S-U2 B.8)
    expect(w.find('input[type="search"]').exists()).toBe(false)
    expect(w.find('button[aria-label="Who: All"]').exists()).toBe(true)
    expect(w.find('button[aria-label="Reviewed: All"]').exists()).toBe(true)
    // S0310 (BL-0445): the count is of changes (12), never of rows (14: two outside rows)
    expect(t).toContain('Showing 12 of 12 changes')
    expect(t).not.toContain('Showing 14')
  })

  // S0310 (BL-0445; verifier V4): a change recorded by a newer Finzytrack is a change, counted on screen as the server
  // counts it. Must not pass: its row left out of the shown count ("Showing 12 of 13 changes").
  it('"Showing N of M changes" counts a record by a newer Finzytrack, never the outside rows', async () => {
    const { w } = await page(createActivityServer({ count: 12, newer: true }))
    const t = text(w)
    expect(t).toContain('Recorded by a newer Finzytrack')
    expect(t).toContain('Showing 13 of 13 changes')
  })

  it('Enter on an outside row shows its files and the changes on either side; again hides them', async () => {
    const { w } = await page(createActivityServer({ count: 12 }))
    const outside = w.findAll('tbody').find((b) => b.text().includes('Outside change, no Undo'))
    const cell = outside?.find('[role="gridcell"][tabindex]')
    if (cell === undefined) throw new Error('no outside row')
    await cell.trigger('focus')
    ;(cell.element as HTMLElement).focus()
    await cell.trigger('keydown', { key: 'Enter' })
    await settle()
    expect(text(w)).toContain('Files changed outside: main.beancount')
    expect(text(w)).toContain('Next Finzytrack change:')
    expect(text(w)).toContain('Outside changes show only with no filter but the period.')
    const again = w.findAll('tbody').find((b) => b.text().includes('Outside change, no Undo'))
    await again?.find('[role="gridcell"][tabindex]').trigger('keydown', { key: 'Enter' })
    await settle()
    expect(text(w)).not.toContain('Files changed outside')
  })

  it('a filter but the period: no outside rows, and a line says so', async () => {
    const { w, server } = await page(createActivityServer({ count: 12 }), `/w/${WS}/activity?reviewed=false`)
    expect(text(w)).toContain('Outside changes show only with no filter but the period.')
    expect(text(w)).not.toContain('Outside change, no Undo')
    expect(listReads(server).at(-1)?.query).toMatchObject({ reviewed: 'false' })
  })
})

// S1027 (the UX red team's UX-3, INV-22): a change that was not saved, or whose save cannot be told, keeps its plan's
// net effect (the trail records it); the list says what the figures are. Must not pass: pills under "Not saved" with no
// word that they did not happen.
describe('the Net effect cell by outcome (S1027, UX-3)', () => {
  it('"Would have changed:" for a change not saved, "If saved:" for one that cannot be told, nothing for a saved one', async () => {
    const { w } = await page(createActivityServer({ count: 12 }))
    const net = (id: string) => {
      const body = w.find(`tbody[id$="-b-${id}"]`)
      const heads = w.findAll('thead th').map((th) => th.text().trim())
      return body.findAll('[role="gridcell"]')[heads.indexOf('Net effect')]?.text().replace(/\s+/g, ' ') ?? ''
    }
    expect(net('c3')).toMatch(/^Would have changed: ?Liabilities:Card −70\.00 EUR/)
    expect(net('c2')).toMatch(/^If saved: ?Expenses/)
    expect(net('c0')).toMatch(/^Liabilities:Card −100\.35 EUR/)
  })
})

describe('the set-aside line (board 8)', () => {
  it('names how many changes have records set aside', async () => {
    const { w } = await page(createActivityServer({ count: 3, setAside: 2 }))
    expect(text(w)).toContain(
      '2 changes have damaged records set aside. They are not in this list and cannot be undone.',
    )
  })
  it('one change, and a count that cannot be told', async () => {
    const one = await page(createActivityServer({ count: 3, setAside: 1 }))
    expect(text(one.w)).toContain(
      '1 change has damaged records set aside. It is not in this list and cannot be undone.',
    )
    one.w.unmount()
    const unknown = await page(createActivityServer({ count: 3, setAside: null }))
    expect(text(unknown.w)).toContain('Finzytrack cannot tell whether damaged records were set aside.')
  })
  it('nothing when none is set aside', async () => {
    const { w } = await page(createActivityServer({ count: 3, setAside: 0 }))
    expect(text(w)).not.toContain('set aside')
  })
})

// S0305 fix round 1 (verifier F1): the hold helper itself
describe('the test helper holdReads', () => {
  it('must not pass: a request let go and then aborted takes a later held request out of the queue', async () => {
    const hold = holdReads(createActivityServer({ count: 3 }))
    const fetch = hold.server.respond as unknown as (input: Request) => Promise<Response>
    const list = (signal?: AbortSignal) =>
      new Request(`http://127.0.0.1:9/api/w/${WS}/ops/changes.list`, signal === undefined ? {} : { signal })
    const first = new AbortController()
    hold.hold((path) => path === 'changes.list')
    const answered = fetch(list(first.signal))
    await settle()
    hold.releaseAll()
    expect((await answered).status).toBe(200)
    hold.hold((path) => path === 'changes.list')
    const later = fetch(list())
    await settle()
    first.abort() // the first request's signal ends after its answer, as a left page's does
    expect(hold.held()).toHaveLength(1)
    hold.releaseAll()
    expect((await later).status).toBe(200)
  })
})

describe('the empty states (board 7)', () => {
  it('no change at all: "No changes yet.", no button', async () => {
    const { w } = await page(createActivityServer({ count: 0 }))
    expect(text(w)).toContain('No changes yet.')
    expect(text(w)).toContain('Changes you or an AI save appear here.')
    expect(w.findAll('button').some((b) => b.text() === 'Clear filters')).toBe(false)
  })
  it('filters that match nothing: the filtered words and Clear filters, which leaves All', async () => {
    const { w, router } = await page(createActivityServer({ count: 0 }), `/w/${WS}/activity?period=mtd`)
    expect(text(w)).toContain('No changes match these filters.')
    expect(text(w)).toContain('Clear a filter or choose a longer period.')
    const clear = w.findAll('button').find((b) => b.text() === 'Clear filters')
    await clear?.trigger('click')
    await new Promise((r) => setTimeout(r, 200))
    await settle()
    expect(router.currentRoute.value.query).toEqual({})
  })
})

describe('the read’s errors (board 8)', () => {
  it('TRAIL_UNREADABLE: the registry’s words with Try again; never a toast', async () => {
    const server = createActivityServer({ count: 3, state: 'unreadable' })
    const { w, errors } = await page(server)
    expect(text(w)).toContain('Finzytrack could not read its activity list.')
    expect(text(w)).toContain('Try again in a moment.')
    expect(w.findAll('button').some((b) => b.text() === 'Try again')).toBe(true)
    expect(w.findAll('button').some((b) => b.text().startsWith('Set aside'))).toBe(false)
    expect(errors.notices.value).toHaveLength(0)
    expect(toastEntries.value).toHaveLength(0)
    server.setState('ok')
    await w
      .findAll('button')
      .find((b) => b.text() === 'Try again')
      ?.trigger('click')
    await settle()
    expect(text(w)).toContain('Claude Desktop')
  })

  it('a re-read that fails with rows on screen: the stale strip, the rows kept; never a toast', async () => {
    const server = createActivityServer({ count: 3 })
    const { w, client, errors } = await page(server)
    server.failReads(1)
    // ⌘R's path: the ledger queries on screen read again
    await client().invalidateQueries({ queryKey: ['ws', WS] })
    await settle()
    expect(text(w)).toContain('Could not update the activity list. Showing what was read at')
    expect(text(w)).toContain('Claude Desktop')
    expect(errors.notices.value).toHaveLength(0)
  })
})

describe('Set aside damaged records (INV-16)', () => {
  const pressSetAside = async (w: VueWrapper) => {
    const b = w.findAll('button').find((x) => x.text() === 'Set aside damaged records…')
    if (b === undefined) throw new Error('no Set aside button')
    await b.trigger('click')
    await settle()
  }
  const dialogButton = (label: string) =>
    [...document.querySelectorAll<HTMLButtonElement>('[role="alertdialog"] button')].find(
      (b) => b.textContent.trim() === label,
    )

  it('the damaged card: the registry’s words, "Set aside damaged records…" first, Copy diagnostics', async () => {
    const { w } = await page(createActivityServer({ count: 3, state: 'damaged' }))
    expect(text(w)).toContain('Finzytrack cannot show its activity list: a change record in it is damaged.')
    expect(text(w)).toContain('Set aside the damaged change records, then show the list again.')
    const labels = w.findAll('button').map((b) => b.text())
    expect(labels).toContain('Set aside damaged records…')
    expect(labels).not.toContain('Try again') // not retryable: the record stays damaged until it is set aside
  })

  it('asks first, focus on Cancel; Cancel sends nothing', async () => {
    const server = createActivityServer({ count: 3, state: 'damaged' })
    const { w } = await page(server)
    await pressSetAside(w)
    expect(bodyText()).toContain('Set aside the damaged change records?')
    expect(bodyText()).toContain(
      'Finzytrack moves them out of the activity list into a folder beside it. Nothing is deleted, and nothing in your ledger changes. The changes they belong to can no longer be undone.',
    )
    expect(document.activeElement?.textContent.trim()).toBe('Cancel')
    dialogButton('Cancel')?.click()
    await settle()
    expect(server.reads.some((r) => r.path === 'changes.set_aside_damaged')).toBe(false)
  })

  it('Set aside sends one request, says the server’s count, and the list reads again', async () => {
    const server = createActivityServer({ count: 3, state: 'damaged' })
    const { w } = await page(server)
    await pressSetAside(w)
    dialogButton('Set aside')?.click()
    await settle()
    const asides = server.reads.filter((r) => r.path === 'changes.set_aside_damaged')
    expect(asides.map((r) => Object.keys(withoutRequestId(r.body)))).toEqual([[]]) // its request id alone (S0307, F9)
    expect(toastEntries.value.map((t) => t.title)).toContain('Set aside 2 damaged changes.')
    expect(text(w)).toContain('Claude Desktop')
    expect(text(w)).toContain('2 changes have damaged records set aside.')
  })

  // S1057 (BL-1043; owner, 2026-12-29: "Fixes the band bug"): a set-aside changes the change log, so every read of
  // it on screen reads again, the alert band's too (before, only the list did, and the band kept its answer until the
  // next ledger change). Must not pass: the band's read left as it was.
  it('[BL-1043] Set aside reads every read of the change log again, the alert band’s too', async () => {
    const server = createActivityServer({ count: 3, state: 'damaged' })
    const { w, client } = await page(server)
    let bandReads = 0
    const band = new QueryObserver(client(), {
      queryKey: [...queryKey('/api/w/{ws}/ops/changes.list', { path: { ws: WS }, query: { flagged: true } })],
      queryFn: () => {
        bandReads += 1
        return Promise.resolve({ items: [] })
      },
      retry: false,
    })
    const stop = band.subscribe(() => undefined)
    await settle()
    expect(bandReads).toBe(1)
    await pressSetAside(w)
    dialogButton('Set aside')?.click()
    await settle()
    expect(bandReads).toBe(2)
    stop()
  })

  it('a refusal goes to the error path in the registry’s words; the list reads again', async () => {
    const server = createActivityServer({ count: 3, state: 'damaged' })
    const { w, errors } = await page(server)
    server.failSetAside(1)
    const before = listReads(server).length
    await pressSetAside(w)
    dialogButton('Set aside')?.click()
    await settle()
    expect(errors.notices.value.length).toBe(1)
    expect(JSON.stringify(errors.notices.value)).toContain('TRAIL_SET_ASIDE_FAILED')
    expect(toastEntries.value.map((t) => t.title)).not.toContain('Set aside 2 damaged changes.')
    expect(listReads(server).length).toBeGreaterThan(before)
    expect(text(w)).toContain('a change record in it is damaged')
  })
})

describe('the card layout under 640 px of the table’s width (D7, board 3)', () => {
  it('two-line cards with their checkbox; one pill and the count of the rest', async () => {
    width = 400
    const { w } = await page(createActivityServer({ count: 5 }))
    const cards = w.findAll('td.ft-card')
    expect(cards.length).toBeGreaterThan(0)
    expect(cards[0]?.find('.ft-card-meta').text()).toContain('Claude Desktop')
    expect(cards[0]?.find('.ft-cell-select').exists()).toBe(true)
    // BL-0427: the cards are rows 1, 2, 3…
    expect(cards.slice(0, 3).map((c) => c.element.closest('tr')?.getAttribute('aria-rowindex'))).toEqual([
      '1',
      '2',
      '3',
    ])
  })
})

// S0255 (the S0252 verifier's F4, F5, F9 and F3; repros C1, C2, S1, W1-W3 adopted)
describe('[BL-0442] F4: ⌘C counts changes and outside changes apart', () => {
  const copyFrom = async (w: VueWrapper, cell: ReturnType<VueWrapper['find']>, keys: string[]) => {
    ;(cell.element as HTMLElement).focus()
    await cell.trigger('focus')
    for (const key of keys) {
      await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key, metaKey: true })
      await settle()
    }
  }
  it('C1: must not pass: ⌘C on an outside row says it copied a change', async () => {
    const { w } = await page(createActivityServer({ count: 12 }))
    const outside = w.findAll('tbody').find((b) => b.text().includes('Outside change, no Undo'))
    const cell = outside?.find('[role="gridcell"][tabindex]')
    if (cell === undefined) throw new Error('no outside row')
    await copyFrom(w, cell, ['c'])
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Copied 1 outside change.'])
  })
  it('C2: must not pass: ⌘A then ⌘C with 12 changes and 2 outside rows says "Copied 14 changes."', async () => {
    const { w } = await page(createActivityServer({ count: 12 }))
    await copyFrom(w, w.find('[role="gridcell"][tabindex]'), ['a', 'c'])
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Copied 12 changes and 2 outside changes.'])
  })
})

describe('[BL-0442] F5: a trail damaged while rows are on screen', () => {
  it('S1: the stale strip offers "Set aside damaged records…", which asks first and then reads the list again', async () => {
    const server = createActivityServer({ count: 3 })
    const { w, client } = await page(server)
    server.setState('damaged')
    await client().invalidateQueries({ queryKey: ['ws', WS] })
    await settle()
    expect(text(w)).toContain('Could not update the activity list. Showing what was read at')
    expect(text(w)).toContain('a change record in it is damaged')
    const b = w.findAll('button').find((x) => x.text() === 'Set aside damaged records…')
    if (b === undefined) throw new Error('no Set aside button in the strip')
    await b.trigger('click')
    await settle()
    expect(document.activeElement?.textContent.trim()).toBe('Cancel')
    ;[...document.querySelectorAll<HTMLButtonElement>('[role="alertdialog"] button')]
      .find((x) => x.textContent.trim() === 'Set aside')
      ?.click()
    await settle()
    const asides = server.reads.filter((r) => r.path === 'changes.set_aside_damaged')
    expect(asides.map((r) => Object.keys(withoutRequestId(r.body)))).toEqual([[]]) // its request id alone (S0307, F9)
    expect(toastEntries.value.map((t) => t.title)).toContain('Set aside 2 damaged changes.')
    expect(text(w)).not.toContain('Could not update the activity list.')
  })
  // @regression-guard (S0255): the must-pass beside S1
  it('must not pass: the strip offers it for an error that is not a damaged record', async () => {
    const server = createActivityServer({ count: 3 })
    const { w, client } = await page(server)
    server.failReads(1)
    await client().invalidateQueries({ queryKey: ['ws', WS] })
    await settle()
    expect(text(w)).toContain('Could not update the activity list.')
    expect(w.findAll('button').map((b) => b.text())).not.toContain('Set aside damaged records…')
  })
})

describe('[BL-0442] F9: the help of "Review mark unreadable" is seen, not only heard', () => {
  it('must not pass: the help in a screen-reader-only element', async () => {
    const { w } = await page(createActivityServer({ count: 5 }))
    const help = w.findAll('span').find((s) => s.text() === 'Finzytrack cannot read this change’s review mark.')
    if (help === undefined) throw new Error('no help')
    expect(help.element.closest('.sr-only')).toBeNull()
    expect(help.classes()).not.toContain('sr-only')
  })
})

describe('[BL-0444] a claimed name never reads as You or AI Assistant: the agent mark wherever a party is drawn', () => {
  const HOSTILE = ['Claude Desktop, saved by You', 'AI  Assistant']
  /** A Who cell's parts in order: its words, and "[agent]" where the mark is drawn (the icon, hidden from screen
   * readers, followed by its screen-reader words). */
  const marked = (el: Element): string => {
    let out = ''
    const visit = (n: Node) => {
      if (n instanceof Element && n.matches('svg[data-agent-mark]')) {
        expect(n.getAttribute('aria-hidden')).toBe('true')
        const words = n.nextElementSibling
        expect(words?.classList.contains('sr-only')).toBe(true)
        expect(words?.textContent).toBe(' (agent)')
        out += '[agent]'
        return
      }
      if (
        n instanceof Element &&
        n.classList.contains('sr-only') &&
        n.previousElementSibling?.matches('svg[data-agent-mark]')
      )
        return
      if (n.nodeType === Node.TEXT_NODE) out += n.textContent ?? ''
      n.childNodes.forEach(visit)
    }
    visit(el)
    return out.replace(/\s+/g, ' ').trim()
  }
  it('the Who column: the mark after every agent’s name, never after You', async () => {
    const { w } = await page(createActivityServer({ count: 12, agents: HOSTILE }))
    const whos = w.findAll('[role="gridcell"]').map((c) => marked(c.element))
    expect(whos).toContain('Claude Desktop, saved by You[agent]')
    expect(whos).toContain('AI Assistant[agent], saved by You')
    expect(whos).toContain('You')
    expect(whos).not.toContain('You[agent]')
    expect(text(w)).toContain('Claude Desktop, saved by You (agent)')
  })
  it('a nameless agent: "An agent" with the icon after it, and no spoken "(agent)" (verifier F1)', async () => {
    const { w } = await page(createActivityServer({ count: 12, agents: [''] }))
    const cells = w.findAll('[role="gridcell"]').filter((c) => c.text().startsWith('An agent'))
    // the cell's text is what a screen reader reads and a copy holds: "An agent" already says it
    expect(cells.map((c) => c.text().replace(/\s+/g, ' ').trim()).sort()).toEqual([
      'An agent',
      'An agent',
      'An agent, saved by You',
    ])
    for (const c of cells) {
      expect(c.text()).not.toContain('(agent)')
      expect(c.find('.sr-only').exists()).toBe(false)
      // the icon, hidden from screen readers, right after the words "An agent"
      const mark = c.element.querySelector('svg[data-agent-mark]')
      expect(mark?.getAttribute('aria-hidden')).toBe('true')
      let before = mark?.previousSibling ?? null
      while (before !== null && (before.textContent ?? '') === '') before = before.previousSibling // Vue's anchors
      expect(before?.textContent).toBe('An agent')
      expect(c.element.querySelectorAll('svg[data-agent-mark]')).toHaveLength(1)
    }
  })
  it('⌘C’s Who: the mark’s words after the name, as a screen reader hears it', async () => {
    const { w } = await page(createActivityServer({ count: 12, agents: HOSTILE }))
    const cell = w.find('[role="gridcell"][tabindex]')
    ;(cell.element as HTMLElement).focus()
    await cell.trigger('focus')
    for (const key of ['a', 'c']) {
      await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key, metaKey: true })
      await settle()
    }
    const all = copied.join('\n')
    expect(all).toContain('Claude Desktop, saved by You (agent)')
    expect(all).toContain('AI  Assistant (agent), saved by You')
    expect(all).not.toContain('(an agent)')
  })
  it('the Who menu’s choices and button: the mark on every name, none on the fixed choices', async () => {
    const { w } = await page(createActivityServer({ count: 12, agents: HOSTILE }))
    const trigger = w.find('button[aria-label="Who: All"]')
    await trigger.trigger('pointerdown', { button: 0, ctrlKey: false })
    await trigger.trigger('keydown', { key: 'Enter' })
    await settle()
    const items = [...document.querySelectorAll('[role="menuitemradio"]')].map((i) => marked(i))
    expect(items).toEqual(['All', 'You', 'AI Assistant', 'Claude Desktop, saved by You[agent]', 'AI Assistant[agent]'])
  })
  it('the chosen name on the Who button, whole, with its mark; its name says "(agent)"', async () => {
    const long = `AI Assistant ${'x'.repeat(80)}`
    const { w } = await page(
      createActivityServer({ count: 12, agents: [long] }),
      `/w/${WS}/activity?client=${encodeURIComponent(long)}`,
    )
    const trigger = w.find(`button[aria-label="Who: ${long} (agent)"]`)
    expect(trigger.exists()).toBe(true)
    expect(marked(trigger.element)).toBe(`Who${long}[agent]`)
    expect(trigger.find('.truncate').exists()).toBe(false)
  })
  it('the card’s line of who and when', async () => {
    width = 400
    const { w } = await page(createActivityServer({ count: 5, agents: HOSTILE }))
    const meta = w.findAll('td.ft-card')[0]?.find('.ft-card-meta')
    expect(meta === undefined ? '' : marked(meta.element)).toContain('Claude Desktop, saved by You[agent]')
  })
})

// S0257 (U2-7): Looks right, Mark all reviewed, ⌥J (⌥N until S0294) (S-U2 Part A "The Activity page" Actions, States
// "Stale"; D1, D2; B.5 row "Mark reviewed")
describe('[CAP-ACT-REVIEWED] [INV-22] Looks right (⌥R, the menu) and ⌥J', () => {
  const marks = (s: ActivityServer) => s.reads.filter((r) => r.path === 'changes.mark_reviewed')
  const rowOf = (w: VueWrapper, id: string) => w.find(`tbody[id$="-b-${id}"]`)
  const focusRow = async (w: VueWrapper, id: string) => {
    const cell = rowOf(w, id).find('[role="gridcell"]')
    ;(cell.element as HTMLElement).focus()
    await cell.trigger('focus')
    await settle()
  }
  const activeRowId = () => document.activeElement?.closest('tbody')?.id.replace(/^.*-b-/, '') ?? null
  const press = async (w: VueWrapper, code: string, key: string) => {
    await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key, code, altKey: true })
    await settle()
  }

  it('⌥R marks the focused change by its id alone; the pill goes and focus stays on the row', async () => {
    const server = createActivityServer({ count: 12 })
    const { w } = await page(server)
    expect(rowOf(w, 'c0').text()).toContain('Not reviewed')
    await focusRow(w, 'c0')
    await press(w, 'KeyR', '®')
    expect(marks(server).map((r) => withoutRequestId(r.body))).toEqual([{ change_ids: ['c0'] }])
    expect(rowOf(w, 'c0').text()).not.toContain('Not reviewed')
    expect(activeRowId()).toBe('c0')
    // no toast for a mark that worked; the live line says it
    expect(toastEntries.value).toHaveLength(0)
    expect(bodyText()).toContain('Marked as reviewed.')
  })

  it('two presses send two different request ids (one per press; S0307 fix round 3, Q2)', async () => {
    const server = createActivityServer({ count: 12 })
    const { w } = await page(server)
    const open = w
      .findAll('tbody[id*="-b-"]')
      .filter((b) => b.text().includes('Not reviewed'))
      .map((b) => b.attributes('id')?.replace(/^.*-b-/, '') ?? '')
    expect(open.length).toBeGreaterThanOrEqual(2)
    for (const id of open.slice(0, 2)) {
      await focusRow(w, id)
      await press(w, 'KeyR', '®')
      await settle()
    }
    const ids = marks(server).map((r) => (r.body as Readonly<Record<string, unknown>>)['request_id'])
    expect(ids).toHaveLength(2)
    expect(ids[0]).toMatch(UUID)
    expect(ids[1]).toMatch(UUID)
    expect(ids[0]).not.toEqual(ids[1])
  })

  it('a mark that could not be made says so, and the pill stays', async () => {
    const server = createActivityServer({ count: 12 })
    server.refuseMarks(['c0'])
    const { w } = await page(server)
    await focusRow(w, 'c0')
    await press(w, 'KeyR', '®')
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Could not mark this change as reviewed.'])
    expect(rowOf(w, 'c0').text()).toContain('Not reviewed')
  })

  it('must not pass: ⌥R from a stale list sends a mark', async () => {
    const server = createActivityServer({ count: 12 })
    const { w, client } = await page(server)
    server.failReads(5)
    await client().invalidateQueries({ queryKey: ['ws', WS, 'trail'] }) // the change log's reads (S1057)
    await settle()
    expect(text(w)).toContain('Could not update the activity list.')
    await focusRow(w, 'c0')
    await press(w, 'KeyR', '®')
    expect(marks(server)).toHaveLength(0)
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Try again first: the list may be out of date.'])
  })

  // S0305 (BL-0484): the first mark is held until the test lets it go, so the second press meets it running
  it('must not pass: a second ⌥R while the first mark runs sends a second mark @regression-guard', async () => {
    const server = createActivityServer({ count: 12 })
    const hold = holdReads(server)
    const { w } = await page(hold.server)
    await focusRow(w, 'c0')
    hold.hold((path) => path === 'changes.mark_reviewed')
    const cell = w.find('[role="gridcell"][tabindex="0"]')
    await cell.trigger('keydown', { key: '®', code: 'KeyR', altKey: true })
    await cell.trigger('keydown', { key: '®', code: 'KeyR', altKey: true })
    await settle()
    expect(hold.asked()).toBe(1)
    hold.releaseAll()
    await settle()
    expect(marks(server)).toHaveLength(1)
  })

  it('⌥R on an outside row or a reviewed change sends nothing', async () => {
    const server = createActivityServer({ count: 12 })
    const { w } = await page(server)
    await focusRow(w, 'outside-c1')
    await press(w, 'KeyR', '®')
    await focusRow(w, 'c1')
    await press(w, 'KeyR', '®')
    expect(marks(server)).toHaveLength(0)
  })

  it('the row’s ⋯ menu offers Looks right with its key; its press marks the change', async () => {
    const server = createActivityServer({ count: 12 })
    const { w } = await page(server)
    await focusRow(w, 'c0')
    await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key: 'F10', shiftKey: true })
    await settle()
    const item = [...document.querySelectorAll('[role="menuitem"]')].find((e) => e.textContent.includes('Looks right'))
    expect(item?.textContent).toContain('⌥R')
    ;(item as HTMLElement).click()
    await settle()
    expect(marks(server).map((r) => withoutRequestId(r.body))).toEqual([{ change_ids: ['c0'] }])
  })

  // S0294 (BL-0507; conventions §5, JA-3): "next needing you" is ⌥J on every page; a Mac's ⌥J types ∆, so the key is
  // matched by its place (`KeyJ`)
  it('⌥J moves focus to the next change not reviewed, skipping reviewed and outside rows, then wraps', async () => {
    const server = createActivityServer({ count: 12 })
    const { w } = await page(server)
    await focusRow(w, 'c1')
    await press(w, 'KeyJ', '∆')
    expect(activeRowId()).toBe('c4')
    await press(w, 'KeyJ', '∆')
    expect(activeRowId()).toBe('c5')
    await focusRow(w, 'c10')
    await press(w, 'KeyJ', '∆')
    expect(activeRowId()).toBe('c0')
    expect(server.reads.filter((r) => r.path === 'changes.mark_reviewed')).toHaveLength(0)
  })

  it('⌥J with no other change to review says so and moves nothing', async () => {
    const server = createActivityServer({ count: 2 })
    const { w } = await page(server)
    await focusRow(w, 'c0')
    await press(w, 'KeyJ', '∆')
    expect(activeRowId()).toBe('c0')
    expect(toastEntries.value.map((t) => t.title)).toEqual(['No other loaded change needs a review.'])
  })

  it('S0294: must not pass: ⌥N still moves to the next change not reviewed (⌥N is "New …", and Activity has none)', async () => {
    const server = createActivityServer({ count: 12 })
    const { w } = await page(server)
    await focusRow(w, 'c1')
    await press(w, 'KeyN', 'Dead')
    expect(activeRowId()).toBe('c1')
    expect(toastEntries.value).toEqual([])
  })

  it('S0294: the row menu’s "Next not reviewed" names ⌥J, and pressing it moves to the next change', async () => {
    const server = createActivityServer({ count: 12 })
    const { w } = await page(server)
    await focusRow(w, 'c1')
    await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key: 'F10', shiftKey: true })
    await settle()
    const item = [...document.querySelectorAll('[role="menuitem"]')].find((e) =>
      e.textContent.includes('Next not reviewed'),
    )
    expect(item?.textContent).toContain('⌥J')
    expect(item?.textContent).not.toContain('⌥N')
    ;(item as HTMLElement).click()
    await settle()
    expect(activeRowId()).toBe('c4')
  })
})

describe('[CAP-ACT-REVIEWED] [INV-22] [INV-13] Mark all reviewed (N) (D2)', () => {
  const button = (w: VueWrapper) => w.findAll('button').find((b) => /^Mark (all|\d[\d,]*) reviewed/.test(b.text()))

  it('shown only while Reviewed is "Not reviewed" (never with the broken-balance filter), with the list’s count', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    expect(button((await page(server)).w)).toBeUndefined()
    const { w } = await page(server, `/w/${WS}/activity?reviewed=false`)
    // S1027 (UX-11): the changes it marks, and the ones it leaves (must not pass: the list's 5, which counts them)
    expect(button(w)?.text()).toBe('Mark 3 reviewed (2 need a look)')
    expect(button((await page(server, `/w/${WS}/activity?reviewed=false&flagged=true`)).w)).toBeUndefined()
  })

  it('one press: the list’s filters, through the newest change on screen, skip_flagged; the exact toast; the list again', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const { w } = await page(server, `/w/${WS}/activity?reviewed=false`)
    const before = listReads(server).length
    await button(w)?.trigger('click')
    await settle()
    const sent = server.reads.filter((r) => r.path === 'changes.mark_reviewed').map((r) => withoutRequestId(r.body))
    expect(sent).toEqual([{ reviewed: false, through: 'c0', skip_flagged: true }])
    expect(toastEntries.value.map((t) => [t.title, t.body])).toEqual([
      ['Marked 3 changes as reviewed.', '2 that broke a reconciled balance were left: review each one.'],
    ])
    // the list is read again: only the two changes that broke a balance are left
    expect(listReads(server).length).toBeGreaterThan(before)
    const ids = w.findAll('tbody[id*="-b-"]').map((b) => b.attributes('id')?.replace(/^.*-b-/, ''))
    expect(ids).toEqual(['c0', 'c10'])
    expect(server.marked()).not.toContain('c0')
    expect(server.marked()).not.toContain('c10')
  })

  it('must not pass: a press while the list is stale sends a mark', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const { w, client } = await page(server, `/w/${WS}/activity?reviewed=false`)
    server.failReads(5)
    await client().invalidateQueries({ queryKey: ['ws', WS, 'trail'] }) // the change log's reads (S1057)
    await settle()
    expect(button(w)?.attributes('aria-disabled')).toBe('true')
    await button(w)?.trigger('click')
    await settle()
    expect(server.reads.filter((r) => r.path === 'changes.mark_reviewed')).toHaveLength(0)
    // fix round 2 (verifier R2 F4): the press says why
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Try again first: the list may be out of date.'])
  })

  // S0305 (BL-0484): the new filter's first page is held, so the old rows are on screen while the test presses
  it('must not pass: a press while the rows on screen are another filter’s (the new filter’s first page reads) @regression-guard', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const hold = holdReads(server)
    const { w, router } = await page(hold.server, `/w/${WS}/activity?reviewed=false`)
    expect(button(w)?.attributes('aria-disabled')).toBeUndefined()
    hold.hold((path) => path === 'changes.list')
    await router.push(`/w/${WS}/activity?reviewed=false&kind=assistant`)
    await settle()
    expect(hold.held().map((r) => r.query['kind'])).toEqual(['assistant']) // the new filter's first page is read
    expect(button(w)?.text()).toMatch(/^Mark /) // the old rows, still shown
    expect(button(w)?.attributes('aria-disabled')).toBe('true')
    await button(w)?.trigger('click')
    await settle()
    expect(server.reads.filter((r) => r.path === 'changes.mark_reviewed')).toHaveLength(0)
    hold.releaseAll()
    await settle()
    expect(server.reads.filter((r) => r.path === 'changes.mark_reviewed')).toHaveLength(0)
  })

  // S1027 (the UX red team's UX-11): the count is the server's, for the list's own filters (a second read: the same
  // filters, flagged), so a filtered list counts its own; with that read failed the button says no number
  it('UX-11: with no flagged change in the list the button counts them all; a failed count read gives no number', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 1000 })
    const { w } = await page(server, `/w/${WS}/activity?reviewed=false`)
    // c0 is the one flagged; the other four are marked
    expect(button(w)?.text()).toBe('Mark 4 reviewed (1 needs a look)')
    const { w: w2 } = await page(server, `/w/${WS}/activity?reviewed=false&kind=assistant`)
    expect(button(w2)?.text()).toBe('Mark all reviewed (2)')
    const counts = server.reads.filter((r) => r.path === 'changes.list' && r.query['flagged'] === 'true')
    expect(counts.map((r) => r.query)).toContainEqual({
      reviewed: 'false',
      kind: 'assistant',
      flagged: 'true',
      limit: '1',
    })
  })

  it('UX-11: must not pass: the list’s total shown while the count of changes it leaves is unknown', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const respond = server.respond as unknown as (input: Request) => Promise<Response>
    const failing = {
      ...server,
      respond: (async (input: Request) => {
        const url = new URL(input.url)
        if (url.pathname.endsWith('changes.list') && url.searchParams.get('flagged') === 'true')
          return new Response(
            JSON.stringify({
              error: {
                code: 'TRAIL_UNREADABLE',
                class: 'unavailable',
                message: 'Finzytrack could not read its activity list.',
                data_safe: true,
                next_step: 'Try again in a moment. If it keeps happening, copy the diagnostics and report a problem.',
                issues: [],
                retryable: true,
                retry_after_ms: null,
                details: null,
                correlation_id: 'x',
                outcome: null, // S1052: the server's outcome for the code
              },
            }),
            { status: 503, headers: { 'Content-Type': 'application/json' } },
          )
        return respond(input)
      }) as unknown as typeof globalThis.fetch,
    }
    const { w } = await page(failing, `/w/${WS}/activity?reviewed=false`)
    expect(button(w)?.text()).toBe('Mark all reviewed')
    expect(toastEntries.value).toEqual([])
  })

  it('changes that could not be marked are counted apart, with a generic cause', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    server.refuseMarks(['c4'])
    const { w } = await page(server, `/w/${WS}/activity?reviewed=false`)
    await button(w)?.trigger('click')
    await settle()
    expect(toastEntries.value.map((t) => [t.tone, t.title, t.body])).toEqual([
      [
        'warning',
        'Marked 2 changes as reviewed.',
        '2 that broke a reconciled balance were left: review each one. 1 could not be marked. Try again.',
      ],
    ])
  })
})

// S0257 fix round 1 (verifier F1-F4, data-safety red team F1-F3; repros V1-V3, A3, A4, A7 adopted)
describe('[CAP-ACT-REVIEWED] [INV-22] fix round 1', () => {
  const marks = (s: ActivityServer) => s.reads.filter((r) => r.path === 'changes.mark_reviewed')
  const rowOf = (w: VueWrapper, id: string) => w.find(`tbody[id$="-b-${id}"]`)
  const focusRow = async (w: VueWrapper, id: string) => {
    const cell = rowOf(w, id).find('[role="gridcell"]')
    ;(cell.element as HTMLElement).focus()
    await cell.trigger('focus')
    await settle()
  }
  const pressR = async (w: VueWrapper) => {
    await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key: '®', code: 'KeyR', altKey: true })
    await settle()
  }
  const button = (w: VueWrapper) => w.findAll('button').find((b) => /^Mark (all|\d[\d,]*) reviewed/.test(b.text()))
  const live = () => document.querySelector('main p[aria-live="polite"].sr-only')?.textContent ?? ''

  it('V1: must not pass: a change marked by ⌥R reads "Not reviewed" again after a filter round trip', async () => {
    const server = createActivityServer({ count: 12 })
    const { w, router } = await page(server)
    await focusRow(w, 'c0')
    await pressR(w)
    expect(server.marked()).toContain('c0')
    await router.push(`/w/${WS}/activity?reviewed=true`)
    await settle()
    await router.push(`/w/${WS}/activity`)
    await settle()
    expect(rowOf(w, 'c0').text()).not.toContain('Not reviewed')
  })

  it('V1, another filter’s cached list shown again while it reads: its rows keep the mark made after they were read @regression-guard', async () => {
    const server = createActivityServer({ count: 12 })
    const hold = holdReads(server)
    // each step at its own instant (Date only; the timers stay real), so "read before the mark" never rests on a
    // millisecond passing between two steps
    const t0 = Date.parse('2026-12-04T10:00:00Z')
    vi.setSystemTime(t0)
    const { w, router, client } = await page(hold.server, `/w/${WS}/activity?reviewed=false`)
    vi.setSystemTime(t0 + 1000)
    await router.push(`/w/${WS}/activity`)
    await settle()
    await focusRow(w, 'c0')
    vi.setSystemTime(t0 + 2000)
    await pressR(w)
    expect(server.marked()).toContain('c0')
    // S0305: the list on screen is read again after the mark (a newer ledger, a refocus), so the last read started
    // after the mark while the cached list was read before it (must not pass: cached rows timed by the last read's
    // start; S0257's `cached-rows-newest-start`, which this test had stopped catching once ⌥R no longer read the
    // list on screen again)
    vi.setSystemTime(t0 + 2500)
    await client().invalidateQueries({ queryKey: ['ws', WS, 'trail'] }) // the change log's reads (S1057)
    await settle()
    // the "Not reviewed" list, read before the mark, is cached and out of date: it shows while it reads again (held)
    hold.hold((path, q) => path === 'changes.list' && q.get('reviewed') === 'false')
    vi.setSystemTime(t0 + 3000)
    await router.push(`/w/${WS}/activity?reviewed=false`)
    await settle()
    expect(hold.held()).toHaveLength(1)
    expect(rowOf(w, 'c0').exists()).toBe(true)
    expect(rowOf(w, 'c0').text()).not.toContain('Not reviewed')
    hold.releaseAll()
    await settle()
    expect(rowOf(w, 'c0').exists()).toBe(false) // the server's word: it is reviewed now
  })

  it('V2: must not pass: a change marked by ⌥R reads "Not reviewed" after leaving Activity and coming back @regression-guard', async () => {
    const server = createActivityServer({ count: 12 })
    const { w, router } = await page(server)
    await focusRow(w, 'c0')
    await pressR(w)
    await router.push(`/w/${WS}/other`)
    await settle()
    await router.push(`/w/${WS}/activity`)
    await settle()
    expect(rowOf(w, 'c0').exists()).toBe(true)
    expect(rowOf(w, 'c0').text()).not.toContain('Not reviewed')
  })

  it('fix round 3: after ⌥R the list on screen is not read again (focus stays); a list read later sees the mark', async () => {
    const server = createActivityServer({ count: 12 })
    const { w, client } = await page(server)
    const own = () => server.reads.filter((r) => r.path === 'changes.list' && r.query['kind'] === undefined).length
    const before = own()
    await focusRow(w, 'c0')
    await pressR(w)
    await settle()
    expect(own()).toBe(before)
    expect(rowOf(w, 'c0').text()).not.toContain('Not reviewed')
    expect(document.activeElement?.closest('tbody')?.id.endsWith('-b-c0')).toBe(true)
    const lists = client()
      .getQueryCache()
      .findAll({ queryKey: ['ws', WS] })
      .filter((q) => JSON.stringify(q.queryKey).includes('changes.list'))
    expect(lists.map((q) => q.state.isInvalidated)).not.toContain(false)
  })

  // the round 3 verifier's repros P, P2 and F, adopted; S0305 (BL-0484): the reads held, never a clock
  it('P: must not pass: ⌥R while a new filter’s first read runs, and that read’s rows from before the mark stay cached as fresh @regression-guard', async () => {
    const base = createActivityServer({ count: 12 })
    const hold = holdReads(base)
    const { w, router } = await page(hold.server)
    hold.hold((path, q) => path === 'changes.list' && q.get('reviewed') === 'false')
    await router.push(`/w/${WS}/activity?reviewed=false`)
    await settle()
    expect(hold.held()).toHaveLength(1) // the new filter's first read runs (it saw the trail before the mark)
    await focusRow(w, 'c0') // the old rows, shown while the new filter's first page reads
    await pressR(w)
    expect(base.marked()).toContain('c0')
    // that read was cancelled by the mark's answer and read again
    expect(hold.asked()).toBe(2)
    expect(hold.held()).toHaveLength(1)
    hold.releaseAll()
    await settle()
    // the new filter's rows are shown (c1, a window change, was only in the old filter's rows)
    expect(rowOf(w, 'c1').exists()).toBe(false)
    expect(rowOf(w, 'c4').exists()).toBe(true)
    await router.push(`/w/${WS}/activity`)
    await settle()
    await router.push(`/w/${WS}/activity?reviewed=false`)
    await settle()
    expect(rowOf(w, 'c0').exists() && rowOf(w, 'c0').text().includes('Not reviewed')).toBe(false)
  })

  it('P2: must not pass: the same, then leaving Activity and coming back @regression-guard', async () => {
    const base = createActivityServer({ count: 12 })
    const hold = holdReads(base)
    const { w, router } = await page(hold.server)
    hold.hold((path, q) => path === 'changes.list' && q.get('reviewed') === 'false')
    await router.push(`/w/${WS}/activity?reviewed=false`)
    await settle()
    expect(hold.held()).toHaveLength(1)
    await focusRow(w, 'c0')
    await pressR(w)
    expect(base.marked()).toContain('c0')
    expect(hold.asked()).toBe(2)
    hold.releaseAll()
    await settle()
    await router.push(`/w/${WS}/other`)
    await settle()
    await router.push(`/w/${WS}/activity?reviewed=false`)
    await settle()
    expect(rowOf(w, 'c0').exists() && rowOf(w, 'c0').text().includes('Not reviewed')).toBe(false)
  })

  it('F: must not pass: on "Not reviewed", ⌥R moves focus off the change or makes ⌥J skip the next one @regression-guard', async () => {
    const server = createActivityServer({ count: 40, flaggedEvery: 2 })
    const hold = holdReads(server)
    const { w } = await page(hold.server, `/w/${WS}/activity?reviewed=false`)
    const active = () => document.activeElement?.closest('tbody')?.id.replace(/^.*-b-/, '') ?? null
    const order = w.findAll('tbody[id*="-b-"]').map((t) => t.attributes('id')?.replace(/^.*-b-/, '') ?? '')
    await focusRow(w, order[0] ?? '')
    // S0305 (BL-0484): a read of the list would be held, so a re-read after ⌥R is seen whenever it would answer
    hold.hold((path) => path === 'changes.list')
    const visited: (string | null)[] = []
    for (let i = 0; i < 3; i++) {
      await pressR(w)
      expect(server.marked()).toContain(order[i])
      expect(hold.asked()).toBe(0) // the list on screen is not read again
      expect(active()).toBe(order[i]) // focus stays on the change just marked
      await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key: '∆', code: 'KeyJ', altKey: true })
      await settle()
      visited.push(active())
    }
    expect(visited).toEqual(order.slice(1, 4))
    hold.releaseAll()
  })

  it('R1: must not pass: ⌥R answered after the page left, and back on Activity the change reads "Not reviewed" @regression-guard', async () => {
    const server = createActivityServer({ count: 12 })
    const hold = holdReads(server)
    const { w, router } = await page(hold.server)
    await focusRow(w, 'c0')
    hold.hold((path) => path === 'changes.mark_reviewed')
    await pressR(w)
    expect(hold.held()).toHaveLength(1) // the mark runs
    await router.push(`/w/${WS}/other`) // leave before the answer
    await settle()
    hold.releaseAll()
    await settle()
    expect(server.marked()).toContain('c0')
    await router.push(`/w/${WS}/activity`)
    await settle()
    expect(rowOf(w, 'c0').exists()).toBe(true)
    expect(rowOf(w, 'c0').text()).not.toContain('Not reviewed')
  })

  it('R1b: must not pass: ⌥R answered after the page left leaves a cached list of the workspace up to date @regression-guard', async () => {
    const server = createActivityServer({ count: 12 })
    const hold = holdReads(server)
    const { w, router, client } = await page(hold.server)
    await router.push(`/w/${WS}/activity?reviewed=false`)
    await settle()
    await router.push(`/w/${WS}/activity`)
    await settle()
    await focusRow(w, 'c0')
    hold.hold((path) => path === 'changes.mark_reviewed')
    await pressR(w)
    expect(hold.held()).toHaveLength(1)
    await router.push(`/w/${WS}/other`)
    await settle()
    hold.releaseAll()
    await settle()
    expect(server.marked()).toContain('c0')
    const lists = client()
      .getQueryCache()
      .findAll({ queryKey: ['ws', WS] })
      .filter((q) => JSON.stringify(q.queryKey).includes('changes.list'))
    expect(lists.length).toBeGreaterThan(0)
    expect(lists.map((q) => q.state.isInvalidated)).not.toContain(false)
  })

  it('R1c: must not pass: Mark all answered after the page left, and back on Activity the list still offers them @regression-guard', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const hold = holdReads(server)
    const { w, router } = await page(hold.server, `/w/${WS}/activity?reviewed=false`)
    expect(button(w)?.text()).toBe('Mark 3 reviewed (2 need a look)')
    hold.hold((path) => path === 'changes.mark_reviewed')
    await button(w)?.trigger('click')
    await settle()
    expect(hold.held()).toHaveLength(1)
    await router.push(`/w/${WS}/other`)
    await settle()
    hold.releaseAll()
    await settle()
    expect(server.marked()).toHaveLength(3)
    await router.push(`/w/${WS}/activity?reviewed=false`)
    await settle()
    // S1027 (UX-11): the two left need a look each, so nothing is left for the button to mark: it is gone
    expect(w.findAll('tbody[id*="-b-"]')).toHaveLength(2)
    expect(button(w)).toBeUndefined()
  })

  it('R2: must not pass: a list read that started before Mark all answers after it and puts the marked rows back @regression-guard', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const hold = holdReads(server)
    const { w, client } = await page(hold.server, `/w/${WS}/activity?reviewed=false`)
    expect(button(w)?.text()).toBe('Mark 3 reviewed (2 need a look)')
    // a list read sees the trail when it starts; it is held until the test lets it go
    hold.hold((path) => path === 'changes.list')
    void client().invalidateQueries({ queryKey: ['ws', WS, 'trail'] }) // the change log's reads (S1057)
    await settle()
    expect(hold.held()).toHaveLength(1)
    await button(w)?.trigger('click')
    await settle()
    // the mark answered; the older read was cancelled and the list reads again
    expect(server.marked()).toHaveLength(3)
    expect(hold.asked()).toBe(2)
    expect(hold.held()).toHaveLength(1)
    hold.releaseAll()
    await settle()
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Marked 3 changes as reviewed.'])
    const marked = server.marked()
    expect(marked).toHaveLength(3)
    for (const id of marked) if (rowOf(w, id).exists()) expect(rowOf(w, id).text(), id).not.toContain('Not reviewed')
  })

  it('V3: after ⌥R on the "Not reviewed" list, Mark all counts one fewer', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const { w } = await page(server, `/w/${WS}/activity?reviewed=false`)
    expect(button(w)?.text()).toBe('Mark 3 reviewed (2 need a look)')
    await focusRow(w, 'c4')
    await pressR(w)
    expect(server.marked()).toEqual(['c4'])
    expect(button(w)?.text()).toBe('Mark 2 reviewed (2 need a look)')
  })

  it('A3: must not pass: a second Mark all after the answer, before the list is read again, sends a second mark @regression-guard', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const hold = holdReads(server)
    const { w } = await page(hold.server, `/w/${WS}/activity?reviewed=false`)
    hold.hold((path) => path === 'changes.list')
    await button(w)?.trigger('click')
    await settle()
    // the mark answered; the list's re-read is held
    expect(marks(server)).toHaveLength(1)
    expect(hold.held()).toHaveLength(1)
    expect(button(w)?.attributes('aria-disabled')).toBe('true')
    await button(w)?.trigger('click')
    expect(live()).toBe('Still marking. Try again in a moment.')
    hold.releaseAll()
    await settle()
    expect(marks(server)).toHaveLength(1)
    expect(toastEntries.value.map((t) => t.title)).toEqual(['Marked 3 changes as reviewed.'])
    expect(button(w)?.attributes('aria-disabled')).toBeUndefined()
  })

  it('A4: must not pass: a mark answered after the page left still toasts @regression-guard', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const hold = holdReads(server)
    const { w } = await page(hold.server, `/w/${WS}/activity?reviewed=false`)
    hold.hold((path) => path === 'changes.mark_reviewed')
    await button(w)?.trigger('click')
    await settle()
    expect(hold.held()).toHaveLength(1)
    w.unmount()
    mounted.splice(mounted.indexOf(w), 1)
    dismissAllToasts() // the shell's dismissal at a switch, before the answer
    hold.releaseAll()
    await settle()
    expect(marks(server)).toHaveLength(1)
    expect(toastEntries.value).toEqual([])
  })

  it('A7: ⌥R while Mark all runs sends nothing and says so @regression-guard', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const hold = holdReads(server)
    const { w } = await page(hold.server, `/w/${WS}/activity?reviewed=false`)
    await focusRow(w, 'c0')
    hold.hold((path) => path === 'changes.mark_reviewed')
    await button(w)?.trigger('click')
    await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key: '®', code: 'KeyR', altKey: true })
    await settle()
    expect(hold.asked()).toBe(1) // Mark all still runs; ⌥R sent nothing
    expect(live()).toBe('Still marking. Try again in a moment.')
    hold.releaseAll()
    await settle()
    expect(marks(server).map((m) => withoutRequestId(m.body))).toEqual([
      { reviewed: false, through: 'c0', skip_flagged: true },
    ])
  })

  it('F2: the button is never natively disabled (focus would fall to the page) while blocked @regression-guard', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const hold = holdReads(server)
    const { w } = await page(hold.server, `/w/${WS}/activity?reviewed=false`)
    hold.hold((path) => path === 'changes.mark_reviewed')
    await button(w)?.trigger('click')
    await settle()
    expect(hold.held()).toHaveLength(1) // the mark runs: the button is blocked
    expect(button(w)?.attributes('disabled')).toBeUndefined()
    expect(button(w)?.attributes('aria-disabled')).toBe('true')
    hold.releaseAll()
    await settle()
  })
})
