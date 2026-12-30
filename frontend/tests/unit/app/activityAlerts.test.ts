// [CAP-ACT-REVIEWED] [CAP-NOTIFY-SERVER] [CAP-NOTIFY-PANEL] [INV-22] [INV-28] The band and the bell for AI changes
// that broke a reconciled balance (S0257; S1015: what the server flags, R-1/C-1; S-U2 Part A "The band and the bell",
// board 1; B.5 row "Band and bell"): the
// shell's `ActivityAlerts` over the invented Activity server, the real API layer, version tracker and notices store,
// with the Activity page beside it so a mark there reaches the band. Must not pass: a band line from a failed read; a
// Dismiss on it; the line staying after the change is marked; a second bell entry (or an entry marked unread again) for
// the same change at each read; anything left after the workspace's alerts end; (S1015) a flagged change whose save
// cannot be told, or that an AI undid, left out of the band; the line staying after a person's undo.
import { useQueryClient, type QueryClient } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, ref, type App } from 'vue'
import { createMemoryHistory, createRouter, RouterView, type Router } from 'vue-router'

import { createActivityServer, type ActivityServer } from '../../../src/app/gallery/activityServer'
import { HARNESS_WORKSPACE } from '../../../src/app/gallery/tableSpecimen'
import { installFoundations } from '../../../src/app/install'
import { useNotices, type Notices } from '../../../src/app/notices'
import ActivityAlerts from '../../../src/app/shell/ActivityAlerts.vue'
import NoticeBand from '../../../src/app/shell/NoticeBand.vue'
import { installPlatform } from '../../../src/app/shell/platform'
import { useShortcuts } from '../../../src/app/shell/useShortcuts'
import { provideTablePort } from '../../../src/components/app/table/tablePort'
import { dismissAllToasts } from '../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../src/components/ui/tooltip'
import { ActivityPage, ChangeDetailPage } from '../../../src/features/activity'

const WS = HARNESS_WORKSPACE
const CANNOT_CHECK = 'Couldn’t check for AI changes that need a look.'

// happy-dom lays nothing out: the table's region is 600 px high and 1000 px wide, each block 44 px per row (as in the
// Activity page's own tests), so the virtualized table draws its rows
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
  def('clientHeight', (el) => (region(el) ? 600 : 0))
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
  document.body.innerHTML = ''
})

const settle = async () => {
  for (let i = 0; i < 8; i += 1) {
    await flushPromises()
    await new Promise((r) => setTimeout(r, 0))
  }
  await nextTick()
}

interface Mounted {
  w: VueWrapper
  router: Router
  notices: () => Notices
  client: () => QueryClient
  shown: { value: boolean }
}

async function shell(server: ActivityServer, path = `/w/${WS}/transactions`): Promise<Mounted> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/w/:ws/activity', name: 'activity', component: ActivityPage, meta: { description: 'Activity' } },
      { path: '/w/:ws/activity/:changeId', name: 'activity-change', component: ChangeDetailPage },
      { path: '/w/:ws/transactions', name: 'transactions', component: { render: () => h('h1', 'Transactions') } },
    ],
  })
  let store: Notices | null = null
  let qc: QueryClient | null = null
  const shown = ref(true)
  const Root = defineComponent({
    setup() {
      store = useNotices()
      qc = useQueryClient()
      provideTablePort({ apple: true })
      // the shell's one key listener runs the page's keys (BL-1048)
      useShortcuts(true, () => undefined)
      return () =>
        h(TooltipProvider, null, () => [
          h(NoticeBand),
          shown.value ? h(ActivityAlerts, { ws: WS }) : null,
          h('main', { id: 'main' }, [h(RouterView)]),
        ])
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
  const need = <T>(v: T | null): T => {
    if (v === null) throw new Error('not mounted')
    return v
  }
  return { w, router, notices: () => need(store), client: () => need(qc), shown }
}

/** The band's reads (`flagged: true`; the Activity page here sends no filter) held until the test lets each go (S0278): each answers the trail as it was when
 * the read was asked, and arrives when the test says, so a loaded run cannot change the order. */
function holdBandReads(server: ActivityServer) {
  const respond = server.respond as unknown as (input: Request) => Promise<Response>
  const held: (() => void)[] = []
  let holding = true
  const fetch = (async (input: Request) => {
    const res = await respond(input)
    if (holding && new URL(input.url).searchParams.get('flagged') === 'true')
      await new Promise<void>((r) => {
        held.push(r)
      })
    return res
  }) as unknown as typeof globalThis.fetch
  return {
    server: { ...server, respond: fetch },
    /** How many band reads wait now. */
    held: () => held.length,
    /** The oldest waiting band read answers. */
    releaseOldest: () => {
      held.shift()?.()
    },
    /** Every waiting band read answers, and later ones answer at once. */
    releaseAll: () => {
      holding = false
      for (const r of held.splice(0)) r()
    },
  }
}

/** ⌥R on the Activity page's first row (c0), then everything settles. */
async function markFirst(w: VueWrapper): Promise<void> {
  const cell = w.find('tbody[id$="-b-c0"] [role="gridcell"]')
  ;(cell.element as HTMLElement).focus()
  await cell.trigger('focus')
  await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key: '®', code: 'KeyR', altKey: true })
  await settle()
}

const bandLines = () => [...document.querySelectorAll('[role="status"]')].filter((e) => e.querySelector('strong'))
const bandText = () => bandLines().map((e) => e.textContent.replace(/\s+/g, ' ').trim())

describe('the band (board 1)', () => {
  it('one agent change that broke a balance: who, when, the account and off-by; Review and no Dismiss', async () => {
    const server = createActivityServer({ count: 3 })
    await shell(server)
    expect(bandText()).toHaveLength(1)
    expect(bandText()[0]).toContain('An AI’s change broke a reconciled balance.')
    expect(bandText()[0]).toContain('Claude Desktop (agent), ')
    // S0306 (BL-0520, UX-D8; JA-7): the change the ledger would need, signed, the check named by the end of its day
    // S1027 (UX-12): one colon in the balance's part: who and when end with a full stop
    expect(bandText()[0]).toMatch(
      /Claude Desktop \(agent\), 2026-11-\d\d \d\d:\d\d\. Liabilities:Card at the end of 2026-11-30: after this change your ledger would need \+100\.35 EUR to agree\./,
    )
    const buttons = [...(bandLines()[0]?.querySelectorAll('button') ?? [])].map(
      (b) => b.getAttribute('aria-label') ?? b.textContent.trim(),
    )
    expect(buttons).toEqual(['Review'])
    // the band reads what the server flags and no person reviewed, one bounded page: the bell's Review target, with no
    // `kind` (S1015, C-16: an AI app's and the AI Assistant's changes alike; the window's are reviewed by rule)
    const read = server.reads.find((r) => r.path === 'changes.list')
    expect(read?.query).toEqual({ flagged: 'true', reviewed: 'false', limit: '1000' })
  })

  it('two or more are counted; Review opens Activity filtered to them', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const { router } = await shell(server)
    expect(bandText()[0]).toContain('2 AI changes broke reconciled balances.')
    ;(bandLines()[0]?.querySelector('button') as HTMLElement).click()
    await settle()
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity`)
    expect(router.currentRoute.value.query).toEqual({ flagged: 'true', reviewed: 'false' })
  })

  it('S0263 (BL-0448): one change: Review opens that change’s own page', async () => {
    const server = createActivityServer({ count: 3 })
    const { router } = await shell(server)
    ;(bandLines()[0]?.querySelector('button') as HTMLElement).click()
    await settle()
    // must-not-pass: Activity filtered to the flagged changes (S0257's stand-in)
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity/c0`)
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('gone after the change is marked reviewed on the page Review opens (⌥R)', async () => {
    const server = createActivityServer({ count: 3 })
    const { w } = await shell(server)
    ;(bandLines()[0]?.querySelector('button') as HTMLElement).click()
    await settle()
    expect(w.find('h1').text()).toBe('Add 3 transactions dated 2026-11-28 to 2026-11-30.')
    ;(w.find('h1').element as HTMLElement).focus()
    await w.find('h1').trigger('keydown', { key: '®', code: 'KeyR', altKey: true })
    await settle()
    expect(server.marked()).toEqual(['c0'])
    expect(bandText()).toEqual([])
  })

  // @regression-guard (S0278, BL-0483): Q1b and Q1 held the band's reads for a fixed 300 ms, so under a loaded full
  // run the first read answered before the mark (twice seen; a 350 ms stall replays it). The reads are now held until
  // the test lets each go, so the order is the test's, never the clock's; the product is unchanged.
  it('Q1b (verifier round 4): must not pass: a mark answered during the band’s first read leaves the band empty while flagged changes remain', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2, markDelay: 0 })
    const band = holdBandReads(server)
    const { w, client } = await shell(band.server, `/w/${WS}/activity`)
    // the band's first read (c0 and c10) is held: no band yet
    expect(band.held()).toBe(1)
    expect(bandText()).toEqual([])
    await markFirst(w)
    expect(server.marked()).toEqual(['c0'])
    // the mark's answer cancelled the held read and read again (held too)
    expect(band.held()).toBe(2)
    // the read from before the mark answers first: it is not kept
    band.releaseOldest()
    await settle()
    expect(bandText()).toEqual([])
    band.releaseAll()
    await settle()
    expect(client().isFetching()).toBe(0)
    // c10 is still flagged and not reviewed
    expect(bandText()).toHaveLength(1)
    expect(bandText()[0]).toContain('An AI’s change broke a reconciled balance.')
  })

  it('Q1 (fix round 3): ⌥R answered while the band’s first read runs: that read is not kept; the band leaves', async () => {
    const server = createActivityServer({ count: 3, markDelay: 0 })
    const band = holdBandReads(server)
    const { w, client } = await shell(band.server, `/w/${WS}/activity`)
    // the band's first read (c0) is held: no band yet
    expect(band.held()).toBe(1)
    expect(bandText()).toEqual([])
    await markFirst(w)
    expect(server.marked()).toEqual(['c0'])
    expect(band.held()).toBe(2)
    // the read that saw the trail before the mark answers: it was cancelled, so it is not kept
    band.releaseOldest()
    await settle()
    expect(bandText()).toEqual([])
    band.releaseAll()
    await settle()
    expect(client().isFetching()).toBe(0)
    // read again after the mark: nothing to tell
    expect(bandText()).toEqual([])
  })

  it('S1015 (R-1, INV-22): must not pass: a flagged change whose save cannot be told left out of the band', async () => {
    const server = createActivityServer({ count: 3 })
    server.unsettle('c0')
    await shell(server)
    expect(bandText()).toHaveLength(1)
    // fix round 1 (V-1): conditional, as the change's page says
    expect(bandText()[0]).toContain('If an AI’s change was saved, it broke a reconciled balance.')
    expect(bandText()[0]).toContain('Claude Desktop (agent), ')
    expect(bandText()[0]).toContain('(Cannot tell whether it was saved). ')
  })

  it('S1015 (R-1, BL-0525): must not pass: a change an AI undid leaves the band; a person’s undo clears it', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const { client } = await shell(server)
    expect(bandText()[0]).toContain('2 AI changes broke reconciled balances.')
    // an AI app undoes its own c0: only a person's undo clears the flag, so both are still told
    server.undoneByAgent('c0')
    server.changeLedger()
    await client().invalidateQueries({ queryKey: ['ws', WS, 'trail'] }) // the change log's reads (S1057)
    await settle()
    expect(bandText()[0]).toContain('2 AI changes broke reconciled balances.')
    // the person undoes c10 in the window (its propose, then its apply): c10 is no longer told
    const post = (op: string, body: unknown) =>
      server.respond(
        new Request(`http://127.0.0.1:9/api/w/${WS}/ops/${op}`, { method: 'POST', body: JSON.stringify(body) }),
      )
    const plan = (await (await post('changes.propose_undo', { change_id: 'c10' })).json()) as {
      data: { plan_id: string; preview_hash: string }
    }
    await post('changes.apply', { plan_id: plan.data.plan_id, preview_hash: plan.data.preview_hash })
    await client().invalidateQueries({ queryKey: ['ws', WS, 'trail'] }) // the change log's reads (S1057)
    await settle()
    expect(bandText()).toHaveLength(1)
    expect(bandText()[0]).toContain('An AI’s change broke a reconciled balance.')
    expect(bandText()[0]).toContain(' (Undone). ')
    // fix round 1 (V-1): the AI's undo may have put the balance back, so no gap is told
    expect(bandText()[0]).toContain(' (Undone). Liabilities:Card at the end of 2026-11-30.')
    expect(bandText()[0]).not.toContain('would need')
    expect(server.undone().get('c10')).toBeDefined()
  })

  it('must not pass: a line from a failed read (nothing from the older read; S1027: the neutral line instead)', async () => {
    const server = createActivityServer({ count: 3 })
    const { client } = await shell(server)
    expect(bandText()).toHaveLength(1)
    server.failReads(3)
    await client().invalidateQueries({ queryKey: ['ws', WS, 'trail'] }) // the change log's reads (S1057)
    await settle()
    expect(bandText()).toEqual([`${CANNOT_CHECK} Retry`])
  })

  // S1027 (UX-2; owner, 2026-12-19: "Neutral line"): a failed check never reads as "nothing wrong"
  it('UX-2: a failed read shows the neutral line with Retry; it leaves once a read answers', async () => {
    const server = createActivityServer({ count: 3 })
    const { client, notices } = await shell(server)
    server.failReads(1)
    await client().invalidateQueries({ queryKey: ['ws', WS, 'trail'] }) // the change log's reads (S1057)
    await settle()
    expect(bandText()).toEqual([`${CANNOT_CHECK} Retry`])
    // its own notice, no Dismiss, neutral, with the data notices
    const line = notices().band.value.find((n) => n.title === CANNOT_CHECK)
    expect(line).toMatchObject({ tone: 'info', rank: 'data', dismissible: false })
    // the bell is told once for the failure
    const told = () => notices().items.value.filter((n) => n.title === CANNOT_CHECK)
    expect(told()).toHaveLength(1)
    const retry = [...(bandLines()[0]?.querySelectorAll('button') ?? [])].find((b) => b.textContent.trim() === 'Retry')
    expect(retry).toBeDefined()
    retry?.click()
    await settle()
    // the read answered: the failure line leaves and the alert is told again from the new read
    expect(bandText()).toHaveLength(1)
    expect(bandText()[0]).toContain('An AI’s change broke a reconciled balance.')
    expect(bandText()[0]).not.toContain(CANNOT_CHECK)
    expect(told()).toHaveLength(1)
  })

  it('UX-2: the line stays while the read keeps failing on Retry, and the bell is not told again', async () => {
    const server = createActivityServer({ count: 3 })
    const { client, notices } = await shell(server)
    server.failReads(5)
    await client().invalidateQueries({ queryKey: ['ws', WS, 'trail'] }) // the change log's reads (S1057)
    await settle()
    const retry = () =>
      [...(bandLines()[0]?.querySelectorAll('button') ?? [])].find((b) => b.textContent.trim() === 'Retry')
    retry()?.click()
    await settle()
    expect(bandText()).toEqual([`${CANNOT_CHECK} Retry`])
    expect(notices().items.value.filter((n) => n.title === CANNOT_CHECK)).toHaveLength(1)
  })

  it('nothing for window changes, and nothing when no AI change broke a balance', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 1000 })
    await shell(server)
    // only c0 is flagged (every 1000th agent change): one line, never a count of other kinds
    expect(bandText()).toHaveLength(1)
    const none = createActivityServer({ count: 0 })
    mounted.splice(0).forEach((m) => {
      m.unmount()
    })
    document.body.innerHTML = ''
    await shell(none)
    expect(bandText()).toEqual([])
  })

  it('withdrawn when the workspace’s alerts end (a switch)', async () => {
    const server = createActivityServer({ count: 3 })
    const { shown } = await shell(server)
    expect(bandText()).toHaveLength(1)
    shown.value = false
    await settle()
    expect(bandText()).toEqual([])
  })
})

describe('the bell', () => {
  it('one entry per change, kept as read across reads (never notified again)', async () => {
    const server = createActivityServer({ count: 12, flaggedEvery: 2 })
    const { notices, client } = await shell(server)
    const items = () => notices().items.value.filter((n) => n.title === 'An AI’s change broke a reconciled balance.')
    expect(items()).toHaveLength(2)
    expect(items().some((n) => n.body?.startsWith('Claude Desktop (agent), ') === true)).toBe(true)
    notices().markAllRead()
    // another tab marks c10: the next read answers other data, so the view is drawn again (S0257 mutant
    // bell-notify-again: a repeat of c0's entry would mark it unread)
    await server.respond(
      new Request(`http://127.0.0.1:9/api/w/${WS}/ops/changes.mark_reviewed`, {
        method: 'POST',
        body: JSON.stringify({ request_id: crypto.randomUUID(), change_ids: ['c10'] }),
      }),
    )
    server.changeLedger()
    await client().invalidateQueries({ queryKey: ['ws', WS, 'trail'] }) // the change log's reads (S1057)
    await settle()
    expect(bandText()[0]).toContain('An AI’s change broke a reconciled balance.')
    expect(items()).toHaveLength(2)
    expect(items().every((n) => n.read)).toBe(true)
  })
})
