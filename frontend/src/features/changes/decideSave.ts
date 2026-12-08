// The direct-save rule (S0264, S-U2 U2-8; ADR-0038 amendment of 2026-12-03; shared-layer §2.4 item 5;
// A-transactions B.1.10 fact 2 and technical review T8), pure (INV-12): a window save applies at once only when the plan
// needs no look; otherwise ProposalReview opens and saves only on a press. A plan needs a look when
// - it breaks a reconciled balance (`breaks_reconciled`), or
// - it adds a new ledger error (`new_errors`, or `ack_required`: either one is enough, so a plan that says one and not
//   the other still opens the review), or
// - it changes rows that are not on screen: the caller's draft says a step reached beyond the loaded pages, or a
//   changed or removed entry's `key_digest` is not one the draft holds (an added entry is a row of the draft, so it is
//   on screen), or the plan does not list its entries (`entries: null`), which cannot be checked.
// The reasons are for the dialog's why-lines, in its order. A broken balance is also one of the plan's new errors (its
// `BalanceError`, S0239), so "errors" counts the new errors that are not a broken balance's.
import type { Proposal } from '../../api/schemas'

/** What the window shows, as the caller's draft knows it (lane A supplies it, A-transactions B.1.10). */
export interface ScreenFacts {
  /** A step of the draft reached beyond the loaded pages (made under "all", or on a row not loaded then). */
  readonly reachedOffScreen: boolean
  /** The `key_digest` of every row the draft holds. */
  readonly heldKeys: ReadonlySet<string>
}

export type ReviewReason =
  /** It breaks `count` reconciled balances. */
  | { readonly kind: 'breaks'; readonly count: number }
  /** It adds `count` new ledger errors besides the broken balances' own. */
  | { readonly kind: 'errors'; readonly count: number }
  /** It changes rows not on screen: `unseen` of its `total` entries, when the plan lists them (else null). */
  | { readonly kind: 'offscreen'; readonly total: number | null; readonly unseen: number | null }

export type Decision =
  { readonly kind: 'direct' } | { readonly kind: 'review'; readonly reasons: readonly ReviewReason[] }

type Facts = Pick<Proposal, 'ack_required' | 'new_errors' | 'breaks_reconciled' | 'entries'>

export function decideSave(p: Facts, screen: ScreenFacts): Decision {
  const reasons: ReviewReason[] = []
  const breakKeys = new Set(p.breaks_reconciled.map((b) => b.key))
  if (p.breaks_reconciled.length > 0) reasons.push({ kind: 'breaks', count: p.breaks_reconciled.length })
  const others = p.new_errors.filter((e) => !breakKeys.has(e.key)).length
  if (others > 0) reasons.push({ kind: 'errors', count: others })
  else if ((p.ack_required || p.new_errors.length > 0) && p.breaks_reconciled.length === 0)
    reasons.push({ kind: 'errors', count: Math.max(1, p.new_errors.length) })
  if (p.entries === null) reasons.push({ kind: 'offscreen', total: null, unseen: null })
  else {
    const unseen = p.entries.filter((e) => e.change !== 'added' && !screen.heldKeys.has(e.key_digest)).length
    if (unseen > 0 || screen.reachedOffScreen) reasons.push({ kind: 'offscreen', total: p.entries.length, unseen })
  }
  return reasons.length === 0 ? { kind: 'direct' } : { kind: 'review', reasons }
}
