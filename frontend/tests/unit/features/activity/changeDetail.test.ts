// [CAP-AI-PROPOSALS] [CAP-ACT-REVIEWED] [CAP-ACT-SHOW-IN] [INV-22] [INV-09] A change's page against the invented server
// (S0263, S-U2 U2-6; Part A "ChangeView", "A change's detail page", "Show in Activity"; boards 2, 3, 6; B.5 rows
// "ChangeView" and "Change link"): the real API layer, QueryClient and marks run; only the sidecar is invented
// (`app/gallery/activityServer.ts`). Each state shows its own words; ⌥R and ⌥J work from the page; the list's Enter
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
import { useShortcuts } from '../../../../src/app/shell/useShortcuts'
import { provideClipboard } from '../../../../src/components/app/clipboard'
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

// a Mac's ⌥R types ®, ⌥J ∆, and ⌥N starts a dead key: the page matches each by its place (`code`)
const ALT_CHARACTER = { KeyR: '®', KeyJ: '∆', KeyN: 'Dead' } as const
const altKey = async (w: VueWrapper, code: keyof typeof ALT_CHARACTER) => {
  const h1 = w.find('h1')
  ;(h1.element as HTMLElement).focus()
  await h1.trigger('keydown', { key: ALT_CHARACTER[code], code, altKey: true })
  await settle()
}

describe('[CAP-AI-PROPOSALS] an agent’s change (board 2)', () => {
  it('the header, the broken balance in plain words, the warning, the pills and the tabs; Undo (S0280)', async () => {
    const { w } = await open(`/w/${WS}/activity/c0`)
    const t = text(w)
    expect(w.find('h1').text()).toBe('Add 3 transactions dated 2026-11-28 to 2026-11-30.')
    expect(field(w, 'Who')).toBe('Claude Desktop (agent) · The name the agent gave. Finzytrack cannot check it.')
    // [BL-0444] the agent mark after the name: an icon the screen reader skips, then the words it reads
    const dd = w.findAll('dt').find((d) => d.text() === 'Who')?.element.nextElementSibling
    const mark = dd?.querySelector('svg[data-agent-mark]')
    expect(mark?.getAttribute('aria-hidden')).toBe('true')
    expect(mark?.nextElementSibling?.classList.contains('sr-only')).toBe(true)
    expect(mark?.nextElementSibling?.textContent).toBe(' (agent)')
    // 2026-11-28T23:59:00Z in the app's time zone (Tokyo, UTC+9; BL-1048), never the computer's
    expect(field(w, 'When')).toBe('2026-11-29 08:59')
    expect(field(w, 'Status')).toBe('Saved Not reviewed')
    expect(w.find('blockquote').text()).toBe('Import my November card statement')
    expect(t).toContain('The agent’s own words.')
    expect(t).toContain('AI can make mistakes — review output carefully.')
    expect(t).toContain('Breaks a reconciled balance.')
    expect(t).toContain(
      // S0306 (BL-0520): one wording for every kind, the change the ledger would need (UX-D8, MR14; JA-7)
      'Liabilities:Card at the end of 2026-11-30: the statement says −1,240.00 (your ledger agreed); after this change your ledger has −1,340.35: to agree, it would need +100.35 EUR.',
    )
    expect(t).toContain('Saved with 1 warning accepted.')
    // S1027 (UX-6): the accepted warning is the broken balance's own error, said once, in the strip above: not again
    // with its written date and the engine's class name
    expect(t).not.toContain('BalanceError')
    expect(t).not.toContain('Balance failed for Liabilities:Card')
    // four pills, then the count of the rest (a count of lines, never a sum)
    const pills = w.findAll('ul[aria-label="Net effect"] > li')
    expect(pills.map((p) => p.text().replace(/\s+/g, ' '))).toEqual([
      'Liabilities:Card −100.35 EUR',
      'Expenses:Food:Groceries +96.15 EUR',
      'Expenses:Food:Coffee +4.20 EUR',
      'Assets:Cash −1.00 EUR',
      '1 more',
    ])
    expect(t).toContain('+ means the balance goes up, − means it goes down.')
    // S0306 (BL-0520, MR14): the key reads no meaning from an account's kind
    expect(t).not.toMatch(/owe more|earned more/)
    expect(w.findAll('[role="tab"]').map((x) => x.text())).toEqual(['Transactions (3)', 'File diff (1 file)'])
    expect(t).toContain('Market Hall')
    expect(t).toContain('Files: main.beancount')
    // S0280 (U2-10) offers Undo here (⌥Z); with no UndoHost mounted the page still draws it (the press says so)
    expect(t).toContain('Undo ⌥Z')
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

  it('[BL-1048] must not pass: with no shell listener, the page binds no key of its own', async () => {
    const { w, server } = await openWith(createActivityServer({ count: 12 }), `/w/${WS}/activity/c0`, false)
    await altKey(w, 'KeyR')
    expect(server.marked()).toEqual([])
    expect(w.findAll('button').some((b) => b.text().startsWith('Looks right'))).toBe(true)
  })

  it('a reviewed change offers no Looks right', async () => {
    const { w } = await open(`/w/${WS}/activity/c1`)
    expect(field(w, 'Status')).toBe('Saved This change is an undo. Open the change it undid')
    expect(w.findAll('button').some((b) => b.text().startsWith('Looks right'))).toBe(false)
  })

  it('⌥J opens the next change not reviewed, in the list’s order (a reviewed one and an outside row skipped)', async () => {
    const { w, router } = await open(`/w/${WS}/activity/c0`)
    await altKey(w, 'KeyJ')
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity/c4`)
    expect(w.find('h1').text()).toBe(
      'Change the narration of 1 transaction dated 2026-11-27, a long summary that wraps onto a second line on a card.',
    )
  })

  // S0294 (BL-0507; conventions §5, JA-3): ⌥N is "New …" on every page, and this page has nothing new to make
  it('S0294: must not pass: ⌥N still opens the next change not reviewed', async () => {
    const { w, router } = await open(`/w/${WS}/activity/c0`)
    await altKey(w, 'KeyN')
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity/c0`)
    expect(toastEntries.value).toEqual([])
  })

  it('S0294: the button names ⌥J, to the eye and to a screen reader', async () => {
    const { w } = await open(`/w/${WS}/activity/c0`)
    const button = w.findAll('button').find((b) => b.attributes('aria-label') === 'Next not reviewed')
    expect(button?.text()).toBe('Next not reviewed ⌥J')
    expect(button?.attributes('aria-keyshortcuts')).toBe('Alt+J')
  })

  it('with the list unread, ⌥J says why; Looks right still stands on the change’s own mark', async () => {
    const { w, router } = await open(`/w/${WS}/activity/c0`, { state: 'unreadable' })
    expect(w.findAll('button').some((b) => b.attributes('aria-label') === 'Looks right')).toBe(true)
    await altKey(w, 'KeyJ')
    expect(toastEntries.value.map((e) => e.title)).toContain('Try again first: the list may be out of date.')
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity/c0`)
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
    expect(t).toContain('If saved, changes · 1') // S1027 verifier round 1, F-2
  })

  // S0300 (BL-0463): the registry's words; must not pass: the code alone where the server gave its words
  it('Not saved: the reason in the registry’s words', async () => {
    const { w } = await open(`/w/${WS}/activity/c3`)
    expect(field(w, 'Status')).toBe(
      'Not saved Your ledger changed after this preview, so Finzytrack did not save your change.',
    )
  })

  // S1027 (the UX red team's UX-3, INV-22): the plan's figures of a change that was not saved are labelled as what it
  // would have done. Must not pass: "No balance changes" for an add of 70.00 EUR; pills or "Added" read as done.
  it('UX-3: not saved: "Would have changed:" before the pills, "Would add · 1"; never "No balance changes"', async () => {
    const { w } = await open(`/w/${WS}/activity/c3`)
    const t = text(w)
    expect(t).not.toContain('No balance changes')
    expect(t).toContain('Would have changed:')
    expect(t).toContain('Liabilities:Card −70.00 EUR')
    expect(t).toContain('Would add · 1')
    expect(t).not.toMatch(/\bAdded · \d/)
  })

  it('UX-3: cannot tell: "If saved:" before the pills', async () => {
    const { w } = await open(`/w/${WS}/activity/c2`)
    const t = text(w)
    expect(t).toContain('If saved:')
    expect(t).not.toContain('Would have changed:')
    // verifier round 1, F-2: the groups take the same conditional; must not pass: a bare "Changed · 1" (read as done)
    expect(t).toContain('If saved, changes · 1')
    expect(t).not.toMatch(/\b(Added|Changed|Removed) · \d/)
  })

  // S1027 (UX-17): a table of one currency names it in its header (conventions §3, MR2-3), and the link names the page
  it('UX-17: the table of one currency: "Amount (EUR)", no Currency column; "Show Transactions (…)"', async () => {
    const { w } = await open(`/w/${WS}/activity/c0`)
    const heads = w.findAll('[aria-label="Transactions in this change"] thead th').map((th) => th.text().trim())
    expect(heads).toContain('Amount (EUR)')
    expect(heads).not.toContain('Currency')
    expect(heads).not.toContain('Amount')
    expect(text(w)).toContain('Show Transactions (2026-11-28 to 2026-11-30)')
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
    // fix round 2 (verifier R2-F1): its applier cannot be read, so whether it is reviewed cannot be told either
    expect(field(unreadable.w, 'Status')).toContain('Review mark unreadable')
    expect(field(unreadable.w, 'Status')).not.toContain('Not reviewed')
  })

  it('a failed read: Try again in the page, no toast', async () => {
    const server0 = createActivityServer({ count: 12 })
    server0.failGets(1)
    const { w } = await openWith(server0, `/w/${WS}/activity/c0`)
    expect(w.findAll('button').some((b) => b.text() === 'Try again')).toBe(true)
    expect(toastEntries.value).toEqual([])
  })

  it('a format-1 record: no diff, the warnings’ text not kept, the same sentence (no kind needed)', async () => {
    const { w } = await open(`/w/${WS}/activity/c0`, { format1: true })
    const t = text(w)
    expect(t).toContain('This change was recorded before Finzytrack kept the text of its warnings.')
    // no kind known (a format-1 record kept none): the same words, since none is read from a kind (S0306, BL-0520)
    expect(t).toContain(
      'the statement says −1,240.00 (your ledger agreed); after this change your ledger has −1,340.35: to agree, it would need +100.35 EUR.',
    )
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

async function openWith(server: ActivityServer, path: string, shell = true): Promise<Mounted> {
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
      provideTablePort({ apple: true })
      provideClipboard((t) => {
        copied.push(t)
        return Promise.resolve(true)
      })
      // the shell's one key listener runs the page's keys (BL-1048); without it the page binds none of its own
      if (shell) useShortcuts(true, () => undefined)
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

/** A server whose answers are rewritten (fix round 1: the verifier's repros): `get` edits `changes.get`'s data, `list`
 * edits `changes.list`'s. */
function rewriting(
  server: ActivityServer,
  edit: { get?: (d: Record<string, unknown>) => void; list?: (d: Record<string, unknown>, url: URL) => void },
): ActivityServer {
  const respond = async (input: Request): Promise<Response> => {
    const r = await (server.respond as unknown as (i: Request) => Promise<Response>)(input)
    const url = new URL(input.url)
    const which = url.pathname.endsWith('changes.get')
      ? edit.get
      : url.pathname.endsWith('changes.list')
        ? edit.list
        : undefined
    if (which === undefined || r.status !== 200) return r
    const body = (await r.json()) as { data: Record<string, unknown> }
    if (edit.get === which) edit.get(body.data)
    else edit.list?.(body.data, url)
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }
  return { ...server, respond: respond as unknown as typeof globalThis.fetch }
}

describe('[INV-22] fix round 1: the verifier’s findings', () => {
  it('V1: a change not saved shows no broken balance (it broke nothing the ledger holds)', async () => {
    const server = rewriting(createActivityServer({ count: 12 }), {
      get: (d) => {
        if (d['change_id'] === 'c0') {
          d['status'] = 'not_applied'
          d['code'] = 'LEDGER_EXTERNALLY_CHANGED'
        }
      },
    })
    const { w } = await openWith(server, `/w/${WS}/activity/c0`)
    const t = text(w)
    expect(field(w, 'Status')).toContain('Not saved')
    expect(t).not.toContain('reconciled balance')
    expect(t).not.toContain('would need')
    expect(t).toContain('1 warning accepted for this change.')
    // no strip says the balance here, so its error is listed (S1027, UX-6), without the class name
    expect(t).toContain('Balance failed for Liabilities:Card')
    expect(t).not.toContain('BalanceError')
  })

  // S1027 (the UX red team's UX-5): after an undo the balance may agree again: the strip says what the change did, in
  // the past. Must not pass: "Breaks a reconciled balance." under "Undone".
  it('UX-5: undone: "Broke a reconciled balance (since undone)."; cannot tell whether undone: it may have been', async () => {
    for (const [undone, heading] of [
      [true, 'Broke a reconciled balance (since undone).'],
      [null, 'Broke a reconciled balance; it may since have been undone.'],
    ] as const) {
      const server = rewriting(createActivityServer({ count: 12 }), {
        get: (d) => {
          if (d['change_id'] === 'c0') {
            d['undone'] = undone
            d['undone_by'] = undone === true ? 'c1' : null
            d['undo_refused'] = undone === true ? 'undone' : 'cannot_tell'
          }
        },
      })
      const { w } = await openWith(server, `/w/${WS}/activity/c0`)
      const t = text(w)
      expect(t).toContain(heading)
      expect(t).not.toContain('Breaks a reconciled balance.')
      // the figures stay anchored to the change itself ("after this change")
      expect(t).toContain('after this change your ledger has −1,340.35')
      for (const m of mounted.splice(0)) m.unmount()
    }
  })

  // S1027 (UX-6): an accepted error that is not a broken balance's own is said without the engine's class name
  it('UX-6: an accepted error in its own words, no class name', async () => {
    const server = rewriting(createActivityServer({ count: 12 }), {
      get: (d) => {
        if (d['change_id'] !== 'c0') return
        const c = d['change'] as Record<string, unknown>
        c['acknowledged_error_keys'] = ['warning-1', 'warning-2']
        c['acknowledged_errors'] = [
          ...(c['acknowledged_errors'] as unknown[]),
          {
            key: 'warning-2',
            type: 'ValidationError',
            message: 'Account Expenses:Food:Groceries is not open on 2026-12-02',
            account: 'Expenses:Food:Groceries',
            date: '2026-12-02',
          },
        ]
      },
    })
    const { w } = await openWith(server, `/w/${WS}/activity/c0`)
    const t = text(w)
    expect(t).toContain('Saved with 2 warnings accepted.')
    expect(t).toContain('Account Expenses:Food:Groceries is not open on 2026-12-02')
    expect(t).not.toContain('ValidationError')
    expect(t).not.toContain('BalanceError')
  })

  it('V1b: Cannot tell: the strip is conditional and says nothing about the ledger now', async () => {
    const server = rewriting(createActivityServer({ count: 12 }), {
      get: (d) => {
        if (d['change_id'] === 'c0') d['status'] = 'unknown'
      },
    })
    const { w } = await openWith(server, `/w/${WS}/activity/c0`)
    const t = text(w)
    expect(t).toContain('If this change was saved, it breaks a reconciled balance.')
    // S0300: the sentence speaks of "after this change", so it holds whether or not the change was saved
    expect(t).toContain(
      'Liabilities:Card at the end of 2026-11-30: the statement says −1,240.00 (your ledger agreed); after this change your ledger has −1,340.35: to agree, it would need +100.35 EUR.',
    )
    expect(t).not.toContain('ledger now')
    expect(t).not.toContain('Saved with')
  })

  it('V2: a change the list read does not hold keeps its own mark ("Not reviewed", Looks right)', async () => {
    const server = rewriting(createActivityServer({ count: 12 }), {
      list: (d) => {
        d['items'] = (d['items'] as { change: { change_id: string } | null }[]).filter(
          (r) => r.change?.change_id !== 'c0',
        )
      },
    })
    const { w } = await openWith(server, `/w/${WS}/activity/c0`)
    expect(field(w, 'Status')).toBe('Saved Not reviewed')
    expect(w.findAll('button').some((b) => b.attributes('aria-label') === 'Looks right')).toBe(true)
  })

  it('V2: ⌥J finding none in a list that holds only the newest changes says so, never "none"', async () => {
    const server = rewriting(createActivityServer({ count: 12 }), {
      list: (d) => {
        d['items'] = (d['items'] as { change: { change_id: string } | null }[]).filter(
          (r) => r.change?.change_id === 'c0' || r.change?.change_id === 'c1',
        )
        d['next_cursor'] = '1.2'
      },
    })
    const { w } = await openWith(server, `/w/${WS}/activity/c0`)
    await altKey(w, 'KeyJ')
    const titles = toastEntries.value.map((e) => e.title)
    expect(titles).toContain('No other change among the newest ones needs a review. Open Activity for older changes.')
    expect(titles).not.toContain('No other change needs a review.')
  })

  it('V3: a record by a newer Finzytrack: no Looks right, and ⌥R sends nothing', async () => {
    const { w, server } = await open(`/w/${WS}/activity/${NEWER_ID}`)
    expect(w.findAll('button').some((b) => b.attributes('aria-label') === 'Looks right')).toBe(false)
    await altKey(w, 'KeyR')
    expect(server.reads.filter((r) => r.path === 'changes.mark_reviewed')).toHaveLength(0)
  })

  it('V3: a reviewed change: ⌥R sends nothing', async () => {
    const { w, server } = await open(`/w/${WS}/activity/c1`)
    await altKey(w, 'KeyR')
    expect(server.reads.filter((r) => r.path === 'changes.mark_reviewed')).toHaveLength(0)
  })

  it('V4: an entry filter with a period that finds nothing is the filters’, with Clear filters', async () => {
    const server = rewriting(createActivityServer({ count: 12 }), {
      list: (d, url) => {
        if (url.searchParams.has('since')) {
          d['items'] = []
          d['total'] = 0
        }
      },
    })
    const { w, router } = await openWith(server, `/w/${WS}/activity?entry=${entryDigest(0, 1)}&period=lastYear`)
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity`)
    const t = text(w)
    expect(t).not.toContain('No change in Activity wrote this transaction as it is now.')
    expect(t).toContain('No changes match these filters.')
  })

  it('V4: the "no change wrote it" state offers Clear filters', async () => {
    const { w, router } = await open(`/w/${WS}/activity?entry=${'f'.repeat(64)}`)
    await w
      .findAll('button')
      .find((b) => b.text() === 'Clear filters')
      ?.trigger('click')
    await settle()
    await new Promise((r) => setTimeout(r, 200))
    await settle()
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('V6: ⌥J before the list has answered says it is still reading, never "none"', async () => {
    const server0 = createActivityServer({ count: 12 })
    let release: () => void = () => undefined
    const gate = new Promise<void>((r) => {
      release = r
    })
    const respond0 = server0.respond as unknown as (i: Request) => Promise<Response>
    const server = {
      ...server0,
      respond: (async (input: Request) => {
        if (new URL(input.url).pathname.endsWith('changes.list')) await gate
        return respond0(input)
      }) as unknown as typeof globalThis.fetch,
    }
    const { w, router } = await openWith(server, `/w/${WS}/activity/c0`)
    await altKey(w, 'KeyJ')
    const titles = toastEntries.value.map((e) => e.title)
    release()
    await settle()
    expect(titles).toContain('Still reading the activity list. Try again in a moment.')
    expect(titles).not.toContain('No other change needs a review.')
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity/c0`)
  })
})

describe('[INV-09] fix round 1: the missing tests (T1)', () => {
  it('a reason and a payee that hold markup are drawn as text; 1,000 entries are one virtualized table', async () => {
    const server = rewriting(createActivityServer({ count: 12 }), {
      get: (d) => {
        if (d['change_id'] !== 'c0') return
        const change = d['change'] as Record<string, unknown>
        const [e0] = change['entries'] as Record<string, unknown>[]
        change['reason'] = '<img src=x onerror="window.__pwned=1"><b>bold</b>'
        change['entries'] = Array.from({ length: 1000 }, (_, i) => ({
          ...e0,
          payee: i === 0 ? '<b>Market</b>' : `P${String(i)}`,
          key_digest: String(i).padStart(64, '0'),
        }))
        change['entries_total'] = 1000
      },
    })
    const { w } = await openWith(server, `/w/${WS}/activity/c0`)
    expect(w.find('blockquote').text()).toBe('<img src=x onerror="window.__pwned=1"><b>bold</b>')
    expect(w.find('blockquote b').exists()).toBe(false)
    expect(text(w)).toContain('<b>Market</b>')
    expect((window as unknown as { __pwned?: unknown }).__pwned).toBeUndefined()
    expect(w.findAll('[role="tab"]').map((x) => x.text())).toContain('Transactions (1,000)')
    expect(w.findAll('[role="grid"][aria-label="Transactions in this change"] tbody').length).toBeLessThan(200)
  })

  it('the list’s ⋯ menu: Show Transactions (S1027: conventions §1, MR8) opens the change’s dates; Copy link copies its address', async () => {
    const { w, router, copied } = await open(`/w/${WS}/activity`)
    const openMenu = async () => {
      const cell = w.find('tbody[id$="-b-c0"] [role="gridcell"]')
      ;(cell.element as HTMLElement).focus()
      await cell.trigger('focus')
      await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key: 'F10', shiftKey: true })
      await settle()
    }
    const item = (label: string) =>
      [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find((e) =>
        e.textContent.trim().startsWith(label),
      )
    await openMenu()
    item('Copy link')?.click()
    await settle()
    expect(copied[0]).toMatch(new RegExp(`/w/${WS}/activity/c0$`))
    await openMenu()
    item('Show Transactions')?.click()
    await settle()
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/transactions`)
    expect(router.currentRoute.value.query).toMatchObject({ dateFrom: '2026-11-28', dateTo: '2026-11-30' })
  })

  it('‹ Activity by a click goes back to the list it came from', async () => {
    const { w, router } = await open(`/w/${WS}/activity`)
    await router.push(`/w/${WS}/activity/c0`)
    await settle()
    await w
      .findAll('button')
      .find((b) => b.text() === '‹ Activity')
      ?.trigger('click')
    await settle()
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity`)
  })
})

describe('fix round 2 (verifier R2-F2): a changes.get read running across a mark', () => {
  it('a get read that started before ⌥R and answers after it never brings back "Not reviewed"', async () => {
    const server0 = createActivityServer({ count: 12 })
    const respond0 = server0.respond as unknown as (i: Request) => Promise<Response>
    let hold = false
    let release: () => void = () => undefined
    const gate = new Promise<void>((r) => {
      release = r
    })
    const server = {
      ...server0,
      respond: (async (input: Request) => {
        if (hold && new URL(input.url).pathname.endsWith('changes.get')) {
          hold = false
          const early = await respond0(input) // the server read the trail now: before the mark
          await gate
          return early
        }
        return respond0(input)
      }) as unknown as typeof globalThis.fetch,
    }
    const { w } = await openWith(server, `/w/${WS}/activity/c0`)
    expect(field(w, 'Status')).toContain('Not reviewed')
    // a re-read of the change starts (a window refocus or a ledger version change does this)
    const client = (w.vm.$.appContext.provides as Record<string, { refetchQueries: (f: unknown) => Promise<void> }>)[
      'VUE_QUERY_CLIENT'
    ]
    hold = true
    void client?.refetchQueries({ type: 'active' })
    await settle()
    await altKey(w, 'KeyR')
    expect(server0.marked()).toEqual(['c0'])
    expect(field(w, 'Status')).not.toContain('Not reviewed')
    await new Promise((r) => setTimeout(r, 5))
    release()
    await settle()
    expect(field(w, 'Status')).not.toContain('Not reviewed')
    expect(w.findAll('button').some((b) => b.attributes('aria-label') === 'Looks right')).toBe(false)
  })
})
