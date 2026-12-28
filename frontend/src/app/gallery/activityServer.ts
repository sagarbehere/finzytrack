// An invented server for the Activity page (S0252; INV-23: every change, name, file and amount here is made up): a fetch
// function that answers `changes.list`, `changes.set_aside_damaged` and an empty `accounts.list` as the sidecar does
// (the envelope; `ActivityPage` pages of `limit` rows with keyset-like cursors; the registry's own words for
// `TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED` and `TRAIL_SET_ASIDE_FAILED`), so the gallery's Activity page and the unit
// tests drive the real API layer, the paging adapter and the page with no backend. The list holds `count` changes,
// newest first, cycling through the kinds of row board 1 shows (an agent's change that broke a reconciled balance and is
// not reviewed, a window change, a change that cannot be told, one not saved, an assistant's with a review mark that
// cannot be read), with an outside row below every fifth change. Filters it honours: `kind`, `client`, `key`, `reviewed`,
// `flagged` and (S0263) `entry` (and any of them drops the outside rows, as the server does); `since`, `until` and
// `account` are recorded, not applied. It computes no amount (EP-23): each line's delta is a fixed string.
// S0257: it also answers `changes.mark_reviewed` as the sidecar does (S0254: by ids, or by the list's filters at or
// before `through` with `skip_flagged`, default true; a change the window applied counts as marked by rule; a change
// made unmarkable by `refuseMarks` is "not marked"; an id not in the trail is `CHANGE_NOT_FOUND`), keeping the marks
// so the list then says `reviewed: true`; and `changes.get` with each agent change's broken balance
// (`Liabilities:Card`, its ledger 100.35 EUR below the statement), for the band. `flaggedEvery: n` flags only every n-th agent change, so a
// "Not reviewed" list holds agent changes Mark all marks and ones it leaves.
// S0263: `changes.get` answers a whole record (entries added, changed and removed, the net effect, an accepted warning,
// the diff, an undo's `undoes`), as format 2 or, with `format1`, as format 1; `newer` adds a record by a newer
// Finzytrack to the list; `failGets` fails the next record reads.
// S0280 (U2-10): every change row carries the undone rule's fields as the sidecar answers them (S0261: `undone`,
// `undone_by`, `undo_refused`; change 1 is an undo of change 6, so 6 reads undone and 1 `an_undo`; a change not saved
// `not_applied`, one that cannot be told `not_settled`; change 11 reads "cannot tell whether undone"), and it answers
// `changes.propose_undo` (a plan removing what the change added, putting back what it removed; its registry refusal
// by `undo_refused`; a test queues other answers with `proposeUndo`, such as a plan with a warning or
// `CHANGE_TOUCHED_LATER`) and `changes.apply` of such a plan (default `applied`: the change then reads undone and the
// ledger moves on; a test queues refusals and statuses with `applyUndo`; an undo whose outcome is unknown leaves the
// change "cannot tell whether undone", `undone: null` naming the undo, as the sidecar's rule does: S0302, BL-0515).
// S1015: `undoneByAgent` makes a change read undone by an AI's undo, which keeps its flag (S0310, BL-0525: only a
// person's undo clears it); every other undo here is the window's.
// S1027 (the UX red team's UX-18): its records follow the server's shapes: a change that was not saved keeps its plan's
// net effect (the trail records the plan's lines whatever the outcome), a broken balance carries the key of its own
// new error (as `app.ops.proposal` keys it), and every error it answers is the registry's words and the contract's
// class (`tests/unit/app/activityServer.test.ts` holds them to the backend's registry and the generated classes). `addChanges(n)` puts `n` new
// changes in front of the list (the ledger moves on); `version()` is the ledger version its answers name now.
import { isAiApp } from '../../components/app/party'
import { HARNESS_WORKSPACE } from './tableSpecimen'
import { outcomeOf } from './errorOutcome'

interface ActivityRead {
  readonly path:
    | 'changes.list'
    | 'changes.set_aside_damaged'
    | 'accounts.list'
    | 'changes.mark_reviewed'
    | 'changes.get'
    | 'changes.propose_undo'
    | 'changes.apply'
    | 'workspace.version'
  readonly query: Readonly<Record<string, string>>
  /** A POST's body (`changes.mark_reviewed`). */
  readonly body?: unknown
}

export type TrailState = 'ok' | 'damaged' | 'unreadable'

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

/** The registry's words (backend `app.platform.errors.registry`), as the sidecar answers them. */
const ERRORS = {
  CHANGE_NOT_APPLIED: {
    klass: 'conflict',
    message: 'Nothing to undo: this change was not saved.',
    next_step: 'Choose a change that was saved.',
    retryable: false,
  },
  CHANGE_NOT_SETTLED: {
    klass: 'conflict',
    message: 'Finzytrack cannot tell yet whether this change, or a change after it, was saved.',
    next_step: 'Try again in a moment. If it keeps happening, undo the change by hand.',
    retryable: true,
  },
  CHANGE_IS_AN_UNDO: {
    klass: 'conflict',
    message: 'An undo cannot be undone.',
    next_step: 'To get the change back, apply it again.',
    retryable: false,
  },
  CHANGE_ALREADY_UNDONE: {
    klass: 'conflict',
    message: 'Already undone.',
    next_step: 'Nothing more to do. To see the undo, open it in Activity.',
    retryable: false,
  },
  CHANGE_TOUCHED_LATER: {
    klass: 'conflict',
    message: 'A later change edited these transactions.',
    next_step: 'Undo it first.',
    retryable: false,
  },
  CHANGE_TOUCHED_LATER_UNDONE: {
    klass: 'conflict',
    message: 'A later change edited these transactions and was undone since.',
    next_step: 'Undo this change by hand.',
    retryable: false,
  },
  CHANGE_CHANGED_OUTSIDE: {
    klass: 'conflict',
    message: 'This file was changed outside Finzytrack since.',
    next_step: 'Undo it by hand.',
    retryable: false,
  },
  PREVIEW_STALE: {
    klass: 'conflict',
    message: 'This preview is out of date, so Finzytrack did not save the change.',
    next_step: 'Preview the change again.',
    retryable: false,
  },
  // the stale codes an apply of an undo's plan may answer (S1027, UX-18; `applyOutcome`'s STALE)
  LEDGER_EXTERNALLY_CHANGED: {
    klass: 'conflict',
    message: 'Your ledger changed after this preview, so Finzytrack did not save your change.',
    next_step: 'Review it again.',
    retryable: false,
  },
  PLAN_EXPIRED: {
    klass: 'not_found',
    message: 'This preview is no longer available, so Finzytrack did not save the change this time.',
    next_step: 'Preview the change again.',
    retryable: false,
  },
  PLAN_UNKNOWN: {
    klass: 'not_found',
    message: 'Finzytrack does not know this preview, so it did not save the change this time.',
    next_step: 'Check your ledger first: an earlier confirm may have saved this change.',
    retryable: false,
  },
  CHANGE_OUTCOME_UNKNOWN: {
    klass: 'unavailable',
    message: 'The ledger engine stopped before it finished, so Finzytrack does not know yet whether it was done.',
    next_step: 'Check your files before you try again: trying again could do it twice.',
    retryable: false,
  },
  INTERNAL: {
    klass: 'internal',
    message: 'Something went wrong inside Finzytrack.',
    next_step: 'Copy the diagnostics and report a problem.',
    retryable: false,
  },
  TRAIL_UNAVAILABLE: {
    klass: 'unavailable',
    message: 'Finzytrack could not record this change in its activity list, so it did not save it.',
    next_step:
      'Preview the change again. If it keeps happening, check that your disk has free space, or copy the diagnostics and report a problem.',
    retryable: false,
  },
  TRAIL_UNREADABLE: {
    klass: 'unavailable',
    message: 'Finzytrack could not read its activity list.',
    next_step: 'Try again in a moment. If it keeps happening, copy the diagnostics and report a problem.',
    retryable: true,
  },
  TRAIL_RECORDS_DAMAGED: {
    klass: 'unavailable',
    message: 'Finzytrack cannot show its activity list: a change record in it is damaged.',
    next_step: 'Set aside the damaged change records, then show the list again.',
    retryable: false,
  },
  TRAIL_SET_ASIDE_FAILED: {
    klass: 'unavailable',
    message: 'Finzytrack could not set aside every damaged change record.',
    next_step: 'Try again. If it keeps happening, restart Finzytrack and try again.',
    retryable: true,
  },
  CHANGE_NOT_FOUND: {
    klass: 'not_found',
    message: 'This workspace has no record of that change.',
    next_step: "Check the change's id and the workspace it was made in.",
    retryable: false,
  },
} as const

type ActivityErrorCode = keyof typeof ERRORS
/** The errors this server answers, with the registry's words (S1027: a test holds them to the backend's registry). */
export const ACTIVITY_ERRORS: Readonly<
  Record<
    ActivityErrorCode,
    { readonly klass: string; readonly message: string; readonly next_step: string; readonly retryable: boolean }
  >
> = ERRORS

/** The registry's words for the codes this server records (S0300; the backend's registry is the source). */
const REASONS: Readonly<Record<string, string>> = {
  LEDGER_EXTERNALLY_CHANGED: 'Your ledger changed after this preview, so Finzytrack did not save your change.',
}

/** The HTTP status of each error class (ARCHITECTURE.md §6.1, as the sidecar answers them). */
const STATUS: Readonly<Record<string, number>> = {
  contract_refused: 422,
  validation: 422,
  forbidden: 403,
  not_found: 404,
  conflict: 409,
  unavailable: 503,
  internal: 500,
}

function failure(code: ActivityErrorCode, details: unknown = null): Response {
  const e = ERRORS[code]
  // the contract's class of the code (S1027, UX-18; the test holds it to the generated classes)
  const klass: string = e.klass
  const status = STATUS[klass] ?? 500
  return json(status, {
    error: {
      code,
      class: klass,
      message: e.message,
      data_safe: code !== 'CHANGE_OUTCOME_UNKNOWN',
      next_step: e.next_step,
      issues: [],
      retryable: e.retryable,
      retry_after_ms: null,
      details,
      correlation_id: 'invented-correlation-id',
      outcome: outcomeOf(code), // S1052: the server's outcome for the code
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

/** S1027 (UX-18): the plan's lines of the add that was not saved (the trail keeps them whatever the outcome). */
const ADD_LINES = [
  { account: 'Liabilities:Card', commodity: 'EUR', delta: '-70.00', account_kind: null },
  { account: 'Expenses:Food:Groceries', commodity: 'EUR', delta: '70.00', account_kind: null },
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

/** An invented AI app's key id (S1006: an app is its key; the gallery gives each name one, 11 base64url characters). */
export function agentKey(name: string): string {
  let h = 7
  for (const ch of name) h = (h * 31 + (ch.codePointAt(0) ?? 0)) % 2147483647
  return `k${h.toString(36)}`.padEnd(11, '0').slice(0, 11)
}
const party = (kind: 'window' | 'agent' | 'assistant', client: string | null, keyless = false) => ({
  kind,
  client,
  conversation: null,
  key: isAiApp({ kind }) && !keyless ? agentKey(client ?? '') : null,
})
const two = (n: number) => String(n).padStart(2, '0')

type Refused = 'not_applied' | 'not_settled' | 'newer' | 'an_undo' | 'undone' | 'cannot_tell'

/** The undone rule's fields of change `i` (S0280): change 1 is an undo of change 6; change 11 cannot be told;
 * `undone` holds the undos the server applied since (change id → the undo's id), `maybe` those whose outcome is
 * unknown (S0302, BL-0515: the sidecar's rule then answers "cannot tell", `undone: null`, naming the undo). */
function undoFields(
  i: number,
  status: string,
  undone: ReadonlyMap<string, string>,
  maybe: ReadonlyMap<string, string> = new Map(),
): { undone: boolean | null; undone_by: string | null; undo_refused: Refused | null } {
  const by = undone.get(`c${String(i)}`) ?? (i === 6 ? 'c1' : null)
  if (status === 'not_applied') return { undone: false, undone_by: null, undo_refused: 'not_applied' }
  if (status !== 'applied') return { undone: false, undone_by: null, undo_refused: 'not_settled' }
  if (i === 1) return { undone: false, undone_by: null, undo_refused: 'an_undo' }
  if (by !== null) return { undone: true, undone_by: by, undo_refused: 'undone' }
  const unsure = maybe.get(`c${String(i)}`)
  if (unsure !== undefined) return { undone: null, undone_by: unsure, undo_refused: 'cannot_tell' }
  if (i === 11) return { undone: null, undone_by: null, undo_refused: 'cannot_tell' }
  return { undone: false, undone_by: null, undo_refused: null }
}

/** The server's "breaks a reconciled balance" (`activity.flagged_of`, S0288): the plan breaks one and the change
 * was saved or cannot be told; a change not saved broke nothing; one a person undid is not flagged (S0301, BL-0505:
 * its undo put the balance back), while one that cannot tell whether it is undone keeps its flag, and so does one an
 * AI undid (S0310, BL-0525, owner: "Only a person's undo"; S1015: `undoneByAgent`, the undos in `byAgent`). Every
 * other undo here is the window's (a person's). */
function flaggedOf(
  c: { status: string; breaks_reconciled: number | null; undone: boolean | null; undone_by: string | null },
  byAgent: ReadonlySet<string>,
): boolean {
  const byPerson = c.undone === true && !(c.undone_by !== null && byAgent.has(c.undone_by))
  return (c.breaks_reconciled ?? 0) > 0 && c.status !== 'not_applied' && !byPerson
}

/** Change `i` (0 the newest) as `changes.list` answers it; agents' changes cycle through `agents`; only every
 * `flaggedEvery`-th agent change breaks a reconciled balance (S0257). */
function changeRow(
  i: number,
  agents: readonly string[] = AGENTS,
  flaggedEvery = 1,
  undone: ReadonlyMap<string, string> = new Map(),
  maybe: ReadonlyMap<string, string> = new Map(),
  keyless = false,
) {
  const k = i % 5
  const agent = agents[Math.floor(i / 5) % agents.length] ?? 'Claude Desktop'
  const proposer = k === 0 ? party('agent', agent, keyless) : k === 4 ? party('assistant', null) : party('window', null)
  const applier = k === 0 && i % 10 === 5 ? party('window', null) : proposer
  const status = k === 2 ? 'unknown' : k === 3 ? 'not_applied' : 'applied'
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
      status,
      code: k === 3 ? 'LEDGER_EXTERNALLY_CHANGED' : null,
      proposer,
      applier,
      reason: k === 0 ? 'Import my November card statement' : null,
      summary: SUMMARIES[i % SUMMARIES.length] ?? '',
      net_effect: k === 3 ? ADD_LINES : k === 0 ? LINES : LINES.slice(1, 3),
      net_effect_more: k === 0 ? 2 : 0,
      breaks_reconciled: k === 0 && Math.floor(i / 5) % flaggedEvery === 0 ? 1 : 0,
      entries: 1,
      reviewed: k === 0 ? false : k === 4 ? null : true,
      ...undoFields(i, status, undone, maybe),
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
  /** S1006: the agents' changes were recorded before keys (format 1-2): their parties hold no key. */
  keyless?: boolean
}

/** S0280: an answer of `changes.propose_undo` a test queues: a plan (`warn`: it breaks the card's reconciled balance)
 * or a refusal with its details. */
export type UndoProposeAnswer =
  | { plan: 'plain' | 'warn' | 'unlisted' }
  | { error: ActivityErrorCode; details?: unknown }
  /** S0280 fix round 1: the connection is lost before an answer (nothing proposed). */
  | { network: true }
/** S0280: an answer of `changes.apply` of an undo's plan a test queues. */
export type UndoApplyAnswer =
  | { status: 'applied' | 'not_applied' | 'unknown' }
  | { error: ActivityErrorCode }
  /** S0280 fix round 1: the connection is lost (`saved`: after the undo was saved). */
  | { network: true; saved?: boolean }

/** The undo's net effect: the change's lines, signs turned (fixed strings, EP-23: nothing computed). */
const UNDO_LINES = [
  { account: 'Liabilities:Card', commodity: 'EUR', delta: '100.35' },
  { account: 'Expenses:Food:Groceries', commodity: 'EUR', delta: '-96.15' },
  { account: 'Expenses:Food:Coffee', commodity: 'EUR', delta: '-4.20' },
]
const TURNED: Readonly<Record<string, string>> = { added: 'removed', removed: 'added', changed: 'changed' }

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
  /** S0280: the undos applied (change id → undo id), the plans proposed and the answers a test queued. */
  const undone = new Map<string, string>()
  /** S0302 (BL-0515): the undos whose outcome is unknown (change id → undo id): the change cannot tell. */
  const maybeUndone = new Map<string, string>()
  /** S1015: the undos an AI applied (undo ids): the change they undid keeps its flag. */
  const agentUndos = new Set<string>()
  const undoPlans = new Map<string, { target: string; hash: string; status: string | null; undoId: string }>()
  const undoProposes: UndoProposeAnswer[] = []
  const undoApplies: UndoApplyAnswer[] = []
  let undoSerial = 0
  /** S0280 fix round 1: changes whose own outcome a test makes unknown (`not_settled`). */
  const unsettled = new Set<string>()
  /** S1027 (BL-1067): how many new changes `addChanges` put in front: `n1` (the oldest of them) to `n<added>`. */
  let added = 0
  /** New change `j`: a window's saved add (change 16's shape), a minute after the one before it, newer than every
   * change the list held at first. Its record is not served (`changes.get` answers `CHANGE_NOT_FOUND`). */
  const newRow = (j: number) => {
    const made = changeRow(16, options.agents, options.flaggedEvery, undone, maybeUndone, options.keyless === true)
    const id = `n${String(j)}`
    return { ...made, id, at: `2026-11-29T00:${two(j % 60)}:00Z`, change: { ...made.change, change_id: id } }
  }
  const rowOf = (i: number) => {
    const made = changeRow(i, options.agents, options.flaggedEvery, undone, maybeUndone, options.keyless === true)
    const r = unsettled.has(made.change.change_id)
      ? {
          ...made,
          change: {
            ...made.change,
            status: 'unknown',
            undone: false,
            undone_by: null,
            undo_refused: 'not_settled' as const,
          },
        }
      : made
    return marked.has(r.change.change_id) ? { ...r, change: { ...r.change, reviewed: true } } : r
  }
  const meta = () => ({
    request_id: 'invented-request',
    workspace_id: workspace,
    ledger_version: `${String(generation)}/sha256:${'a'.repeat(64)}`,
    config_version: null,
  })

  function rows(query: Readonly<Record<string, string>>): Row[] {
    const narrowed = ['kind', 'client', 'key', 'reviewed', 'flagged', 'account', 'entry'].some(
      (n) => query[n] !== undefined,
    )
    const out: Row[] = []
    for (let j = added; j >= 1; j--) {
      const r = newRow(j)
      const c = r.change
      const kinds = [c.proposer.kind, c.applier.kind]
      if (query['kind'] !== undefined && !kinds.includes(query['kind'] as never)) continue
      if (query['reviewed'] !== undefined && (c.reviewed === true) !== (query['reviewed'] === 'true')) continue
      if (['client', 'key', 'entry'].some((n) => query[n] !== undefined)) continue
      if (query['flagged'] === 'true') continue
      out.push(r)
    }
    for (let i = 0; i < options.count; i++) {
      const r = rowOf(i)
      const c = r.change
      const kinds = [c.proposer.kind, c.applier.kind]
      const names = [c.proposer.client, c.applier.client]
      if (query['kind'] !== undefined && !kinds.includes(query['kind'] as never)) continue
      if (query['client'] !== undefined && !names.includes(query['client'])) continue
      if (query['key'] !== undefined && ![c.proposer.key, c.applier.key].includes(query['key'])) continue
      if (query['reviewed'] !== undefined && (c.reviewed === true) !== (query['reviewed'] === 'true')) continue
      if (query['flagged'] !== undefined && flaggedOf(c, agentUndos) !== (query['flagged'] === 'true')) continue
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
        // S0310 (BL-0445): the changes among the rows (a newer record is one, an outside row is not)
        total_changes: all.filter((r) => r.outside === null).length,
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
        const left1 = skip && flaggedOf(c, agentUndos) && c.reviewed !== true && c.applier.kind !== 'window'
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

  /** `changes.propose_undo` (S0280): the queued answer, else the registry's refusal by `undo_refused`, else a plan. */
  function proposeUndoAnswer(id: string): Response {
    const queued = undoProposes.shift()
    if (queued !== undefined && 'network' in queued) throw new TypeError('Failed to fetch')
    if (queued !== undefined && 'error' in queued) return failure(queued.error, queued.details ?? null)
    const i = Array.from({ length: options.count }, (_, n) => n).find((n) => `c${String(n)}` === id)
    if (i === undefined) return failure('CHANGE_NOT_FOUND')
    const row = rowOf(i)
    const c = row.change
    if (queued === undefined && c.undo_refused !== null) {
      const code: ActivityErrorCode =
        c.undo_refused === 'not_applied'
          ? 'CHANGE_NOT_APPLIED'
          : c.undo_refused === 'an_undo'
            ? 'CHANGE_IS_AN_UNDO'
            : c.undo_refused === 'undone'
              ? 'CHANGE_ALREADY_UNDONE'
              : 'CHANGE_NOT_SETTLED'
      return failure(code, code === 'CHANGE_ALREADY_UNDONE' ? { undone_by: c.undone_by } : null)
    }
    undoSerial += 1
    const planId = `undo-plan-${String(undoSerial)}`
    const hash = `undo-hash-${String(undoSerial)}`
    undoPlans.set(planId, { target: id, hash, status: null, undoId: `u${String(undoSerial)}` })
    const kind = queued?.plan ?? 'plain'
    const warn = kind === 'warn'
    const breaks = warn
      ? [
          {
            key: 'err-undo-balance',
            account: 'Liabilities:Card',
            date: '2026-12-01',
            commodity: 'EUR',
            expected: '-1240.00',
            actual: '-1139.65',
            off_by: '100.35',
          },
        ]
      : []
    const entries =
      kind === 'unlisted'
        ? null
        : recordEntries(i, false).map((e) => ({ ...e, change: TURNED[e.change] ?? e.change, old: null }))
    return json(200, {
      data: {
        plan_id: planId,
        preview_hash: hash,
        summary: `Undo of “${c.summary}”`,
        net_effect: UNDO_LINES,
        entries,
        diff: [{ path: 'main.beancount', hunks: [DIFF_HUNK.replaceAll('\n+', '\n-')] }],
        new_errors: warn
          ? [
              {
                key: 'err-undo-balance',
                type: 'BalanceError',
                message: 'Balance failed for Liabilities:Card',
                account: 'Liabilities:Card',
                date: '2026-12-01',
              },
            ]
          : [],
        ack_required: warn,
        breaks_reconciled: breaks,
        warnings: [],
        expires_at: '2026-12-02T15:00:00Z',
        undoing: { change_id: id, at: row.at, proposer: c.proposer, applier: c.applier, summary: c.summary },
      },
      meta: meta(),
    })
  }

  /** `changes.apply` of an undo's plan (S0280): a repeat of a plan answers its status; a queued answer, else
   * `applied`, which makes the change read undone and moves the ledger on. */
  function applyUndoAnswer(body: Readonly<Record<string, unknown>>): Response {
    const plan = undoPlans.get(String(body['plan_id']))
    if (plan === undefined) return failure('PREVIEW_STALE')
    if (plan.hash !== body['preview_hash']) return failure('PREVIEW_STALE')
    if (plan.status !== null)
      return json(200, { data: { change_id: plan.undoId, status: plan.status, link: null }, meta: meta() })
    const next = undoApplies.shift() ?? { status: 'applied' as const }
    if ('network' in next) {
      if (next.saved === true) {
        plan.status = 'applied'
        undone.set(plan.target, plan.undoId)
        generation += 1
      }
      throw new TypeError('Failed to fetch')
    }
    if ('error' in next) {
      if (next.error === 'CHANGE_OUTCOME_UNKNOWN' || next.error === 'INTERNAL') {
        plan.status = 'unknown'
        maybeUndone.set(plan.target, plan.undoId)
      }
      return failure(next.error)
    }
    plan.status = next.status
    if (next.status === 'unknown') maybeUndone.set(plan.target, plan.undoId)
    if (next.status === 'applied') {
      undone.set(plan.target, plan.undoId)
      generation += 1
    }
    return json(200, { data: { change_id: plan.undoId, status: next.status, link: null }, meta: meta() })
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
        data: {
          change_id: id,
          status: 'unknown',
          code: null,
          reason: null,
          change: null,
          newer: true,
          reviewed: false,
        },
        meta: meta(),
      })
    if (id === UNREADABLE_ID)
      return json(200, {
        // its record cannot be read, so whether the window saved it (reviewed by rule) cannot be told (S0263 R2-F1)
        data: {
          change_id: id,
          status: 'applied',
          code: null,
          reason: null,
          change: null,
          newer: false,
          reviewed: null,
        },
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
              // the key of the break's own new error (`app.ops.proposal`), the accepted warning below
              key: 'warning-1',
              account: 'Liabilities:Card',
              account_kind: null,
              date: '2026-12-01',
              commodity: 'EUR',
              expected: '-1240.00',
              actual: '-1340.35',
              off_by: '-100.35',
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
        // S0300 (BL-0463): the registry's words for the code (the sidecar's `spec_for(code).message`)
        reason: c.code === null ? null : (REASONS[c.code] ?? null),
        newer: false,
        reviewed: c.reviewed, // S0263 fix round 1: the change's own mark, as the list tells it
        undone: c.undone,
        undone_by: c.undone_by,
        undo_refused: c.undo_refused,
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
          net_effect: k === 0 ? [...LINES, ...MORE_LINES] : k === 3 ? ADD_LINES : k === 4 ? [] : LINES.slice(1, 3),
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
          : url.pathname.endsWith('/workspace.version')
            ? 'workspace.version'
            : url.pathname.endsWith('/changes.propose_undo')
              ? 'changes.propose_undo'
              : url.pathname.endsWith('/changes.apply')
                ? 'changes.apply'
                : url.pathname.endsWith('/changes.get')
                  ? 'changes.get'
                  : 'changes.list'
    if (path === 'changes.propose_undo' || path === 'changes.apply') {
      const body = (await input.json()) as Readonly<Record<string, unknown>>
      reads.push({ path, query, body })
      await wait(options.delay ?? 0, input.signal)
      return path === 'changes.apply' ? applyUndoAnswer(body) : proposeUndoAnswer(String(body['change_id']))
    }
    if (path === 'changes.set_aside_damaged') {
      reads.push({ path, query, body: (await input.json()) as Readonly<Record<string, unknown>> })
      await wait(options.delay ?? 0, input.signal)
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
    // S0280: the ledger's version now (the window asks after a write)
    if (path === 'workspace.version')
      return json(200, { data: { ledger_version: meta().ledger_version }, meta: meta() })
    if (path === 'accounts.list')
      return json(200, {
        data: { items: [], next_cursor: null, prev_cursor: null, total: 0 },
        meta: meta(),
      })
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
    /** S1027 (BL-1067): `n` new changes are saved, newest first in front of the list; the ledger moves on. */
    addChanges(n = 1): void {
      added += n
      generation += 1
    },
    /** S1027: the ledger version this server's answers name now. */
    version: (): string => meta().ledger_version,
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
    /** S0280: the next `changes.propose_undo` answers. */
    proposeUndo(...answers: UndoProposeAnswer[]): void {
      undoProposes.push(...answers)
    },
    /** S0280: the next `changes.apply` answers for an undo's plan. */
    applyUndo(...answers: UndoApplyAnswer[]): void {
      undoApplies.push(...answers)
    },
    /** S0280 fix round 1: change `id`'s own outcome reads unknown from now on (Undo `not_settled`). */
    unsettle(id: string): void {
      unsettled.add(id)
    },
    /** S1015: change `id` reads undone by an AI's undo from now on (its flag stays: only a person's undo clears it). */
    undoneByAgent(id: string): void {
      undoSerial += 1
      const undoId = `u${String(undoSerial)}`
      undone.set(id, undoId)
      agentUndos.add(undoId)
    },
    /** S0280: the changes undone so far (change id → undo id). */
    undone: (): ReadonlyMap<string, string> => new Map(undone),
    /** The changes marked reviewed so far (S0257). */
    marked: (): readonly string[] => [...marked],
  }
}

export type ActivityServer = ReturnType<typeof createActivityServer>
