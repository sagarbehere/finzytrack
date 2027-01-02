// The Transactions draft, as the window holds it (S1059, A-transactions TS17; B.2.3 "The model"). Pure (INV-12): every
// function takes a draft and gives a new one, or says why not.
// - **A step** is one user act: a label ("Fill account · 12 txns"), a scope, an action and whether it reached rows off
//   screen when it was made (B.1.10 fact 2). Its types are the contract's (`StepInput`, S1012), so what the encoder
//   sends is the step itself (`encode.ts`). A hand step names its rows as `{id, content_hash, key_digest}`: the pair
//   locates the row (BL-0059), the key digest is the entry the user saw, the step's **base** (R2-T1). A row is
//   matched by that pair only, never by its place on screen or its content (I1 in the journal).
// - **`drop_mine` and `rebase`** (R2-D38, Q5) are steps too, so ⌘Z takes them back. `drop_mine` takes this draft's hand
//   steps made before it off the named rows; never a scope step, so an exclusion from "all matching" stays (dropping
//   it would apply the bulk change to that row). `rebase` moves the hand steps made before it, and the exclusions of
//   scope steps, onto the row's new version (its new key digest). A step that names a posting by its place is moved
//   only when the written postings of the version it was made on and of the new one are equal place by place: then
//   place i is the posting the user edited, as a stated fact; otherwise the row's rebase is refused whole (I5).
// - **Changed elsewhere** (Δ11): a row the list brings with another key digest than a hand step's base. A row the list
//   no longer brings proves nothing (it may only be off the loaded pages), so nothing is marked or dropped for it; the
//   server refuses a save on it (`TARGET_CHANGED`) and the user drops or undoes (I3).
// - **Undo of a step** (Δ4): the last step always; an earlier one only when no later step touches the same row and
//   field. A scope step's rows are not known here (TS22's marks), so it touches every row on its fields.
// - **Bounds** (INV-10): the draft holds its steps and the blocks the hand steps were made on (O(edits)), never the
//   list's pages. The effective steps and their per-row index are built once per draft (memoised on the draft object),
//   so a row's view costs O(steps on it + scope steps).
import type {
  AllScope,
  HeldTarget,
  StepAction,
  TargetsScope,
  TransactionItem,
  TransactionPosting,
} from '../../../api/schemas'
import { blockId } from '../view'

/** A row's reference as one string, `blockId`'s: `id` and `content_hash`. */
export type RowKey = string

/** The rows a `drop_mine` or `rebase` names; a rebase gives each row's new key digest. */
interface DropMine {
  readonly kind: 'drop_mine'
  readonly targets: readonly HeldTarget[]
}
interface Rebase {
  readonly kind: 'rebase'
  readonly targets: readonly HeldTarget[]
}
export type DraftAction = StepAction | DropMine | Rebase
export type HandAction = Exclude<StepAction, { kind: 'add' }>
export type AddAction = Extract<StepAction, { kind: 'add' }>

export interface DraftStep {
  readonly id: string
  readonly label: string
  /** The rows (`targets` or `all`); null for an add, a `drop_mine` and a `rebase` (their rows are in the action). */
  readonly scope: TargetsScope | AllScope | null
  readonly action: DraftAction
  readonly reachedOffScreen: boolean
}

export interface Draft {
  readonly steps: readonly DraftStep[]
  /** The blocks hand steps were made on, by `baseKey` (the row and its key digest): TS20's three values, and a draft row
   * drawn from its base when it is off the held pages (P12). */
  readonly bases: ReadonlyMap<string, TransactionItem>
}

export const EMPTY_DRAFT: Draft = { steps: [], bases: new Map() }

export type Made = { readonly ok: true; readonly draft: Draft } | { readonly ok: false; readonly why: string }

export const NOT_EDITABLE = 'This transaction is made by a plugin, not written in a file, so it cannot be edited here.'
export const NO_ROWS = 'Pick at least one transaction.'
export const ROW_TWICE = 'A transaction is named twice in one step.'
export const ID_TAKEN = 'A step with this id is already in the draft.'
export const LATER_STEP = 'A later step changed these cells. Undo it first.'
export const NO_STEP = 'This step is not in the draft.'
export const NOTHING_TO_DROP = 'You have no edits on these transactions.'
export const NOTHING_TO_APPLY = 'Your edits on these transactions are already on their current version.'
export const LINE_CHANGED = 'A line of this transaction changed elsewhere. Drop your edit and make it again.'
export const TWINS =
  'Two transactions in the ledger have the same reference, so an edit cannot tell them apart. Edit the file to make them differ.'
export const NO_BASE = 'The version you edited is no longer known here. Drop your edit and make it again.'

export function rowKey(t: { readonly id: string; readonly content_hash: string }): RowKey {
  return blockId(t as TransactionItem)
}

function baseKey(t: HeldTarget): string {
  return `${rowKey(t)}\u0000${t.key_digest}`
}

/** A block as a step's target, or null when no file holds it (no key digest: a plugin's entry; I9). */
export function heldTarget(block: TransactionItem): HeldTarget | null {
  if (block.key_digest === null || block.key_digest === '') return null
  return { id: block.id, content_hash: block.content_hash, key_digest: block.key_digest }
}

function withStep(draft: Draft, step: DraftStep, bases: readonly TransactionItem[] = []): Made {
  if (draft.steps.some((s) => s.id === step.id)) return { ok: false, why: ID_TAKEN }
  let held = draft.bases
  if (bases.length > 0) {
    const next = new Map(draft.bases)
    for (const b of bases) {
      const t = heldTarget(b)
      if (t !== null) next.set(baseKey(t), b)
    }
    held = next
  }
  return { ok: true, draft: { steps: [...draft.steps, step], bases: held } }
}

/** The references that name two or more rows among `blocks` (two entries with the same `(id, content_hash)`, BL-0059;
 * the server's `TARGET_AMBIGUOUS`). The page builds it from the rows it holds and passes it as `ambiguous`. */
export function twinKeys(blocks: readonly TransactionItem[]): ReadonlySet<RowKey> {
  const digests = new Map<RowKey, string | null>()
  const twins = new Set<RowKey>()
  for (const b of blocks) {
    const k = blockId(b)
    if (!digests.has(k)) digests.set(k, b.key_digest)
    else if (digests.get(k) !== b.key_digest || b.key_digest === null) twins.add(k)
  }
  return twins
}

function targetsOf(
  blocks: readonly TransactionItem[],
  ambiguous: (key: RowKey) => boolean,
): readonly HeldTarget[] | string {
  if (blocks.length === 0) return NO_ROWS
  const seen = new Set<RowKey>()
  const out: HeldTarget[] = []
  for (const b of blocks) {
    const t = heldTarget(b)
    if (t === null) return NOT_EDITABLE
    const k = rowKey(t)
    if (ambiguous(k)) return TWINS
    if (seen.has(k)) return ROW_TWICE
    seen.add(k)
    out.push(t)
  }
  return out
}

/** A hand step on `blocks` (the rows the user picked, as the list gave them). `onScreen` says whether a row is loaded
 * now: a step that names a row not loaded reached rows off screen (B.1.10 fact 2). */
export function addHandStep(
  draft: Draft,
  made: {
    readonly id: string
    readonly label: string
    readonly blocks: readonly TransactionItem[]
    readonly action: HandAction
    readonly onScreen: (key: RowKey) => boolean
    /** Whether the reference names two rows (`twinKeys` over the rows the page holds): such a row takes no step. */
    readonly ambiguous: (key: RowKey) => boolean
  },
): Made {
  const targets = targetsOf(made.blocks, made.ambiguous)
  if (typeof targets === 'string') return { ok: false, why: targets }
  const step: DraftStep = {
    id: made.id,
    label: made.label,
    scope: { kind: 'targets', targets: targets.map((t) => ({ ...t })) },
    action: made.action,
    reachedOffScreen: targets.some((t) => !made.onScreen(rowKey(t))),
  }
  return withStep(draft, step, made.blocks)
}

/** A step on every row matching the filters but the excluded ones ("Select all N matching", S.7; R2-T5): it always
 * reaches rows off screen. */
export function addScopeStep(
  draft: Draft,
  made: { readonly id: string; readonly label: string; readonly scope: AllScope; readonly action: HandAction },
): Made {
  const step: DraftStep = {
    id: made.id,
    label: made.label,
    scope: made.scope,
    action: made.action,
    reachedOffScreen: true,
  }
  return withStep(draft, step)
}

/** A new transaction (⌥N; `add`). */
export function addNew(
  draft: Draft,
  made: { readonly id: string; readonly label: string; readonly action: AddAction },
): Made {
  return withStep(draft, { id: made.id, label: made.label, scope: null, action: made.action, reachedOffScreen: false })
}

// -- the effective steps ------------------------------------------------------------------------------------------------

/** A step as the later `drop_mine` and `rebase` steps leave it: its hand targets less the dropped ones, each with the
 * key digest the last later rebase gave it, and a scope step's exclusions rebased. */
export interface Effective {
  readonly step: DraftStep
  readonly index: number
  /** The hand targets left (empty: every row was dropped); null for a scope step or an add. */
  readonly targets: readonly HeldTarget[] | null
  /** A scope step's exclusions with their rebased key digests; null otherwise. */
  readonly excluded: readonly HeldTarget[] | null
  /** The same targets and exclusions by row, so a row's lookups never scan a step's whole list (B.2.3's cost). */
  readonly targetOf: ReadonlyMap<RowKey, HeldTarget>
  readonly excludedOf: ReadonlyMap<RowKey, HeldTarget>
}

function byKey(ts: readonly HeldTarget[] | null): ReadonlyMap<RowKey, HeldTarget> {
  const m = new Map<RowKey, HeldTarget>()
  for (const t of ts ?? []) m.set(rowKey(t), t)
  return m
}

function effective(
  step: DraftStep,
  i: number,
  targets: readonly HeldTarget[] | null,
  excluded: readonly HeldTarget[] | null,
): Effective {
  return { step, index: i, targets, excluded, targetOf: byKey(targets), excludedOf: byKey(excluded) }
}

interface Index {
  /** Every step but `drop_mine` and `rebase`, in order. */
  readonly steps: readonly Effective[]
  /** The hand steps on each row that still name it, in order. */
  readonly byRow: ReadonlyMap<RowKey, readonly Effective[]>
  /** The scope ("all matching") steps, in order. */
  readonly scoped: readonly Effective[]
}

const indexes = new WeakMap<Draft, Index>()

function index(draft: Draft): Index {
  const kept = indexes.get(draft)
  if (kept !== undefined) return kept
  // Walk back from the last step: a row is dropped for a step when a drop_mine on it comes later; its digest is the
  // one the first rebase after the step gives (the latest seen walking back) unless a drop comes later.
  const dropped = new Set<RowKey>()
  const rebased = new Map<RowKey, string>()
  const out: Effective[] = []
  for (let i = draft.steps.length - 1; i >= 0; i--) {
    const step = draft.steps[i] as DraftStep
    const a = step.action
    if (a.kind === 'drop_mine') {
      for (const t of a.targets) dropped.add(rowKey(t))
      continue
    }
    if (a.kind === 'rebase') {
      // walking back, the first rebase seen is the latest: an earlier one never overrides it
      for (const t of a.targets) if (!rebased.has(rowKey(t))) rebased.set(rowKey(t), t.key_digest)
      continue
    }
    const moved = (t: HeldTarget): HeldTarget => {
      const digest = rebased.get(rowKey(t))
      return digest === undefined ? t : { ...t, key_digest: digest }
    }
    const scope = step.scope
    if (scope?.kind === 'targets') {
      const targets = scope.targets.filter((t) => !dropped.has(rowKey(t))).map(moved)
      out.push(effective(step, i, targets, null))
    } else if (scope?.kind === 'all') {
      out.push(effective(step, i, null, (scope.excluded ?? []).map(moved)))
    } else {
      out.push(effective(step, i, null, null))
    }
  }
  out.reverse()
  const byRow = new Map<RowKey, Effective[]>()
  const scoped: Effective[] = []
  for (const e of out) {
    if (e.step.scope?.kind === 'all') scoped.push(e)
    for (const t of e.targets ?? []) {
      const k = rowKey(t)
      const list = byRow.get(k)
      if (list === undefined) byRow.set(k, [e])
      else list.push(e)
    }
  }
  const built: Index = { steps: out, byRow, scoped }
  indexes.set(draft, built)
  return built
}

/** Every step but `drop_mine` and `rebase`, as those leave it, in order. */
export function effectiveSteps(draft: Draft): readonly Effective[] {
  return index(draft).steps
}

/** The hand steps that still name the row, in order. */
export function handStepsOn(draft: Draft, key: RowKey): readonly Effective[] {
  return index(draft).byRow.get(key) ?? []
}

/** The scope steps, in order. */
export function scopeSteps(draft: Draft): readonly Effective[] {
  return index(draft).scoped
}

/** The rows the draft's hand steps name, each once, in the order first named. */
export function handRows(draft: Draft): readonly RowKey[] {
  return [...index(draft).byRow.keys()]
}

function targetOn(e: Effective, key: RowKey): HeldTarget | undefined {
  return e.targetOf.get(key)
}

/** The key digests the row's hand steps were made on (after rebases), each once. */
export function basesOn(draft: Draft, key: RowKey): readonly string[] {
  const out = new Set<string>()
  for (const e of handStepsOn(draft, key)) {
    const t = targetOn(e, key)
    if (t !== undefined) out.add(t.key_digest)
  }
  return [...out]
}

/** S1078 (BL-1201; the owner's "2", 2027-01-01): what the draft does to row `key`, as one value: each step that can
 * change it (its hand steps and every scope step, after `drop_mine`), with the key digest it holds the row at (after
 * `rebase`; for a scope step, the digest of its exclusion of the row, if it excludes it). Equal while that row's steps
 * are unchanged, whatever other rows' steps do; null when no step reaches the row by its reference (an added
 * transaction). */
export function stepsOnRow(draft: Draft, key: RowKey): string | null {
  // fix round 1 (Q2): a scope step's exclusion of the row is in `excludedOf`, not `targetOf`
  const parts = [
    ...handStepsOn(draft, key).map((e) => `${e.step.id}@${targetOn(e, key)?.key_digest ?? ''}`),
    ...scopeSteps(draft).map((e) => `${e.step.id}!${e.excludedOf.get(key)?.key_digest ?? ''}`),
  ]
  return parts.length === 0 ? null : parts.join(' ')
}

/** Whether the row changed elsewhere since the user's steps read it (Δ11; I2): the list brings it with another key
 * digest than a hand step's base, or than the base of its exclusion from a scope step (the save refuses both,
 * `TARGET_CHANGED`; a rebase settles both). A row with no key digest now (no file holds it any more: a plugin's) is
 * marked too when the draft has steps on it: the save refuses it (`TARGET_NOT_EDITABLE`). A row with no step is not. */
export function changedElsewhere(draft: Draft, block: TransactionItem): boolean {
  const now = block.key_digest
  return basesOn(draft, blockId(block)).some((d) => d !== now) || staleExclusion(draft, block)
}

/** Whether a scope step excludes the row at another key digest than the row's now (a rebase moves it). */
function staleExclusion(draft: Draft, block: TransactionItem): boolean {
  const key = blockId(block)
  return scopeSteps(draft).some((e) => {
    const t = e.excludedOf.get(key)
    return t !== undefined && t.key_digest !== block.key_digest
  })
}

// -- undo -----------------------------------------------------------------------------------------------------------------

/** The cells a step changes: its rows ('*': every row, a scope step's) and its field paths. A path is a list of parts;
 * '*' as a part matches any one part, and as the last part any rest. Rows are a set, so two steps meet in O(the
 * smaller one's rows), never by comparing every pair (B.2.3's cost). */
interface Footprint {
  readonly rows: ReadonlySet<RowKey> | '*'
  readonly fields: readonly (readonly string[])[]
}

const ANY: readonly string[] = ['*']

function fieldsOf(a: DraftAction): readonly (readonly string[])[] {
  switch (a.kind) {
    case 'set':
    case 'append':
      return [[a.field]]
    case 'tags':
    case 'links':
      return [[a.kind]]
    case 'posting': {
      const parts = [
        ...Object.entries(a.set ?? {})
          .filter(([, v]) => v !== null)
          .map(([k]) => k),
        ...(a.clear ?? []),
      ]
      return parts.map((p) => ['posting', String(a.source_index), p])
    }
    case 'posting_add':
      return [['posting', '+']]
    case 'posting_remove':
      return [['posting', String(a.source_index), '*']]
    case 'replace_account':
      return [['posting', '*', 'account']]
    case 'meta': {
      const keys = a.op === 'rename' && a.to != null ? [a.key, a.to] : [a.key]
      return keys.map((k) => (a.source_index == null ? ['meta', k] : ['posting', String(a.source_index), 'meta', k]))
    }
    case 'delete':
    case 'keep':
      return [['deleted']]
    case 'add':
      return []
    case 'drop_mine':
    case 'rebase':
      return [ANY]
  }
}

const footprints = new WeakMap<DraftStep, Footprint>()

function footprint(step: DraftStep): Footprint {
  const kept = footprints.get(step)
  if (kept !== undefined) return kept
  const fields = fieldsOf(step.action)
  const a = step.action
  let rows: ReadonlySet<RowKey> | '*'
  if (a.kind === 'drop_mine' || a.kind === 'rebase') rows = new Set(a.targets.map(rowKey))
  else if (step.scope?.kind === 'targets') rows = new Set(step.scope.targets.map(rowKey))
  else if (step.scope?.kind === 'all') rows = '*'
  else rows = new Set()
  const made: Footprint = { rows, fields }
  footprints.set(step, made)
  return made
}

function rowsMeet(a: ReadonlySet<RowKey> | '*', b: ReadonlySet<RowKey> | '*'): boolean {
  if (a === '*') return b === '*' || b.size > 0
  if (b === '*') return a.size > 0
  const [small, big] = a.size <= b.size ? [a, b] : [b, a]
  for (const r of small) if (big.has(r)) return true
  return false
}

function pathsMeet(a: readonly string[], b: readonly string[]): boolean {
  const n = Math.max(a.length, b.length)
  for (let i = 0; i < n; i++) {
    const x = a[i]
    const y = b[i]
    if ((x === '*' && i === a.length - 1) || (y === '*' && i === b.length - 1)) return true
    if (x === undefined || y === undefined) return false
    if (x !== '*' && y !== '*' && x !== y) return false
  }
  return true
}

function meet(a: Footprint, b: Footprint): boolean {
  return a.fields.some((fa) => b.fields.some((fb) => pathsMeet(fa, fb))) && rowsMeet(a.rows, b.rows)
}

/** Whether the step may be undone now (Δ4), or why not. */
export function undoable(
  draft: Draft,
  stepId: string,
): { readonly ok: true } | { readonly ok: false; readonly why: string } {
  const at = draft.steps.findIndex((s) => s.id === stepId)
  if (at < 0) return { ok: false, why: NO_STEP }
  const mine = footprint(draft.steps[at] as DraftStep)
  for (let i = at + 1; i < draft.steps.length; i++)
    if (meet(mine, footprint(draft.steps[i] as DraftStep))) return { ok: false, why: LATER_STEP }
  return { ok: true }
}

/** The draft without the step (its own Undo), or why not. The blocks kept for it stay (O(edits)). */
export function undo(draft: Draft, stepId: string): Made {
  const can = undoable(draft, stepId)
  if (!can.ok) return can
  return { ok: true, draft: { steps: draft.steps.filter((s) => s.id !== stepId), bases: draft.bases } }
}

/** ⌘Z: the draft without its last step; null when it has none. */
export function undoLast(draft: Draft): { readonly draft: Draft; readonly undone: DraftStep } | null {
  const last = draft.steps.at(-1)
  if (last === undefined) return null
  return { draft: { steps: draft.steps.slice(0, -1), bases: draft.bases }, undone: last }
}

// -- Drop my edit, Apply my edit -------------------------------------------------------------------------------------------

/** "Drop my edit" (R2-D38): one `drop_mine` step on the rows that have hand steps; the rows without are left out. */
export function dropMine(
  draft: Draft,
  made: { readonly id: string; readonly label: string; readonly rows: readonly HeldTarget[] },
): Made {
  const seen = new Set<RowKey>()
  const targets: HeldTarget[] = []
  for (const t of made.rows) {
    const k = rowKey(t)
    if (seen.has(k) || handStepsOn(draft, k).length === 0) continue
    seen.add(k)
    targets.push({ id: t.id, content_hash: t.content_hash, key_digest: t.key_digest })
  }
  if (targets.length === 0) return { ok: false, why: NOTHING_TO_DROP }
  return withStep(draft, {
    id: made.id,
    label: made.label,
    scope: null,
    action: { kind: 'drop_mine', targets },
    reachedOffScreen: false,
  })
}

/** The posting fields I5's check does not compare, each with why: every other field the list gives is compared, so a
 * field the contract gains is compared from the start (a test holds this list to the contract's `PostingItem`). */
export const UNCOMPARED_POSTING_FIELDS: Readonly<Record<string, string>> = {
  balance_after: 'the running balance moves with every other transaction of the account',
}

/** The postings of a block as the list gives them, place by place, every field but `UNCOMPARED_POSTING_FIELDS`, for
 * I5's check (keys in order, so two equal postings give the same text). */
function writtenPostings(block: TransactionItem): string {
  const lines = block.postings
    .filter((p) => p.source_index !== null)
    .map((p: TransactionPosting) =>
      Object.entries(p)
        .filter(([k]) => !(k in UNCOMPARED_POSTING_FIELDS))
        .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)),
    )
  return JSON.stringify(lines)
}

/** Whether the step's places still name the postings it was made on, on `block` (I5): a step that names no place
 * always does; one that does only when its target is on `block`'s key digest, or the version it was made on is held
 * and its postings equal `block`'s place by place. */
export function placesHold(draft: Draft, e: Effective, block: TransactionItem): boolean {
  return placeRefusal(draft, e, block) === null
}

function placeRefusal(draft: Draft, e: Effective, block: TransactionItem): string | null {
  const t = targetOn(e, blockId(block))
  if (t === undefined || t.key_digest === block.key_digest || !namesPlace(e.step.action)) return null
  const base = draft.bases.get(baseKey(t))
  if (base === undefined) return NO_BASE
  return writtenPostings(base) === writtenPostings(block) ? null : LINE_CHANGED
}

function namesPlace(a: DraftAction): boolean {
  return a.kind === 'posting' || a.kind === 'posting_remove' || (a.kind === 'meta' && a.source_index != null)
}

export interface Rebased {
  readonly made: Made
  /** The rows whose rebase was refused, with why. */
  readonly refused: readonly { readonly key: RowKey; readonly why: string }[]
}

/** "Apply my edit to the new version" (Q5, R2-D23; "Apply my edits to all N", R2-D12): one `rebase` step moving every
 * row's hand steps and scope exclusions onto `blocks`, the rows' versions now. A row whose steps are already on that
 * version is left out; a row with no key digest, or a posting step that cannot be moved (I5), refuses that row whole. */
export function rebase(
  draft: Draft,
  made: {
    readonly id: string
    readonly label: string
    readonly blocks: readonly TransactionItem[]
    /** Whether the reference names two rows (`twinKeys`); a twin given twice in `blocks` is one too. */
    readonly ambiguous: (key: RowKey) => boolean
  },
): Rebased {
  const targets: HeldTarget[] = []
  const news: TransactionItem[] = []
  const refused: { key: RowKey; why: string }[] = []
  const twins = twinKeys(made.blocks)
  const seen = new Set<RowKey>()
  for (const block of made.blocks) {
    const key = blockId(block)
    if (seen.has(key)) continue
    seen.add(key)
    if (!changedElsewhere(draft, block)) continue
    if (twins.has(key) || made.ambiguous(key)) {
      refused.push({ key, why: TWINS })
      continue
    }
    const now = heldTarget(block)
    if (now === null) {
      refused.push({ key, why: NOT_EDITABLE })
      continue
    }
    const why = moveRefusal(draft, key, block)
    if (why !== null) {
      refused.push({ key, why })
      continue
    }
    targets.push(now)
    news.push(block)
  }
  if (targets.length === 0) {
    const why = refused[0]?.why ?? NOTHING_TO_APPLY
    return { made: { ok: false, why }, refused }
  }
  const step: DraftStep = {
    id: made.id,
    label: made.label,
    scope: null,
    action: { kind: 'rebase', targets },
    reachedOffScreen: false,
  }
  return { made: withStep(draft, step, news), refused }
}

/** Why the row's stale posting steps cannot move onto `block` (I5), or null when every one can. */
function moveRefusal(draft: Draft, key: RowKey, block: TransactionItem): string | null {
  for (const e of handStepsOn(draft, key)) {
    const why = placeRefusal(draft, e, block)
    if (why !== null) return why
  }
  return null
}
