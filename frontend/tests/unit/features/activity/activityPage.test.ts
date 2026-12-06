// [CAP-ACT-PAGE] [INV-16] [INV-22] The Activity page against the invented server (S0252; S-U2 Part A "The Activity page"
// "States", board 7, 8; B.5 rows "Activity list" and "Set aside"): the real API layer, paging adapter, QueryClient and
// version tracker run; only the sidecar is invented (`app/gallery/activityServer.ts`). Each state shows its own words:
// a filled list (who, status markers, the review pill, the outside row and its details on Enter), the set-aside line,
// "No changes yet.", the filtered empty state, `TRAIL_UNREADABLE`, the damaged card with "Set aside damaged records…"
// (it asks first, focus on Cancel; Cancel sends nothing; Set aside sends one request, says the server's count, and reads
// the list again; a refusal goes to the error path and the list still reads again), and the stale strip.
// Must not pass: a set-aside sent without the confirm; "Set aside" offered while the list reads; a list read's error
// shown as a toast.
import { useQueryClient, type QueryClient } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, type App } from 'vue'
import { createMemoryHistory, createRouter, RouterView, type Router } from 'vue-router'

import { installFoundations } from '../../../../src/app/install'
import { createActivityServer, type ActivityServer } from '../../../../src/app/gallery/activityServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import { installPlatform } from '../../../../src/app/shell/platform'
import ConfirmHost from '../../../../src/components/app/ConfirmHost.vue'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { ActivityPage } from '../../../../src/features/activity'

const WS = HARNESS_WORKSPACE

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
  for (const w of mounted.splice(0)) w.unmount()
  dismissAllToasts()
  width = 1000
})

interface Mounted {
  w: VueWrapper
  server: ActivityServer
  router: Router
  errors: { notices: { value: readonly unknown[] } }
  client: () => QueryClient
}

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
    ],
  })
  let sink: { notices: { value: readonly unknown[] } } = { notices: { value: [] } }
  let qc: QueryClient | null = null
  const Root = defineComponent({
    setup() {
      qc = useQueryClient()
      provideTablePort({ copy: () => Promise.resolve(true), apple: true })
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

describe('a filled list (board 1)', () => {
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
    expect(t).toContain('Showing 14 of 14')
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

describe('the empty states (board 7)', () => {
  it('no change at all: "No changes yet.", no button', async () => {
    const { w } = await page(createActivityServer({ count: 0 }))
    expect(text(w)).toContain('No changes yet.')
    expect(text(w)).toContain('Changes you or an agent save appear here.')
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
    expect(server.reads.filter((r) => r.path === 'changes.set_aside_damaged')).toHaveLength(1)
    expect(toastEntries.value.map((t) => t.title)).toContain('Set aside 2 damaged changes.')
    expect(text(w)).toContain('Claude Desktop')
    expect(text(w)).toContain('2 changes have damaged records set aside.')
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
