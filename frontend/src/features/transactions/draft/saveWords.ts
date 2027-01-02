// What the Transactions page's save says and decides, pure (S1066, A-transactions TS18; INV-12): the bottom bar's words
// (Δ1, R2-D37: counts are transactions, never lines), the "Last save" line (A-J28; its count the applied Proposal's,
// B-J2), the focus remap after a save (R2-D7: by the server's `targets` only, a null pair remaps nothing), and when the
// page asks the server to settle its draft (owner, 2026-12-30: "Settle from this run's proof (Rec.)").
import type { Proposal } from '../../../api/schemas'
import { formatCount } from '../../../domain/format'
import { rowKey, type Draft, type RowKey } from './draft'

const plural = (n: number, one: string, other: string): string => `${formatCount(n)} ${n === 1 ? one : other}`

/** The transactions the draft changes, adds or deletes: each hand-targeted row once, each added transaction once. */
export function draftCount(draft: Draft): number {
  const rows = new Set<RowKey>()
  let added = 0
  for (const s of draft.steps) {
    if (s.action.kind === 'add') added += 1
    else if (s.scope?.kind === 'targets') for (const t of s.scope.targets) rows.add(rowKey(t))
  }
  return rows.size + added
}

interface RowRef {
  readonly id: string
  readonly content_hash: string
}

/** One of the plan's `targets`: a row and where the save puts it (`Moved`: its id and hash null when the server
 * cannot name them, a content-fallback id; S1013). */
interface PlanTarget {
  readonly old: RowRef
  readonly new: { readonly id: string | null; readonly content_hash: string | null; readonly key_digest: string } | null
}

/** The key digests of every row the draft holds (`ScreenFacts.heldKeys`, B.2.3 "Saving"): each target's base, and,
 * from the plan's `targets` (the server's old → new pairs), the new key digest of each held row it changes, since a
 * changed entry carries its new digest. A row the server paired with none is not counted (the review opens). */
export function heldKeys(
  draft: Draft,
  plan: { readonly targets?: readonly PlanTarget[] | null } | null = null,
): ReadonlySet<string> {
  const keys = new Set<string>()
  const rows = new Set<RowKey>()
  for (const s of draft.steps)
    if (s.scope?.kind === 'targets')
      for (const t of s.scope.targets) {
        keys.add(t.key_digest)
        rows.add(rowKey(t))
      }
  for (const t of plan?.targets ?? []) if (t.new !== null && rows.has(rowKey(t.old))) keys.add(t.new.key_digest)
  return keys
}

export interface BarWords {
  readonly stepsLabel: string
  readonly summary: string
  readonly saveLabel: string
}

/** "3 steps" · "42 transactions changed · nothing is saved yet" · "Save 42 transactions" (Δ1, R2-D37); with `hidden`
 * draft rows the filters do not select (R2-D8, S1067: the server's count), "42 transactions changed (5 not shown by
 * these filters) · …". */
export function barWords(draft: Draft, hidden = 0): BarWords {
  const n = draftCount(draft)
  const notShown = hidden > 0 ? ` (${formatCount(hidden)} not shown by these filters)` : ''
  return {
    stepsLabel: plural(draft.steps.length, 'step', 'steps'),
    summary: `${plural(n, 'transaction', 'transactions')} changed${notShown} · nothing is saved yet`,
    saveLabel: `Save ${plural(n, 'transaction', 'transactions')}`,
  }
}

/** "Last save: 3 transactions at 14:32." (A-J28); the counts from the applied plan's entries (B-J2), in the saved
 * toast's shape (Δ10; S1067 verifier round 2, V2-1): "Last save: 42 transactions, 2 deleted, at 14:32.", and "Last
 * save: 2 transactions deleted at 14:32." when the save only deleted; `time` the clock when the window learned the
 * outcome, in the workspace's zone (`domain/dates.localClock`). */
export function lastSaveLine(p: Pick<Proposal, 'entries'>, time: string): string {
  if (p.entries === null) return `Last save at ${time}.`
  const deleted = p.entries.filter((e) => e.change === 'removed').length
  const kept = p.entries.length - deleted
  if (deleted === 0) return `Last save: ${plural(kept, 'transaction', 'transactions')} at ${time}.`
  if (kept === 0) return `Last save: ${plural(deleted, 'transaction', 'transactions')} deleted at ${time}.`
  return `Last save: ${plural(kept, 'transaction', 'transactions')}, ${formatCount(deleted)} deleted, at ${time}.`
}

type Targets = { readonly targets?: readonly PlanTarget[] | null }

/** Where a row went in the save (`targets`, the server's old → new pairs): its new key, or null when the server paired
 * it with none (never guessed by content, place or id alone). */
export function remapKey(answer: Targets, key: RowKey): RowKey | null {
  for (const t of answer.targets ?? []) {
    if (rowKey(t.old) !== key) continue
    const to = t.new
    return to === null || to.id === null || to.content_hash === null
      ? null
      : rowKey({ id: to.id, content_hash: to.content_hash })
  }
  return null
}

/** The page asks the server what became of its proposed draft once the save flow rests: nothing in flight, no plan
 * held for a Cannot tell, and no press left that applies the plan shown. From the window save's statechart
 * (`proposalMachine`): `idle` shows no plan; `stale` has no Save (only Preview again, which proposes anew); `notSaved`
 * has Save again only when the refusal may pass (`canRetry`), and then the settle waits for its close (round 1, RT-I);
 * `reviewing` still saves on a press; `unknown` holds its plan. Round 2 (V2-1): the stale row was wrong. Preview again
 * settles first in any case (`useDraftSave`'s propose). A page left meanwhile settles from the store (`ensureSettled`). */
export function mustSettle(flow: {
  readonly tag: string
  readonly held: boolean
  readonly calling: boolean
  /** `notSaved` only: its Save again may apply the plan. */
  readonly canRetry?: boolean
}): boolean {
  if (flow.held || flow.calling) return false
  if (flow.tag === 'notSaved') return flow.canRetry !== true
  return flow.tag === 'idle' || flow.tag === 'stale'
}

/** R2-D8 (S1067): how many of the draft's rows the filters do not select, from `transactions.of_targets`'s answer (the
 * server's `selected`, never the pages loaded): a row (one reference; twins count once) is hidden when the answer
 * holds it and selects none of its transactions; a row the answer does not hold (gone from the ledger) is not counted. */
export function hiddenCount(
  items: readonly {
    readonly transaction: { readonly id: string; readonly content_hash: string }
    readonly selected: boolean
  }[],
): number {
  const shown = new Map<RowKey, boolean>()
  for (const i of items) {
    const k = rowKey(i.transaction)
    shown.set(k, (shown.get(k) ?? false) || i.selected)
  }
  return [...shown.values()].filter((s) => !s).length
}

/** A refused save's words naming the transaction the server refused (S1074 fix rounds 2 and 3; the owner's "2",
 * 2027-01-01: the save names the transaction, not the line): `TRANSACTION_NOT_READ`'s transaction, its date and payee
 * (its narration when it has none, or an empty one) as the steps leave them and the server sends them (fix round 4,
 * RT4-1: as the grid draws the row), so the words need nothing the window holds and read the same after a reload. */
export function refusedSaveWords(
  transaction: { readonly date: string; readonly payee: string | null; readonly narration: string },
  message: string,
): string {
  // fix round 4 (RT4-2): an empty payee names nothing: the narration then
  const who = transaction.payee !== null && transaction.payee !== '' ? transaction.payee : transaction.narration
  return `Not saved. ${transaction.date} ${who}: ${message} Change it and save again.`
}

/** The server's words for a refused transaction (S1079, BL-1195): the reason it states for that transaction (an issue
 * at the request, exactly as sent) in place of the registry's message, which then says only that Beancount would not
 * read it; the message when the server states none. The window never derives a reason of its own (BL-1178). */
export function refusedReason(
  message: string,
  issues: readonly { readonly path: string; readonly message: string }[],
): string {
  const stated = issues.filter((i) => i.path === '').map((i) => i.message)
  return stated.length > 0 ? stated.join(' ') : message
}

/** Why a refused save's "Show it" found no row in the grid (S1074 fix round 6, V6-F2: the words fit the cause), from
 * what the server states (`transactions.of_targets`: whether these filters, the search included, select it): they do
 * not, so clearing them shows it; they do, so it is in the list but not loaded yet; no answer for it yet, the fact
 * alone. */
export function notShownWords(
  target: { readonly id: string; readonly content_hash: string },
  answer:
    | readonly {
        readonly transaction: { readonly id: string; readonly content_hash: string }
        readonly selected: boolean
      }[]
    | undefined,
): string {
  const k = rowKey(target)
  const mine = (answer ?? []).filter((i) => rowKey(i.transaction) === k)
  if (mine.length === 0) return 'That transaction is not in the rows shown.'
  if (mine.some((i) => i.selected)) return 'That transaction is not loaded yet. Scroll the list to load more rows.'
  return 'That transaction is not in the rows shown. Clear the search or filters to see it.'
}
