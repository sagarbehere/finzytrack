// [CAP-TXN-INLINE-EDIT] [CAP-TXN-SAVE] [CAP-TXN-MODIFIED] [CAP-TXN-DELETE] [INV-22] [INV-33] The Transactions page with
// its editing on (S1067, A-transactions TS19a; BL-1165's page-level checks): the real page, API layer, QueryClient,
// DataTable, kept draft and window save (`useProposal`), against an invented sidecar: the list server
// (`app/gallery/listServer.ts`) and, in this file, a stand-in of the draft's operations, the propose and the apply that
// keeps policy A (a proposed draft takes no stage) and the settle (the plan's fate only), and renames a saved row (its
// content hash changes, as a payee edit's does: R2-T1). Invented data only (INV-23).
// Paths: a cell edit by keyboard is one staged step and draws the bar; ⌘S from an open cell keeps its edit first, then
// saves (R2-T8); while the save runs the rows it sent take no edit ("This row is being saved."; BL-1165), other rows
// do; after Saved the toast says so, the focus and the selection follow the server's pairs to the renamed rows, the
// bar goes, and "Last save: N transactions at …" shows once the toast has closed (A-J28); ⌘⌫ marks the focused row
// deleted and ⌥K keeps it; ⌘Z takes back the last step and says R2-D17's words with none; Show changes draws the old
// payee over the new with R2-D34's words; the hidden draft rows are counted from the server's answer (R2-D8).
// Must not pass: an edit kept on a locked row; focus or selection lost after the save; the Last save line before the
// toast closed; an edit open at ⌘S not saved; a deleted row's step sent without the user's key.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { defineComponent, h, nextTick, type App } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

import { createListServer, type ListServer } from '../../../../src/app/gallery/listServer'
import { installFoundations } from '../../../../src/app/install'
import { installPlatform } from '../../../../src/app/shell/platform'
import { provideClipboard } from '../../../../src/components/app/clipboard'
import { injectPageKeys } from '../../../../src/components/app/pageKeys'
import { provideTablePort } from '../../../../src/components/app/table/tablePort'
import { dismissAllToasts, toastEntries } from '../../../../src/components/app/useToasts'
import { TooltipProvider } from '../../../../src/components/ui/tooltip'
import { TransactionsPage } from '../../../../src/features/transactions'
import { entry, proposal } from '../changes/proposalFixtures'

/** One workspace per test: the window keeps one kept draft per workspace for its life (`useDraftSave`). */
let wsCount = 0
/** The page's error sink (the app's error path), to read what a refusal presented. */
let sink: ReturnType<typeof installFoundations>['errors'] | null = null
let WS = ''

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
const listeners: (() => void)[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  for (const off of listeners.splice(0)) off()
  dismissAllToasts()
  localStorage.clear()
  document.body.innerHTML = ''
})

const version = (g: number) => `${String(g)}/sha256:${'a'.repeat(64)}`
const reply = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

interface Step extends Record<string, unknown> {
  id: string
}
/** The stand-in of the draft's operations, the propose and the apply (the module's comment). */
function sidecar(server: ListServer) {
  const s = {
    draft: null as { id: string; revision: number; steps: Step[]; proposed: string | null } | null,
    plans: new Map<string, 'free' | 'claimed' | 'applied'>(),
    /** The next apply waits for `release()`. */
    holdApply: false,
    release: null as (() => void) | null,
    /** Saved rows: the old content hash → the new one, as the list answers them after the save. */
    renamed: new Map<string, string>(),
    /** References the next `of_targets` answers as not selected by the filters. */
    hidden: new Set<string>(),
    generation: 1,
    calls: [] as { op: string; body: Record<string, unknown> }[],
    /** S1073: the promotion guard's facts `changes.save_guard` answers (a real ledger: no mark, txn.batch not promoted). */
    guard: { test_copy: false, promoted: ['balance.add', 'data.undo', 'txn.add'] },
    /** S1074 fix round 3: the next propose refused at the transaction of the draft's first step of this action kind,
     * named as the server names it (`TRANSACTION_NOT_READ {transaction}`). */
    refuseAt: null as { kind: string; noTarget?: boolean } | null,
    /** S1074 fix round 5: the next propose waits for `releasePropose()`. */
    holdPropose: false,
    releasePropose: null as (() => void) | null,
  }
  const meta = () => ({
    request_id: 'invented',
    workspace_id: WS,
    ledger_version: version(s.generation),
    config_version: null,
  })
  const ok = (data: unknown) => reply({ data, meta: meta() })
  const refused = (code: string) =>
    reply(
      {
        error: {
          code,
          class: 'conflict',
          message: code,
          data_safe: true,
          next_step: '',
          issues: [],
          retryable: false,
          retry_after_ms: null,
          details: null,
          correlation_id: 'c',
          outcome: null,
        },
        meta: meta(),
      },
      409,
    )
  const targetsOf = (d: NonNullable<typeof s.draft>) => {
    const out = new Map<string, { id: string; content_hash: string; key_digest: string }>()
    for (const st of d.steps) {
      const scope = st['scope'] as {
        kind: string
        targets?: { id: string; content_hash: string; key_digest: string }[]
      }
      for (const t of scope.targets ?? []) out.set(`${t.id}/${t.content_hash}`, t)
    }
    return [...out.values()]
  }
  async function listed(): Promise<{ id: string; content_hash: string }[]> {
    const r = await server.respond(new Request(`http://127.0.0.1:9/api/w/${WS}/ops/transactions.list?limit=500`))
    return ((await r.json()) as { data: { items: { id: string; content_hash: string }[] } }).data.items
  }
  async function fetchFn(input: Request): Promise<Response> {
    const url = new URL(input.url)
    const op = url.pathname.split('/').pop() ?? ''
    // the version a save moves (`afterWrite` asks it; the tracker then reads the ledger's screens again)
    if (op === 'workspace.version') return ok({ ledger_version: version(s.generation) })
    if (op === 'changes.save_guard') return ok(s.guard)
    if (op === 'transactions.drafts.get') {
      const d = s.draft
      return ok({
        draft:
          d === null
            ? null
            : {
                draft_id: d.id,
                revision: d.revision,
                steps: { items: d.steps, next_cursor: null, total: d.steps.length },
              },
        damaged: [],
      })
    }
    if (input.method === 'POST') {
      const body = (await input.clone().json()) as Record<string, unknown>
      s.calls.push({ op, body })
      const d = s.draft
      switch (op) {
        case 'transactions.drafts.stage': {
          if (d?.proposed != null) return refused('DRAFT_PROPOSED')
          let into = d
          if (into === null)
            s.draft = into = { id: `d${String(s.calls.length)}`, revision: 0, steps: [], proposed: null }
          else if (body['expected_revision'] !== into.revision) return refused('DRAFT_STALE')
          const rid = body['request_id'] as string
          const added = ((body['append'] ?? []) as Record<string, unknown>[]).map((x, i) => {
            const id = `${rid}.${String(i)}`
            into.steps.push({ ...x, id })
            return id
          })
          const gone = new Set((body['remove'] ?? []) as string[])
          into.steps = into.steps.filter((x) => !gone.has(x.id))
          into.revision += 1
          return ok({ draft_id: into.id, revision: into.revision, added })
        }
        case 'transactions.drafts.settle': {
          if (d === null) return refused('DRAFT_UNKNOWN')
          if (d.proposed === null) return ok({ last_save: 'none', revision: d.revision })
          const fate = s.plans.get(d.proposed)
          if (fate === 'claimed') return refused('DRAFT_HELD')
          if (fate === 'applied') {
            s.draft = null
            return ok({ last_save: 'saved', revision: null })
          }
          d.proposed = null
          d.revision += 1
          return ok({ last_save: 'not_saved', revision: d.revision })
        }
        case 'transactions.drafts.discard':
          s.draft = null
          return ok({ last_save: 'none' })
        case 'transactions.propose_changes': {
          if (s.holdPropose) {
            s.holdPropose = false
            await new Promise<void>((resolve) => {
              s.releasePropose = resolve
            })
          }
          if (d === null || d.revision !== body['expected_revision']) return refused('DRAFT_STALE')
          const at = s.refuseAt
          const bad = at === null ? undefined : d.steps.find((x) => (x['action'] as { kind: string }).kind === at.kind)
          const named = (bad?.['scope'] as { targets?: { id: string; content_hash: string }[] } | undefined)
            ?.targets?.[0]
          const row =
            named === undefined
              ? undefined
              : (
                  (await listed()) as {
                    id: string
                    content_hash: string
                    date?: string
                    payee?: string | null
                    narration?: string
                  }[]
                ).find((t) => t.id === named.id && t.content_hash === named.content_hash)
          if (at !== null && named !== undefined && row !== undefined) {
            s.refuseAt = null
            return reply(
              {
                error: {
                  code: 'TRANSACTION_NOT_READ',
                  class: 'invalid',
                  message: 'Beancount would not read this transaction as the change asked for.',
                  data_safe: true,
                  next_step: 'Nothing was saved.',
                  issues: [],
                  retryable: false,
                  retry_after_ms: null,
                  details: {
                    ...(at.noTarget === true ? {} : { target: { id: named.id, content_hash: named.content_hash } }),
                    date: row.date,
                    payee: row.payee ?? null,
                    narration: row.narration,
                  },
                  correlation_id: 'c',
                  outcome: null,
                },
                meta: meta(),
              },
              422,
            )
          }
          const plan = `p${String(s.calls.length)}`
          d.proposed = plan
          s.plans.set(plan, 'free')
          const rows = targetsOf(d)
          return ok(
            proposal({
              plan_id: plan,
              preview_hash: `h-${plan}`,
              entries: rows.map((t) => entry({ change: 'changed', key_digest: `n-${t.key_digest}` })),
              targets: rows.map((t) => ({
                old: { id: t.id, content_hash: t.content_hash, key_digest: t.key_digest },
                new: { id: t.id, content_hash: `${t.content_hash}-saved`, key_digest: `n-${t.key_digest}` },
              })),
              review_reasons: [],
            } as never),
          )
        }
        case 'changes.apply': {
          const plan = body['plan_id'] as string
          s.plans.set(plan, 'claimed')
          if (s.holdApply)
            await new Promise<void>((resolve) => {
              s.release = resolve
            })
          s.plans.set(plan, 'applied')
          for (const t of targetsOf(s.draft ?? { id: '', revision: 0, steps: [], proposed: null }))
            s.renamed.set(t.content_hash, `${t.content_hash}-saved`)
          s.generation += 1
          server.changeLedger()
          return ok({ status: 'applied', change_id: `c-${plan}`, link: null })
        }
        case 'transactions.of_targets': {
          const wanted = new Set(
            (body['targets'] as { id: string; content_hash: string }[]).map((t) => `${t.id}/${t.content_hash}`),
          )
          const items = (await listed()).filter((t) => wanted.has(`${t.id}/${t.content_hash}`))
          return ok({
            items: items.map((t) => ({ transaction: t, selected: !s.hidden.has(`${t.id}/${t.content_hash}`) })),
          })
        }
        default:
          break
      }
    }
    const r = await server.respond(input)
    if (op !== 'transactions.list' || s.renamed.size === 0) return r
    const answer = (await r.json()) as { data: { items: { content_hash: string; key_digest: string | null }[] } }
    for (const t of answer.data.items) {
      const to = s.renamed.get(t.content_hash)
      if (to !== undefined) {
        t.content_hash = to
        t.key_digest = `n-${t.key_digest ?? ''}`
      }
    }
    return reply(answer)
  }
  return { s, fetch: fetchFn as unknown as typeof globalThis.fetch, listed }
}

async function page(
  guard?: { test_copy: boolean; promoted: string[] },
  /** S1074 fix round 3: a kept draft the server holds before the page opens (read back: steps, no blocks). */
  kept?: (rows: { id: string; content_hash: string; key_digest?: string | null }[]) => Step[],
) {
  wsCount += 1
  WS = `00000000000000${wsCount.toString(16).padStart(2, '0')}`
  const server = createListServer({ count: 30, delay: 0, workspace: WS })
  const side = sidecar(server)
  if (guard !== undefined) side.s.guard = guard
  if (kept !== undefined) side.s.draft = { id: 'd-kept', revision: 1, steps: kept(await side.listed()), proposed: null }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/w/:ws/transactions', name: 'transactions', component: TransactionsPage },
      { path: '/w/:ws/activity', name: 'activity', component: { render: () => h('p', 'Activity') } },
      { path: '/w/:ws/activity/:changeId', name: 'activity-change', component: { render: () => h('p', 'Change') } },
    ],
  })
  const Root = defineComponent({
    setup() {
      provideTablePort({ apple: true })
      provideClipboard(() => Promise.resolve(true))
      // the shell's one key listener hands the page its keys (`useShortcuts` → `pageKeys.press`)
      const keys = injectPageKeys()
      const listen = (e: KeyboardEvent) => keys?.press(e, true)
      document.addEventListener('keydown', listen)
      listeners.push(() => {
        document.removeEventListener('keydown', listen)
      })
      return () => h(TooltipProvider, null, () => [h('main', [h(RouterView)])])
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
              api: { baseUrl: 'http://127.0.0.1:9', token: null, fetch: side.fetch },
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
  return { w, side: side.s, listed: side.listed }
}

/** Waits until `ok()` holds, up to `rounds` settles. */
async function until(ok: () => boolean, rounds = 100): Promise<void> {
  for (let i = 0; i < rounds && !ok(); i += 1) await settle()
}
const settle = async () => {
  for (let i = 0; i < 10; i += 1) {
    await flushPromises()
    await new Promise((r) => setTimeout(r, 0))
  }
  await nextTick()
}
const grid = () => document.querySelector('[role="grid"][aria-label="Transactions"]')
const rowOf = (n: number) =>
  [...(grid()?.querySelectorAll('tbody') ?? [])].find((b) =>
    [...b.querySelectorAll('td')].some((td) => td.textContent.includes(`Invented transaction ${String(n)}`)),
  ) ?? null
/** The Payee cell of transaction `n` (the column after the checkbox, Status, # and Date). */
const payeeOf = (n: number) => rowOf(n)?.querySelector<HTMLElement>('tr:first-of-type > td[aria-colindex="5"]') ?? null
function key(target: Element | null, init: KeyboardEventInit): void {
  target?.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init }))
}
const editor = () => document.querySelector<HTMLInputElement>('table input')
const said = () => toastEntries.value.map((t) => t.title)
const text = (w: VueWrapper) => w.text().replace(/\s+/g, ' ')
async function typeInto(n: number, typed: string): Promise<void> {
  payeeOf(n)?.click()
  await settle()
  key(document.activeElement, { key: typed.slice(0, 1) })
  await settle()
  const box = editor()
  if (box === null) throw new Error('no editor opened')
  box.value = typed
  box.dispatchEvent(new Event('input', { bubbles: true }))
  await settle()
}
const stages = (side: ReturnType<typeof sidecar>['s']) => side.calls.filter((c) => c.op === 'transactions.drafts.stage')

describe('[CAP-TXN-INLINE-EDIT] an edit on the page is a staged step', () => {
  it('a payee typed and kept with Enter: one step, the bar, the row marked changed', async () => {
    const { w, side } = await page()
    await typeInto(3, 'Riverside Deli')
    key(editor(), { key: 'Enter' })
    await settle()
    const [staged] = stages(side)
    expect((staged?.body['append'] as { action: unknown; label: string }[])[0]).toMatchObject({
      label: 'Payee · 1 txn',
      action: { kind: 'set', field: 'payee', value: 'Riverside Deli' },
    })
    expect(text(w)).toContain('1 transaction changed · nothing is saved yet')
    expect(rowOf(3)?.textContent).toContain('Riverside Deli')
    expect(rowOf(3)?.querySelector('[aria-label="Changed in your draft, not saved yet"]')).not.toBeNull()
  })

  it('Show changes draws the old payee over the new, and says both (R2-D34)', async () => {
    const { w } = await page()
    const before = payeeOf(3)?.textContent.trim() ?? ''
    await typeInto(3, 'Riverside Deli')
    key(editor(), { key: 'Enter' })
    await settle()
    const toggle = w.findAll('button').find((b) => b.text() === 'Show changes')
    expect(toggle?.attributes('aria-pressed')).toBe('false')
    // must not pass: the old value drawn while Show changes is off
    expect(payeeOf(3)?.querySelector('s')).toBeNull()
    expect(payeeOf(3)?.textContent).not.toContain(before)
    await toggle?.trigger('click')
    await settle()
    expect(payeeOf(3)?.querySelector('s')?.textContent).toBe(before)
    expect(payeeOf(3)?.querySelector('.sr-only')?.textContent).toBe(`Payee: Riverside Deli, was ${before}`)
  })

  it('⌘⌫ marks the focused row deleted, ⌥K keeps it; ⌘Z takes back the last step, then says R2-D17', async () => {
    const { w, side } = await page()
    payeeOf(4)?.click()
    await settle()
    key(document.activeElement, { key: 'Backspace', metaKey: true })
    await settle()
    expect(rowOf(4)?.textContent).toContain('will be deleted when you save')
    expect(rowOf(4)?.querySelector('s')).not.toBeNull()
    // board 4: the deleted row's Status mark is the draft's dot, the legend's "changed in your draft" (V5)
    const icon = (el: Element | null | undefined) =>
      [...(el?.querySelector('svg')?.classList ?? [])].filter((c) => c.startsWith('lucide-')).join(' ')
    const legend = [...document.querySelectorAll('[aria-label="What the status icons mean"] > span')].find((s) =>
      s.textContent.includes('changed in your draft'),
    )
    expect(icon(legend)).not.toBe('')
    expect(icon(rowOf(4)?.querySelector('[aria-label="Will be deleted when you save"]'))).toBe(icon(legend))
    key(document.activeElement, { key: 'k', code: 'KeyK', altKey: true })
    await settle()
    expect(rowOf(4)?.textContent).not.toContain('will be deleted when you save')
    expect(stages(side).map((c) => (c.body['append'] as { action: { kind: string } }[])[0]?.action.kind)).toEqual([
      'delete',
      'keep',
    ])
    key(document.activeElement, { key: 'z', metaKey: true })
    await settle()
    expect(rowOf(4)?.textContent).toContain('will be deleted when you save') // the Keep taken back
    key(document.activeElement, { key: 'z', metaKey: true })
    await settle()
    key(document.activeElement, { key: 'z', metaKey: true })
    await settle()
    expect(said()).toContain(
      'Nothing to undo in the draft. To undo the last save, use Undo on its message (⌥T) or in Activity.',
    )
    expect(text(w)).not.toContain('nothing is saved yet')
  })

  it('⌘S from the search field still saves with ⌘Z bound on the page (one binding: a second would shadow it)', async () => {
    const { side } = await page()
    await typeInto(3, 'Riverside Deli')
    key(editor(), { key: 'Enter' })
    await settle()
    const search = document.querySelector<HTMLInputElement>('input[type="search"]')
    search?.focus()
    key(search, { key: 's', metaKey: true })
    await until(() => side.calls.some((c) => c.op === 'transactions.propose_changes'))
    expect(side.calls.some((c) => c.op === 'transactions.propose_changes')).toBe(true)
    // ⌘Z in a field is the field's (the draft keeps its step)
    key(search, { key: 'z', metaKey: true })
    await settle()
    expect(said()).not.toContain('Undone: Payee · 1 txn')
  })

  it('R2-D8: draft rows these filters do not select are counted from the server’s answer', async () => {
    const { w, side } = await page()
    await typeInto(3, 'Riverside Deli')
    key(editor(), { key: 'Enter' })
    await settle()
    expect(text(w)).not.toContain('not shown by these filters')
    side.hidden.add('t2/h2') // invented transaction 3 is `t2`
    await typeInto(5, 'Another')
    key(editor(), { key: 'Enter' })
    await settle()
    expect(text(w)).toContain('2 transactions changed (1 not shown by these filters)')
    expect(w.findAll('button').some((b) => b.text() === 'Show draft only')).toBe(true)
  })
})

/** The grid's cell (a `td`) of transaction `n` whose text holds `text`: a line's Account cell, by its account. */
const cellWith = (n: number, text: string) =>
  [...(rowOf(n)?.querySelectorAll<HTMLElement>('td') ?? [])].find((td) => td.textContent.trim() === text) ?? null
const menuItems = () => [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')]
const menuItem = (label: string) => menuItems().find((m) => m.textContent.trim().startsWith(label)) ?? null
const appended = (side: ReturnType<typeof sidecar>['s']) =>
  stages(side).flatMap((c) => (c.body['append'] ?? []) as { label: string; action: Record<string, unknown> }[])

describe('[CAP-TXN-INLINE-EDIT] [INV-33] Add posting and Remove posting on the page (S.5, D19; verifier round 1, V2, V3)', () => {
  it('⌥A on the focused row opens "Add posting" with the transaction’s currency, the first time too (S.5)', async () => {
    await page()
    payeeOf(3)?.click()
    await settle()
    key(document.activeElement, { key: 'å', code: 'KeyA', altKey: true })
    await settle()
    const dialog = document.querySelector<HTMLElement>('[role="dialog"]')
    expect(dialog?.textContent).toContain('Add posting')
    // must not pass: the first open of the page's dialog leaves the currency empty (V2)
    expect(dialog?.querySelector('[aria-label^="Currency:"]')?.getAttribute('aria-label')).toBe('Currency: EUR')
    key(document.activeElement, { key: 'Escape' })
    await settle()
  })

  it('Shift+F10 on a line, then "Remove posting": one step removing that line by its written place', async () => {
    const { side } = await page()
    // invented transaction 4 (`t3`) has three lines; its second is the receivable, written third (source_index 2)
    cellWith(4, 'Assets:Receivable')?.click()
    await settle()
    key(document.activeElement, { key: 'F10', shiftKey: true })
    await settle()
    const item = menuItem('Remove posting')
    expect(item?.textContent).toContain('Assets:Receivable')
    item?.click()
    await settle()
    expect(appended(side).map((a) => a.action)).toEqual([{ kind: 'posting_remove', source_index: 2 }])
    expect(appended(side)[0]?.label).toBe('Remove posting · 1 txn')
  })

  it('must not pass: "Remove posting" offered on a line already removed (Show changes draws it, struck; V7)', async () => {
    const { w, side } = await page()
    const toggle = () => w.findAll('button').find((b) => b.text() === 'Show changes')
    cellWith(4, 'Assets:Receivable')?.click()
    await settle()
    key(document.activeElement, { key: 'F10', shiftKey: true })
    await settle()
    menuItem('Remove posting')?.click()
    await settle()
    expect(appended(side)).toHaveLength(1)
    await toggle()?.trigger('click')
    await settle()
    // the removed line is drawn struck at its place; its ⋯ offers no Remove posting there
    const removed = cellWith(4, 'Assets:Receivable')
    expect(removed?.querySelector('s')).not.toBeNull()
    removed?.click()
    await settle()
    key(document.activeElement, { key: 'F10', shiftKey: true })
    await settle()
    expect(menuItems().length).toBeGreaterThan(0)
    expect(menuItem('Remove posting')).toBeNull()
    key(document.activeElement, { key: 'Escape' })
    await settle()
  })
})

describe('[CAP-TXN-MODIFIED] Show draft only draws the server’s answer (R2-D8; verifier round 1, V3)', () => {
  it('only the draft’s transactions, as the server answers them; must not pass: a listed row not in the draft', async () => {
    const { w, side } = await page()
    side.hidden.add('t2/h2') // invented transaction 3 is `t2`: the filters do not select it
    await typeInto(3, 'Riverside Deli')
    key(editor(), { key: 'Enter' })
    await settle()
    expect(rowOf(7)).not.toBeNull()
    const only = w.findAll('button').find((b) => b.text() === 'Show draft only')
    await only?.trigger('click')
    await until(() => rowOf(7) === null)
    expect(text(w)).toContain('Showing only the transactions in your draft.')
    expect(rowOf(7)).toBeNull()
    expect(rowOf(3)?.textContent).toContain('Riverside Deli')
    expect(grid()?.querySelectorAll('tbody[id]').length).toBe(1)
  })
})

describe('[CAP-TXN-SAVE] BL-1165: the page’s save', () => {
  it('⌘S from an open cell keeps its edit first; the sent rows are locked while the save runs; after Saved the focus and the selection follow the renamed rows, and the Last save line shows once the toast closed', async () => {
    const { w, side } = await page()
    await typeInto(3, 'Riverside Deli')
    key(editor(), { key: 'Enter' })
    await settle()
    // select transactions 3 and 4 (Space on each)
    payeeOf(3)?.click()
    await settle()
    key(document.activeElement, { key: ' ' })
    payeeOf(4)?.click()
    await settle()
    key(document.activeElement, { key: ' ' })
    await settle()
    expect(text(w)).toContain('2 selected')
    // an edit left open on transaction 4, then ⌘S from it
    side.holdApply = true
    await typeInto(4, 'Market Stall')
    key(editor(), { key: 's', metaKey: true })
    await settle()
    expect(stages(side)).toHaveLength(2) // the open edit was kept first (R2-T8)
    expect(side.calls.some((c) => c.op === 'changes.apply')).toBe(true)
    // while the save runs: the sent rows take no edit (must not pass: an editor on a locked row)
    payeeOf(3)?.click()
    await settle()
    key(document.activeElement, { key: 'x' })
    await settle()
    expect(editor()).toBeNull()
    expect(said()).toContain('This row is being saved.')
    // another row still edits
    payeeOf(7)?.click()
    await settle()
    key(document.activeElement, { key: 'y' })
    await settle()
    expect(editor()).not.toBeNull()
    key(editor(), { key: 'Escape' })
    await settle()
    // back on transaction 4, then the save ends
    payeeOf(4)?.click()
    await settle()
    side.release?.()
    await settle()
    await settle()
    expect(said()).toContain('Saved 2 transactions.')
    expect(text(w)).not.toContain('nothing is saved yet')
    // the focus followed the server's pair to the renamed row; the selection kept both saved rows
    await until(() => document.activeElement?.closest('tbody')?.id.includes('h3-saved') === true)
    expect(document.activeElement?.closest('tbody')?.textContent).toContain('Invented transaction 4')
    expect(document.activeElement?.closest('tbody')?.id).toContain('h3-saved')
    expect(text(w)).toContain('2 selected')
    // A-J28: the line once the toast has closed, never beside it
    expect(text(w)).not.toMatch(/Last save: 2 transactions at/)
    await new Promise((r) => setTimeout(r, 5200))
    await settle()
    expect(text(w)).toMatch(/Last save: 2 transactions at \d\d:\d\d/)
  })
})

describe('[CAP-TXN-SAVE] [INV-22] S1074 fix rounds 1 and 2: the posting editor keeps at once; the server judges at the save', () => {
  /** Opens the posting editor on transaction `n`'s first line and types `units` into Units. */
  async function postingEdit(n: number, units: string): Promise<void> {
    const amount = rowOf(n)?.querySelector<HTMLElement>(`tr:first-of-type > td[aria-colindex="${String(amountCol())}"]`)
    amount?.click()
    await settle()
    key(document.activeElement, { key: 'Enter' })
    await settle()
    const box = document.querySelector<HTMLInputElement>('[role="dialog"] input')
    if (box === null)
      throw new Error(
        `no posting editor: col ${String(amountCol())} active ${String(document.activeElement?.getAttribute('aria-colindex'))} toasts ${said().join('|')} dialog ${String(dialog()?.textContent)}`,
      )
    box.value = units
    box.dispatchEvent(new Event('input', { bubbles: true }))
    await settle()
  }
  const amountCol = () =>
    Number(
      [...document.querySelectorAll('th[scope="col"]')]
        .find((h) => h.textContent.trim().startsWith('Amount'))
        ?.getAttribute('aria-colindex'),
    )
  const dialog = () => document.querySelector('[role="dialog"]')
  const saveButton = () =>
    [...document.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent.trim().startsWith('Save')) ??
    null
  /** A press on the bar's Save: the pointer goes down outside the editor (which keeps), then the click. */
  async function pressSave(): Promise<void> {
    const b = saveButton()
    b?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    b?.click()
    await settle()
  }
  const ops = (side: ReturnType<typeof sidecar>['s']) =>
    side.calls.map((c) => c.op).filter((o) => o !== 'transactions.of_targets')
  const postingStaged = (side: ReturnType<typeof sidecar>['s']) =>
    stages(side).some((c) =>
      ((c.body['append'] ?? []) as { action: { kind: string } }[]).some((a) => a.action.kind === 'posting'),
    )

  for (const sameRow of [false, true])
    it(`Save pressed with the posting editor open keeps its edit first, then proposes with it (${sameRow ? 'the same row' : 'another row'})`, async () => {
      const { side } = await page()
      await typeInto(3, 'Riverside Deli')
      key(editor(), { key: 'Enter' })
      await settle()
      await postingEdit(sameRow ? 3 : 5, '-7')
      await pressSave()
      await until(() => ops(side).includes('transactions.propose_changes'))
      const order = ops(side)
      expect(postingStaged(side)).toBe(true)
      expect(order.lastIndexOf('transactions.drafts.stage')).toBeLessThan(order.indexOf('transactions.propose_changes'))
      expect(said()).not.toContain('This row is being saved.')
      expect(dialog()).toBeNull()
    })

  it('Review… pressed with the posting editor open keeps its edit first too', async () => {
    const { side } = await page()
    await typeInto(3, 'Riverside Deli')
    key(editor(), { key: 'Enter' })
    await settle()
    await postingEdit(5, '-7')
    const review = [...document.querySelectorAll<HTMLButtonElement>('button')].find((b) =>
      b.textContent.trim().startsWith('Review'),
    )
    review?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    review?.click()
    await until(() => ops(side).includes('transactions.propose_changes'))
    expect(postingStaged(side)).toBe(true)
  })

  it('⌘S in the posting editor keeps its edit, then saves (RT1-4)', async () => {
    const { side } = await page()
    await postingEdit(5, '-7')
    key(document.querySelector('[role="dialog"] input'), { key: 's', metaKey: true })
    await until(() => ops(side).includes('transactions.propose_changes'))
    const order = ops(side)
    expect(order.indexOf('transactions.drafts.stage')).toBeLessThan(order.indexOf('transactions.propose_changes'))
    expect(postingStaged(side)).toBe(true)
  })

  it('must not pass (RT2-1): a press outside the posting editor (a link, the page left) drops its edit', async () => {
    const { side } = await page()
    await postingEdit(5, '-7')
    document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    await nextTick()
    expect(dialog()).toBeNull() // kept on the press itself: nothing left for a page change to drop
    await settle()
    expect(postingStaged(side)).toBe(true)
  })

  it('must not pass: a save the server refuses saves, loses the draft, names no transaction or offers Activity', async () => {
    const { w, side } = await page()
    await postingEdit(5, '0')
    key(document.querySelector('[role="dialog"] input'), { key: 'Enter' }) // kept at once, as typed
    await settle()
    side.refuseAt = { kind: 'posting' }
    await pressSave()
    await until(() => ops(side).includes('transactions.propose_changes'))
    await settle()
    // the transaction as the server names it (its date and payee), and the server's words
    expect(text(w)).toMatch(
      /Not saved\. \d{4}-\d{2}-\d{2} [^:]+: Beancount would not read this transaction as the change asked for\. Change it and save again\./,
    )
    expect(text(w)).not.toContain('line 1') // the transaction, never a line (the owner's "2", 2027-01-01)
    expect([...document.querySelectorAll('button')].some((b) => b.textContent.includes('Open in Activity'))).toBe(false)
    expect(side.plans.size).toBe(0)
    expect(side.draft?.steps).toHaveLength(1) // the draft as it was: the user changes the cell and saves again
    await postingEdit(5, '-7')
    key(document.querySelector('[role="dialog"] input'), { key: 'Enter' })
    await settle()
    expect(text(w)).not.toContain('Beancount would not read') // the words go once the draft changes
    await pressSave()
    await until(() => side.plans.size > 0)
    expect(side.plans.size).toBe(1)
  })

  it('must not pass (RT4-1, fix round 5): of two rows with one date and payee, "Show it" marks another, or the refusal moves the focus on its own', async () => {
    const { w, side, listed } = await page()
    const rows = (await listed()) as { id: string; date?: string; payee?: string | null; narration?: string }[]
    const seen = new Map<string, number>()
    let pair: [number, number] | null = null
    rows.forEach((r, i) => {
      const k = `${String(r.date)}|${String(r.payee)}`
      const first = seen.get(k)
      if (first === undefined) seen.set(k, i)
      else pair ??= [first, i]
    })
    expect(pair).not.toBeNull()
    const [a, b] = pair as unknown as [number, number]
    const nOf = (i: number) => Number(/Invented transaction (\d+)/.exec(rows[i]?.narration ?? '')?.[1])
    await postingEdit(nOf(b), '0') // the refused one: the second of the two look-alikes
    key(document.querySelector('[role="dialog"] input'), { key: 'Enter' })
    await settle()
    // the other look-alike made the active row, so a page that leaves the focus where it was fails
    rowOf(nOf(a))?.querySelector<HTMLElement>('tr:first-of-type > td[aria-colindex="5"]')?.click()
    await settle()
    expect(document.activeElement?.closest('tbody')?.textContent).toContain(`Invented transaction ${String(nOf(a))}`)
    side.refuseAt = { kind: 'posting' }
    await pressSave()
    await until(() => text(w).includes('Not saved.'))
    await settle()
    // fix round 5 (the owner's "2"): nothing moves on its own
    expect(document.activeElement?.closest('tbody')?.textContent).toContain(`Invented transaction ${String(nOf(a))}`)
    // the words fit both rows; "Show it" makes the one the server named the active row, by its exact reference
    const show = [...document.querySelectorAll<HTMLButtonElement>('button')].find(
      (x) => x.textContent.trim() === 'Show it',
    )
    expect(show).toBeDefined()
    show?.click()
    await settle()
    const active = document.activeElement?.closest('tbody')
    expect(active?.textContent).toContain(`Invented transaction ${String(nOf(b))}`)
    expect(active?.textContent).not.toContain(`Invented transaction ${String(nOf(a))}`)
  })

  it('must not pass: details with no reference name a transaction (or stop the save with a crash)', async () => {
    const { w, side } = await page()
    await postingEdit(5, '0')
    key(document.querySelector('[role="dialog"] input'), { key: 'Enter' })
    await settle()
    side.refuseAt = { kind: 'posting', noTarget: true }
    await pressSave()
    await until(() => ops(side).includes('transactions.propose_changes'))
    await settle()
    // not the server's answer as the contract has it: the bar names nothing
    expect(text(w)).not.toMatch(/Not saved\. \d{4}-\d{2}-\d{2}/)
    // the server's refusal itself on the app's error path (a toast with its words), never a crash of the window's own
    expect(sink?.notices.value.map((x) => [x.error.code, x.presentation])).toEqual([['TRANSACTION_NOT_READ', 'toast']])
    expect(side.draft?.steps).toHaveLength(1)
  })

  it('must not pass (RT5-1): a refusal arriving while the user types in another row moves the focus or changes the draft', async () => {
    const { w, side } = await page()
    await postingEdit(5, '0')
    key(document.querySelector('[role="dialog"] input'), { key: 'Enter' })
    await settle()
    side.refuseAt = { kind: 'posting' }
    side.holdPropose = true
    await pressSave()
    await until(() => side.releasePropose !== null)
    await typeInto(12, 'Corn') // another row's payee, the editor open
    const box = editor()
    const staged = stages(side).length
    side.releasePropose?.()
    await until(() => text(w).includes('Not saved.'))
    await settle()
    expect(document.activeElement).toBe(box)
    expect(box?.value).toBe('Corn')
    expect(stages(side).length).toBe(staged)
    expect(side.draft?.steps).toHaveLength(1)
  })

  // fix round 6 (RT6-2, RT6-3, V6-F3): "Show it" pressed while an editor is open in another row
  const showIt = () =>
    [...document.querySelectorAll<HTMLButtonElement>('button')].find((x) => x.textContent.trim() === 'Show it') ?? null
  const focusedRow = () => document.activeElement?.closest('tbody')?.textContent ?? ''
  async function refusedAt5(w: VueWrapper, side: ReturnType<typeof sidecar>['s']): Promise<void> {
    await postingEdit(5, '0')
    key(document.querySelector('[role="dialog"] input'), { key: 'Enter' })
    await settle()
    side.refuseAt = { kind: 'posting' }
    await pressSave()
    await until(() => text(w).includes('Not saved.'))
    await settle()
  }

  it('must not pass (RT6-3, V6-F3): "Show it" pressed with a cell open in another row shows nothing or drops the focus', async () => {
    const { w, side } = await page()
    await refusedAt5(w, side)
    await typeInto(12, 'Corn')
    const staged = stages(side).length
    showIt()?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    editor()?.blur() // the press takes the focus: the cell keeps its edit (the editor's own rule), the draft changes
    await settle()
    expect(stages(side).length).toBe(staged + 1)
    const pressed = showIt() // the press lands on what was pressed
    expect(pressed).not.toBeNull()
    pressed?.click()
    window.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }))
    await settle()
    expect(focusedRow()).toContain('Invented transaction 5')
    // S1078 (BL-1201, the owner's "2"): transaction 5's steps are unchanged, so its refusal's words stay
    expect(text(w)).toContain('Not saved.')
    expect(side.draft?.steps).toHaveLength(2)
  })

  it('must not pass (BL-1201): an edit or an Undo on another row takes the refused transaction’s words away; one on it keeps them', async () => {
    const { w, side } = await page()
    await refusedAt5(w, side)
    await typeInto(12, 'Corn')
    key(editor(), { key: 'Enter' })
    await settle()
    expect(stages(side)).toHaveLength(2)
    expect(text(w)).toContain('Not saved.') // another row's edit: the refusal still holds for transaction 5
    expect(showIt()).not.toBeNull()
    key(document.activeElement, { key: 'z', metaKey: true }) // the step on 12 undone
    await settle()
    expect(text(w)).toContain('Not saved.')
    await typeInto(5, 'Corner Shop') // transaction 5's own step: the refusal may no longer hold
    key(editor(), { key: 'Enter' })
    await settle()
    expect(text(w)).not.toContain('Not saved.')
    expect(showIt()).toBeNull()
    key(document.activeElement, { key: 'z', metaKey: true }) // undone: 5's steps as refused again
    await settle()
    expect(text(w)).not.toContain('Not saved.') // the words ended at the change; the next save answers again
  })

  it('must not pass (RT6-2): "Show it" pressed while the posting editor stays open moves the grid under it', async () => {
    const { w, side } = await page()
    await refusedAt5(w, side)
    await postingEdit(12, 'abc') // a box that does not read: a press outside keeps the editor open
    showIt()?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    showIt()?.click()
    window.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }))
    await settle()
    expect(dialog()).not.toBeNull()
    expect(dialog()?.contains(document.activeElement)).toBe(true) // the focus back in the editor, at its reason
    expect(text(w)).toContain('Change it and save again.')
    expect(text(w)).not.toContain('not in the rows shown')
    const box = document.querySelector<HTMLInputElement>('[role="dialog"] input')
    if (box === null) throw new Error('no posting editor')
    box.value = '-7'
    box.dispatchEvent(new Event('input', { bubbles: true }))
    await settle()
    key(box, { key: 'Enter' })
    await settle()
    expect(dialog()).toBeNull()
    // Enter moves on from the edited row, never from the refused one "Show it" would have aimed the grid at
    expect(focusedRow()).toContain('Invented transaction 12')
  })

  it("must not pass (F2): the same draft saved again with another answer keeps the last refusal's words", async () => {
    const { w, side } = await page()
    await postingEdit(5, '0')
    key(document.querySelector('[role="dialog"] input'), { key: 'Enter' })
    await settle()
    side.refuseAt = { kind: 'posting' }
    await pressSave()
    await until(() => text(w).includes('Not saved.'))
    // the same draft proposed again (Review…), and now the server plans it (the ledger changed outside meanwhile);
    // the review is left, so the draft is unchanged: the last refusal's words must not come back over it
    const review = [...document.querySelectorAll<HTMLButtonElement>('button')].find((b) =>
      b.textContent.trim().startsWith('Review'),
    )
    expect(review).toBeDefined()
    review?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    review?.click()
    await until(() => side.plans.size > 0)
    await settle()
    key(document.activeElement, { key: 'Escape' })
    await settle()
    expect(ops(side)).not.toContain('changes.apply') // nothing saved: the draft is the one refused before
    expect(text(w)).not.toContain('Not saved.')
  })

  it('V3-2: a draft read back (no blocks of its own, as after a reload) still names the transaction', async () => {
    const { w, side } = await page(undefined, (rows) => {
      const t = rows[4] as { id: string; content_hash: string; key_digest?: string | null }
      return [
        {
          id: '00000000-0000-4000-8000-000000000001.0',
          label: 'Amount · 1 txn',
          reached_off_screen: false,
          scope: { kind: 'targets', targets: [{ id: t.id, content_hash: t.content_hash, key_digest: t.key_digest }] },
          action: {
            kind: 'posting',
            source_index: 0,
            set: { price: { form: '@', number: '-2', currency: 'USD' } },
            clear: [],
          },
        },
      ]
    })
    await until(() => text(w).includes('Draft:'))
    side.refuseAt = { kind: 'posting' }
    await pressSave()
    await until(() => ops(side).includes('transactions.propose_changes'))
    await settle()
    expect(text(w)).toMatch(/Not saved\. \d{4}-\d{2}-\d{2} [^:]+: Beancount would not read this transaction/)
  })
})

describe('[CAP-TXN-SAVE] S1073: R2-D11 and the Date cell on the page', () => {
  const LINE = 'Edits to existing transactions cannot be saved to this ledger yet. Adding one new transaction works.'

  it('R2-D11: from the first edit of a ledger row, the bar says the line on a real ledger (the guard’s facts)', async () => {
    const { w } = await page()
    expect(text(w)).not.toContain(LINE)
    await typeInto(3, 'Riverside Deli')
    key(editor(), { key: 'Enter' })
    await until(() => text(w).includes(LINE))
    expect(document.querySelector('[data-slot="notice"]')?.textContent).toBe(LINE)
  })

  it('must not pass: the line on a test copy, where every writer saves', async () => {
    const { w } = await page({ test_copy: true, promoted: ['balance.add', 'data.undo', 'txn.add'] })
    await typeInto(3, 'Riverside Deli')
    key(editor(), { key: 'Enter' })
    await until(() => text(w).includes('Draft:'))
    await settle()
    expect(text(w)).not.toContain(LINE)
  })

  it('the Date cell edits with the date editor: typed, kept with Enter, one set date step', async () => {
    const { side } = await page()
    const dateCell = rowOf(3)?.querySelector<HTMLElement>('tr:first-of-type > td[aria-colindex="4"]') ?? null
    dateCell?.click()
    await settle()
    key(document.activeElement, { key: 'Enter' })
    await settle()
    const box = document.querySelector<HTMLInputElement>('table input[aria-label="Date"]')
    expect(box).not.toBeNull()
    expect(document.querySelector('table button[aria-label="Choose a date for Date"]')).not.toBeNull()
    if (box === null) return
    box.value = '2026-12-24'
    box.dispatchEvent(new Event('input', { bubbles: true }))
    key(box, { key: 'Enter' })
    await until(() => stages(side).length > 0)
    const [staged] = stages(side)
    expect((staged?.body['append'] as { action: unknown }[])[0]?.action).toEqual({
      kind: 'set',
      field: 'date',
      value: '2026-12-24',
    })
  })
})

// S1078 (BL-1202; INV-33): the bar goes while it holds the focus (its draft emptied by a landed save or by ⌘Z): the
// focus goes to the grid's active cell, never to nothing
describe('[CAP-TXN-SAVE] [INV-33] S1078 (BL-1202): the bar going with the focus in it', () => {
  const inGrid = () => document.activeElement?.closest('[role="grid"]') ?? null
  /** The grid's one Tab stop: its active cell. */
  const tabStop = () => grid()?.querySelector<HTMLElement>('[tabindex="0"]') ?? null
  const saveButton = (w: VueWrapper) => w.findAll('button').find((b) => b.text().startsWith('Save 1'))

  it('must not pass: a save that empties the draft, pressed on the bar’s Save, leaves the focus on nothing', async () => {
    const { w } = await page()
    await typeInto(3, 'Riverside Deli')
    key(editor(), { key: 'Enter' })
    await settle()
    const active = tabStop()?.closest('tbody')?.textContent ?? 'none' // the grid's active row (Enter moved it on)
    const save = saveButton(w)
    ;(save?.element as HTMLElement).focus()
    await save?.trigger('click')
    await until(() => said().includes('Saved 1 transaction.'))
    await until(() => inGrid() !== null)
    expect(text(w)).not.toContain('nothing is saved yet')
    expect(document.activeElement).toBe(tabStop())
    expect(document.activeElement?.closest('tbody')?.textContent).toBe(active)
  })

  it('must not pass (V7-E1b): ⌘Z on the bar’s Save in a one-step draft leaves the focus on nothing', async () => {
    const { w } = await page()
    await typeInto(3, 'Riverside Deli')
    key(editor(), { key: 'Enter' })
    await settle()
    const active = tabStop()?.closest('tbody')?.textContent ?? 'none'
    ;(saveButton(w)?.element as HTMLElement).focus()
    key(document.activeElement, { key: 'z', metaKey: true })
    await settle()
    expect(text(w)).not.toContain('nothing is saved yet')
    expect(document.activeElement).toBe(tabStop())
    expect(document.activeElement?.closest('tbody')?.textContent).toBe(active)
  })

  it('must not pass: a save from the search box (⌘S) that empties the draft takes the focus from the box', async () => {
    const { w } = await page()
    await typeInto(3, 'Riverside Deli')
    key(editor(), { key: 'Enter' })
    await settle()
    const search = document.querySelector<HTMLInputElement>('input[type="search"]')
    search?.focus()
    key(search, { key: 's', metaKey: true })
    await until(() => said().includes('Saved 1 transaction.'))
    await settle()
    expect(text(w)).not.toContain('nothing is saved yet')
    expect(document.activeElement).toBe(search)
  })
})
