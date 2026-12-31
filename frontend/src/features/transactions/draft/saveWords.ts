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

/** A refused save's words naming the transaction and the posting the server refused (S1074 fix round 2; the owner's
 * "2", 2026-12-31: edits are kept at once and the server judges them at the save, naming the posting). The server's
 * issue path is the refused step's (`/draft/<step id>`, more after it for the fold's own refusals); the transaction
 * is the step's first row as the draft holds it (its base), the posting its written place (`source_index`), each as
 * the server named them, never worked out here. Null when the path names no step of this draft (the server's words
 * then show as any refusal does). */
export function refusedSaveWords(draft: Draft, path: string, message: string): string | null {
  const id = /^\/draft\/([^/]+)/.exec(path)?.[1]
  const step = id === undefined ? undefined : draft.steps.find((st) => st.id === id)
  if (step === undefined) return null
  const target = step.scope?.kind === 'targets' ? step.scope.targets[0] : undefined
  const block =
    target === undefined
      ? undefined
      : [...draft.bases.values()].find((b) => b.id === target.id && b.content_hash === target.content_hash)
  const where: string[] = []
  if (block !== undefined) where.push(`${block.date} ${block.payee ?? block.narration}`)
  const a = step.action
  const place = a.kind === 'posting' || a.kind === 'posting_remove' ? a.source_index : null
  if (place !== null) {
    const account = block?.postings.find((l) => l.source_index === place)?.account
    where.push(`line ${String(place + 1)}${account === undefined ? '' : ` (${account})`}`)
  }
  const at = where.length > 0 ? `${where.join(', ')}: ` : ''
  return `Not saved. ${at}${message} Change it and save again.`
}
