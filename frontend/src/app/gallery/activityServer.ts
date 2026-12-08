// An invented server for the Activity page (S0252; INV-23: every change, name, file and amount here is made up): a fetch
// function that answers `changes.list`, `changes.set_aside_damaged` and an empty `accounts.list` as the sidecar does
// (the envelope; `ActivityPage` pages of `limit` rows with keyset-like cursors; the registry's own words for
// `TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED` and `TRAIL_SET_ASIDE_FAILED`), so the gallery's Activity page and the unit
// tests drive the real API layer, the paging adapter and the page with no backend. The list holds `count` changes,
// newest first, cycling through the kinds of row board 1 shows (an agent's change that broke a reconciled balance and is
// not reviewed, a window change, a change that cannot be told, one not saved, an assistant's with a review mark that
// cannot be read), with an outside row below every fifth change. Filters it honours: `kind`, `client`, `reviewed`,
// `flagged` and (S0263) `entry` (and any of them drops the outside rows, as the server does); `since`, `until` and
// `account` are recorded, not applied. It computes no amount (EP-23): each line's delta is a fixed string.
// S0257: it also answers `changes.mark_reviewed` as the sidecar does (S0254: by ids, or by the list's filters at or
// before `through` with `skip_flagged`, default true; a change the window applied counts as marked by rule; a change
// made unmarkable by `refuseMarks` is "not marked"; an id not in the trail is `CHANGE_NOT_FOUND`), keeping the marks
// so the list then says `reviewed: true`; and `changes.get` with each agent change's broken balance
// (`Liabilities:Card`, off by −100.35 EUR), for the band. `flaggedEvery: n` flags only every n-th agent change, so a
// "Not reviewed" list holds agent changes Mark all marks and ones it leaves.
// S0263: `changes.get` answers a whole record (entries added, changed and removed, the net effect, an accepted warning,
// the diff, an undo's `undoes`), as format 2 or, with `format1`, as format 1; `newer` adds a record by a newer
// Finzytrack to the list; `failGets` fails the next record reads.
import { HARNESS_WORKSPACE } from './tableSpecimen'

interface ActivityRead {
  readonly path:
    'changes.list' | 'changes.set_aside_damaged' | 'accounts.list' | 'changes.mark_reviewed' | 'changes.get'
  readonly query: Readonly<Record<string, string>>
  /** A POST's body (`changes.mark_reviewed`). */
  readonly body?: unknown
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
  CHANGE_NOT_FOUND: {
    message: 'This workspace has no record of that change.',
    next_step: 'Open Activity to see the changes it keeps.',
    retryable: false,
  },
} as const

function failure(code: keyof typeof ERRORS): Response {
  const e = ERRORS[code]
  return json(code === 'CHANGE_NOT_FOUND' ? 404 : 503, {
    error: {
      code,
      class: code === 'CHANGE_NOT_FOUND' ? 'not_found' : 'unavailable',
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

/** S0263: the rest of an agent import's net effect on its page (the list row counts them as `net_effect_more`). */
const MORE_LINES = [
  { account: 'Assets:Cash', commodity: 'EUR', delta: '-1.00', account_kind: null },
  { account: 'Expenses:Fees', commodity: 'EUR', delta: '1.00', account_kind: null },
]
/** S0263: the ids of a record by a newer Finzytrack and of one that cannot be read. */
export const NEWER_ID = 'c-newer'
export const UNREADABLE_ID = 'c-unreadable'
/** S0263: a key digest two changes wrote alike (Show in Activity's "several"). */
export const SHARED_ENTRY = 'e'.repeat(64)
/** S0263: the key digest of entry `n` of change `i` (64 hex digits, as the entry filter takes). */
export const entryDigest = (i: number, n: number) =>
  `${String(i).padStart(6, '0')}${String(n).padStart(2, '0')}`.padStart(64, '0')
const DIFF_HUNK = [
  '@@ -412,3 +412,15 @@',
  ' 2026-11-27 * "Bakery" "Bread"',
  '   Expenses:Food:Groceries   3.80 EUR',
  '   Liabilities:Card',
  '+2026-11-28 * "Market Hall" "Weekly shop"',
  '+  Expenses:Food:Groceries   70.00 EUR',
  '+  Liabilities:Card',
  '',
].join('\n')

const posting = (account: string, amount: string | null) => ({ account, amount, commodity: 'EUR' })
const NO_OLD = {
  changed: [] as string[],
  date: null,
  flag: null,
  payee: null,
  narration: null,
  tags: null,
  links: null,
  postings: null,
}
/** The entries change `i` wrote (S0263): an agent's import of three; a window's add of one; an edit of a payee and its
 * amounts (the change that cannot be told); an add that was not saved; an assistant's narration change and a removal.
 * Each entry's key digest is `entryDigest(i, n)`; changes 1 and 6 both hold `SHARED_ENTRY`. */
function recordEntries(i: number, format1: boolean) {
  const base = (n: number, over: Record<string, unknown>) => ({
    change: 'added',
    key_digest: i === 1 || i === 6 ? SHARED_ENTRY : entryDigest(i, n),
    content_hash: null,
    date: '2026-11-28',
    flag: '*',
    payee: 'Market Hall',
    narration: 'Weekly shop',
    tags: [],
    links: [],
    postings: [posting('Expenses:Food:Groceries', '70.00'), posting('Liabilities:Card', '-70.00')],
    old: null,
    ...over,
  })
  const k = i % 5
  if (k === 0)
    return [
      base(0, {}),
      base(1, {
        date: '2026-11-29',
        payee: 'Green Grocer',
        narration: 'Vegetables',
        tags: ['groceries'],
        postings: [posting('Expenses:Food:Groceries', '26.15'), posting('Liabilities:Card', '-26.15')],
      }),
      base(2, {
        date: '2026-11-30',
        payee: 'Coffee Corner',
        narration: 'Latte',
        postings: [posting('Expenses:Food:Coffee', '4.20'), posting('Liabilities:Card', '-4.20')],
      }),
    ]
  if (k === 2 && !format1)
    return [
      base(0, {
        change: 'changed',
        date: '2026-11-29',
        payee: 'Green Grocer',
        narration: 'Vegetables',
        postings: [posting('Expenses:Home:Repairs', '105.00'), posting('Assets:Bank:Checking', '-105.00')],
        old: {
          ...NO_OLD,
          changed: ['payee', 'postings'],
          payee: 'Green Grocr',
          postings: [posting('Expenses:Home:Repairs', '45.00'), posting('Assets:Bank:Checking', '-45.00')],
        },
      }),
    ]
  if (k === 4 && !format1)
    return [
      base(0, {
        change: 'changed',
        narration: 'Weekly shop at the market',
        old: { ...NO_OLD, changed: ['narration'], narration: 'Weekly shop' },
      }),
      base(1, { change: 'removed', date: '2026-11-27', payee: 'Bakery', narration: 'Bread' }),
    ]
  return [base(0, { date: '2026-12-02' })]
}

const party = (kind: 'window' | 'agent' | 'assistant', client: string | null) => ({ kind, client, conversation: null })
const two = (n: number) => String(n).padStart(2, '0')

/** Change `i` (0 the newest) as `changes.list` answers it; agents' changes cycle through `agents`; only every
 * `flaggedEvery`-th agent change breaks a reconciled balance (S0257). */
function changeRow(i: number, agents: readonly string[] = AGENTS, flaggedEvery = 1) {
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
    newer: false,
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
      breaks_reconciled: k === 0 && Math.floor(i / 5) % flaggedEvery === 0 ? 1 : 0,
      entries: 1,
      reviewed: k === 0 ? false : k === 4 ? null : true,
    },
  }
}

function outsideRow(i: number, at: string) {
  return {
    id: `outside-c${String(i)}`,
    at,
    newer: false,
    change: null,
    outside: { files: [{ path: 'main.beancount', last_change: `c${String(i + 1)}` }], next_change: `c${String(i)}` },
  }
}

type Row =
  | ReturnType<typeof changeRow>
  | ReturnType<typeof outsideRow>
  | { id: string; at: string; newer: true; change: null; outside: null }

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
  /** Only every n-th agent change breaks a reconciled balance (S0257; default 1: every one). */
  flaggedEvery?: number
  /** How long a mark takes, in ms (S0257; default `delay`). */
  markDelay?: number
  /** S0263: every record is read as format 1 (no diff, no error texts, no kinds, no old values). */
  format1?: boolean
  /** S0263: the list holds a record by a newer Finzytrack, second from the top. */
  newer?: boolean
}

export function createActivityServer(options: ActivityServerOptions) {
  const workspace = options.workspace ?? HARNESS_WORKSPACE
  let generation = 1
  let state: TrailState = options.state ?? 'ok'
  let setAside = options.setAside === undefined ? 0 : options.setAside
  let failReads = 0
  let failGets = 0
  let failSetAside = 0
  const reads: ActivityRead[] = []
  /** The changes marked reviewed (S0257), and those whose mark cannot be made. */
  const marked = new Set<string>()
  const refused = new Set<string>()
  let markRefusedAll = false
  const rowOf = (i: number) => {
    const r = changeRow(i, options.agents, options.flaggedEvery)
    return marked.has(r.change.change_id) ? { ...r, change: { ...r.change, reviewed: true } } : r
  }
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
      const r = rowOf(i)
      const c = r.change
      const kinds = [c.proposer.kind, c.applier.kind]
      const names = [c.proposer.client, c.applier.client]
      if (query['kind'] !== undefined && !kinds.includes(query['kind'] as never)) continue
      if (query['client'] !== undefined && !names.includes(query['client'])) continue
      if (query['reviewed'] !== undefined && (c.reviewed === true) !== (query['reviewed'] === 'true')) continue
      if (query['flagged'] !== undefined && c.breaks_reconciled > 0 !== (query['flagged'] === 'true')) continue
      // S0263: the entry filter matches the changes whose entries hold that key digest
      const entry = query['entry']
      if (entry !== undefined && !recordEntries(i, options.format1 === true).some((e) => e.key_digest === entry))
        continue
      out.push(r)
      if (options.newer === true && i === 0 && !narrowed && options.count > 1)
        out.push({ id: NEWER_ID, at: r.at, newer: true, change: null, outside: null })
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

  /** `changes.mark_reviewed` (S0254's rules, S0257). */
  function markAnswer(body: Readonly<Record<string, unknown>>): Response {
    const all = Array.from({ length: options.count }, (_, i) => rowOf(i))
    const index = new Map(all.map((r, i) => [r.change.change_id, i]))
    const ids = Array.isArray(body['change_ids']) ? (body['change_ids'] as string[]) : null
    let chosen: (typeof all)[number][]
    let left = 0
    if (ids !== null) {
      if (ids.some((id) => !index.has(id))) return failure('CHANGE_NOT_FOUND')
      chosen = [...new Set(ids)].map((id) => all[index.get(id) ?? 0] as (typeof all)[number])
    } else {
      const through = index.get(String(body['through']))
      if (through === undefined) return failure('CHANGE_NOT_FOUND')
      const q: Record<string, string> = {}
      for (const [k, v] of Object.entries(body))
        if ((typeof v === 'string' || typeof v === 'boolean') && k !== 'through' && k !== 'skip_flagged')
          q[k] = String(v)
      const selected = new Set(rows(q).flatMap((r) => (r.change === null ? [] : [r.change.change_id])))
      const skip = body['skip_flagged'] !== false
      chosen = all.filter((r, i) => i >= through && selected.has(r.change.change_id))
      chosen = chosen.filter((r) => {
        const c = r.change
        const left1 = skip && c.breaks_reconciled > 0 && c.reviewed !== true && c.applier.kind !== 'window'
        if (left1) left += 1
        return !left1
      })
    }
    let done = 0
    let not = 0
    for (const r of chosen) {
      const id = r.change.change_id
      if (r.change.applier.kind !== 'window' && (markRefusedAll || refused.has(id))) not += 1
      else {
        marked.add(id)
        done += 1
      }
    }
    return json(200, { data: { marked: done, not_marked: not, left_flagged: left }, meta: meta() })
  }

  /** `changes.get` (S0257, S0263): the record of change `id` as format 2 holds it (`format1`: as format 1, with no
   * diff, no error texts, no kinds and no old values), with its broken balance when it is flagged; `c-newer` is a
   * record by a newer Finzytrack, `c-unreadable` one that cannot be read. */
  function getAnswer(id: string): Response {
    if (failGets > 0) {
      failGets -= 1
      return failure('TRAIL_UNREADABLE')
    }
    if (id === NEWER_ID)
      return json(200, {
        data: { change_id: id, status: 'unknown', code: null, change: null, newer: true, reviewed: false },
        meta: meta(),
      })
    if (id === UNREADABLE_ID)
      return json(200, {
        // its record cannot be read, so whether the window saved it (reviewed by rule) cannot be told (S0263 R2-F1)
        data: { change_id: id, status: 'applied', code: null, change: null, newer: false, reviewed: null },
        meta: meta(),
      })
    const i = Array.from({ length: options.count }, (_, n) => n).find((n) => `c${String(n)}` === id)
    if (i === undefined) return failure('CHANGE_NOT_FOUND')
    const c = rowOf(i).change
    const f1 = options.format1 === true
    const breaks =
      c.breaks_reconciled > 0
        ? [
            {
              key: 'balance-1',
              account: 'Liabilities:Card',
              account_kind: null,
              date: '2026-12-01',
              commodity: 'EUR',
              expected: '-1240.00',
              actual: '-1340.35',
              off_by: '-100.35',
              sense: f1 ? null : 'owed',
            },
          ]
        : []
    const k = i % 5
    const entries = recordEntries(i, f1)
    return json(200, {
      data: {
        change_id: id,
        status: c.status,
        code: c.code,
        newer: false,
        reviewed: c.reviewed, // S0263 fix round 1: the change's own mark, as the list tells it
        change: {
          at: rowOf(i).at,
          proposer: c.proposer,
          applier: c.applier,
          reason: c.reason,
          summary: c.summary,
          op: 'transactions.add',
          mutator: 'txn.add',
          files: [{ path: 'main.beancount', pre_sha: 'a'.repeat(64), post_sha: 'b'.repeat(64) }],
          entries,
          entries_total: entries.length,
          entries_next: null,
          entries_truncated: null,
          accounts: [],
          net_effect: k === 0 ? [...LINES, ...MORE_LINES] : k === 3 || k === 4 ? [] : LINES.slice(1, 3),
          acknowledged_error_keys: k === 0 ? ['warning-1'] : [],
          acknowledged_errors: f1
            ? null
            : k === 0
              ? [
                  {
                    key: 'warning-1',
                    type: 'BalanceError',
                    message: 'Balance failed for Liabilities:Card',
                    account: 'Liabilities:Card',
                    date: '2026-12-01',
                  },
                ]
              : [],
          breaks_reconciled: breaks,
          diff: f1 ? null : [{ path: 'main.beancount', hunks: [DIFF_HUNK] }],
          diff_truncated: false,
          undoes: f1 ? null : i === 1 ? ['c6'] : [],
          plan_id: 'invented-plan',
          preview_hash: 'invented-hash',
        },
      },
      meta: meta(),
    })
  }

  async function respond(input: Request): Promise<Response> {
    const url = new URL(input.url)
    const query = Object.fromEntries(url.searchParams.entries())
    const path = url.pathname.endsWith('/changes.set_aside_damaged')
      ? 'changes.set_aside_damaged'
      : url.pathname.endsWith('/accounts.list')
        ? 'accounts.list'
        : url.pathname.endsWith('/changes.mark_reviewed')
          ? 'changes.mark_reviewed'
          : url.pathname.endsWith('/changes.get')
            ? 'changes.get'
            : 'changes.list'
    if (path === 'changes.mark_reviewed') {
      const body = (await input.json()) as Readonly<Record<string, unknown>>
      reads.push({ path, query, body })
      await wait(options.markDelay ?? options.delay ?? 0, input.signal)
      if (state === 'damaged') return failure('TRAIL_RECORDS_DAMAGED')
      if (state === 'unreadable') return failure('TRAIL_UNREADABLE')
      return markAnswer(body)
    }
    reads.push({ path, query })
    await wait(options.delay ?? 0, input.signal)
    if (path === 'changes.get') return getAnswer(query['change_id'] ?? '')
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
    /** The next `n` record reads (`changes.get`) fail `TRAIL_UNREADABLE` (S0263). */
    failGets(n = 1): void {
      failGets = n
    },
    /** The next `n` set-asides fail `TRAIL_SET_ASIDE_FAILED`. */
    failSetAside(n = 1): void {
      failSetAside = n
    },
    /** The review marks of these changes (or of every change: 'all') cannot be made: "not marked" (S0257). */
    refuseMarks(ids: readonly string[] | 'all'): void {
      if (ids === 'all') markRefusedAll = true
      else for (const id of ids) refused.add(id)
    },
    /** The changes marked reviewed so far (S0257). */
    marked: (): readonly string[] => [...marked],
  }
}

export type ActivityServer = ReturnType<typeof createActivityServer>
