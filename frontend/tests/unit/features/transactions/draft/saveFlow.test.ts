// [CAP-TXN-SAVE] [INV-22] S1066 fix round 2 (A-transactions TS18; owner, 2026-12-30: "Fix + real-flow test (Rec.)"):
// the page's save run end to end over the REAL window save (`useProposal` and its statechart, nothing stood in for)
// against an invented sidecar that keeps policy A and the settle (`transactions.drafts.*`, `propose_changes`,
// `changes.apply`): a draft proposed takes no stage; a settle answers from the plan's fate only (free: opened again and
// the plan let go; applied: the draft ends; claimed: held; unknown: unsettled). Each path of the flow that meets the
// settle is run as the user meets it: Esc out of the review, Saved, Not saved then Preview again, Stale then Preview
// again, Cannot tell (held, the next Save checks it first) and a flow that ends after its page was left. Must not pass:
// Preview again refused "This row is being saved." (verifier round 2, V2-1); sent steps left in the draft after Saved;
// steps unlocked or settled while a Cannot tell is held; a flow ending after its page left never settling (MU1); a
// draft settled in another window said nothing (MU6).
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, shallowRef } from 'vue'

import { AppError } from '../../../../../src/api/errors'
import type { Proposal } from '../../../../../src/api/schemas'
import { entry, proposal } from '../../changes/proposalFixtures'

/** Invented, INV-23: one step on one made-up row. */
const STEP_INPUT = {
  label: 'Narration · 1 txn',
  reached_off_screen: false,
  scope: { kind: 'targets', targets: [{ id: 'a', content_hash: 'h', key_digest: 'k' }] },
  action: { kind: 'set', field: 'narration', value: 'x' },
}

type PlanFate = 'free' | 'claimed' | 'applied' | 'released' | 'unknown'
type ApplyAnswer = 'saved' | 'not_applied' | 'may_pass' | 'stale' | 'lost' | 'lost_unknown' | 'hang'

/** The invented sidecar of one workspace (the module's comment). */
interface Sidecar {
  draft: { id: string; revision: number; steps: Record<string, unknown>[]; proposed: string | null } | null
  plans: Map<string, PlanFate>
  /** How the next apply answers; a re-send of an applied plan answers applied. */
  apply: ApplyAnswer[]
  /** A hung apply's answer, given by the test. */
  release: ((a: ApplyAnswer) => void) | null
  calls: string[]
  settleAnswers: Map<string, unknown>
  /** Settles whose answer is lost on the way back (the next ones). */
  loseSettles: number
  nextPlan: number
}

const H = vi.hoisted(() => ({
  sidecars: new Map<string, unknown>(),
  toasts: [] as string[],
}))

function refusal(code: string, outcome: 'stale' | 'not_saved' | null = null, retryable = false): AppError {
  return new AppError({
    code: code as never,
    errorClass: 'conflict',
    message: code,
    dataSafe: true,
    nextStep: '',
    issues: [],
    retryable,
    retryAfterMs: null,
    details: null,
    correlationId: null,
    status: 409,
    outcome,
  })
}

function sidecar(ws: string): Sidecar {
  const s: Sidecar = {
    draft: { id: 'd1', revision: 1, steps: [{ ...STEP_INPUT, id: 'r0.0' }], proposed: null },
    plans: new Map(),
    apply: [],
    release: null,
    calls: [],
    settleAnswers: new Map(),
    loseSettles: 0,
    nextPlan: 1,
  }
  H.sidecars.set(ws, s)
  return s
}

function answerApply(s: Sidecar, planId: string, a: ApplyAnswer): Promise<{ data: unknown }> {
  switch (a) {
    case 'saved':
      s.plans.set(planId, 'applied')
      return Promise.resolve({ data: { status: 'applied', change_id: `c-${planId}` } })
    case 'not_applied':
      s.plans.set(planId, 'free') // known not applied: this run proves it never saved
      return Promise.resolve({ data: { status: 'not_applied', change_id: null } })
    case 'may_pass':
      s.plans.set(planId, 'free') // refused before any write, and the same plan may pass on a second try
      return Promise.reject(refusal('WRITES_PAUSED', 'not_saved', true))
    case 'stale':
      s.plans.set(planId, 'free')
      return Promise.reject(refusal('PLAN_STALE', 'stale'))
    case 'lost':
      s.plans.set(planId, 'applied') // it landed; the answer never came back
      return Promise.reject(new TypeError('lost'))
    case 'lost_unknown':
      s.plans.set(planId, 'unknown') // the sidecar itself cannot tell any more (its memory let the plan go)
      return Promise.reject(new TypeError('lost'))
    case 'hang':
      return new Promise((resolve, reject) => {
        s.release = (b) => {
          answerApply(s, planId, b).then(resolve, reject)
        }
      })
  }
}

function post(s: Sidecar, op: string, body: Record<string, unknown>): Promise<{ data: unknown }> {
  s.calls.push(op)
  const d = s.draft
  switch (op) {
    case 'transactions.drafts.stage': {
      if (d?.proposed != null) return Promise.reject(refusal('DRAFT_PROPOSED'))
      return Promise.reject(new Error('this test makes no step'))
    }
    case 'transactions.drafts.settle': {
      const rid = body['request_id'] as string
      if (s.loseSettles > 0) {
        s.loseSettles -= 1
        return Promise.reject(new TypeError('lost'))
      }
      if (s.settleAnswers.has(rid)) return Promise.resolve({ data: s.settleAnswers.get(rid) })
      if (d === null || d.id !== body['draft_id']) return Promise.reject(refusal('DRAFT_UNKNOWN'))
      if (d.proposed === null) return Promise.resolve({ data: { last_save: 'none', revision: d.revision } })
      const fate = s.plans.get(d.proposed)
      if (fate === 'claimed') return Promise.reject(refusal('DRAFT_HELD'))
      if (fate === 'unknown') return Promise.reject(refusal('DRAFT_UNSETTLED'))
      let answer: unknown
      if (fate === 'applied') {
        s.draft = null
        answer = { last_save: 'saved', revision: null }
      } else {
        s.plans.set(d.proposed, 'released') // let go: never applied after
        d.proposed = null
        d.revision += 1
        answer = { last_save: 'not_saved', revision: d.revision }
      }
      s.settleAnswers.set(rid, answer)
      return Promise.resolve({ data: answer })
    }
    case 'transactions.drafts.discard': {
      s.draft = null
      return Promise.resolve({ data: { last_save: 'none' } })
    }
    case 'transactions.propose_changes': {
      if (d === null || d.id !== body['draft_id']) return Promise.reject(refusal('DRAFT_UNKNOWN'))
      if (d.revision !== body['expected_revision']) return Promise.reject(refusal('DRAFT_STALE'))
      if (d.proposed !== null) {
        const fate = s.plans.get(d.proposed)
        if (fate === 'claimed') return Promise.reject(refusal('DRAFT_HELD'))
        if (fate === 'applied') return Promise.reject(refusal('DRAFT_SAVED'))
        if (fate === 'unknown') return Promise.reject(refusal('DRAFT_UNSETTLED'))
        s.plans.set(d.proposed, 'released')
      }
      const planId = `p${String(s.nextPlan++)}`
      d.proposed = planId
      s.plans.set(planId, 'free')
      const p: Proposal = proposal({
        plan_id: planId,
        preview_hash: `h-${planId}`,
        entries: [entry({ change: 'added' })],
        targets: [],
        review_reasons: [],
      } as Partial<Proposal>)
      return Promise.resolve({ data: p })
    }
    case 'changes.apply': {
      const planId = body['plan_id'] as string
      const fate = s.plans.get(planId)
      if (fate === 'applied') return Promise.resolve({ data: { status: 'applied', change_id: `c-${planId}` } })
      if (fate === 'unknown') return Promise.reject(refusal('PLAN_UNKNOWN'))
      if (fate !== 'free') return Promise.reject(refusal('PLAN_UNKNOWN'))
      s.plans.set(planId, 'claimed')
      return answerApply(s, planId, s.apply.shift() ?? 'saved')
    }
  }
  return Promise.reject(new Error(`unexpected ${op}`))
}

vi.mock('../../../../../src/api/client', () => ({
  useApi: () => ({
    get: (_path: string, p: { path: { ws: string } }) => {
      const s = H.sidecars.get(p.path.ws) as Sidecar
      s.calls.push('transactions.drafts.get')
      const d = s.draft
      return Promise.resolve({
        data: {
          draft:
            d === null
              ? null
              : {
                  draft_id: d.id,
                  revision: d.revision,
                  steps: { items: d.steps, next_cursor: null, total: d.steps.length },
                },
          damaged: [],
        },
      })
    },
    post: (path: string, p: { path: { ws: string } }, body: Record<string, unknown>) =>
      post(H.sidecars.get(p.path.ws) as Sidecar, path.split('/').pop() ?? '', body),
  }),
}))
vi.mock('../../../../../src/api/afterWrite', () => ({ useAfterWrite: () => () => Promise.resolve() }))
vi.mock('../../../../../src/components/app/pageKeys', () => ({ usePageKeys: () => undefined }))
vi.mock('../../../../../src/components/app/table/tablePort', () => ({ useTablePort: () => ({ apple: true }) }))
vi.mock('../../../../../src/components/app/timeZone', () => ({ useTimeZone: () => () => 'UTC' }))
vi.mock('../../../../../src/components/app/useToasts', () => ({
  TOAST_DURATION_MS: 5000,
  showToast: (t: { title: string }) => H.toasts.push(t.title),
}))
vi.mock('../../../../../src/components/app/useConfirm', () => ({
  useConfirm: () => () => Promise.resolve(true),
}))
vi.mock('vue-router', async (actual) => ({
  ...(await actual<object>()),
  useRouter: () => ({ push: () => undefined }),
}))

type Save = ReturnType<typeof import('../../../../../src/features/transactions/draft/useDraftSave').useDraftSave>

const mounted: VueWrapper[] = []
afterEach(() => {
  for (const w of mounted.splice(0)) w.unmount()
  H.toasts = []
})

const rest = async () => {
  for (let i = 0; i < 6; i += 1) {
    await flushPromises()
    await new Promise((r) => setTimeout(r, 0))
  }
}

async function page(ws: string) {
  const { useDraftSave } = await import('../../../../../src/features/transactions/draft/useDraftSave')
  const out: { ds: Save | null } = { ds: null }
  const P = defineComponent({
    setup() {
      out.ds = useDraftSave(ws, { root: shallowRef(null) })
      return () => h('div')
    },
  })
  const w = mount(P, { global: { plugins: [[VueQueryPlugin, { queryClient: new QueryClient() }]] } })
  mounted.push(w)
  await rest()
  const ds = out.ds as unknown as Save
  return { w, ds, tag: () => ds.flow.state.value.tag }
}

const count = (s: Sidecar, op: string) => s.calls.filter((c) => c === op).length
const SETTLE = 'transactions.drafts.settle'
const PROPOSE = 'transactions.propose_changes'

describe('[CAP-TXN-SAVE] the real save flow over the settle (fix round 2)', () => {
  it('Esc out of the review: the draft is settled, its steps unlock, its plan is let go', async () => {
    const s = sidecar('ws-esc')
    const a = await page('ws-esc')
    a.ds.review()
    await rest()
    expect(a.tag()).toBe('reviewing')
    expect(a.ds.state.value.sent.size).toBe(1)
    a.ds.flow.cancel()
    await rest()
    expect(a.tag()).toBe('idle')
    expect(a.ds.state.value.sent.size).toBe(0)
    expect(s.draft?.proposed).toBeNull()
    expect(s.plans.get('p1')).toBe('released')
  })

  it('Saved: the toast, the sent steps leave the draft, the draft ends on the server', async () => {
    const s = sidecar('ws-saved')
    const a = await page('ws-saved')
    a.ds.save() // the plan adds one transaction: direct
    await rest()
    expect(H.toasts.some((t) => t.startsWith('Saved'))).toBe(true)
    expect(a.ds.state.value.draft.steps).toEqual([])
    expect(a.ds.state.value.sent.size).toBe(0)
    expect(s.draft).toBeNull()
    expect(a.ds.bar.value).toBeNull()
  })

  it.each([
    ['not_applied', 'notSaved'],
    ['stale', 'stale'],
  ] as const)(
    '%s, then Preview again: a new plan is made, never "This row is being saved." (V2-1)',
    async (answer, tag) => {
      const s = sidecar(`ws-again-${answer}`)
      s.apply = [answer]
      const a = await page(`ws-again-${answer}`)
      a.ds.review()
      await rest()
      a.ds.flow.confirm()
      await rest()
      expect(a.tag()).toBe(tag)
      // no press there applies the plan: settled while the review still shows the outcome
      expect(a.ds.state.value.sent.size).toBe(0)
      expect(s.plans.get('p1')).toBe('released')
      H.toasts = []
      a.ds.flow.previewAgain()
      await rest()
      expect(H.toasts).not.toContain('This row is being saved.')
      expect(a.tag()).toBe('reviewing')
      expect(count(s, PROPOSE)).toBe(2)
      expect(s.draft?.proposed).toBe('p2')
      expect(a.ds.state.value.sent.size).toBe(1) // the new plan's steps, locked again
      a.ds.flow.confirm() // and the new plan saves
      await rest()
      expect(s.draft).toBeNull()
      expect(a.ds.state.value.draft.steps).toEqual([])
    },
  )

  it('Not saved with Save again (a refusal that may pass): no settle while it shows, and Save again saves the plan', async () => {
    const s = sidecar('ws-may-pass')
    s.apply = ['may_pass', 'saved']
    const a = await page('ws-may-pass')
    a.ds.review()
    await rest()
    a.ds.flow.confirm()
    await rest()
    const view = a.ds.flow.state.value
    expect(view.tag === 'notSaved' && view.canRetry).toBe(true)
    expect(a.ds.state.value.sent.size).toBe(1) // its plan still in use
    expect(s.plans.get('p1')).toBe('free')
    a.ds.flow.confirm() // Save again: the same plan
    await rest()
    expect(s.plans.get('p1')).toBe('applied')
    expect(s.draft).toBeNull()
    expect(a.ds.state.value.draft.steps).toEqual([])
  })

  it('Not saved, then closed: the steps unlock and the next Save proposes again', async () => {
    const s = sidecar('ws-closed')
    s.apply = ['not_applied']
    const a = await page('ws-closed')
    a.ds.save()
    await rest()
    expect(a.tag()).toBe('notSaved')
    a.ds.flow.cancel()
    await rest()
    expect(a.ds.state.value.sent.size).toBe(0)
    a.ds.save()
    await rest()
    expect(count(s, PROPOSE)).toBe(2)
    expect(s.draft).toBeNull()
  })

  it('Cannot tell: the steps stay locked and nothing is settled while held; the next Save checks the plan first', async () => {
    const s = sidecar('ws-held')
    s.apply = ['lost']
    const a = await page('ws-held')
    const opened = count(s, SETTLE) // the read back on open settles once
    a.ds.save()
    await rest()
    expect(a.tag()).toBe('unknown')
    expect(a.ds.flow.held.value).toBe(true)
    a.ds.flow.cancel()
    await rest()
    expect(count(s, SETTLE)).toBe(opened)
    expect(a.ds.state.value.sent.size).toBe(1)
    expect(a.ds.reviewDisabled.value).not.toBeNull()
    const proposes = count(s, PROPOSE)
    a.ds.save() // the held plan re-sent first: its save landed
    await rest()
    expect(count(s, PROPOSE)).toBe(proposes) // nothing new proposed
    expect(a.ds.flow.held.value).toBe(false)
    expect(a.ds.state.value.draft.steps).toEqual([])
    expect(s.draft).toBeNull()
  })

  it('Cannot tell twice: while the plan is held the page never settles, so its Save stays the check (round 2)', async () => {
    const s = sidecar('ws-unsure')
    s.apply = ['lost_unknown']
    const a = await page('ws-unsure')
    const opened = count(s, SETTLE)
    a.ds.save()
    await rest()
    expect(a.tag()).toBe('unknown')
    a.ds.flow.cancel()
    await rest()
    H.toasts = []
    a.ds.save() // the check: the sidecar cannot tell either; the flow asks for a new plan, the plan still held
    await rest()
    expect(a.tag()).toBe('unknown') // Cannot tell again, said by the review
    expect(H.toasts).not.toContain('This row is being saved.')
    expect(a.ds.flow.held.value).toBe(true)
    expect(count(s, SETTLE)).toBe(opened) // never "settled" into a draft that refuses the check's next Save
    expect(a.ds.state.value.phase).toBe('ready')
    expect(a.ds.saveDisabled.value).toBeNull()
    expect(a.ds.state.value.sent.size).toBe(1)
  })

  it('a settle whose answer is lost: Save says "Checking the last save…", and saves once it is answered', async () => {
    const s = sidecar('ws-lost-settle')
    const a = await page('ws-lost-settle')
    a.ds.review()
    await rest()
    s.loseSettles = 2 // the page's settle after Esc, and the one Save asks first
    a.ds.flow.cancel()
    await rest()
    expect(a.ds.state.value.phase).toBe('checking')
    expect(a.ds.status.value?.text).toBe('Checking the last save…')
    H.toasts = []
    a.ds.save()
    await rest()
    expect(H.toasts).toContain('Checking the last save…')
    expect(H.toasts).not.toContain('This row is being saved.')
    expect(count(s, PROPOSE)).toBe(1)
    a.ds.save() // answered now: settled first, then the new plan saves
    await rest()
    expect(count(s, PROPOSE)).toBe(2)
    expect(s.draft).toBeNull()
  })

  it('a flow that ends after its page was left: the store settles at once (MU1)', async () => {
    const s = sidecar('ws-left')
    s.apply = ['hang']
    const a = await page('ws-left')
    a.ds.save()
    await rest()
    expect(a.tag()).toBe('applying')
    const kept = a.ds.state
    a.w.unmount()
    mounted.splice(mounted.indexOf(a.w), 1)
    const before = count(s, SETTLE)
    s.release?.('not_applied')
    await rest()
    expect(count(s, SETTLE)).toBe(before + 1)
    expect(kept.value.sent.size).toBe(0) // unlocked without the page opened again
    expect(s.draft?.proposed).toBeNull()
  })

  it('a draft settled in another window: said once, the sent steps leave this window (MU6)', async () => {
    const s = sidecar('ws-elsewhere')
    const a = await page('ws-elsewhere')
    a.ds.review()
    await rest()
    s.draft = null // another window discarded it
    a.ds.flow.cancel()
    await rest()
    expect(H.toasts.filter((t) => t.startsWith('Your draft was settled in another window'))).toHaveLength(1)
    expect(a.ds.state.value.draft.steps).toEqual([])
  })
})
