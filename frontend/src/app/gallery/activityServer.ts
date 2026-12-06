// An invented server for the Activity page (S0252; INV-23: every change, name, file and amount here is made up): a fetch
// function that answers `changes.list`, `changes.set_aside_damaged` and an empty `accounts.list` as the sidecar does
// (the envelope; `ActivityPage` pages of `limit` rows with keyset-like cursors; the registry's own words for
// `TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED` and `TRAIL_SET_ASIDE_FAILED`), so the gallery's Activity page and the unit
// tests drive the real API layer, the paging adapter and the page with no backend. The list holds `count` changes,
// newest first, cycling through the kinds of row board 1 shows (an agent's change that broke a reconciled balance and is
// not reviewed, a window change, a change that cannot be told, one not saved, an assistant's with a review mark that
// cannot be read), with an outside row below every fifth change. Filters it honours: `kind`, `client`, `reviewed`,
// `flagged` (and any of them drops the outside rows, as the server does); `since`, `until`, `account` and `entry` are
// recorded, not applied. It computes no amount (EP-23): each line's delta is a fixed string.
import { HARNESS_WORKSPACE } from './tableSpecimen'

interface ActivityRead {
  readonly path: 'changes.list' | 'changes.set_aside_damaged' | 'accounts.list'
  readonly query: Readonly<Record<string, string>>
}

export type TrailState = 'ok' | 'damaged' | 'unreadable'

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

/** The registry's words (backend `app.platform.errors.registry`), as the sidecar answers them. */
const ERRORS = {
  TRAIL_UNREADABLE: {
    message: 'Finzytrack could not read its activity list.',
    next_step: 'Try again in a moment. If it keeps happening, copy the diagnostics and report a problem.',
    retryable: true,
  },
  TRAIL_RECORDS_DAMAGED: {
    message: 'Finzytrack cannot show its activity list: a change record in it is damaged.',
    next_step: 'Set aside the damaged change records, then show the list again.',
    retryable: false,
  },
  TRAIL_SET_ASIDE_FAILED: {
    message: 'Finzytrack could not set aside every damaged change record.',
    next_step: 'Try again. If it keeps happening, restart Finzytrack and try again.',
    retryable: true,
  },
} as const

function failure(code: keyof typeof ERRORS): Response {
  const e = ERRORS[code]
  return json(503, {
    error: {
      code,
      class: 'unavailable',
      message: e.message,
      data_safe: true,
      next_step: e.next_step,
      issues: [],
      retryable: e.retryable,
      retry_after_ms: null,
      details: null,
      correlation_id: 'invented-correlation-id',
    },
  })
}

const AGENTS = ['Claude Desktop', 'Budget Helper', 'You']
const SUMMARIES = [
  'Add 3 transactions dated 2026-11-28 to 2026-11-30.',
  'Add 1 transaction dated 2026-12-02 with 2 postings.',
  'Edit 1 transaction dated 2026-11-29.',
  'Add 1 transaction dated 2026-11-30 with 2 postings.',
  'Change the narration of 1 transaction dated 2026-11-27, a long summary that wraps onto a second line on a card.',
]

const LINES = [
  { account: 'Liabilities:Card', commodity: 'EUR', delta: '-100.35', account_kind: null },
  { account: 'Expenses:Food:Groceries', commodity: 'EUR', delta: '96.15', account_kind: null },
  { account: 'Expenses:Food:Coffee', commodity: 'EUR', delta: '4.20', account_kind: null },
]

const party = (kind: 'window' | 'agent' | 'assistant', client: string | null) => ({ kind, client, conversation: null })
const two = (n: number) => String(n).padStart(2, '0')

/** Change `i` (0 the newest) as `changes.list` answers it; agents' changes cycle through `agents`. */
function changeRow(i: number, agents: readonly string[] = AGENTS) {
  const k = i % 5
  const agent = agents[Math.floor(i / 5) % agents.length] ?? 'Claude Desktop'
  const proposer = k === 0 ? party('agent', agent) : k === 4 ? party('assistant', null) : party('window', null)
  const applier = k === 0 && i % 10 === 5 ? party('window', null) : proposer
  const minute = 59 - (i % 60)
  const hour = 23 - (Math.floor(i / 60) % 24)
  const day = 28 - (Math.floor(i / 1440) % 27)
  return {
    id: `c${String(i)}`,
    at: `2026-11-${two(day)}T${two(hour)}:${two(minute)}:00Z`,
    outside: null,
    change: {
      change_id: `c${String(i)}`,
      status: k === 2 ? 'unknown' : k === 3 ? 'not_applied' : 'applied',
      code: k === 3 ? 'LEDGER_EXTERNALLY_CHANGED' : null,
      proposer,
      applier,
      reason: k === 0 ? 'Import my November card statement' : null,
      summary: SUMMARIES[i % SUMMARIES.length] ?? '',
      net_effect: k === 3 ? [] : k === 0 ? LINES : LINES.slice(1, 3),
      net_effect_more: k === 0 ? 2 : 0,
      breaks_reconciled: k === 0 ? 1 : 0,
      entries: 1,
      reviewed: k === 0 ? false : k === 4 ? null : true,
    },
  }
}

function outsideRow(i: number, at: string) {
  return {
    id: `outside-c${String(i)}`,
    at,
    change: null,
    outside: { files: [{ path: 'main.beancount', last_change: `c${String(i + 1)}` }], next_change: `c${String(i)}` },
  }
}

type Row = ReturnType<typeof changeRow> | ReturnType<typeof outsideRow>

export interface ActivityServerOptions {
  /** How many changes the trail holds. */
  count: number
  /** How long each read takes, in ms. */
  delay?: number
  workspace?: string
  /** How many changes have records set aside (null: cannot be told). */
  setAside?: number | null
  state?: TrailState
  /** The names the agents claim, in turn (S0255: hostile names for the Who rule); the list's `clients` then names
   * them all. */
  agents?: readonly string[]
}

export function createActivityServer(options: ActivityServerOptions) {
  const workspace = options.workspace ?? HARNESS_WORKSPACE
  let generation = 1
  let state: TrailState = options.state ?? 'ok'
  let setAside = options.setAside === undefined ? 0 : options.setAside
  let failReads = 0
  let failSetAside = 0
  const reads: ActivityRead[] = []
  const meta = () => ({
    request_id: 'invented-request',
    workspace_id: workspace,
    ledger_version: `${String(generation)}/sha256:${'a'.repeat(64)}`,
    config_version: null,
  })

  function rows(query: Readonly<Record<string, string>>): Row[] {
    const narrowed = ['kind', 'client', 'reviewed', 'flagged', 'account', 'entry'].some((n) => query[n] !== undefined)
    const out: Row[] = []
    for (let i = 0; i < options.count; i++) {
      const r = changeRow(i, options.agents)
      const c = r.change
      const kinds = [c.proposer.kind, c.applier.kind]
      const names = [c.proposer.client, c.applier.client]
      if (query['kind'] !== undefined && !kinds.includes(query['kind'] as never)) continue
      if (query['client'] !== undefined && !names.includes(query['client'])) continue
      if (query['reviewed'] !== undefined && (c.reviewed === true) !== (query['reviewed'] === 'true')) continue
      if (query['flagged'] !== undefined && c.breaks_reconciled > 0 !== (query['flagged'] === 'true')) continue
      out.push(r)
      if (!narrowed && i % 5 === 1 && i + 1 < options.count) out.push(outsideRow(i, r.at))
    }
    return out
  }

  function listAnswer(query: Readonly<Record<string, string>>): Response {
    const all = rows(query)
    const limit = Number(query['limit'] ?? '100')
    const cursor = query['cursor']
    const start = cursor === undefined ? 0 : Number(cursor.split('.')[1] ?? '0')
    const items = all.slice(start, start + limit)
    const end = start + items.length
    const first = cursor === undefined
    return json(200, {
      data: {
        items,
        next_cursor: end < all.length ? `${String(generation)}.${String(end)}` : null,
        prev_cursor: null,
        total: all.length,
        set_aside: setAside,
        clients: first ? (options.agents ?? AGENTS.slice(0, options.count > 10 ? 3 : 1)) : null,
        clients_more: first ? 0 : null,
      },
      meta: meta(),
    })
  }

  function wait(ms: number, signal: AbortSignal): Promise<void> {
    return new Promise((resolve, reject) => {
      if (signal.aborted) {
        reject(new DOMException('The read was aborted.', 'AbortError'))
        return
      }
      const timer = setTimeout(() => {
        resolve()
      }, ms)
      signal.addEventListener(
        'abort',
        () => {
          clearTimeout(timer)
          reject(new DOMException('The read was aborted.', 'AbortError'))
        },
        { once: true },
      )
    })
  }

  async function respond(input: Request): Promise<Response> {
    const url = new URL(input.url)
    const query = Object.fromEntries(url.searchParams.entries())
    const path = url.pathname.endsWith('/changes.set_aside_damaged')
      ? 'changes.set_aside_damaged'
      : url.pathname.endsWith('/accounts.list')
        ? 'accounts.list'
        : 'changes.list'
    reads.push({ path, query })
    await wait(options.delay ?? 0, input.signal)
    if (path === 'accounts.list')
      return json(200, {
        data: { items: [], next_cursor: null, prev_cursor: null, total: 0 },
        meta: meta(),
      })
    if (path === 'changes.set_aside_damaged') {
      if (failSetAside > 0) {
        failSetAside -= 1
        return failure('TRAIL_SET_ASIDE_FAILED')
      }
      const moved = state === 'damaged' ? 2 : 0
      if (state === 'damaged') {
        state = 'ok'
        setAside = (setAside ?? 0) + moved
      }
      return json(200, { data: { moved }, meta: meta() })
    }
    if (failReads > 0) {
      failReads -= 1
      return failure('TRAIL_UNREADABLE')
    }
    if (state === 'damaged') return failure('TRAIL_RECORDS_DAMAGED')
    if (state === 'unreadable') return failure('TRAIL_UNREADABLE')
    return listAnswer(query)
  }

  return {
    /** The server as a `fetch` (the API layer's `ApiOptions.fetch`). */
    respond: respond as unknown as typeof globalThis.fetch,
    reads,
    /** The ledger changes (a newer version on the next answer). */
    changeLedger(): void {
      generation += 1
    },
    /** The trail's state from now on. */
    setState(next: TrailState): void {
      state = next
    },
    /** The next `n` list reads fail `TRAIL_UNREADABLE`. */
    failReads(n = 1): void {
      failReads = n
    },
    /** The next `n` set-asides fail `TRAIL_SET_ASIDE_FAILED`. */
    failSetAside(n = 1): void {
      failSetAside = n
    },
  }
}

export type ActivityServer = ReturnType<typeof createActivityServer>
