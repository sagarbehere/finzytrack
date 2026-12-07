// [CAP-AI-PROPOSALS] [CAP-ACT-REVIEWED] [CAP-ACT-SHOW-IN] [INV-22] [INV-09] A change's page against the invented server
// (S0263, S-U2 U2-6; Part A "ChangeView", "A change's detail page", "Show in Activity"; boards 2, 3, 6; B.5 rows
// "ChangeView" and "Change link"): the real API layer, QueryClient and marks run; only the sidecar is invented
// (`app/gallery/activityServer.ts`). Each state shows its own words; ⌥R and ⌥N work from the page; the list's Enter
// opens a change; an entry filter that finds one change opens it.
// Must not pass: an Undo offered or named (U2-10 adds it); "Not saved" for a change that cannot be told; the trail's
// settings written as numbers into the not-found text; a record's reason drawn as markup; a sort inside a group.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, type App } from 'vue'
import { createMemoryHistory, createRouter, RouterView, type Router } from 'vue-router'

import { installFoundations } from '../../../../src/app/install'
import {
  createActivityServer,
  entryDigest,
  NEWER_ID,
  SHARED_ENTRY,
  UNREADABLE_ID,
  type ActivityServer,
  type ActivityServerOptions,
} from '../../../../src/app/gallery/activityServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import { installPlatform } from '../../../../src/app/shell/platform'
import ConfirmHost from '../../../../src/components/app/ConfirmHost.vue'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { ActivityPage, ChangeDetailPage } from '../../../../src/features/activity'

const WS = HARNESS_WORKSPACE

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
})

const settle = async () => {
  for (let i = 0; i < 8; i += 1) {
    await flushPromises()
    await new Promise((r) => setTimeout(r, 0))
  }
  await nextTick()
}
const text = (w: VueWrapper) => w.text().replace(/\s+/g, ' ')
/** The header's value for a label ("Status" → "Saved Not reviewed"). */
const field = (w: VueWrapper, label: string) => {
  const dt = w.findAll('dt').find((d) => d.text() === label)
  const dd = dt?.element.nextElementSibling
  return dd?.textContent.replace(/\s+/g, ' ').trim() ?? null
}

interface Mounted {
  w: VueWrapper
  server: ActivityServer
  router: Router
  copied: string[]
}

async function open(path: string, options: Partial<ActivityServerOptions> = {}): Promise<Mounted> {
  return openWith(createActivityServer({ count: 12, ...options }), path)
}

const altKey = async (w: VueWrapper, code: 'KeyR' | 'KeyN') => {
  const h1 = w.find('h1')
  ;(h1.element as HTMLElement).focus()
  await h1.trigger('keydown', { key: code === 'KeyR' ? '®' : 'Dead', code, altKey: true })
  await settle()
}

describe('[CAP-AI-PROPOSALS] an agent’s change (board 2)', () => {
  it('the header, the broken balance in plain words, the warning, the pills and the tabs; no Undo', async () => {
    const { w } = await open(`/w/${WS}/activity/c0`)
    const t = text(w)
    expect(w.find('h1').text()).toBe('Add 3 transactions dated 2026-11-28 to 2026-11-30.')
    expect(field(w, 'Who')).toBe('Claude Desktop · The name the agent gave. Finzytrack cannot check it.')
    expect(field(w, 'When')).toMatch(/^2026-11-\d\d \d\d:\d\d$/)
    expect(field(w, 'Status')).toBe('Saved Not reviewed')
    expect(w.find('blockquote').text()).toBe('Import my November card statement')
    expect(t).toContain('The agent’s own words.')
    expect(t).toContain('AI can make mistakes — review output carefully.')
    expect(t).toContain('Breaks a reconciled balance.')
    expect(t).toContain(
      'Liabilities:Card on 2026-12-01: statement −1,240.00 (the ledger matched it); after this change −1,340.35, off by −100.35 EUR. The ledger now says you owe 100.35 more than the statement.',
    )
    expect(t).toContain('Saved with 1 warning accepted.')
    expect(t).toContain('BalanceError: Balance failed for Liabilities:Card (Liabilities:Card, 2026-12-01)')
    // four pills, then the count of the rest (a count of lines, never a sum)
    const pills = w.findAll('ul[aria-label="Net effect"] > li')
    expect(pills.map((p) => p.text().replace(/\s+/g, ' '))).toEqual([
      'Liabilities:Card −100.35 EUR',
      'Expenses:Food:Groceries +96.15 EUR',
      'Expenses:Food:Coffee +4.20 EUR',
      'Assets:Cash −1.00 EUR',
      '1 more',
    ])
    expect(t).toContain('+ means the balance goes up, − means it goes down. On a card or a loan, − means you owe more.')
    expect(w.findAll('[role="tab"]').map((x) => x.text())).toEqual(['Transactions (3)', 'File diff (1 file)'])
    expect(t).toContain('Market Hall')
    expect(t).toContain('Files: main.beancount')
    // must-not-pass: an Undo offered before U2-10
    expect(t).not.toMatch(/undo/i)
  })

  it('"1 more" shows every pill in place, "Show fewer" closes them', async () => {
    const { w } = await open(`/w/${WS}/activity/c0`)
    const more = w.findAll('button').find((b) => b.text() === '1 more')
    await more?.trigger('click')
    expect(w.findAll('ul[aria-label="Net effect"] > li').map((p) => p.text().replace(/\s+/g, ' '))).toContain(
      'Expenses:Fees +1.00 EUR',
    )
    expect(w.findAll('button').some((b) => b.text() === 'Show fewer')).toBe(true)
  })

  it('the File diff tab draws each line as text, added and removed named for a screen reader', async () => {
    const { w } = await open(`/w/${WS}/activity/c0`)
    await w.findAll('[role="tab"]')[1]?.trigger('mousedown')
    await w.findAll('[role="tab"]')[1]?.trigger('click')
    await settle()
    const region = w.find('[role="region"][aria-label="Changes to main.beancount"]')
    expect(region.text()).toContain('@@ -412,3 +412,15 @@')
    expect(region.text()).toContain('added: +2026-11-28 * "Market Hall" "Weekly shop"')
  })
})

describe('[CAP-ACT-REVIEWED] Looks right and Next not reviewed on the page', () => {
  it('⌥R marks the change (one request), the pill and the button go', async () => {
    const { w, server } = await open(`/w/${WS}/activity/c0`)
    expect(w.findAll('button').some((b) => b.text().startsWith('Looks right'))).toBe(true)
    await altKey(w, 'KeyR')
    await altKey(w, 'KeyR')
    expect(server.marked()).toEqual(['c0'])
    expect(server.reads.filter((r) => r.path === 'changes.mark_reviewed')).toHaveLength(1)
    expect(text(w)).not.toContain('Not reviewed')
    expect(w.findAll('button').some((b) => b.text().startsWith('Looks right'))).toBe(false)
  })

  it('a reviewed change offers no Looks right', async () => {
    const { w } = await open(`/w/${WS}/activity/c1`)
    expect(field(w, 'Status')).toBe('Saved This change is an undo. Open the change it undid')
    expect(w.findAll('button').some((b) => b.text().startsWith('Looks right'))).toBe(false)
  })

  it('⌥N opens the next change not reviewed, in the list’s order (a reviewed one and an outside row skipped)', async () => {
    const { w, router } = await open(`/w/${WS}/activity/c0`)
    await altKey(w, 'KeyN')
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity/c4`)
    expect(w.find('h1').text()).toBe(
      'Change the narration of 1 transaction dated 2026-11-27, a long summary that wraps onto a second line on a card.',
    )
  })

  it('with the list unread, ⌥R sends nothing and says why', async () => {
    const { w, server } = await open(`/w/${WS}/activity/c0`, { state: 'unreadable' })
    await altKey(w, 'KeyR')
    expect(server.reads.filter((r) => r.path === 'changes.mark_reviewed')).toHaveLength(0)
    expect(toastEntries.value.map((e) => e.title)).toContain('Try again first: the list may be out of date.')
  })
})

describe('[INV-22] each status said as the server says it', () => {
  it('Cannot tell: never "Not saved"; D10’s link to the change’s dates; a changed payee and amounts kept', async () => {
    const { w } = await open(`/w/${WS}/activity/c2`)
    const t = text(w)
    expect(field(w, 'Status')).toContain('Cannot tell Finzytrack cannot tell whether this change was saved.')
    expect(t).not.toContain('Not saved')
    const link = w.findAll('a').find((a) => a.text() === 'Check the ledger: show these transactions')
    expect(link?.attributes('href')).toContain(`/w/${WS}/transactions?`)
    expect(link?.attributes('href')).toContain('dateFrom=2026-11-29')
    expect(link?.attributes('href')).toContain('dateTo=2026-11-29')
    expect(t).toContain('was Green Grocr, now Green Grocer')
    expect(t).toContain('was 45.00, now 105.00')
    expect(t).toContain('Changed')
  })

  it('Not saved: the reason’s code, as text', async () => {
    const { w } = await open(`/w/${WS}/activity/c3`)
    expect(field(w, 'Status')).toBe('Not saved Finzytrack’s reason code: LEDGER_EXTERNALLY_CHANGED.')
  })

  it('a change that moves no balance says so; a removed transaction is its own group', async () => {
    const { w } = await open(`/w/${WS}/activity/c4`)
    const t = text(w)
    expect(t).toContain('No balance changes: only text, dates or tags changed.')
    expect(t).toContain('Removed')
    expect(w.findAll('s').map((s) => s.text())).toContain('Bakery')
  })

  it('not found: the generic words (no number of the trail’s settings) and Go to Activity', async () => {
    const { w, router } = await open(`/w/${WS}/activity/c999`)
    const t = text(w)
    expect(t).toContain('This workspace has no record of that change.')
    expect(t).toContain('Activity keeps only the newest changes, up to a set size.')
    expect(t).not.toMatch(/1,000|256/)
    await w
      .findAll('button')
      .find((b) => b.text() === 'Go to Activity')
      ?.trigger('click')
    await settle()
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity`)
  })

  it('a record by a newer Finzytrack, and one that cannot be read', async () => {
    const newer = await open(`/w/${WS}/activity/${NEWER_ID}`)
    expect(field(newer.w, 'Status')).toContain('Recorded by a newer Finzytrack')
    expect(text(newer.w)).toContain('A newer version of Finzytrack recorded this change.')
    const unreadable = await open(`/w/${WS}/activity/${UNREADABLE_ID}`)
    expect(text(unreadable.w)).toContain('Finzytrack cannot read this change’s record, so its details are not shown.')
  })

  it('a failed read: Try again in the page, no toast', async () => {
    const server0 = createActivityServer({ count: 12 })
    server0.failGets(1)
    const { w } = await openWith(server0, `/w/${WS}/activity/c0`)
    expect(w.findAll('button').some((b) => b.text() === 'Try again')).toBe(true)
    expect(toastEntries.value).toEqual([])
  })

  it('a format-1 record: no diff, the warnings’ text not kept, the facts without plain words', async () => {
    const { w } = await open(`/w/${WS}/activity/c0`, { format1: true })
    const t = text(w)
    expect(t).toContain('This change was recorded before Finzytrack kept the text of its warnings.')
    expect(t).toContain('off by −100.35 EUR.')
    expect(t).not.toContain('The ledger now says you owe')
    expect(w.findAll('[role="tab"]').map((x) => x.text())).toEqual(['Transactions (3)', 'File diff'])
  })
})

describe('the link, and the ways in', () => {
  it('Copy link copies the change’s address', async () => {
    const { w, copied } = await open(`/w/${WS}/activity/c0`)
    await w
      .findAll('button')
      .find((b) => b.text() === 'Copy link')
      ?.trigger('click')
    await settle()
    expect(copied).toHaveLength(1)
    expect(copied[0]).toMatch(new RegExp(`/w/${WS}/activity/c0$`))
  })

  it('Enter on a list row opens its change', async () => {
    const { w, router } = await open(`/w/${WS}/activity`)
    const cell = w.find('tbody[id$="-b-c0"] [role="gridcell"]')
    ;(cell.element as HTMLElement).focus()
    await cell.trigger('focus')
    await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key: 'Enter' })
    await settle()
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity/c0`)
  })

  it('[CAP-ACT-SHOW-IN] an entry filter that finds one change opens it; several stay listed; none says so', async () => {
    const one = await open(`/w/${WS}/activity?entry=${entryDigest(0, 1)}`)
    expect(one.router.currentRoute.value.path).toBe(`/w/${WS}/activity/c0`)
    const several = await open(`/w/${WS}/activity?entry=${SHARED_ENTRY}`)
    expect(several.router.currentRoute.value.path).toBe(`/w/${WS}/activity`)
    expect(text(several.w)).toContain('Add 1 transaction dated 2026-12-02 with 2 postings.')
    const none = await open(`/w/${WS}/activity?entry=${'f'.repeat(64)}`)
    expect(none.router.currentRoute.value.path).toBe(`/w/${WS}/activity`)
    expect(text(none.w)).toContain('No change in Activity wrote this transaction as it is now.')
  })

  it('[BL-0446] a record by a newer Finzytrack is a row of its own', async () => {
    const { w } = await open(`/w/${WS}/activity`, { newer: true })
    expect(text(w)).toContain('Recorded by a newer Finzytrack')
  })
})

async function openWith(server: ActivityServer, path: string): Promise<Mounted> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/w/:ws/activity', name: 'activity', component: ActivityPage, meta: { description: 'Activity' } },
      { path: '/w/:ws/activity/:changeId', name: 'activity-change', component: ChangeDetailPage },
      { path: '/w/:ws/transactions', name: 'transactions', component: { render: () => h('h1', 'Transactions') } },
    ],
  })
  const copied: string[] = []
  const Root = defineComponent({
    setup() {
      provideTablePort({
        copy: (t) => {
          copied.push(t)
          return Promise.resolve(true)
        },
        apple: true,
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
  return { w, server, router, copied }
}

describe('files changed outside Finzytrack after the change', () => {
  it('the list’s outside row after the change names its file', async () => {
    // the invented trail puts an outside row after change 1 (main.beancount, last changed by c2)
    const { w } = await open(`/w/${WS}/activity/c2`)
    expect(text(w)).toContain('Files: main.beancount (changed outside Finzytrack since)')
    const other = await open(`/w/${WS}/activity/c0`)
    expect(text(other.w)).toContain('Files: main.beancount')
    expect(text(other.w)).not.toContain('changed outside Finzytrack since')
  })
})
