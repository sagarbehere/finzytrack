// [CAP-TXN-SAVE] [CAP-AI-PROPOSALS] [INV-22] [INV-33] [INV-13] The window save and its review dialog against the invented
// server (S0264, S-U2 U2-8; Part A "ProposalReview", board 4; B.5 row "`useProposal` and ProposalReview"): the real API
// layer, QueryClient, error sink, toasts and dialog run; only the sidecar is invented (`app/gallery/proposalServer.ts`).
// Must not pass: a direct save of a plan that breaks a balance, adds an error or changes rows not on screen; ⌘S or Enter
// saving inside the dialog; Esc ending a save in flight; "Not saved" for an outcome not known; "Saved" for anything but
// `applied`; a refusal's warning keys sent on a direct save, or not sent on a press; an outcome lost when the caller
// leaves while saving. Fix round 2 (owner, 2026-12-08): a check answered "still saving" lets a new save start; Review…
// re-sends a held plan; a caller that left during a check is asked to propose, or not told the outcome. Fix round 3
// (owner, 2026-12-08: "Keep waiting"): a lost answer, a refusal that may pass or an unreadable 200 ends the wait. Fix
// round 4 (the owner's "Only a real server answer ends the wait", applied by the orchestrator to the first check too):
// the same on a first check (verifier round 4, F1, F1b, F4); "Your last save is still running." once the server's last
// word is no longer so, and a refusal's own words not said while the check waits (F2).
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, ref, type App, type Ref } from 'vue'
import { createMemoryHistory, createRouter, RouterView, type Router } from 'vue-router'

import { useApi } from '../../../../src/api/client'
import type { ErrorSink } from '../../../../src/app/errors'
import { createProposalServer, type FaultAnswer, type ProposalServer } from '../../../../src/app/gallery/proposalServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import { installFoundations } from '../../../../src/app/install'
import { installPlatform } from '../../../../src/app/shell/platform'
import ConfirmHost from '../../../../src/components/app/ConfirmHost.vue'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { Button } from '../../../../src/components/ui/button'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import type { Proposal } from '../../../../src/api/schemas'
import { ProposalReview, useProposal, type ApplyOutcome, type ScreenFacts } from '../../../../src/features/changes'
import type { ProposalFlow } from '../../../../src/features/changes/useProposal'
import { ADVICE, BALANCE_ERROR, breaking, entry, OTHER_ERROR, proposal } from './proposalFixtures'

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
  document.body.innerHTML = ''
})

const settle = async () => {
  for (let i = 0; i < 8; i += 1) {
    await flushPromises()
    await new Promise((r) => setTimeout(r, 0))
  }
  await nextTick()
}

const BODY = {
  date: '2026-12-02',
  flag: '*' as const,
  narration: 'Weekly shop',
  payee: 'Market Hall',
  postings: [
    { account: 'Expenses:Food:Groceries', amount: '70.00', commodity: 'EUR' },
    { account: 'Liabilities:Card', amount: null, commodity: null },
  ],
}

interface Mounted {
  w: VueWrapper
  server: ProposalServer
  errors: ErrorSink
  flow: ProposalFlow
  heard: [ApplyOutcome, Proposal][]
  router: Router
}

interface Opts {
  /** The workspace as the caller passes it (a source that may move, as a page reading the route). */
  ws?: Ref<string>
  /** Wraps the invented server's fetch (to see URLs, or answer one path otherwise). */
  wrap?: (f: typeof globalThis.fetch) => typeof globalThis.fetch
  /** What the screen shows, read when a plan arrives. */
  screen?: () => ScreenFacts
}

async function open(
  screen: ScreenFacts = { reachedOffScreen: false, heldKeys: new Set() },
  opts: Opts = {},
): Promise<Mounted> {
  const server = createProposalServer()
  const heard: [ApplyOutcome, Proposal][] = []
  const holder: { flow: ProposalFlow | null } = { flow: null }
  const sink: { errors: ErrorSink | null } = { errors: null }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/w/:ws/transactions', name: 'transactions', component: { render: () => h('div') } },
      { path: '/w/:ws/activity', name: 'activity', component: { render: () => h('h1', 'Activity') } },
      { path: '/w/:ws/activity/:changeId', name: 'activity-change', component: { render: () => h('h1', 'Change') } },
    ],
  })
  const Host = {
    setup() {
      const api = useApi()
      const flow = useProposal(opts.ws ?? WS, {
        propose: async () => (await api.post('/api/w/{ws}/ops/transactions.add', { path: { ws: WS } }, BODY)).data,
        screen: opts.screen ?? (() => screen),
        settled: (o, p) => heard.push([o, p]),
      })
      holder.flow = flow
      return () =>
        h('div', [
          h(
            Button,
            {
              id: 'save',
              onClick: () => {
                flow.save()
              },
            },
            () => 'Save',
          ),
          h(
            Button,
            {
              id: 'review',
              onClick: () => {
                flow.review()
              },
            },
            () => 'Review…',
          ),
          h(ProposalReview, { flow }),
        ])
    },
  }
  const Root = defineComponent({
    setup() {
      provideTablePort({ apple: true })
      return () => h(TooltipProvider, null, () => [h('main', [h(Host), h(RouterView)]), h(ConfirmHost)])
    },
  })
  await router.push(`/w/${WS}/transactions`)
  const w = mount(Root, {
    attachTo: document.body,
    global: {
      plugins: [
        {
          install(app: App) {
            const f = installFoundations(app, {
              api: {
                baseUrl: 'http://127.0.0.1:9',
                token: null,
                fetch: opts.wrap === undefined ? server.respond : opts.wrap(server.respond),
              },
            })
            f.versions.setOpen(WS)
            f.errors.setOpenWorkspace(WS)
            sink.errors = f.errors
            installPlatform(app, { apple: true })
          },
        },
        router,
      ],
    },
  })
  mounted.push(w)
  await settle()
  if (sink.errors === null || holder.flow === null) throw new Error('not mounted')
  return { w, server, errors: sink.errors, flow: holder.flow, heard, router }
}

const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]')
const dialogText = () => (dialog()?.textContent ?? '').replace(/\s+/g, ' ')
const press = async (id: 'save' | 'review') => {
  document.getElementById(id)?.click()
  await settle()
}
const key = async (init: KeyboardEventInit) => {
  const target = document.activeElement ?? document.body
  target.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init }))
  await settle()
}
const button = (name: RegExp) =>
  [...(dialog()?.querySelectorAll('button') ?? [])].find((b) => name.test(b.textContent.replace(/\s+/g, ' ').trim()))
/** A button of the dialog's footer by its words (the dialog's own × is also named "Close"). */
const footerButton = (name: RegExp) =>
  [...(dialog()?.querySelectorAll<HTMLButtonElement>('[data-slot="dialog-footer"] button') ?? [])].find((b) =>
    name.test(b.textContent.replace(/\s+/g, ' ').trim()),
  )
const applies = (s: ProposalServer) => s.requests.filter((r) => r.path === 'changes.apply')
const toasts = () => toastEntries.value.map((t) => [t.title, t.body ?? ''].join(' ').trim())

describe('[CAP-TXN-SAVE] ⌘S saves at once when nothing needs a look', () => {
  it('one propose, one apply with no warning accepted, the toast; no dialog', async () => {
    const { server } = await open()
    await press('save')
    expect(dialog()).toBeNull()
    expect(server.requests.map((r) => r.path)).toEqual(['transactions.add', 'changes.apply'])
    expect(applies(server)[0]?.body).toEqual({
      plan_id: 'plan-plain-1',
      preview_hash: 'hash-plain-1',
      acknowledged_error_keys: [],
    })
    expect(toasts()).toEqual(['Saved 1 transaction.'])
  })

  it('S0280: the saved toast offers Undo and still closes by itself (owner, 2026-12-09: "Close after 5 s"); with no undo host its press says so', async () => {
    await open()
    await press('save')
    const [t] = toastEntries.value
    expect(t?.action?.label).toBe('Undo')
    expect(t?.sticky).toBe(false)
    t?.action?.run()
    await settle()
    expect(toasts()).toContain('Undo is not available here.')
  })

  it('S0280 fix round 3 (X1; round 2’s V3): must not pass: two saves with the same words merge into one "×2" toast whose Undo undoes only the newer', async () => {
    await open()
    await press('save')
    await press('save')
    expect(toastEntries.value.map((t) => [t.title, t.count])).toEqual([
      ['Saved 1 transaction.', 1],
      ['Saved 1 transaction.', 1],
    ])
  })

  it('a second Save while the first runs sends nothing more', async () => {
    const { server } = await open()
    server.hold()
    document.getElementById('save')?.click()
    document.getElementById('save')?.click()
    await settle()
    document.getElementById('save')?.click()
    await settle()
    server.release()
    await settle()
    expect(server.requests.map((r) => r.path)).toEqual(['transactions.add', 'changes.apply'])
  })

  it('a plan that lists no entries is saved only after a look ("Saved." with its summary)', async () => {
    const { server } = await open()
    server.propose({ proposal: proposal({ entries: null }) })
    await press('save')
    expect(dialogText()).toContain('This save may change transactions that are not on screen.')
    await key({ key: 'Enter', metaKey: true })
    expect(toasts()).toEqual(['Saved. Add 1 transaction dated 2026-12-02 with 2 postings.'])
  })
})

describe('[CAP-TXN-SAVE] [INV-33] the review, when the save needs a look (board 4)', () => {
  it('a broken balance: the why-line, the strip, focus on the table, ⌘S and Enter save nothing, ⌘↵ saves', async () => {
    const { server } = await open()
    server.propose({ proposal: breaking() })
    await press('save')
    expect(dialog()).not.toBeNull()
    const t = dialogText()
    expect(t).toContain('Review before saving')
    expect(t).toContain('This save breaks a balance that matched your statement.')
    // S1027 (UX-15): the strip's heading is left out under the why-line that says it already
    expect(t).not.toContain('This save breaks a reconciled balance.')
    expect(t).toContain(
      // S0306 (BL-0520): the same words before a save, never "now" or a kind's words (UX-D8, MR14)
      'Liabilities:Card at the end of 2026-11-30: the statement says −1,240.00 (your ledger agreed); after this change your ledger has −1,340.35: to agree, it would need +100.35 EUR.',
    )
    // the broken balance is said once, in the strip: its own BalanceError is not listed again (fix round 1, V1)
    expect(t).not.toContain('new ledger error')
    expect(t).not.toContain('BalanceError')
    // S1027 (UX-17): the counted form (conventions §1, R2-D37)
    expect(button(/^Save 1 transaction, 1 warning ⌘↵$/)).toBeDefined()
    // focus starts on the transaction table (its active row, or its region before a row is drawn), so a reflex
    // Enter saves nothing
    expect(document.activeElement?.closest('[aria-label="Transactions in this change"]')).not.toBeNull()
    await key({ key: 'Enter' })
    await key({ key: 's', metaKey: true })
    expect(applies(server)).toHaveLength(0)
    expect(dialog()).not.toBeNull()
    await key({ key: 'Enter', metaKey: true })
    expect(applies(server)[0]?.body).toEqual({
      plan_id: 'plan-1',
      preview_hash: 'hash-1',
      acknowledged_error_keys: ['err-balance'],
    })
    expect(dialog()).toBeNull()
    expect(toasts()).toEqual(['Saved 1 transaction.'])
  })

  it('⌘S is swallowed: the browser’s own Save is stopped too', async () => {
    const { server } = await open()
    server.propose({ proposal: breaking() })
    await press('save')
    const e = new KeyboardEvent('keydown', { key: 's', metaKey: true, bubbles: true, cancelable: true })
    document.activeElement?.dispatchEvent(e)
    await settle()
    expect(e.defaultPrevented).toBe(true)
    expect(applies(server)).toHaveLength(0)
  })

  it('a new ledger error and rows not on screen: one line each, and the button counts the warnings', async () => {
    const { server } = await open({ reachedOffScreen: false, heldKeys: new Set(['k1']) })
    server.propose({
      proposal: proposal({
        new_errors: [OTHER_ERROR],
        ack_required: true,
        entries: [
          entry({ change: 'changed', key_digest: 'k1' }),
          entry({ change: 'changed', key_digest: 'k2' }),
          entry({ change: 'changed', key_digest: 'k3' }),
        ],
      }),
    })
    await press('save')
    const t = dialogText()
    expect(t).toContain('This save adds a new ledger error.')
    expect(t).toContain('This save changes 3 transactions, and 2 of them are not on screen.')
    expect(button(/^Save 3 transactions, 1 warning ⌘↵$/)).toBeDefined()
  })

  it('Review… opens the dialog on request with no reason line; Esc cancels and saves nothing', async () => {
    const { server } = await open()
    await press('review')
    expect(dialogText()).toContain('Review before saving')
    expect(dialogText()).not.toContain('This save')
    expect(button(/^Save 1 transaction ⌘↵$/)).toBeDefined()
    await key({ key: 'Escape' })
    expect(dialog()).toBeNull()
    expect(applies(server)).toHaveLength(0)
  })

  it('Saving…: the button is disabled and Esc does nothing until the answer', async () => {
    const { server } = await open()
    server.propose({ proposal: breaking() })
    await press('save')
    server.hold()
    await key({ key: 'Enter', metaKey: true })
    expect(button(/^Saving…$/)?.disabled).toBe(true)
    expect(button(/^Cancel$/)?.disabled).toBe(true)
    await key({ key: 'Escape' })
    expect(dialog()).not.toBeNull()
    await key({ key: 'Enter', metaKey: true })
    server.release()
    await settle()
    expect(applies(server)).toHaveLength(1)
    expect(dialog()).toBeNull()
    expect(toasts()).toEqual(['Saved 1 transaction.'])
  })
})

describe('[INV-22] each outcome said as it is', () => {
  it('stale: "Nothing was saved." and Preview again, which proposes anew and saves only on a press', async () => {
    const { server } = await open()
    server.propose({ proposal: breaking() })
    server.apply({ error: 'PREVIEW_STALE' })
    await press('save')
    await key({ key: 'Enter', metaKey: true })
    expect(dialogText()).toContain('The ledger changed since this preview. Nothing was saved.')
    expect(button(/^Save/)).toBeUndefined()
    // the Save button that had focus is gone: focus moves to the next step
    expect(document.activeElement?.textContent.trim()).toBe('Preview again')
    // ⌘↵ in the stale state saves nothing
    await key({ key: 'Enter', metaKey: true })
    expect(applies(server)).toHaveLength(1)
    button(/^Preview again$/)?.click()
    await settle()
    expect(server.requests.filter((r) => r.path === 'transactions.add')).toHaveLength(2)
    expect(applies(server)).toHaveLength(1)
    expect(dialogText()).not.toContain('Nothing was saved.')
    // the new plan is drawn: focus back on its table
    expect(document.activeElement?.closest('[aria-label="Transactions in this change"]')).not.toBeNull()
    await key({ key: 'Enter', metaKey: true })
    expect(applies(server)).toHaveLength(2)
    expect(toasts()).toEqual(['Saved 1 transaction.'])
  })

  it('a direct save whose apply turns stale opens the dialog, stale', async () => {
    const { server } = await open()
    server.apply({ error: 'PLAN_EXPIRED' })
    await press('save')
    expect(dialogText()).toContain('This preview is no longer available. Nothing was saved.')
    expect(button(/^Preview again$/)).toBeDefined()
  })

  it('a refusal: "Not saved." with the registry’s reason, "Your ledger files are safe.", Save disabled', async () => {
    const { server } = await open()
    server.apply({ error: 'TRAIL_UNAVAILABLE' })
    await press('save')
    const t = dialogText()
    expect(t).toContain('Not saved.')
    expect(t).toContain('Finzytrack could not record this change in its activity list, so it did not save it.')
    expect(t).toContain('Your ledger files are safe.')
    expect(button(/^Save/)?.disabled).toBe(true)
    expect(t).not.toContain('cannot tell')
  })

  it('a refusal the server says may pass offers Save again; data_safe false says nothing of the files', async () => {
    const { server } = await open()
    server.propose({ proposal: breaking() })
    server.apply({ error: 'ENGINE_QUEUE_FULL' })
    await press('save')
    await key({ key: 'Enter', metaKey: true })
    expect(button(/^Save 1 transaction, 1 warning ⌘↵$/)?.disabled).toBe(false)
    // focus is not on Save (fix round 1, verifier V6): on the table, where a plain Enter saves nothing
    expect(document.activeElement?.closest('[aria-label="Transactions in this change"]')).not.toBeNull()
    await key({ key: 'Enter' })
    expect(applies(server)).toHaveLength(1)
    await key({ key: 'Enter', metaKey: true })
    expect(applies(server)).toHaveLength(2)
    expect(toasts()).toEqual(['Saved 1 transaction.'])
    server.apply({ error: 'CHANGE_NOT_SAVED' })
    await press('save')
    expect(dialogText()).toContain('Not saved.')
    expect(dialogText()).not.toContain('Your ledger files are safe.')
  })

  // must-not-pass: "Not saved" for an outcome not known
  it.each([
    ['CHANGE_OUTCOME_UNKNOWN', { error: 'CHANGE_OUTCOME_UNKNOWN' } as const],
    ['INTERNAL', { error: 'INTERNAL' } as const],
    ['a lost connection', { network: true } as const],
    ['status unknown', { status: 'unknown', change_id: 'c-unknown' } as const],
    ['status pending', { status: 'pending', change_id: 'c-pending' } as const],
  ])('%s: Cannot tell, with Open in Activity and no Save', async (_name, answer) => {
    const { server } = await open()
    server.apply(answer)
    await press('save')
    const t = dialogText()
    expect(t).toContain('Finzytrack cannot tell whether this change was saved.')
    expect(t).not.toContain('Not saved')
    expect(t).not.toContain('Saved ')
    expect(button(/^Save/)).toBeUndefined()
    // S1027 (UX-4): titled by the outcome; the link names where it goes (the change's page, or the list)
    expect(dialog()?.querySelector('h2')?.textContent.trim()).toBe('Cannot tell whether it was saved')
    expect(t).not.toContain('Review before saving')
    const name = 'change_id' in answer ? 'Open the change' : 'Open in Activity'
    const link = [...(dialog()?.querySelectorAll('a') ?? [])].find((a) => a.textContent.trim() === name)
    expect(link?.getAttribute('href')).toBe(
      'change_id' in answer ? `/w/${WS}/activity/${answer.change_id}` : `/w/${WS}/activity`,
    )
    expect(toasts()).toEqual([])
  })

  it('a direct save’s failed propose opens nothing; its error goes to the app’s error path', async () => {
    const { server, errors } = await open()
    server.propose({ error: 'VALIDATION_FAILED' })
    await press('save')
    expect(dialog()).toBeNull()
    expect(applies(server)).toHaveLength(0)
    expect(errors.notices.value.map((n) => n.error.code)).toEqual(['VALIDATION_FAILED'])
  })

  it('Preview again that fails keeps the dialog: Not saved with the reason, Preview again offered again', async () => {
    const { server } = await open()
    server.apply({ error: 'PREVIEW_STALE' })
    await press('save')
    server.propose({ error: 'VALIDATION_FAILED' })
    button(/^Preview again$/)?.click()
    await settle()
    expect(dialogText()).toContain('Not saved.')
    expect(dialogText()).toContain('Finzytrack could not accept this request because some values are not valid.')
    expect(button(/^Preview again$/)).toBeDefined()
    expect(button(/^Save/)?.disabled).toBe(true)
  })
})

// S1057 (BL-1043; verifier round 1, F2): the one refresh after a save (`afterWrite`, a ledger write: one
// `workspace.version` read) runs after an outcome that may have written (Saved, Cannot tell) and never after a proven
// refusal or a stale plan, which wrote nothing. Must not pass: Cannot tell with no refresh (the verifier's M2); a
// refresh after Not saved.
describe('[BL-1043] the refresh after a save follows its outcome', () => {
  const counting = () => {
    const seen = { versions: 0 }
    const wrap = (f: typeof globalThis.fetch) =>
      ((input: Request) => {
        if (new URL(input.url).pathname.endsWith('/workspace.version')) {
          seen.versions += 1
          return Promise.reject(new TypeError('not served here'))
        }
        return f(input)
      }) as typeof globalThis.fetch
    return { seen, wrap }
  }

  it.each([
    ['Saved', 1, null],
    ['Cannot tell (CHANGE_OUTCOME_UNKNOWN)', 1, { error: 'CHANGE_OUTCOME_UNKNOWN' } as const],
    ['Not saved (TRAIL_UNAVAILABLE)', 0, { error: 'TRAIL_UNAVAILABLE' } as const],
    ['stale (PREVIEW_STALE)', 0, { error: 'PREVIEW_STALE' } as const],
  ])('%s: the ledger version is asked %i time(s)', async (_label, asked, answer) => {
    const c = counting()
    const { server } = await open(undefined, { wrap: c.wrap })
    if (answer !== null) server.apply(answer)
    await press('save')
    expect(applies(server)).toHaveLength(1)
    expect(c.seen.versions).toBe(asked)
  })
})

describe('[INV-22] a caller that leaves while saving still hears the outcome', () => {
  it('saved: the toast', async () => {
    const { w, server } = await open()
    server.propose({ proposal: breaking() })
    await press('save')
    server.hold()
    await key({ key: 'Enter', metaKey: true })
    w.unmount()
    mounted.splice(mounted.indexOf(w), 1)
    server.release()
    await settle()
    expect(toasts()).toEqual(['Saved 1 transaction.'])
  })

  it('Cannot tell: a toast that says so, never "Not saved"', async () => {
    const { w, server } = await open()
    server.hold()
    server.apply({ error: 'CHANGE_OUTCOME_UNKNOWN' })
    document.getElementById('save')?.click()
    await settle()
    w.unmount()
    mounted.splice(mounted.indexOf(w), 1)
    server.release()
    await settle()
    expect(toasts()).toEqual(['Finzytrack cannot tell whether this change was saved. Open Activity to check it.'])
  })

  it.each([
    ['saved', { status: 'applied' } as const, 'Saved 1 transaction.'],
    [
      'Cannot tell',
      { error: 'CHANGE_OUTCOME_UNKNOWN' } as const,
      'Finzytrack cannot tell whether this change was saved. Open Activity to check it.',
    ],
  ])(
    'left while the plan was proposed: the direct save still runs and its outcome is told (%s)',
    async (_n, answer, told) => {
      const { w, server } = await open()
      server.apply(answer)
      document.getElementById('save')?.click()
      w.unmount()
      mounted.splice(mounted.indexOf(w), 1)
      await settle()
      expect(applies(server)).toHaveLength(1)
      expect(toasts()).toEqual([told])
    },
  )

  it('not saved: a toast with the registry’s reason', async () => {
    const { w, server } = await open()
    server.hold()
    server.apply({ error: 'TRAIL_UNAVAILABLE' })
    document.getElementById('save')?.click()
    await settle()
    w.unmount()
    mounted.splice(mounted.indexOf(w), 1)
    server.release()
    await settle()
    expect(toasts()).toEqual([
      'Not saved. Finzytrack could not record this change in its activity list, so it did not save it.',
    ])
  })
})

describe('[INV-22] [CAP-TXN-SAVE] the hold: after Cannot tell, the next Save checks the same plan first (owner, 2026-12-08)', () => {
  const close = async () => {
    button(/^Close$/)?.click()
    await settle()
    expect(dialog()).toBeNull()
  }

  // must-not-pass: Close, then Save, writes the same transaction twice (red team RT-1, verifier V2)
  it('the answer was lost after the save: the next Save re-sends the plan, tells Saved, and writes nothing twice', async () => {
    const { server, heard } = await open()
    server.apply({ network: true, saved: true })
    await press('save')
    expect(dialogText()).toContain('Finzytrack cannot tell whether this change was saved.')
    expect(dialogText()).toContain('Your next save checks it first.')
    await close()
    server.hold()
    document.getElementById('save')?.click()
    await settle()
    // the dialog shows the held plan while it is checked; Save is not offered, and Close keeps the hold (fix round 2)
    expect(dialogText()).toContain('Checking the last save…')
    expect(button(/^Save/)).toBeUndefined()
    expect(footerButton(/^Close$/)?.disabled).toBe(false)
    server.release()
    await settle()
    // the same plan, the same (empty) acknowledgement; no new propose
    expect(server.requests.map((r) => r.path)).toEqual(['transactions.add', 'changes.apply', 'changes.apply'])
    expect(applies(server)[1]?.body).toEqual(applies(server)[0]?.body)
    expect(server.writes).toBe(1)
    expect(dialog()).toBeNull()
    expect(toasts()).toEqual(['Saved 1 transaction. This was your last save. Save again for any newer edits.'])
    expect(heard.map(([o, p]) => [o.kind, p.plan_id])).toEqual([
      ['unknown', 'plan-plain-1'],
      ['saved', 'plan-plain-1'],
    ])
    // the hold is gone: the next Save proposes anew and saves at once
    await press('save')
    expect(server.requests.filter((r) => r.path === 'transactions.add')).toHaveLength(2)
    expect(server.writes).toBe(2)
  })

  it('the request never reached the server: the check applies the plan once, Saved', async () => {
    const { server } = await open()
    server.apply({ network: true })
    await press('save')
    await close()
    await press('save')
    // the held plan itself, not a new one: one propose in all
    expect(server.requests.filter((r) => r.path === 'transactions.add')).toHaveLength(1)
    expect(applies(server)).toHaveLength(2)
    expect(applies(server)[1]?.body).toEqual(applies(server)[0]?.body)
    expect(server.writes).toBe(1)
    expect(toasts()).toEqual(['Saved 1 transaction. This was your last save. Save again for any newer edits.'])
  })

  it('the earlier save is proven not saved: "Not saved." about that plan; the hold is gone', async () => {
    const { server } = await open()
    server.apply({ error: 'CHANGE_OUTCOME_UNKNOWN' })
    await press('save')
    await close()
    server.settle('plan-plain-1', 'not_applied')
    await press('save')
    expect(dialogText()).toContain('Not saved.')
    expect(dialogText()).not.toContain('cannot tell')
    expect(server.writes).toBe(0)
    await close()
    await press('save')
    expect(server.writes).toBe(1)
  })

  // must-not-pass: a check that still cannot tell lets a new plan save at once
  it('still Cannot tell: the review of the new plan says "Check Activity before saving again.", saves only on a press', async () => {
    const { server } = await open()
    server.apply({ error: 'CHANGE_OUTCOME_UNKNOWN', details: null })
    await press('save')
    expect(dialogText()).toContain('Finzytrack cannot tell whether this change was saved.')
    await close()
    await press('save')
    // the server's repeat answered `unknown`: the hold stays; the new plan (needing no look) is only reviewed
    const t = dialogText()
    expect(t).toContain('Finzytrack cannot tell whether your last save went through.')
    expect(t).toContain('Check Activity before saving again.')
    const link = [...(dialog()?.querySelectorAll('a') ?? [])].find((a) => a.textContent.trim() === 'Open the change')
    expect(link?.getAttribute('href')).toBe(`/w/${WS}/activity/change-1`)
    expect(applies(server)).toHaveLength(2)
    expect(server.writes).toBe(0)
    expect(document.activeElement?.closest('[aria-label="Transactions in this change"]')).not.toBeNull()
    await key({ key: 'Enter' })
    await key({ key: 's', metaKey: true })
    expect(applies(server)).toHaveLength(2)
    // Cancel keeps the hold: the next Save checks again
    button(/^Cancel$/)?.click()
    await settle()
    await press('save')
    expect(applies(server)).toHaveLength(3)
    expect(dialogText()).toContain('Check Activity before saving again.')
    // a press after the warning saves the new plan; the hold is let go
    await key({ key: 'Enter', metaKey: true })
    expect(applies(server).at(-1)?.body).toMatchObject({ plan_id: 'plan-plain-3' })
    expect(server.writes).toBe(1)
    await press('save')
    expect(dialog()).toBeNull()
    expect(server.writes).toBe(2)
  })

  // fix round 4 (was "the check is lost again: still held, the review warns" until fix round 3): a lost first check
  // is no answer about the plan, so it asks again a second later
  it('the check is lost again: it asks again a second later, Saved, one write, no review that warns', async () => {
    const { server } = await open()
    server.apply({ network: true }, { network: true })
    await press('save')
    await close()
    // the second answer is lost too (the queue's next answer is used: the plan was never claimed)
    await press('save')
    expect(dialogText()).toContain('Checking the last save…')
    expect(dialogText()).not.toContain('Check Activity before saving again.')
    await new Promise((r) => setTimeout(r, 1150))
    await settle()
    expect(dialog()).toBeNull()
    expect(toasts()).toEqual(['Saved 1 transaction. This was your last save. Save again for any newer edits.'])
    expect(server.writes).toBe(1)
    expect(server.requests.filter((r) => r.path === 'transactions.add')).toHaveLength(1)
  })

  // must-not-pass: a refusal of the check told as proof about the earlier save (it may come before the server looks at
  // the plan; PLAN_UNKNOWN is a plan the server no longer knows). ENGINE_QUEUE_FULL, a refusal that may pass, asks
  // again since fix round 4 (below).
  it.each(['PLAN_UNKNOWN', 'TRAIL_UNAVAILABLE'] as const)(
    'the check is refused %s: still Cannot tell, the review warns, never "Not saved"',
    async (code) => {
      const { server } = await open()
      server.apply({ network: true }, { error: code })
      await press('save')
      await close()
      await press('save')
      const t = dialogText()
      expect(t).toContain('Check Activity before saving again.')
      expect(t).not.toContain('Not saved')
      expect(t).not.toContain('Nothing was saved')
    },
  )

  it('the caller’s discard lets the hold go: the next Save proposes anew', async () => {
    const { server, flow } = await open()
    server.apply({ error: 'CHANGE_OUTCOME_UNKNOWN' })
    await press('save')
    await close()
    flow.discard()
    await press('save')
    expect(server.requests.map((r) => r.path)).toEqual([
      'transactions.add',
      'changes.apply',
      'transactions.add',
      'changes.apply',
    ])
  })
})

describe('[INV-22] [INV-13] fix round 1: the workspace, unreadable answers, keys, words', () => {
  // must-not-pass: a plan applied, or its link made, in the workspace the window shows later (red team RT-2, V7)
  it('the apply goes to the workspace the plan was proposed in', async () => {
    const urls: string[] = []
    const ws = ref(WS)
    const wrap = (f: typeof globalThis.fetch) =>
      (async (input: Request) => {
        urls.push(new URL(input.url).pathname)
        return f(input)
      }) as unknown as typeof globalThis.fetch
    const { server } = await open(undefined, { ws, wrap })
    server.propose({ proposal: breaking() })
    await press('save')
    ws.value = 'cccccccccccccccc'
    await settle()
    await key({ key: 'Enter', metaKey: true })
    expect(urls.find((u) => u.endsWith('/changes.apply'))).toContain(`/w/${WS}/`)
  })

  it('a caller that left during a switch: the Cannot tell toast opens Activity in the workspace of the save', async () => {
    const ws = ref(WS)
    const { w, server, router } = await open(undefined, { ws })
    server.hold()
    server.apply({ error: 'CHANGE_OUTCOME_UNKNOWN' })
    document.getElementById('save')?.click()
    await settle()
    ws.value = 'bbbbbbbbbbbbbbbb'
    w.unmount()
    mounted.splice(mounted.indexOf(w), 1)
    server.release()
    await settle()
    const t = toastEntries.value.at(-1)
    expect(t?.title).toBe('Finzytrack cannot tell whether this change was saved.')
    t?.action?.run()
    await settle()
    expect(router.currentRoute.value.fullPath).toBe(`/w/${WS}/activity`)
  })

  // must-not-pass: a 200 that is not an Applied leaves the dialog in Saving… for ever (red team RT-3)
  it.each([
    ['null', null],
    ['a status it does not know', { change_id: 'c1', status: 'done', link: null }],
  ])('a 200 whose data is %s: Cannot tell, and the flow is not stuck', async (_name, garbled) => {
    const { server } = await open()
    server.propose({ proposal: breaking() })
    server.apply({ garbled })
    await press('save')
    await key({ key: 'Enter', metaKey: true })
    expect(dialogText()).toContain('Finzytrack cannot tell whether this change was saved.')
    expect(button(/^Close$/)?.disabled).toBe(false)
  })

  it('a direct save answered with an unreadable 200 opens Cannot tell', async () => {
    const { server } = await open()
    server.apply({ garbled: null })
    await press('save')
    expect(dialogText()).toContain('Finzytrack cannot tell whether this change was saved.')
  })

  it('a screen that throws is the propose’s failure (the app’s error path), and the next Save works', async () => {
    let calls = 0
    const { server, errors } = await open(undefined, {
      screen: () => {
        calls += 1
        if (calls === 1) throw new Error('the draft could not say')
        return { reachedOffScreen: false, heldKeys: new Set() }
      },
    })
    await press('save')
    expect(dialog()).toBeNull()
    expect(applies(server)).toHaveLength(0)
    expect(errors.notices.value).toHaveLength(1)
    await press('save')
    expect(applies(server)).toHaveLength(1)
    expect(toasts()).toEqual(['Saved 1 transaction.'])
  })

  // a regression guard (it passes on e5c75754 too: the client's decoder refuses the answer before the rule reads it)
  it('a propose answer the rule cannot read is the propose’s failure, and the next Save works', async () => {
    const { server } = await open()
    const bad = { ...proposal() } as Record<string, unknown>
    delete bad['new_errors']
    server.propose({ proposal: bad as unknown as Proposal })
    await press('save')
    await press('save')
    expect(server.requests.filter((r) => r.path === 'transactions.add')).toHaveLength(2)
    expect(applies(server)).toHaveLength(1)
  })

  // must-not-pass: a held ⌘↵ (key repeat) retries a refused save (red team RT-4)
  it('a held ⌘↵ (key repeat) does not save again', async () => {
    const { server } = await open()
    server.propose({ proposal: breaking() })
    server.apply({ error: 'ENGINE_QUEUE_FULL' })
    await press('save')
    await key({ key: 'Enter', metaKey: true })
    await key({ key: 'Enter', metaKey: true, repeat: true })
    expect(applies(server)).toHaveLength(1)
    await key({ key: 'Enter', metaKey: true, repeat: true })
    expect(applies(server)).toHaveLength(1)
  })

  // must-not-pass: "Nothing was saved." for a plan the server no longer knows (red team RT-5). S1052 round 1 (V1;
  // owner, 2026-12-28: "Record plan in the trail (Rec.)", Cannot tell until BL-1153): its outcome is `unknown`, since
  // an earlier apply may have saved it, so it is Cannot tell, never Stale ("Preview again" could save it twice)
  it('PLAN_UNKNOWN: Cannot tell, never "Nothing was saved." or Preview again', async () => {
    const { server } = await open()
    server.apply({ error: 'PLAN_UNKNOWN' })
    await press('save')
    const t = dialogText()
    expect(t).toContain('Finzytrack cannot tell whether this change was saved.')
    expect(t).not.toContain('Nothing was saved.')
    expect(t).not.toContain('Preview again')
  })

  it('every outcome names the plan it is about (red team RT-6)', async () => {
    const { server, heard } = await open()
    server.apply({ error: 'TRAIL_UNAVAILABLE' })
    await press('save')
    button(/^Cancel$/)?.click()
    await settle()
    await press('save')
    expect(heard.map(([o, p]) => [o.kind, p.plan_id])).toEqual([
      ['not-saved', 'plan-plain-1'],
      ['saved', 'plan-plain-2'],
    ])
  })

  // must-not-pass: the why-lines, ChangeView and the button count a broken balance and its BalanceError differently
  it('one count on the dialog: a broken balance and another error are two warnings, said once each (verifier V1)', async () => {
    const { server } = await open()
    server.propose({ proposal: breaking({ new_errors: [BALANCE_ERROR, OTHER_ERROR] }) })
    await press('save')
    const t = dialogText()
    expect(t).toContain('This save breaks a balance that matched your statement.')
    expect(t).toContain('This save adds a new ledger error.')
    expect(t).toContain('1 new ledger error. You can save anyway.')
    // S1027 (UX-6): the error in its words, without the engine's class name
    expect(t).toContain('Account Expenses:Old is closed')
    expect(t).not.toContain('ValidationError')
    expect(t).not.toContain('BalanceError')
    expect(button(/^Save 1 transaction, 2 warnings ⌘↵$/)).toBeDefined()
    await key({ key: 'Enter', metaKey: true })
    // the press still acknowledges every new error the server listed, the balance's own included
    expect(applies(server)[0]?.body).toMatchObject({ acknowledged_error_keys: ['err-balance', 'err-other'] })
  })

  // must-not-pass: ⌘S reaches a page's own listener while the dialog is open (verifier V5; a listener that does not
  // check defaultPrevented would save). A mutant killer (the verifier's M19: no stopPropagation): it passes on e5c75754.
  it('⌘S never reaches a page listener while the dialog is open', async () => {
    const { server, flow } = await open()
    server.propose({ proposal: breaking() })
    let heardS = 0
    const pageKey = (e: KeyboardEvent) => {
      if (e.metaKey && e.key === 's') {
        heardS += 1
        flow.save()
      }
    }
    window.addEventListener('keydown', pageKey)
    try {
      await press('save')
      await key({ key: 's', metaKey: true })
      expect(heardS).toBe(0)
      expect(applies(server)).toHaveLength(0)
    } finally {
      window.removeEventListener('keydown', pageKey)
    }
  })
})

describe('[INV-22] [CAP-TXN-SAVE] fix round 2: still saving, Review… while held, a caller that left (owner, 2026-12-08)', () => {
  const close = async () => {
    footerButton(/^Close$/)?.click()
    await settle()
    expect(dialog()).toBeNull()
  }
  /** A little more than the check's wait between two re-sends (about a second). */
  const aSecond = async () => {
    await new Promise((r) => setTimeout(r, 1150))
    await settle()
  }
  const proposes = (s: ProposalServer) => s.requests.filter((r) => r.path === 'transactions.add').length
  /** A save whose answer cannot be told (the server holds its change `unknown`), then Close: the plan is held. */
  const heldPlan = async () => {
    const m = await open()
    m.server.apply({ error: 'CHANGE_OUTCOME_UNKNOWN' })
    await press('save')
    await close()
    return m
  }

  // must-not-pass: "still saving" taken as Cannot tell, so one press saves the same draft again while the first save
  // still runs: two writes (verifier round 2, tests B and C)
  it.each(['pending', 'queued'] as const)(
    'the check is answered %s: "Checking the last save…" stays, the same plan is re-sent until Saved, one write',
    async (status) => {
      const { server, heard } = await heldPlan()
      server.settle('plan-plain-1', status)
      await press('save')
      expect(dialogText()).toContain('Checking the last save…')
      expect(dialogText()).toContain('Your last save is still running.')
      expect(dialogText()).not.toContain('Check Activity before saving again.')
      expect(button(/^Save/)).toBeUndefined()
      // ⌘↵, Save and Review… start nothing new
      await key({ key: 'Enter', metaKey: true })
      await press('save')
      await press('review')
      await aSecond()
      await aSecond()
      expect(proposes(server)).toBe(1)
      const sent = applies(server)
      expect(sent.length).toBeGreaterThanOrEqual(4)
      for (const r of sent) expect(r.body).toEqual(sent[0]?.body)
      expect(dialogText()).toContain('Your last save is still running.')
      // the first save ends: the next re-send tells it
      server.settle('plan-plain-1', 'applied')
      await aSecond()
      expect(dialog()).toBeNull()
      expect(toasts()).toEqual(['Saved 1 transaction. This was your last save. Save again for any newer edits.'])
      expect(server.writes).toBe(1)
      expect(heard.map(([o]) => o.kind)).toEqual(['unknown', 'saved'])
      // the hold is gone: re-sending stops, the next Save proposes anew
      const after = applies(server).length
      await aSecond()
      expect(applies(server)).toHaveLength(after)
      await press('save')
      expect(proposes(server)).toBe(2)
    },
  )

  it('still saving, then the first save is proven not saved: "Not saved.", the hold gone', async () => {
    const { server } = await heldPlan()
    server.settle('plan-plain-1', 'pending')
    await press('save')
    server.settle('plan-plain-1', 'not_applied')
    await aSecond()
    expect(dialogText()).toContain('Not saved.')
    expect(server.writes).toBe(0)
  })

  it('still saving, then the server cannot tell: the review of a new plan warns, as before', async () => {
    const { server } = await heldPlan()
    server.settle('plan-plain-1', 'pending')
    await press('save')
    server.settle('plan-plain-1', 'unknown')
    await aSecond()
    expect(dialogText()).toContain('Check Activity before saving again.')
    expect(server.writes).toBe(0)
  })

  it('Close while it still runs keeps the hold: the re-sending stops, and the next Save checks the same plan', async () => {
    const { server } = await heldPlan()
    server.settle('plan-plain-1', 'pending')
    await press('save')
    expect(footerButton(/^Close$/)?.disabled).toBe(false)
    await key({ key: 'Escape' })
    expect(dialog()).toBeNull()
    const n = applies(server).length
    await aSecond()
    expect(applies(server)).toHaveLength(n)
    server.settle('plan-plain-1', 'applied')
    await press('save')
    expect(applies(server)).toHaveLength(n + 1)
    expect(applies(server).at(-1)?.body).toEqual(applies(server)[0]?.body)
    expect(toasts()).toEqual(['Saved 1 transaction. This was your last save. Save again for any newer edits.'])
    expect(proposes(server)).toBe(1)
  })

  // must-not-pass: a press of Review… saves the held plan (verifier round 2, test E)
  it('Review… does nothing while a plan is held (the flow says so: held); Save checks it', async () => {
    const { server, flow } = await open()
    server.apply({ network: true })
    await press('save')
    await close()
    expect(flow.held.value).toBe(true)
    await press('review')
    expect(dialog()).toBeNull()
    expect(applies(server)).toHaveLength(1)
    expect(server.writes).toBe(0)
    await press('save')
    expect(server.writes).toBe(1)
    expect(flow.held.value).toBe(false)
    // with no hold, Review… opens the review again
    await press('review')
    expect(dialog()).not.toBeNull()
  })

  // must-not-pass: the departed caller's propose() is called after it left, and the outcome is told nowhere (test A)
  it('left during the check, which still cannot tell: a Cannot tell toast, and no propose after leaving', async () => {
    const { w, server } = await heldPlan()
    dismissAllToasts()
    server.hold()
    document.getElementById('save')?.click()
    await settle()
    expect(dialogText()).toContain('Checking the last save')
    w.unmount()
    mounted.splice(mounted.indexOf(w), 1)
    server.release()
    await settle()
    expect(proposes(server)).toBe(1)
    expect(toasts()).toEqual(['Finzytrack cannot tell whether this change was saved. Open Activity to check it.'])
  })

  it('left while the first save still runs: the re-sending stops, a Cannot tell toast', async () => {
    const { w, server } = await heldPlan()
    dismissAllToasts()
    server.settle('plan-plain-1', 'pending')
    await press('save')
    w.unmount()
    mounted.splice(mounted.indexOf(w), 1)
    await settle()
    const n = applies(server).length
    await aSecond()
    expect(applies(server)).toHaveLength(n)
    expect(proposes(server)).toBe(1)
    expect(toasts()).toEqual(['Finzytrack cannot tell whether this change was saved. Open Activity to check it.'])
  })

  // A mutant killer (the verifier's N8: the check not counted as a call in flight); it passes on d6f47d70 (test G).
  it('left during the check, which proves Saved: the saved toast is still told', async () => {
    const { w, server } = await open()
    server.apply({ network: true, saved: true })
    await press('save')
    await close()
    dismissAllToasts()
    server.hold()
    document.getElementById('save')?.click()
    await settle()
    w.unmount()
    mounted.splice(mounted.indexOf(w), 1)
    server.release()
    await settle()
    expect(toasts()).toEqual(['Saved 1 transaction. This was your last save. Save again for any newer edits.'])
  })

  // A mutant killer (the verifier's N15: the workspace read when the plan arrives); it passes on d6f47d70 (test F).
  it('the workspace moves while the propose runs: the apply goes to the workspace the propose started in', async () => {
    const urls: string[] = []
    const ws = ref(WS)
    const wrap = (f: typeof globalThis.fetch) =>
      (async (input: Request) => {
        urls.push(new URL(input.url).pathname)
        return f(input)
      }) as unknown as typeof globalThis.fetch
    const { server } = await open(undefined, { ws, wrap })
    server.propose({ proposal: breaking() })
    document.getElementById('save')?.click()
    ws.value = 'cccccccccccccccc'
    await settle()
    await key({ key: 'Enter', metaKey: true })
    const sent = urls.filter((u) => u.endsWith('/changes.apply'))
    expect(sent).toHaveLength(1)
    expect(sent[0]).toContain(`/w/${WS}/`)
  })
})

describe('[INV-22] [CAP-TXN-SAVE] fix round 3: only a server answer ends the wait (owner, 2026-12-08: "Keep waiting")', () => {
  const close = async () => {
    footerButton(/^Close$/)?.click()
    await settle()
    expect(dialog()).toBeNull()
  }
  /** A little more than the check's wait between two re-sends (about a second). */
  const aSecond = async () => {
    await new Promise((r) => setTimeout(r, 1150))
    await settle()
  }
  const proposes = (s: ProposalServer) => s.requests.filter((r) => r.path === 'transactions.add').length
  /** A held plan whose first save still runs: the check is in its wait ("Your last save is still running."). */
  const waiting = async () => {
    const m = await open()
    m.server.apply({ error: 'CHANGE_OUTCOME_UNKNOWN' })
    await press('save')
    await close()
    m.server.settle('plan-plain-1', 'pending')
    await press('save')
    expect(dialogText()).toContain('Your last save is still running.')
    return m
  }

  // must-not-pass: one lost poll while the server has just said the first save still runs ends the wait in the review
  // that warns, where a press saves a second copy (verifier round 3, F1; its test brought in, the lost answer given by
  // the invented server's `fault` in place of a wrapped fetch)
  it('a lost poll mid-wait keeps "Checking the last save…" and the wait; then Saved, one write, one propose', async () => {
    const { server, heard } = await waiting()
    server.fault({ network: true })
    await aSecond()
    expect(dialogText()).toContain('Checking the last save')
    expect(dialogText()).not.toContain('Check Activity before saving again.')
    expect(proposes(server)).toBe(1)
    const n = applies(server).length
    await aSecond()
    // it asked again, with the same plan
    expect(applies(server).length).toBeGreaterThan(n)
    for (const r of applies(server)) expect(r.body).toEqual(applies(server)[0]?.body)
    server.settle('plan-plain-1', 'applied')
    await aSecond()
    expect(dialog()).toBeNull()
    expect(toasts()).toEqual(['Saved 1 transaction. This was your last save. Save again for any newer edits.'])
    expect(server.writes).toBe(1)
    expect(proposes(server)).toBe(1)
    expect(heard.map(([o]) => o.kind)).toEqual(['unknown', 'saved'])
  })

  // must-not-pass: a refusal the server says may pass, or a 200 the window cannot read, ends the wait
  it.each<[string, FaultAnswer[]]>([
    ['ENGINE_QUEUE_FULL', [{ error: 'ENGINE_QUEUE_FULL' }]],
    ['MIRROR_UNAVAILABLE', [{ error: 'MIRROR_UNAVAILABLE' }]],
    ['an unreadable 200', [{ garbled: { status: 'done' } }]],
    ['two lost answers in a row', [{ network: true }, { network: true }]],
  ])('%s mid-wait: the wait goes on, then Saved with one write', async (_name, faults) => {
    const { server } = await waiting()
    server.fault(...faults)
    for (let i = 0; i < faults.length; i += 1) await aSecond()
    // fix round 4 (verifier round 4, F2): the last answer said nothing about the save, so the dialog no longer says it
    // still runs
    expect(dialogText()).toContain('Still checking your last save.')
    expect(dialogText()).not.toContain('Your last save is still running.')
    expect(dialogText()).not.toContain('Check Activity before saving again.')
    expect(proposes(server)).toBe(1)
    server.settle('plan-plain-1', 'applied')
    await aSecond()
    expect(toasts()).toEqual(['Saved 1 transaction. This was your last save. Save again for any newer edits.'])
    expect(server.writes).toBe(1)
  })

  // the server answered, and truly cannot tell: the owner's decision 1 (the review that warns) stands
  it.each(['PLAN_UNKNOWN', 'INTERNAL', 'CHANGE_OUTCOME_UNKNOWN'] as const)(
    '%s mid-wait (the server cannot tell): the review warns, never "Not saved"',
    async (code) => {
      const { server } = await waiting()
      server.fault({ error: code })
      await aSecond()
      const t = dialogText()
      expect(t).toContain('Check Activity before saving again.')
      expect(t).not.toContain('Not saved')
      expect(server.writes).toBe(0)
    },
  )

  it('Close during the wait, then Save: a lost answer still waits', async () => {
    const { server } = await waiting()
    await key({ key: 'Escape' })
    expect(dialog()).toBeNull()
    server.fault({ network: true })
    await press('save')
    expect(dialogText()).toContain('Checking the last save…')
    expect(dialogText()).not.toContain('Check Activity before saving again.')
    expect(proposes(server)).toBe(1)
    server.settle('plan-plain-1', 'applied')
    await aSecond()
    expect(server.writes).toBe(1)
    expect(toasts()).toEqual(['Saved 1 transaction. This was your last save. Save again for any newer edits.'])
  })

  it('left during the wait while a re-send is lost: Cannot tell at once, no propose, no more re-sends', async () => {
    const { w, server } = await waiting()
    dismissAllToasts()
    server.fault({ network: true })
    server.hold()
    await aSecond()
    w.unmount()
    mounted.splice(mounted.indexOf(w), 1)
    server.release()
    await settle()
    expect(toasts()).toEqual(['Finzytrack cannot tell whether this change was saved. Open Activity to check it.'])
    const n = applies(server).length
    await aSecond()
    expect(applies(server)).toHaveLength(n)
    expect(proposes(server)).toBe(1)
  })

  // F2 (verifier round 3, mutant M7: no wait between re-sends; a mutant killer, it passes on 196bd9c7): the re-send
  // rate is bounded, about one a second
  it('the same plan is re-sent at most about once a second', async () => {
    const { server } = await waiting()
    const start = applies(server).length
    await new Promise((r) => setTimeout(r, 600))
    await settle()
    expect(applies(server)).toHaveLength(start)
    await new Promise((r) => setTimeout(r, 1900))
    await settle()
    const more = applies(server).length - start
    expect(more).toBeGreaterThanOrEqual(1)
    expect(more).toBeLessThanOrEqual(3)
  })
})

describe('[INV-22] [CAP-TXN-SAVE] fix round 4: a first check asks again too; what the check last heard (verifier round 4)', () => {
  const close = async () => {
    footerButton(/^Close$/)?.click()
    await settle()
    expect(dialog()).toBeNull()
  }
  const aSecond = async () => {
    await new Promise((r) => setTimeout(r, 1150))
    await settle()
  }
  const proposes = (s: ProposalServer) => s.requests.filter((r) => r.path === 'transactions.add').length
  /** A save that went through, then its answer was lost: Cannot tell, the plan held, the dialog closed. */
  const savedButLost = async () => {
    const m = await open()
    m.server.apply({ network: true, saved: true })
    await press('save')
    expect(dialogText()).toContain('Finzytrack cannot tell whether this change was saved.')
    await close()
    return m
  }

  // must-not-pass (V4-F1, the verifier's test brought in): a first check's lost answer opens the review that warns,
  // while the server, which would have told the held plan's outcome, is reachable
  it('a first check whose answer is lost asks again a second later: Saved, never the review that warns', async () => {
    const { server } = await savedButLost()
    server.fault({ network: true })
    await press('save')
    expect(dialogText()).toContain('Checking the last save…')
    expect(dialogText()).toContain('Still checking your last save.')
    expect(dialogText()).toContain('Finzytrack could not get an answer from its server.')
    expect(dialogText()).not.toContain('Check Activity before saving again.')
    expect(dialogText()).not.toContain('Your last save is still running.')
    await aSecond()
    expect(dialog()).toBeNull()
    expect(toasts()).toEqual(['Saved 1 transaction. This was your last save. Save again for any newer edits.'])
    expect(server.writes).toBe(1)
    expect(proposes(server)).toBe(1)
  })

  // must-not-pass (V4-F1b, the verifier's test brought in): the press the review that warns offers writes a second
  // copy of a save that went through
  it('a lost first check, then the press it offers: no second write', async () => {
    const { server } = await savedButLost()
    server.fault({ network: true })
    await press('save')
    button(/^Save/)?.click()
    await settle()
    await key({ key: 'Enter', metaKey: true })
    expect(server.writes).toBe(1)
    await aSecond()
    expect(server.writes).toBe(1)
  })

  // V4-F4 (kills the verifier's mutant R11: a 200 the window cannot read taken as "still running"): a first check
  // answered with an unreadable 200, or a refusal that may pass, asks again and says why it waits
  it.each<[string, FaultAnswer, string[]]>([
    ['an unreadable 200', { garbled: { status: 'done' } }, []],
    [
      'ENGINE_QUEUE_FULL',
      { error: 'ENGINE_QUEUE_FULL' },
      // round 5 (V5-F1): the refusal's reason, then the check's own fixed line in place of its next step
      ['Finzytrack is busy with other ledger work.', 'Finzytrack keeps checking.'],
    ],
  ])('a first check answered with %s asks again a second later, saying why it waits', async (_name, fault, words) => {
    const { server } = await savedButLost()
    server.fault(fault)
    await press('save')
    const t = dialogText()
    expect(t).toContain('Still checking your last save.')
    for (const w of words) expect(t).toContain(w)
    expect(t).not.toContain('Your last save is still running.')
    expect(t).not.toContain('Check Activity before saving again.')
    await aSecond()
    expect(toasts()).toEqual(['Saved 1 transaction. This was your last save. Save again for any newer edits.'])
    expect(server.writes).toBe(1)
    expect(proposes(server)).toBe(1)
  })

  // must-not-pass (V4-F2, the verifier's test brought in): "Your last save is still running." said from an earlier
  // answer while every re-send meets a refusal that may pass; the refusal's own reason and next step are not said
  it('the first save ends, then every re-send meets a refusal that may pass: its words, never "still running"', async () => {
    const { server } = await open()
    server.apply({ error: 'CHANGE_OUTCOME_UNKNOWN' })
    await press('save')
    await close()
    server.settle('plan-plain-1', 'pending')
    await press('save')
    expect(dialogText()).toContain('Your last save is still running.')
    server.settle('plan-plain-1', 'applied')
    server.fault(...Array.from({ length: 3 }, () => ({ error: 'MIRROR_UNAVAILABLE' as const })))
    await aSecond()
    const t = dialogText()
    expect(t).not.toContain('Your last save is still running.')
    expect(t).toContain('Still checking your last save.')
    expect(t).toContain("Finzytrack could not read this workspace's data just now.")
    // round 5 (V5-F1): the check's own fixed line in place of the refusal's next step
    expect(t).toContain('Finzytrack keeps checking.')
    expect(t).not.toContain('Try again. If it keeps happening, open the workspace again.')
    // Close keeps the hold, and what the check last heard: the next Save's check says the refusal's words at once
    await close()
    server.hold()
    await press('save')
    expect(dialogText()).toContain("Finzytrack could not read this workspace's data just now.")
    expect(dialogText()).not.toContain('Your last save is still running.')
    server.release()
    // the server's answer ends it: Saved, one write
    for (let i = 0; i < 4 && dialog() !== null; i += 1) await aSecond()
    expect(dialog()).toBeNull()
    expect(toasts().at(-1)).toBe('Saved 1 transaction. This was your last save. Save again for any newer edits.')
    expect(server.writes).toBe(1)
  })
})

describe('[INV-22] [CAP-TXN-SAVE] round 5: a check never shows a next step that drops the hold (verifier round 5, V5-F1)', () => {
  const close = async () => {
    footerButton(/^Close$/)?.click()
    await settle()
    expect(dialog()).toBeNull()
  }
  const KEEPS = 'Finzytrack keeps checking.'
  /** The second apply (the first check's re-send) answers `answer`; every other call reaches the invented server. */
  const firstCheckAnswers = (answer: () => Response) => ({
    wrap:
      (f: typeof fetch): typeof fetch =>
      async (input, init) => {
        const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
        if (url.includes('changes.apply')) {
          n += 1
          if (n === 2) return answer()
        }
        return f(input, init)
      },
  })
  let n = 0
  afterEach(() => {
    n = 0
  })

  // must-not-pass (V5-F1, the verifier's repro brought in): a lost answer's next step said while the plan is held only
  // in this window's memory: "Quit Finzytrack and open it again" (CLIENT_DECODE) would drop the hold and allow a second
  // write after the restart
  it('a first check answered with an unreadable 502: its reason, then "Finzytrack keeps checking.", never "Quit"', async () => {
    const { server } = await open(
      undefined,
      firstCheckAnswers(() => new Response('<html>Bad gateway</html>', { status: 502 })),
    )
    server.apply({ network: true, saved: true })
    await press('save')
    expect(dialogText()).toContain('Finzytrack cannot tell whether this change was saved.')
    await close()
    await press('save')
    const t = dialogText()
    expect(t).toContain('Still checking your last save.')
    expect(t).toContain('Finzytrack received an answer it could not read.')
    expect(t).toContain(KEEPS)
    expect(t).not.toContain('Quit Finzytrack and open it again.')
  })

  // must-not-pass: a server refusal's own next step ("try again") said while the check already re-sends by itself
  it('a refusal that may pass mid-check: its reason, then "Finzytrack keeps checking.", never its "try again"', async () => {
    const { server } = await open()
    server.apply({ network: true, saved: true })
    await press('save')
    await close()
    server.fault({ error: 'ENGINE_QUEUE_FULL' })
    await press('save')
    const t = dialogText()
    expect(t).toContain('Finzytrack is busy with other ledger work.')
    expect(t).toContain(KEEPS)
    expect(t).not.toContain('Please try again in a moment.')
  })
})

// [CAP-ACCT-ASSERTIONS] S2000 round 3 (verifier X2; ADR-0067): Finzytrack's advice adds no error to the ledger, so the
// dialog never calls it one: not in the why-lines, not in ChangeView's heading.
describe('S2000: advice is never a ledger error on the dialog', () => {
  it('a plan with only advice says advice, and never "new ledger error"', async () => {
    const { server } = await open()
    server.propose({ proposal: proposal({ new_errors: [ADVICE], ack_required: true }) })
    await press('save')
    const t = dialogText()
    expect(t).toContain('This save has advice to read first.')
    expect(t).toContain('1 piece of advice from Finzytrack. You can save anyway.')
    expect(t).not.toContain('new ledger error')
  })

  it('a plan with an error and advice names each', async () => {
    const { server } = await open()
    server.propose({ proposal: proposal({ new_errors: [OTHER_ERROR, ADVICE], ack_required: true }) })
    await press('save')
    expect(dialogText()).toContain('1 new ledger error and 1 piece of advice from Finzytrack. You can save anyway.')
  })
})
