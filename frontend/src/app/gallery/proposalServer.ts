// An invented server for the window save (S0264, S-U2 U2-8; INV-23: every account, payee and amount here is made up): a
// fetch function that answers `transactions.add` with a `Proposal` and `changes.apply` with an `Applied` or a refusal,
// in the sidecar's envelope and with the registry's own words (backend `app.platform.errors.registry`), so the gallery's
// add form and the unit tests drive the real API layer, `useProposal` and ProposalReview with no backend. A test chooses
// the next answers (`propose`, `apply`, each a queue; when empty: the plain proposal, then `applied`), may hold the next
// apply until `release` (the dialog's Saving…), and reads every request it got (`requests`). Like the sidecar
// (`app.workspaces.applies._repeat`), it remembers each plan an apply reached (claimed): a second apply of that plan id
// and hash answers that change's status (`PREVIEW_STALE` for another hash) and never saves twice; `writes` counts the
// saves made, and `settle` changes a remembered change's status (an unknown one that a later open settled). A lost
// connection is `{ network: true }` (the request never reached it) or `{ network: true, saved: true }` (it saved, then
// the answer was lost). `fault` queues answers given before the plan is looked at (as the edge or the dispatcher
// would: a lost connection, a refusal, an unreadable 200), for a re-sent plan the server already claimed (fix round 3).
// S0280 (U2-10): it also answers `changes.propose_undo` of a change it saved (the saved toast's Undo): a plan that
// removes what that save added, applied as any plan (a later propose of it: `CHANGE_ALREADY_UNDONE`).
// Any other path goes to
// `fallback` (the gallery gives the invented Activity server, so "Open in Activity" lands on a page). It computes no
// amount (EP-23): every amount is a fixed string.
import type { Applied, Proposal } from '../../api/schemas'
import { HARNESS_WORKSPACE } from './tableSpecimen'
import { outcomeOf } from './errorOutcome'

export type ProposalCase = 'plain' | 'breaks' | 'error' | 'offscreen' | 'unlisted'

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

/** The registry's words and class for the codes the gallery answers (as the sidecar answers them). */
const ERRORS = {
  PREVIEW_STALE: {
    class: 'conflict',
    message: 'This preview is out of date, so Finzytrack did not save the change.',
    next_step: 'Preview the change again.',
    data_safe: true,
    retryable: false,
  },
  PLAN_EXPIRED: {
    class: 'not_found',
    message: 'This preview is no longer available, so Finzytrack did not save the change this time.',
    next_step: 'Preview the change again.',
    data_safe: true,
    retryable: false,
  },
  PLAN_UNKNOWN: {
    class: 'not_found',
    message: 'Finzytrack does not know this preview, so it did not save the change this time.',
    next_step: 'Check your ledger first: an earlier confirm may have saved this change.',
    data_safe: true,
    retryable: false,
  },
  TRAIL_UNAVAILABLE: {
    class: 'unavailable',
    message: 'Finzytrack could not record this change in its activity list, so it did not save it.',
    next_step:
      'Preview the change again. If it keeps happening, check that your disk has free space, or copy the diagnostics and report a problem.',
    data_safe: true,
    retryable: false,
  },
  MIRROR_UNAVAILABLE: {
    class: 'unavailable',
    message: "Finzytrack could not read this workspace's data just now.",
    next_step: 'Try again. If it keeps happening, open the workspace again.',
    data_safe: true,
    retryable: true,
  },
  ENGINE_QUEUE_FULL: {
    class: 'unavailable',
    message: 'Finzytrack is busy with other ledger work.',
    next_step: 'Please try again in a moment.',
    data_safe: true,
    retryable: true,
  },
  CHANGE_ALREADY_UNDONE: {
    class: 'conflict',
    message: 'Already undone.',
    next_step: 'Nothing more to do. To see the undo, open it in Activity.',
    data_safe: true,
    retryable: false,
  },
  CHANGE_NOT_SAVED: {
    class: 'conflict',
    message: 'Finzytrack did not save your change.',
    next_step: 'Follow the steps shown, then try again.',
    data_safe: false,
    retryable: false,
  },
  CHANGE_OUTCOME_UNKNOWN: {
    class: 'unavailable',
    message: 'The ledger engine stopped before it finished, so Finzytrack does not know yet whether it was done.',
    next_step: 'Check your files before you try again: trying again could do it twice.',
    data_safe: false,
    retryable: false,
  },
  INTERNAL: {
    class: 'internal',
    message: 'Something went wrong inside Finzytrack.',
    next_step: 'Copy the diagnostics and report a problem.',
    data_safe: false,
    retryable: false,
  },
  VALIDATION_FAILED: {
    class: 'invalid',
    message: 'Finzytrack could not accept this request because some values are not valid.',
    next_step: 'Correct the values shown and try again.',
    data_safe: true,
    retryable: false,
  },
} as const

type GalleryErrorCode = keyof typeof ERRORS

function failure(code: GalleryErrorCode, details: unknown = null): Response {
  const e = ERRORS[code]
  return json(
    code === 'INTERNAL'
      ? 500
      : code === 'VALIDATION_FAILED'
        ? 422
        : code === 'PLAN_EXPIRED' || code === 'PLAN_UNKNOWN'
          ? 404
          : 409,
    {
      error: {
        code,
        class: e.class,
        message: e.message,
        data_safe: e.data_safe,
        next_step: e.next_step,
        issues: [],
        retryable: e.retryable,
        retry_after_ms: null,
        details,
        correlation_id: 'invented-correlation-id',
        outcome: outcomeOf(code), // S1052: the server's outcome for the code
      },
    },
  )
}

type Entry = NonNullable<Proposal['entries']>[number]

const added = (key: string, payee: string, amount: string): Entry =>
  ({
    change: 'added',
    content_hash: null,
    date: '2026-12-02',
    flag: '*',
    key_digest: key,
    links: [],
    narration: 'Weekly shop',
    old: null,
    payee,
    postings: [
      { account: 'Expenses:Food:Groceries', amount, commodity: 'EUR' },
      { account: 'Liabilities:Card', amount: `-${amount}`, commodity: 'EUR' },
    ],
    tags: [],
  }) as unknown as Entry

/** The gallery's proposals, one per case of the dialog (board 4). */
function specimenProposal(kind: ProposalCase, n = 1): Proposal {
  const base = {
    plan_id: `plan-${kind}-${String(n)}`,
    preview_hash: `hash-${kind}-${String(n)}`,
    summary: 'Add 1 transaction dated 2026-12-02 with 2 postings.',
    net_effect: [
      { account: 'Liabilities:Card', commodity: 'EUR', delta: '-70.00' },
      { account: 'Expenses:Food:Groceries', commodity: 'EUR', delta: '70.00' },
    ],
    entries: [added('k-new', 'Market Hall', '70.00')],
    diff: [
      {
        path: 'main.beancount',
        hunks: [
          '@@ -412,0 +412,3 @@\n+2026-12-02 * "Market Hall" "Weekly shop"\n+  Expenses:Food:Groceries  70.00 EUR\n+  Liabilities:Card',
        ],
      },
    ],
    new_errors: [] as Proposal['new_errors'],
    ack_required: false,
    breaks_reconciled: [] as Proposal['breaks_reconciled'],
    warnings: [] as Proposal['warnings'],
    review_reasons: [] as Proposal['review_reasons'],
    expires_at: '2026-12-02T15:00:00Z',
  }
  const balanceError = {
    key: 'err-balance',
    type: 'BalanceError',
    message: 'Balance failed for Liabilities:Card: expected -1240.00 EUR != accumulated -1310.00 EUR',
    account: 'Liabilities:Card',
    date: '2026-12-01',
    advice: false,
  }
  switch (kind) {
    case 'plain':
      return base as unknown as Proposal
    case 'breaks':
      return {
        ...base,
        entries: [{ ...added('k-new', 'Market Hall', '70.00'), date: '2026-11-28' } as Entry],
        new_errors: [balanceError],
        ack_required: true,
        breaks_reconciled: [
          {
            key: 'err-balance',
            account: 'Liabilities:Card',
            date: '2026-12-01',
            commodity: 'EUR',
            expected: '-1240.00',
            actual: '-1310.00',
            off_by: '-70.00',
          },
        ],
      } as unknown as Proposal
    case 'error':
      return {
        ...base,
        new_errors: [
          {
            key: 'err-closed',
            type: 'ValidationError',
            message: 'Account Expenses:Food:Groceries is not open on 2026-12-02',
            account: 'Expenses:Food:Groceries',
            date: '2026-12-02',
            advice: false,
          },
        ],
        ack_required: true,
      } as unknown as Proposal
    case 'offscreen':
      return {
        ...base,
        summary: 'Change the payee of 3 transactions.',
        entries: [
          { ...added('k-seen', 'Market Hall', '70.00'), change: 'changed' } as Entry,
          { ...added('k-away-1', 'Corner Bakery', '4.20'), change: 'changed' } as Entry,
          { ...added('k-away-2', 'Corner Bakery', '26.15'), change: 'changed' } as Entry,
        ],
        net_effect: [],
      } as unknown as Proposal
    case 'unlisted':
      return { ...base, entries: null } as unknown as Proposal
  }
}

type ProposeAnswer = { proposal: Proposal } | { error: GalleryErrorCode }
type ApplyAnswer =
  | { status: Applied['status']; change_id?: string }
  | { error: GalleryErrorCode; details?: unknown }
  | { network: true; saved?: boolean }
  /** A 200 whose data is the given value (not an `Applied`): an answer the window cannot read. */
  | { garbled: unknown }

/** An answer given before the plan is looked at (`fault`): nothing is claimed or saved. */
export type FaultAnswer = { error: GalleryErrorCode } | { network: true } | { garbled: unknown }

export interface ProposalServerOptions {
  /** Answers every other path (the gallery's Activity server). */
  fallback?: (input: Request) => Promise<Response>
  /** Each answer's delay, in ms. */
  delay?: number
  /** The proposal answered when no answer is queued. */
  defaultCase?: ProposalCase
}

export interface ProposalServer {
  respond: typeof globalThis.fetch
  /** Queues the next propose answers. */
  propose(...answers: ProposeAnswer[]): void
  /** Queues the next apply answers. */
  apply(...answers: ApplyAnswer[]): void
  /** Queues answers the next applies get before their plan is looked at (a re-sent plan's lost or refused answer). */
  fault(...answers: FaultAnswer[]): void
  /** The next apply waits for `release`. */
  hold(): void
  release(): void
  /** The status a later read finds for the change of plan `planId` (an unknown one settled). */
  settle(planId: string, status: Applied['status']): void
  readonly requests: { path: string; body: unknown }[]
  /** How many saves were made (a repeat of a plan makes none). */
  readonly writes: number
}

const wait = (ms: number) =>
  new Promise<void>((r) => {
    setTimeout(r, ms)
  })

export function createProposalServer(options: ProposalServerOptions = {}): ProposalServer {
  const proposes: ProposeAnswer[] = []
  const applies: ApplyAnswer[] = []
  const faults: FaultAnswer[] = []
  const requests: { path: string; body: unknown }[] = []
  let held: Promise<void> | null = null
  let releaseHeld: (() => void) | null = null
  let proposed = 0
  let changes = 0
  let writes = 0
  /** S0280: the undo plans proposed (plan id → the change it undoes), and the changes undone (→ the undo). */
  const undoPlans = new Map<string, string>()
  const undone = new Map<string, string>()
  /** Every plan an apply reached: its hash, its change and that change's status. */
  const claimed = new Map<string, { hash: string; changeId: string; status: Applied['status'] }>()
  const meta = () => ({
    request_id: 'invented-request',
    workspace_id: HARNESS_WORKSPACE,
    ledger_version: `7/sha256:${'b'.repeat(64)}`,
    config_version: null,
  })

  async function respond(input: Request): Promise<Response> {
    const path = new URL(input.url).pathname
    const name = path.endsWith('/transactions.add')
      ? 'transactions.add'
      : path.endsWith('/changes.apply')
        ? 'changes.apply'
        : path.endsWith('/changes.propose_undo')
          ? 'changes.propose_undo'
          : null
    if (name === null) {
      if (options.fallback !== undefined) return options.fallback(input)
      return failure('INTERNAL')
    }
    const body: unknown = await input.json()
    requests.push({ path: name, body })
    if (name === 'changes.propose_undo') {
      await wait(options.delay ?? 0)
      const id = (body as { change_id: string }).change_id
      const saved = [...claimed.entries()].find(([, c]) => c.changeId === id && c.status === 'applied')
      if (saved === undefined) return failure('VALIDATION_FAILED')
      if (undone.has(id)) return failure('CHANGE_ALREADY_UNDONE', { undone_by: undone.get(id) })
      const [planId] = saved
      const base = specimenProposal('plain', proposed)
      const plan = {
        ...base,
        plan_id: `undo-${planId}`,
        preview_hash: `undo-hash-${planId}`,
        summary: `Undo of “${base.summary}”`,
        entries: (base.entries ?? []).map((e) => ({ ...e, change: 'removed' })),
        undoing: {
          change_id: id,
          at: '2026-12-02T14:32:00Z',
          proposer: { kind: 'window', client: null, conversation: null, key: null },
          applier: { kind: 'window', client: null, conversation: null, key: null },
          summary: base.summary,
        },
      }
      undoPlans.set(plan.plan_id, id)
      return json(200, { data: plan, meta: meta() })
    }
    if (name === 'transactions.add') {
      await wait(options.delay ?? 0)
      proposed += 1
      const next = proposes.shift() ?? { proposal: specimenProposal(options.defaultCase ?? 'plain', proposed) }
      if ('error' in next) return failure(next.error)
      return json(200, { data: next.proposal, meta: meta() })
    }
    if (held !== null) {
      const h = held
      held = null
      await h
    }
    await wait(options.delay ?? 0)
    const fault = faults.shift()
    if (fault !== undefined) {
      if ('network' in fault) throw new TypeError('Failed to fetch')
      if ('garbled' in fault) return json(200, { data: fault.garbled, meta: meta() })
      return failure(fault.error)
    }
    const { plan_id: planId, preview_hash: hash } = body as { plan_id: string; preview_hash: string }
    const known = claimed.get(planId)
    if (known !== undefined) {
      if (known.hash !== hash) return failure('PREVIEW_STALE')
      const repeat: Applied = { change_id: known.changeId, status: known.status, link: null }
      return json(200, { data: repeat, meta: meta() })
    }
    const next = applies.shift() ?? { status: 'applied' as const }
    if ('garbled' in next) return json(200, { data: next.garbled, meta: meta() })
    const claim = (status: Applied['status'], changeId?: string): string => {
      changes += 1
      const id = changeId ?? `change-${String(changes)}`
      claimed.set(planId, { hash, changeId: id, status })
      if (status === 'applied') writes += 1
      return id
    }
    if ('network' in next) {
      if (next.saved === true) claim('applied')
      throw new TypeError('Failed to fetch')
    }
    if ('error' in next) {
      // a save that cannot tell, or that raised after its pending record, is `unknown` in the trail
      if (next.error === 'CHANGE_OUTCOME_UNKNOWN' || next.error === 'INTERNAL') claim('unknown')
      return failure(next.error, next.details ?? null)
    }
    const answer: Applied = { change_id: claim(next.status, next.change_id), status: next.status, link: null }
    const target = undoPlans.get(planId)
    if (target !== undefined && next.status === 'applied') undone.set(target, answer.change_id)
    return json(200, { data: answer, meta: meta() })
  }

  return {
    respond: respond as unknown as typeof globalThis.fetch,
    propose: (...a) => {
      proposes.push(...a)
    },
    apply: (...a) => {
      applies.push(...a)
    },
    fault: (...a) => {
      faults.push(...a)
    },
    hold() {
      held = new Promise<void>((r) => {
        releaseHeld = r
      })
    },
    release() {
      releaseHeld?.()
      releaseHeld = null
    },
    settle(planId, status) {
      const known = claimed.get(planId)
      if (known === undefined) return
      if (status === 'applied' && known.status !== 'applied') writes += 1
      claimed.set(planId, { ...known, status })
    },
    requests,
    get writes() {
      return writes
    },
  }
}
