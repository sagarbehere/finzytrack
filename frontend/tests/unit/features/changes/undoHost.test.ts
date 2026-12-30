// [CAP-DATA-UNDO] [INV-22] [INV-13] [INV-16] [INV-33] Undo in the window against the invented server (S0280, S-U2
// U2-10; Part A "Undo", boards 1, 5, 6; B.5 row "Undo"): the real API layer, QueryClient, toasts, confirm and dialog
// run, with the shell's one `UndoHost`; the Activity page and a change's page are the ways in, and `requestUndo` the
// toast's. Only the sidecar is invented (`app/gallery/activityServer.ts`).
// Must not pass: an undo with a warning applied without a press; Enter or ⌘S undoing in the preview; "Undone" for
// anything but `applied`; "Not undone" for an outcome not known; a held plan re-sent on the next undo (an undo holds
// none); an undo proposed for a change the server says cannot be undone, for an outside row, while one runs, from a
// stale list, from a filter field (T8) or for another workspace; the chain started without its question, or going on
// past a refusal; a toast per step of the chain; the chain applying, or previewing, an undo that needs a look (fix
// round 3, "B: Simplify chain"); a chain step whose outcome is not known told "not undone" or counted; a second undo of
// a change proposed after its workspace was closed and opened again while its apply runs (red team F3); an undo
// running in one workspace blocking another's (verifier round 4, V4-01); the chain applying a plan that warns by a new
// error or `ack_required` alone (V4-03, M8); no version asked after a chain step whose outcome is not known (V4-03, M2).
import { useQueryClient, type QueryClient } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, ref, type App } from 'vue'
import { createMemoryHistory, createRouter, RouterView, type Router } from 'vue-router'

import {
  agentKey,
  createActivityServer,
  type ActivityServer,
  type ActivityServerOptions,
} from '../../../../src/app/gallery/activityServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import { installFoundations } from '../../../../src/app/install'
import { installPlatform } from '../../../../src/app/shell/platform'
import ConfirmHost from '../../../../src/components/app/ConfirmHost.vue'
import { useShortcuts } from '../../../../src/app/shell/useShortcuts'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { ActivityPage, ChangeDetailPage } from '../../../../src/features/activity'
import { requestUndo, UndoHost } from '../../../../src/features/changes'
import { raiseUndoRunning, registerUndoHost, undoRunning } from '../../../../src/features/changes/undoRequests'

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
/** The host is drawn (false: the workspace was closed, a switch or a quit, so the shell unmounts it). */
const hostOn = ref(true)
/** Verifier round 4 (V4-03): the fields to replace in the next plans `changes.propose_undo` answers, one per plan, in
 * order (`null`: the server's plan as it is). The sidecar's `warn` plan breaks a balance; these draw a warning without
 * one (a new error alone, or `ack_required` alone). */
const planEdits: (Record<string, unknown> | null)[] = []
afterEach(() => {
  hostOn.value = true
  planEdits.length = 0
  for (const w of mounted.splice(0)) w.unmount()
  dismissAllToasts()
  document.body.innerHTML = ''
})

const settle = async () => {
  for (let i = 0; i < 10; i += 1) {
    await flushPromises()
    await new Promise((r) => setTimeout(r, 0))
  }
  await nextTick()
}

/** The server's answers, with a plan edited by `planEdits` (V4-03). */
const edited =
  (respond: typeof globalThis.fetch): typeof globalThis.fetch =>
  async (input, init) => {
    const r = await respond(input, init)
    const url = input instanceof Request ? input.url : String(input)
    if (!r.ok || !new URL(url).pathname.endsWith('/changes.propose_undo')) return r
    const edit = planEdits.shift() ?? null
    if (edit === null) return r
    const body = (await r.json()) as { data: Record<string, unknown> }
    return new Response(JSON.stringify({ ...body, data: { ...body.data, ...edit } }), {
      status: r.status,
      headers: r.headers,
    })
  }

interface Mounted {
  w: VueWrapper
  server: ActivityServer
  router: Router
  client: () => QueryClient
}

async function open(
  path = `/w/${WS}/activity`,
  options: Partial<ActivityServerOptions> = {},
  host = true,
): Promise<Mounted> {
  const server = createActivityServer({ count: 12, ...options })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/w/:ws/activity', name: 'activity', component: ActivityPage, meta: { description: 'Activity' } },
      { path: '/w/:ws/activity/:changeId', name: 'activity-change', component: ChangeDetailPage },
      { path: '/w/:ws/transactions', name: 'transactions', component: { render: () => h('h1', 'Transactions') } },
    ],
  })
  let qc: QueryClient | null = null
  const Root = defineComponent({
    setup() {
      qc = useQueryClient()
      provideTablePort({ apple: true })
      // the shell's one key listener runs the page's keys (BL-1048)
      useShortcuts(true, () => undefined)
      return () =>
        h(TooltipProvider, null, () => [
          h('main', [h(RouterView)]),
          h(ConfirmHost),
          ...(host && hostOn.value ? [h(UndoHost, { ws: WS })] : []),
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
              api: { baseUrl: 'http://127.0.0.1:9', token: null, fetch: edited(server.respond) },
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
  return {
    w,
    server,
    router,
    client: () => {
      if (qc === null) throw new Error('no client')
      return qc
    },
  }
}

/** The workspace is closed (the host leaves) when the `n`-th request to `path` is sent. */
function leaveAt(s: ActivityServer, path: string, n: number): void {
  let seen = 0
  const push = s.reads.push.bind(s.reads)
  s.reads.push = (...items: (typeof s.reads)[number][]) => {
    for (const it of items) if (it.path === path && ++seen === n) hostOn.value = false
    return push(...items)
  }
}
const calls = (s: ActivityServer, path: string) => s.reads.filter((r) => r.path === path)
const proposes = (s: ActivityServer) => calls(s, 'changes.propose_undo').map((r) => r.body)
const applies = (s: ActivityServer) => calls(s, 'changes.apply').map((r) => r.body)
const toasts = () => toastEntries.value.map((t) => [t.title, t.body ?? ''].join(' ').trim())
const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]')
const dialogText = () => (dialog()?.textContent ?? '').replace(/\s+/g, ' ')
const dialogTitle = () => dialog()?.querySelector('h2')?.textContent.trim() ?? null
const alertText = () => (document.querySelector('[role="alertdialog"]')?.textContent ?? '').replace(/\s+/g, ' ')
const key = async (init: KeyboardEventInit) => {
  const target = document.activeElement ?? document.body
  target.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init }))
  await settle()
}
const rowOf = (w: VueWrapper, id: string) => w.find(`tbody[id$="-b-${id}"]`)
const focusRow = async (w: VueWrapper, id: string) => {
  const cell = rowOf(w, id).find('[role="gridcell"]')
  ;(cell.element as HTMLElement).focus()
  await cell.trigger('focus')
  await settle()
}
const activeRowId = () => document.activeElement?.closest('tbody')?.id.replace(/^.*-b-/, '') ?? null
const altZ = async (w: VueWrapper) => {
  await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key: 'Ω', code: 'KeyZ', altKey: true })
  await settle()
}
const menuItem = (label: string) =>
  [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find((e) => e.textContent.trim().startsWith(label))
const openMenu = async (w: VueWrapper) => {
  await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key: 'F10', shiftKey: true })
  await settle()
}

describe('[CAP-DATA-UNDO] one change, at once when the undo adds no warning (D5)', () => {
  it('⌥Z on a row: one propose, one apply naming its plan with no warning accepted, "Undone." with the counts; focus stays', async () => {
    const { w, server } = await open()
    await focusRow(w, 'c0')
    await altZ(w)
    expect(proposes(server)).toEqual([{ change_id: 'c0' }])
    expect(applies(server)).toEqual([
      { plan_id: 'undo-plan-1', preview_hash: 'undo-hash-1', acknowledged_error_keys: [] },
    ])
    expect(dialog()).toBeNull()
    expect(toasts()).toEqual(['Undone. 3 transactions removed.'])
    expect(activeRowId()).toBe('c0')
    expect(server.undone().get('c0')).toBe('u1')
  })

  it('the list then reads the change "Undone" and its Undo is disabled with "Already undone."', async () => {
    const { w, server } = await open()
    await focusRow(w, 'c0')
    await altZ(w)
    await new Promise((r) => setTimeout(r, 1200)) // the list's trailing pause after a newer ledger version (T6)
    await settle()
    expect(rowOf(w, 'c0').text()).toContain('Undone')
    expect(rowOf(w, 'c0').text()).not.toContain('Breaks balance')
    await focusRow(w, 'c0')
    await openMenu(w)
    const undo = menuItem('Undo')
    expect(undo?.getAttribute('data-disabled')).not.toBeNull()
    expect(undo?.textContent).toContain('Already undone.')
    expect(proposes(server)).toHaveLength(1)
  })

  it('a plan that lists no transactions: "Undone." with the undone change’s summary', async () => {
    const { w, server } = await open()
    server.proposeUndo({ plan: 'unlisted' })
    await focusRow(w, 'c0')
    await altZ(w)
    expect(toasts()).toEqual(['Undone. Add 3 transactions dated 2026-11-28 to 2026-11-30.'])
  })
})

describe('[CAP-DATA-UNDO] [INV-33] the Undo preview, when the undo adds a warning (board 5)', () => {
  // S0306 verifier r1 V1: the one built path whose ledger is above its statement (off_by +100.35), so the change the
  // ledger would need is −100.35 (statement minus ledger); must not pass the server's sign kept ("+100.35 EUR")
  it('S0306: the strip says the change the ledger would need, signed statement minus ledger (−100.35)', async () => {
    const { w, server } = await open()
    server.proposeUndo({ plan: 'warn' })
    await focusRow(w, 'c0')
    await altZ(w)
    expect(dialogText()).toContain(
      'Liabilities:Card at the end of 2026-11-30: the statement says −1,240.00 (your ledger agreed); after this change ' +
        'your ledger has −1,139.65: to agree, it would need −100.35 EUR.',
    )
  })

  it('opens with its line, focus on the table; Enter and ⌘S undo nothing; ⌘↵ undoes with the warning accepted', async () => {
    const { w, server } = await open()
    server.proposeUndo({ plan: 'warn' })
    await focusRow(w, 'c0')
    await altZ(w)
    expect(toasts()).toEqual([])
    expect(applies(server)).toHaveLength(0)
    const t = dialogText()
    expect(t).toContain('Undo preview')
    expect(t).toContain('Undo “Add 3 transactions dated 2026-11-28 to 2026-11-30.” (Claude Desktop (agent), ')
    expect(t).toContain('This undo breaks a balance that matched your statement.')
    // S1027 (UX-15): the strip says it once (its heading left out under the why-line) and never "save"
    expect(t).not.toContain('This save breaks')
    expect(t).not.toContain('This undo breaks a reconciled balance.')
    expect(t).toContain('Undo with 1 warning')
    expect(t).toContain('Removed')
    expect(dialog()?.querySelector('[role="grid"]')?.contains(document.activeElement)).toBe(true)
    await key({ key: 'Enter' })
    await key({ key: 's', code: 'KeyS', metaKey: true })
    expect(applies(server)).toHaveLength(0)
    await key({ key: 'Enter', metaKey: true })
    expect(applies(server)).toEqual([
      { plan_id: 'undo-plan-1', preview_hash: 'undo-hash-1', acknowledged_error_keys: ['err-undo-balance'] },
    ])
    expect(dialog()).toBeNull()
    expect(toasts()).toEqual(['Undone. 3 transactions removed.'])
  })

  it('Cancel (Esc) undoes nothing', async () => {
    const { w, server } = await open()
    server.proposeUndo({ plan: 'warn' })
    await focusRow(w, 'c0')
    await altZ(w)
    await key({ key: 'Escape' })
    expect(dialog()).toBeNull()
    expect(applies(server)).toHaveLength(0)
    expect(toasts()).toEqual([])
  })
})

describe('[CAP-DATA-UNDO] [INV-22] outcomes said as they are', () => {
  it('a stale plan: "Nothing was undone." with Preview again, which proposes anew for the same change', async () => {
    const { w, server } = await open()
    server.applyUndo({ error: 'PREVIEW_STALE' })
    await focusRow(w, 'c0')
    await altZ(w)
    expect(dialogText()).toContain('The ledger changed since this preview. Nothing was undone.')
    const again = [...(dialog()?.querySelectorAll('button') ?? [])].find((b) => b.textContent.includes('Preview again'))
    again?.click()
    await settle()
    expect(proposes(server)).toEqual([{ change_id: 'c0' }, { change_id: 'c0' }])
    expect(applies(server)).toHaveLength(1)
    expect(toasts()).toEqual([])
  })

  it('must not pass: "Not undone" for an outcome not known; Cannot tell, then the next undo proposes anew (no hold)', async () => {
    const { w, server } = await open()
    server.applyUndo({ error: 'CHANGE_OUTCOME_UNKNOWN' })
    await focusRow(w, 'c0')
    await altZ(w)
    const t = dialogText()
    expect(t).toContain('Finzytrack cannot tell whether this change was undone.')
    // S1027 (UX-4): titled by the outcome, never "Undo preview" after the act; the link opens the change's own page
    expect(dialogTitle()).toBe('Cannot tell whether it was undone')
    expect(t).not.toContain('Undo preview')
    expect(t).toContain('Open the change')
    expect(t).not.toContain('Open in Activity')
    expect(t).not.toContain('Not undone')
    expect(t).not.toContain('Undone.')
    await key({ key: 'Escape' })
    expect(dialog()).toBeNull()
    await focusRow(w, 'c5')
    await altZ(w)
    // the next press proposes the undo of c5; the plan of c0 is not re-sent first
    expect(proposes(server)).toEqual([{ change_id: 'c0' }, { change_id: 'c5' }])
    expect(applies(server).map((b) => (b as { plan_id: string }).plan_id)).toEqual(['undo-plan-1', 'undo-plan-2'])
  })

  it('an apply refused before its save: "Not undone." with the registry’s reason', async () => {
    const { w, server } = await open()
    server.applyUndo({ error: 'TRAIL_UNAVAILABLE' })
    await focusRow(w, 'c0')
    await altZ(w)
    expect(dialogText()).toContain('Not undone.')
    expect(dialogTitle()).toBe('Not undone') // S1027 (UX-4)
    expect(dialogText()).toContain(
      'Finzytrack could not record this change in its activity list, so it did not save it.',
    )
    expect(dialogText()).not.toContain('Undone.')
  })

  it('F2: an apply answered INTERNAL, or a lost connection: Cannot tell, never "Not undone"', async () => {
    for (const answer of [{ error: 'INTERNAL' as const }, { network: true as const }]) {
      dismissAllToasts()
      const { w, server } = await open()
      server.applyUndo(answer)
      await focusRow(w, 'c0')
      await altZ(w)
      const t = dialogText()
      expect(t).toContain('Finzytrack cannot tell whether this change was undone.')
      expect(t).not.toContain('Not undone')
      await key({ key: 'Escape' })
    }
  })

  it('F2: a stale row (the change was undone meanwhile): "Not undone. Already undone."', async () => {
    const { w, server } = await open()
    server.proposeUndo({ error: 'CHANGE_ALREADY_UNDONE', details: { undone_by: 'u9' } })
    await focusRow(w, 'c0')
    await altZ(w)
    expect(applies(server)).toHaveLength(0)
    expect(toasts()).toEqual(['Not undone. Already undone. Nothing more to do. To see the undo, open it in Activity.'])
  })

  it('F2: the propose’s connection lost: "Not undone." with the client’s words; nothing applied', async () => {
    const { w, server } = await open()
    server.proposeUndo({ network: true })
    await focusRow(w, 'c0')
    await altZ(w)
    expect(applies(server)).toHaveLength(0)
    expect(toasts()).toEqual([
      'Not undone. Finzytrack could not get an answer from its server. Check that Finzytrack is still running, then try again.',
    ])
  })

  it('F2: a later change whose record cannot be read is named "a change Finzytrack could not read"', async () => {
    const { w, server } = await open()
    server.proposeUndo({ error: 'CHANGE_TOUCHED_LATER', details: { later: ['c0'] } })
    server.failGets(1)
    await focusRow(w, 'c5')
    await altZ(w)
    expect(toasts()).toEqual([
      'Not undone. A later change edited these transactions. Undo it first: a change Finzytrack could not read.',
    ])
  })

  it('F2: the workspace closed while an undo’s apply runs: its outcome is still told', async () => {
    const { w, server } = await open()
    leaveAt(server, 'changes.apply', 1)
    await focusRow(w, 'c0')
    await altZ(w)
    await settle()
    expect(applies(server)).toHaveLength(1)
    expect(toasts()).toEqual(['Undone. 3 transactions removed.'])
  })

  it('a refused propose: "Not undone." toast with the reason and next step; nothing applied', async () => {
    const { w, server } = await open()
    server.proposeUndo({ error: 'CHANGE_CHANGED_OUTSIDE', details: { path: 'main.beancount' } })
    await focusRow(w, 'c0')
    await altZ(w)
    expect(applies(server)).toHaveLength(0)
    expect(toasts()).toEqual(['Not undone. This file was changed outside Finzytrack since. Undo it by hand.'])
  })

  it('CHANGE_TOUCHED_LATER names the later changes newest first, from their records (D4)', async () => {
    const { w, server } = await open()
    server.proposeUndo({ error: 'CHANGE_TOUCHED_LATER', details: { later: ['c4', 'c0'] } })
    await focusRow(w, 'c5')
    await altZ(w)
    const [t] = toasts()
    expect(t).toMatch(/^Not undone\. A later change edited these transactions\. Undo them first, newest first: /)
    expect(t?.indexOf('“Add 3 transactions dated 2026-11-28 to 2026-11-30.” (Claude Desktop (agent)')).toBeLessThan(
      t?.indexOf('(AI Assistant') ?? -1,
    )
    expect(toastEntries.value[0]?.action?.label).toBe('Open the later change')
  })
})

describe('[CAP-DATA-UNDO] when Undo is not offered (never proposed)', () => {
  it('a change not saved, one that cannot be told, an undo, an undone one: ⌥Z says why and sends nothing', async () => {
    const { w, server } = await open()
    for (const [id, why] of [
      ['c3', 'Nothing to undo: this change was not saved.'],
      ['c2', 'Undo is not available: Finzytrack cannot tell whether this change was saved.'],
      ['c1', 'An undo cannot be undone. To get the change back, apply it again.'],
      ['c6', 'Already undone.'],
      ['c11', 'Undo is not available: Finzytrack cannot tell whether this change was already undone.'],
    ] as const) {
      dismissAllToasts()
      await focusRow(w, id)
      await altZ(w)
      expect(toasts()).toEqual([why])
    }
    expect(proposes(server)).toHaveLength(0)
  })

  it('an outside row: no Undo', async () => {
    const { w, server } = await open()
    await focusRow(w, 'outside-c1')
    await altZ(w)
    expect(proposes(server)).toHaveLength(0)
    expect(toasts()[0]).toContain('Outside change, no Undo')
  })

  it('the menu shows Undo disabled with its reason under it, and the chain item only on an agent’s change', async () => {
    const { w } = await open()
    await focusRow(w, 'c3')
    await openMenu(w)
    expect(menuItem('Undo')?.textContent).toContain('Nothing to undo: this change was not saved.')
    expect(menuItem('Undo this and every later change')).toBeUndefined()
    await key({ key: 'Escape' })
    await focusRow(w, 'c0')
    await openMenu(w)
    expect(menuItem('Undo')?.getAttribute('data-disabled')).toBeNull()
    expect(menuItem('Undo this and every later change by Claude Desktop (agent)…')).toBeDefined()
  })

  it('must not pass: ⌥Z from a stale list proposes an undo', async () => {
    const { w, server, client } = await open()
    server.failReads(5)
    await client().invalidateQueries({ queryKey: ['ws', WS, 'trail'] }) // the change log's reads (S1057)
    await settle()
    await focusRow(w, 'c0')
    await altZ(w)
    expect(proposes(server)).toHaveLength(0)
    expect(toasts()).toEqual(['Try again first: the list may be out of date.'])
  })

  it('must not pass: a second ⌥Z while an undo runs proposes a second undo (T9)', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, { delay: 40 })
    await new Promise((r) => setTimeout(r, 200))
    await settle()
    await focusRow(w, 'c0')
    const cell = w.find('[role="gridcell"][tabindex="0"]')
    await cell.trigger('keydown', { key: 'Ω', code: 'KeyZ', altKey: true })
    await cell.trigger('keydown', { key: 'Ω', code: 'KeyZ', altKey: true })
    expect(toasts()).toContain('Undo is running.')
    await new Promise((r) => setTimeout(r, 300))
    await settle()
    expect(proposes(server)).toHaveLength(1)
    // S1027 (UX-14): must not pass: "Undo is running." still shown after the undo ended
    expect(toasts().some((t) => t.startsWith('Undone.'))).toBe(true)
    expect(toasts()).not.toContain('Undo is running.')
  })

  it('must not pass: ⌥Z in a filter field undoes (T8)', async () => {
    const { w, server } = await open()
    const field = document.querySelector<HTMLElement>('[role="search"] button, [role="search"] input')
    field?.focus()
    field?.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Ω', code: 'KeyZ', altKey: true, bubbles: true, cancelable: true }),
    )
    await settle()
    expect(proposes(server)).toHaveLength(0)
    expect(w.exists()).toBe(true)
  })

  it('must not pass: a second request from a toast while an undo runs proposes a second undo (T9, the host’s guard)', async () => {
    const { server } = await open(`/w/${WS}/activity`, { delay: 40 })
    await new Promise((r) => setTimeout(r, 200))
    await settle()
    requestUndo(WS, 'c0')
    requestUndo(WS, 'c5')
    expect(toasts()).toContain('Undo is running.')
    await new Promise((r) => setTimeout(r, 300))
    await settle()
    expect(proposes(server)).toEqual([{ change_id: 'c0' }])
    // S1027 (UX-14): the running toast closes when the undo ends
    expect(toasts()).not.toContain('Undo is running.')
  })

  it('RT3 (fix round 3, red team F3): must not pass: the workspace closed and opened again while an undo’s apply runs, then a second undo of it proposed', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, { count: 12, delay: 40 })
    await new Promise((r) => setTimeout(r, 300))
    await settle()
    leaveAt(server, 'changes.apply', 1)
    await focusRow(w, 'c0')
    await w.find('[role="gridcell"][tabindex="0"]').trigger('keydown', { key: 'Ω', code: 'KeyZ', altKey: true })
    for (let i = 0; i < 50 && hostOn.value; i += 1) await new Promise((r) => setTimeout(r, 10))
    expect(hostOn.value).toBe(false)
    // opened again at once (A, then B, then A): a new host, while the first apply is still in flight
    hostOn.value = true
    await nextTick()
    requestUndo(WS, 'c0')
    expect(toasts()).toContain('Undo is running.')
    await new Promise((r) => setTimeout(r, 200))
    await settle()
    expect(proposes(server)).toEqual([{ change_id: 'c0' }])
    expect(applies(server)).toHaveLength(1)
    // once the first apply was told, Undo is offered again
    await new Promise((r) => setTimeout(r, 200))
    await settle()
    requestUndo(WS, 'c5')
    await new Promise((r) => setTimeout(r, 300))
    await settle()
    expect(proposes(server)).toEqual([{ change_id: 'c0' }, { change_id: 'c5' }])
  })

  it('V4-01 (verifier round 4): must not pass: an undo running in one workspace blocks Undo in another (the guard is per workspace)', () => {
    const lowerA = raiseUndoRunning('A')
    const asked: string[] = []
    const release = registerUndoHost({ ws: 'B', undo: (id) => asked.push(id), chain: () => undefined })
    try {
      expect(undoRunning.value).toBe(false)
      requestUndo('B', 'c1')
      expect(asked).toEqual(['c1'])
      expect(toasts()).toEqual([])
    } finally {
      lowerA()
      release()
    }
  })

  it('another workspace’s request (a toast after a switch) is refused; with no host, Undo is not available', async () => {
    const { server } = await open()
    requestUndo('another', 'c0')
    await settle()
    expect(toasts()).toEqual(['This change is in another workspace.'])
    expect(proposes(server)).toHaveLength(0)
  })
})

describe('[CAP-DATA-UNDO] a change’s page', () => {
  it('Undo (⌥Z) undoes this change; Status then says Undone with the undo to open', async () => {
    const { server } = await open(`/w/${WS}/activity/c0`)
    const undo = document.querySelector<HTMLElement>('button[aria-label="Undo"]')
    expect(undo?.getAttribute('aria-keyshortcuts')).toBe('Alt+Z')
    undo?.focus()
    await key({ key: 'Ω', code: 'KeyZ', altKey: true })
    expect(proposes(server)).toEqual([{ change_id: 'c0' }])
    expect(toasts()).toEqual(['Undone. 3 transactions removed.'])
    expect(document.activeElement).toBe(undo)
    await new Promise((r) => setTimeout(r, 50))
    await settle()
    const text = (document.querySelector('main')?.textContent ?? '').replace(/\s+/g, ' ')
    expect(text).toContain('Undone')
    expect(text).toContain('Open the undo')
    expect(text).toContain('Already undone.')
  })

  it('a change that cannot be undone: the Undo button is disabled with its reason, and a press sends nothing', async () => {
    const { server } = await open(`/w/${WS}/activity/c1`)
    const undo = document.querySelector<HTMLElement>('button[aria-label="Undo"]')
    expect(undo?.getAttribute('aria-disabled')).toBe('true')
    const text = (document.querySelector('main')?.textContent ?? '').replace(/\s+/g, ' ')
    expect(text).toContain('An undo cannot be undone. To get the change back, apply it again.')
    undo?.click()
    await settle()
    expect(proposes(server)).toHaveLength(0)
  })

  it('a change that cannot be told whether undone says so', async () => {
    await open(`/w/${WS}/activity/c11`)
    const text = (document.querySelector('main')?.textContent ?? '').replace(/\s+/g, ' ')
    expect(text).toContain('Cannot tell whether undone')
  })
})

describe('[CAP-DATA-UNDO] [INV-16] this and every later change by an agent (D8)', () => {
  const agents = { agents: ['Claude Desktop'], count: 12 }

  it('S1006: a change recorded before keys (no key) offers Undo of itself only, never the chain', async () => {
    const { w } = await open(`/w/${WS}/activity`, { ...agents, keyless: true })
    await focusRow(w, 'c10')
    await openMenu(w)
    expect(menuItem('Undo this and every later change')).toBeUndefined()
    expect(menuItem('Undo')).toBeDefined()
  })

  it('asks first, Cancel focused; Cancel undoes nothing', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    await focusRow(w, 'c10')
    await openMenu(w)
    menuItem('Undo this and every later change by Claude Desktop (agent)…')?.click()
    await settle()
    expect(alertText()).toContain('Undo 3 changes by Claude Desktop (agent)?')
    expect(document.activeElement?.textContent.trim()).toBe('Cancel')
    ;(document.activeElement as HTMLElement).click()
    await settle()
    expect(proposes(server)).toHaveLength(0)
    const list = calls(server, 'changes.list').at(-1)
    // S1006: the chain reads the app's changes by its key's id, never by its name
    expect(list?.query).toMatchObject({ key: agentKey('Claude Desktop'), kind: 'agent', limit: '1000' })
    expect(list?.query).not.toHaveProperty('client')
  })

  it('then undoes each, newest first, with one summary toast and none per step', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    await focusRow(w, 'c10')
    await openMenu(w)
    menuItem('Undo this and every later change by Claude Desktop (agent)…')?.click()
    await settle()
    const action = [...document.querySelectorAll<HTMLElement>('[role="alertdialog"] button')].find((b) =>
      b.textContent.includes('Undo 3 changes'),
    )
    action?.click()
    await settle()
    expect(proposes(server)).toEqual([{ change_id: 'c0' }, { change_id: 'c5' }, { change_id: 'c10' }])
    expect(applies(server)).toHaveLength(3)
    expect(toasts()).toEqual(['Undone 3 changes by Claude Desktop (agent).'])
    // fix round 3: the chain applies itself, so it asks the ledger's version after its last apply (the screens read again)
    const paths = server.reads.map((r) => r.path)
    expect(paths.indexOf('workspace.version', paths.lastIndexOf('changes.apply'))).toBeGreaterThan(-1)
  })

  it('must not pass: going on past a refusal; it stops there and says where and why', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    server.proposeUndo({ plan: 'plain' }, { error: 'CHANGE_NOT_SETTLED', details: { change_id: 'c5' } })
    await focusRow(w, 'c10')
    await openMenu(w)
    menuItem('Undo this and every later change by Claude Desktop (agent)…')?.click()
    await settle()
    ;[...document.querySelectorAll<HTMLElement>('[role="alertdialog"] button')]
      .find((b) => b.textContent.includes('Undo 3 changes'))
      ?.click()
    await settle()
    expect(proposes(server)).toEqual([{ change_id: 'c0' }, { change_id: 'c5' }])
    expect(applies(server)).toHaveLength(1)
    const [t] = toasts()
    expect(t).toMatch(/^Undid 1 of 3 changes by Claude Desktop \(agent\)\. Stopped at “/)
    expect(t).toContain('Finzytrack cannot tell yet whether this change, or a change after it, was saved.')
  })

  // S1057 (BL-1043; verifier round 1, F2): the chain's one refresh (`afterWrite`, a ledger write: the version read)
  // runs only when an apply was sent; a chain refused at its first propose wrote nothing and asks nothing
  it('[BL-1043] a chain refused before any apply asks no ledger version', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    server.proposeUndo({ error: 'CHANGE_NOT_SETTLED', details: { change_id: 'c0' } })
    const before = server.reads.filter((r) => r.path === 'workspace.version').length
    await startChain(w)
    expect(applies(server)).toHaveLength(0)
    expect(server.reads.filter((r) => r.path === 'workspace.version')).toHaveLength(before)
  })

  it('must not pass: going on past an undo that was not undone (no dialog; the summary says why it stopped)', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    server.applyUndo({ status: 'applied' }, { error: 'TRAIL_UNAVAILABLE' })
    await focusRow(w, 'c10')
    await openMenu(w)
    menuItem('Undo this and every later change by Claude Desktop (agent)…')?.click()
    await settle()
    ;[...document.querySelectorAll<HTMLElement>('[role="alertdialog"] button')]
      .find((b) => b.textContent.includes('Undo 3 changes'))
      ?.click()
    await settle()
    expect(dialog()).toBeNull()
    expect(proposes(server)).toEqual([{ change_id: 'c0' }, { change_id: 'c5' }])
    expect(toasts()).toHaveLength(1)
    expect(toasts()[0]).toMatch(/^Undid 1 of 3 changes by Claude Desktop \(agent\)\. Stopped at “[^”]*”: \S/)
  })

  const startChain = async (w: VueWrapper, total = 3) => {
    await focusRow(w, 'c10')
    await openMenu(w)
    menuItem('Undo this and every later change by Claude Desktop (agent)…')?.click()
    await settle()
    ;[...document.querySelectorAll<HTMLElement>('[role="alertdialog"] button')]
      .find((b) => b.textContent.includes(`Undo ${String(total)} changes`))
      ?.click()
    await settle()
  }

  it('F1: the workspace closed mid-chain: what was undone is told, the step in flight counted once it settles', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    leaveAt(server, 'changes.apply', 2)
    await startChain(w)
    await settle()
    expect(applies(server)).toHaveLength(2)
    expect(proposes(server)).toHaveLength(2)
    expect(toasts()).toEqual(['Undid 2 of 3 changes by Claude Desktop (agent). Stopped: the workspace was closed.'])
  })

  it('F1: the workspace closed while a step’s propose runs: nothing more is applied, and the summary says so', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    leaveAt(server, 'changes.propose_undo', 2)
    await startChain(w)
    await settle()
    expect(applies(server)).toHaveLength(1)
    expect(toasts()).toEqual(['Undid 1 of 3 changes by Claude Desktop (agent). Stopped: the workspace was closed.'])
  })

  it('fix round 3: a stale step stops the chain with no dialog; the summary says it was not undone', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    server.applyUndo({ status: 'applied' }, { error: 'PREVIEW_STALE' })
    await startChain(w)
    expect(dialog()).toBeNull()
    expect(proposes(server)).toHaveLength(2)
    expect(applies(server)).toHaveLength(2)
    expect(toasts()).toEqual([
      'Undid 1 of 3 changes by Claude Desktop (agent). Stopped at “Add 3 transactions dated 2026-11-28 to ' +
        '2026-11-30.”: the ledger changed meanwhile, so it was not undone.',
    ])
  })

  // S1052 round 2 (F4): a step answered PLAN_UNKNOWN (the server no longer knows the undo's plan: an earlier apply may
  // have saved it) stops the chain as Cannot tell, never "the undo prepared for it is no longer available … not undone"
  it('S1052: a step answered PLAN_UNKNOWN stops the chain as Cannot tell, never "not undone"', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    server.applyUndo({ status: 'applied' }, { error: 'PLAN_UNKNOWN' })
    await startChain(w)
    expect(dialog()).toBeNull()
    expect(applies(server)).toHaveLength(2)
    const [toast] = toasts()
    expect(toast).toContain('Cannot tell whether “Add 3 transactions dated 2026-11-28 to 2026-11-30.” was undone.')
    expect(toast).not.toContain('not undone')
  })

  it('V2 (fix round 2): the newest change from the picked one on cannot be undone now: an error "Not undone." saying why', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    server.unsettle('c0')
    await focusRow(w, 'c10')
    await openMenu(w)
    menuItem('Undo this and every later change by Claude Desktop (agent)…')?.click()
    await settle()
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
    expect(proposes(server)).toHaveLength(0)
    expect(toastEntries.value.map((t) => t.tone)).toEqual(['error'])
    expect(toasts()).toEqual([
      'Not undone. “Add 3 transactions dated 2026-11-28 to 2026-11-30.”, a later change by Claude Desktop (agent), ' +
        'cannot be undone now, so the chain stops before it and nothing was undone. Undo is not available: ' +
        'Finzytrack cannot tell whether this change was saved.',
    ])
  })

  it('fix round 2: the workspace closed while the chain reads its list: no question is asked, nothing is proposed', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    const push = server.reads.push.bind(server.reads)
    server.reads.push = (...items: (typeof server.reads)[number][]) => {
      for (const it of items) if (it.path === 'changes.list' && it.query['key'] !== undefined) hostOn.value = false
      return push(...items)
    }
    await focusRow(w, 'c10')
    await openMenu(w)
    menuItem('Undo this and every later change by Claude Desktop (agent)…')?.click()
    await settle()
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
    expect(proposes(server)).toHaveLength(0)
  })

  it('F2: the chain’s list read failing: "Not undone." with the read’s reason; nothing proposed', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    await focusRow(w, 'c10')
    await openMenu(w)
    server.failReads(1)
    menuItem('Undo this and every later change by Claude Desktop (agent)…')?.click()
    await settle()
    expect(document.querySelector('[role="alertdialog"]')).toBeNull()
    expect(proposes(server)).toHaveLength(0)
    expect(toasts()[0]).toMatch(/^Not undone\. Finzytrack could not read its activity list\./)
  })

  it('RT1 (fix round 3, B): must not pass: a step that needs a look applied or previewed by the chain; it stops before it, named', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    server.proposeUndo({ plan: 'plain' }, { plan: 'warn' })
    server.applyUndo({ status: 'applied' }, { status: 'unknown' })
    await startChain(w)
    expect(dialog()).toBeNull()
    expect(proposes(server)).toEqual([{ change_id: 'c0' }, { change_id: 'c5' }])
    // only the first plan was applied; the second (undo-plan-2, with a warning) never was
    expect(applies(server).map((b) => (b as { plan_id: string }).plan_id)).toEqual(['undo-plan-1'])
    expect([...server.undone().keys()]).toEqual(['c0'])
    expect(toasts()).toEqual([
      'Undid 1 of 3 changes by Claude Desktop (agent). Stopped before “Add 3 transactions dated 2026-11-28 to ' +
        '2026-11-30.”: undoing it would add a warning. Undo it on its own, with its preview.',
    ])
    expect(toasts().join(' ')).not.toContain('not undone')
  })

  it('RT1b (fix round 3, B): a lost connection queued for the step that needs a look is never reached', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    server.proposeUndo({ plan: 'plain' }, { plan: 'warn' })
    server.applyUndo({ status: 'applied' }, { network: true, saved: true })
    await startChain(w)
    expect(dialog()).toBeNull()
    expect(applies(server)).toHaveLength(1)
    expect([...server.undone().keys()]).toEqual(['c0'])
    expect(toasts()[0]).toMatch(/^Undid 1 of 3 changes by Claude Desktop \(agent\)\. Stopped before “/)
    expect(toasts().join(' ')).not.toContain('not undone')
  })

  it('fix round 3, B: the summary’s "Open it" opens the change it stopped before, whose Undo has the preview', async () => {
    const { w, server, router } = await open(`/w/${WS}/activity`, agents)
    server.proposeUndo({ plan: 'plain' }, { plan: 'warn' })
    await startChain(w)
    const [t] = toastEntries.value
    expect(t?.action?.label).toBe('Open it')
    t?.action?.run()
    await settle()
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity/c5`)
  })

  it('RT2 (fix round 3, red team F2): a direct step whose apply ends Cannot tell: the chain stops, says so, and counts only proven undos', async () => {
    const { w, server, router } = await open(`/w/${WS}/activity`, agents)
    server.applyUndo({ status: 'applied' }, { network: true, saved: true })
    await startChain(w)
    expect(dialog()).toBeNull()
    expect(proposes(server)).toHaveLength(2)
    // the server did undo both; the window can prove only the first
    expect([...server.undone().keys()].sort()).toEqual(['c0', 'c5'])
    expect(toasts()).toEqual([
      'Undid 1 of 3 changes by Claude Desktop (agent). Cannot tell whether “Add 3 transactions dated 2026-11-28 to ' +
        '2026-11-30.” was undone. Open Activity to check it.',
    ])
    expect(toasts().join(' ')).not.toMatch(/not undone/i)
    const [t] = toastEntries.value
    expect(t?.action?.label).toBe('Open in Activity')
    t?.action?.run()
    await settle()
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity`)
  })

  it('fix round 3, red team F2: an apply answered `unknown` (named): Cannot tell, its Activity link the undo’s page', async () => {
    const { w, server, router } = await open(`/w/${WS}/activity`, agents)
    server.applyUndo({ status: 'unknown' })
    await startChain(w)
    expect(toasts()).toEqual([
      'Undid 0 of 3 changes by Claude Desktop (agent). Cannot tell whether “Add 3 transactions dated 2026-11-28 to ' +
        '2026-11-30.” was undone. Open Activity to check it.',
    ])
    // V4-F (verifier round 4, M2): the apply may have written, so the ledger's version is asked after it
    const paths = server.reads.map((r) => r.path)
    expect(paths.indexOf('workspace.version', paths.lastIndexOf('changes.apply'))).toBeGreaterThan(-1)
    toastEntries.value[0]?.action?.run()
    await settle()
    expect(router.currentRoute.value.path).toBe(`/w/${WS}/activity/u1`)
  })

  it('fix round 3: the workspace closed while a step’s apply runs and it ends Cannot tell: Cannot tell is told, not "closed"', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    server.applyUndo({ status: 'applied' }, { error: 'CHANGE_OUTCOME_UNKNOWN' })
    leaveAt(server, 'changes.apply', 2)
    await startChain(w)
    await settle()
    expect(toasts()).toHaveLength(1)
    expect(toasts()[0]).toMatch(/^Undid 1 of 3 changes by Claude Desktop \(agent\)\. Cannot tell whether “/)
  })

  it('F5: a change it cannot undo now: the question counts only the ones above it and names it; it stops before it', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    // c5 cannot be told whether it was saved (`not_settled`): the chain from c10 stops before it
    server.unsettle('c5')
    await focusRow(w, 'c10')
    await openMenu(w)
    menuItem('Undo this and every later change by Claude Desktop (agent)…')?.click()
    await settle()
    const q = alertText()
    expect(q).toContain('Undo 1 change by Claude Desktop (agent)?')
    expect(q).toMatch(
      /It stops before “[^”]*”\. Undo is not available: Finzytrack cannot tell whether this change was saved\./,
    )
    ;[...document.querySelectorAll<HTMLElement>('[role="alertdialog"] button')]
      .find((b) => b.textContent.includes('Undo 1 change'))
      ?.click()
    await settle()
    expect(proposes(server)).toEqual([{ change_id: 'c0' }])
    expect(toasts()[0]).toMatch(/^Undid 1 of 1 change by Claude Desktop \(agent\)\. Stopped before “/)
  })

  it('V4-03 (verifier round 4, M8): must not pass: the chain applying a plan that warns by a new error alone, or by `ack_required` alone, with no balance broken', async () => {
    const warnings: Record<string, unknown>[] = [
      {
        new_errors: [
          {
            key: 'err-undo-other',
            type: 'ValidationError',
            message: 'Invalid account',
            account: 'Expenses:Food',
            date: '2026-12-01',
            advice: false,
          },
        ],
        ack_required: false,
        breaks_reconciled: [],
      },
      { new_errors: [], ack_required: true, breaks_reconciled: [] },
    ]
    for (const warning of warnings) {
      const { w, server } = await open(`/w/${WS}/activity`, agents)
      planEdits.push(null, warning)
      await startChain(w)
      expect(dialog()).toBeNull()
      expect(proposes(server)).toEqual([{ change_id: 'c0' }, { change_id: 'c5' }])
      expect(applies(server).map((b) => (b as { plan_id: string }).plan_id)).toEqual(['undo-plan-1'])
      expect(toasts()).toHaveLength(1)
      expect(toasts()[0]).toMatch(
        /^Undid 1 of 3 changes by Claude Desktop \(agent\)\. Stopped before “.*”: undoing it would add a warning\./,
      )
      for (const m of mounted.splice(0)) m.unmount()
      dismissAllToasts()
      document.body.innerHTML = ''
    }
  })

  it('the first change needs a look: nothing is applied, no preview opens, and the summary names it', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    server.proposeUndo({ plan: 'warn' })
    await startChain(w)
    expect(dialog()).toBeNull()
    expect(proposes(server)).toEqual([{ change_id: 'c0' }])
    expect(applies(server)).toHaveLength(0)
    expect(toasts()[0]).toMatch(
      /^Undid 0 of 3 changes by Claude Desktop \(agent\)\. Stopped before “.*”: undoing it would add a warning\./,
    )
  })

  it('X2 (fix round 3): the picked change itself is the one that cannot be undone now: "This change cannot be undone now."', async () => {
    const { w, server } = await open(`/w/${WS}/activity`, agents)
    server.unsettle('c0')
    await focusRow(w, 'c0')
    await openMenu(w)
    menuItem('Undo this and every later change by Claude Desktop (agent)…')?.click()
    await settle()
    expect(proposes(server)).toHaveLength(0)
    expect(toasts()).toEqual([
      'Not undone. This change cannot be undone now. Undo is not available: Finzytrack cannot tell whether this change was saved.',
    ])
  })
})
