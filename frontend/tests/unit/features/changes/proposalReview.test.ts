// [CAP-TXN-SAVE] [CAP-AI-PROPOSALS] [INV-22] [INV-33] [INV-13] The window save and its review dialog against the invented
// server (S0264, S-U2 U2-8; Part A "ProposalReview", board 4; B.5 row "`useProposal` and ProposalReview"): the real API
// layer, QueryClient, error sink, toasts and dialog run; only the sidecar is invented (`app/gallery/proposalServer.ts`).
// Must not pass: a direct save of a plan that breaks a balance, adds an error or changes rows not on screen; ⌘S or Enter
// saving inside the dialog; Esc ending a save in flight; "Not saved" for an outcome not known; "Saved" for anything but
// `applied`; a refusal's warning keys sent on a direct save, or not sent on a press; an outcome lost when the caller
// leaves while saving.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, type App } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

import { useApi } from '../../../../src/api/client'
import type { ErrorSink } from '../../../../src/app/errors'
import { createProposalServer, type ProposalServer } from '../../../../src/app/gallery/proposalServer'
import { HARNESS_WORKSPACE } from '../../../../src/app/gallery/tableSpecimen'
import { installFoundations } from '../../../../src/app/install'
import { installPlatform } from '../../../../src/app/shell/platform'
import ConfirmHost from '../../../../src/components/app/ConfirmHost.vue'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { Button } from '../../../../src/components/ui/button'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { ProposalReview, useProposal, type ScreenFacts } from '../../../../src/features/changes'
import { breaking, entry, OTHER_ERROR, proposal } from './proposalFixtures'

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
}

async function open(screen: ScreenFacts = { reachedOffScreen: false, heldKeys: new Set() }): Promise<Mounted> {
  const server = createProposalServer()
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
      const flow = useProposal(WS, {
        propose: async () => (await api.post('/api/w/{ws}/ops/transactions.add', { path: { ws: WS } }, BODY)).data,
        screen: () => screen,
      })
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
      provideTablePort({ copy: () => Promise.resolve(true), apple: true })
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
              api: { baseUrl: 'http://127.0.0.1:9', token: null, fetch: server.respond },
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
  if (sink.errors === null) throw new Error('no error sink')
  return { w, server, errors: sink.errors }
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
    expect(t).toContain('This save breaks a reconciled balance.')
    expect(t).toContain(
      'Liabilities:Card on 2026-12-01: statement −1,240.00 (the ledger matched it); after this change −1,340.35, off by −100.35 EUR.',
    )
    expect(t).toContain('1 new ledger error. You can save anyway.')
    expect(t).toContain('BalanceError: Balance failed for Liabilities:Card (Liabilities:Card, 2026-12-01)')
    expect(button(/^Save with 1 warning ⌘↵$/)).toBeDefined()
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
    expect(button(/^Save with 1 warning ⌘↵$/)).toBeDefined()
  })

  it('Review… opens the dialog on request with no reason line; Esc cancels and saves nothing', async () => {
    const { server } = await open()
    await press('review')
    expect(dialogText()).toContain('Review before saving')
    expect(dialogText()).not.toContain('This save')
    expect(button(/^Save ⌘↵$/)).toBeDefined()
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
    expect(button(/^Save with 1 warning ⌘↵$/)?.disabled).toBe(false)
    expect(document.activeElement?.textContent.replace(/\s+/g, ' ').trim()).toBe('Save with 1 warning ⌘↵')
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
    const link = [...(dialog()?.querySelectorAll('a') ?? [])].find((a) => a.textContent.trim() === 'Open in Activity')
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
