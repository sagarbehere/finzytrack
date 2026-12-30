// The direct-save rule (S0264, S-U2 U2-8; ADR-0038 amendment of 2026-12-03; shared-layer §2.4 item 5;
// A-transactions B.1.10 fact 2 and technical review T8), pure (INV-12): a window save applies at once only when the plan
// needs no look; otherwise ProposalReview opens and saves only on a press. A plan needs a look when
// - it breaks a reconciled balance (`breaks_reconciled`), or
// - it adds a new ledger error (`new_errors`, or `ack_required`: either one is enough, so a plan that says one and not
//   the other still opens the review), or
// - the server names a reason in the plan (`review_reasons`, B-J9, S1066: the plan's own reasons, seen by agents too), or
// - it changes rows that are not on screen: the caller's draft says a step reached beyond the loaded pages, or a
//   changed or removed entry's `key_digest` is not one the draft holds (an added entry is a row of the draft, so it is
//   on screen), or the plan does not list its entries (`entries: null`), which cannot be checked.
// The reasons are for the dialog's why-lines, in its order. A broken balance is also one of the plan's new errors (its
// `BalanceError`, S0239), so "errors" counts the new errors that are not a broken balance's. Finzytrack's own advice
// (S2000: a new error marked `advice`, which adds no error to the ledger) is counted apart as "advice"; it is
// acknowledged like the errors (its key is in `otherErrors`).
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
  /** Finzytrack has `count` pieces of advice on it (S2000). */
  | { readonly kind: 'advice'; readonly count: number }
  /** It changes rows not on screen: `unseen` of its `total` entries, when the plan lists them (else null). */
  | { readonly kind: 'offscreen'; readonly total: number | null; readonly unseen: number | null }
  /** The server names reasons in the plan itself (`review_reasons`, bound by its preview hash; B-J9, S1066). */
  | { readonly kind: 'server'; readonly reasons: Proposal['review_reasons'] }

export type Decision =
  { readonly kind: 'direct' } | { readonly kind: 'review'; readonly reasons: readonly ReviewReason[] }

type Facts = Pick<Proposal, 'ack_required' | 'new_errors' | 'breaks_reconciled' | 'entries' | 'review_reasons'>
type Warned = Pick<Proposal, 'ack_required' | 'new_errors' | 'breaks_reconciled'>

/** The plan's new errors that are not a broken balance's own (the strip shows those). */
export function otherErrors<P extends Pick<Proposal, 'new_errors' | 'breaks_reconciled'>>(p: P): P['new_errors'] {
  const breakKeys = new Set(p.breaks_reconciled.map((b) => b.key))
  return p.new_errors.filter((e) => !breakKeys.has(e.key))
}

/** The one count of what a press accepts, which the why-lines, ChangeView and the button all say (fix round 1, verifier
 * V1): each broken balance once (its `BalanceError` is not counted again), each other new ledger error, and each piece
 * of Finzytrack's advice (S2000); a plan that says `ack_required` but lists nothing and breaks nothing has one unnamed
 * error. */
export function warningsOf(p: Warned): {
  readonly breaks: number
  readonly errors: number
  readonly advice: number
} {
  const breaks = p.breaks_reconciled.length
  const others = otherErrors(p)
  const advice = others.filter((e) => e.advice).length
  const errors = others.length - advice
  return { breaks, errors: others.length > 0 ? errors : p.ack_required && breaks === 0 ? 1 : 0, advice }
}

export function decideSave(p: Facts, screen: ScreenFacts): Decision {
  const reasons: ReviewReason[] = []
  const warned = warningsOf(p)
  if (warned.breaks > 0) reasons.push({ kind: 'breaks', count: warned.breaks })
  if (warned.errors > 0) reasons.push({ kind: 'errors', count: warned.errors })
  if (warned.advice > 0) reasons.push({ kind: 'advice', count: warned.advice })
  if (p.entries === null) reasons.push({ kind: 'offscreen', total: null, unseen: null })
  else {
    const unseen = p.entries.filter((e) => e.change !== 'added' && !screen.heldKeys.has(e.key_digest)).length
    if (unseen > 0 || screen.reachedOffScreen) reasons.push({ kind: 'offscreen', total: p.entries.length, unseen })
  }
  if (p.review_reasons.length > 0) reasons.push({ kind: 'server', reasons: p.review_reasons })
  return reasons.length === 0 ? { kind: 'direct' } : { kind: 'review', reasons }
}

/** The undo's rule for acting at once (S0280, S-U2 U2-10; Part A "Undo", D5, Q2 (a): "the same everywhere"): (a)
 * "nothing has touched those transactions since" is the server's (`changes.propose_undo` refuses
 * `CHANGE_TOUCHED_LATER` otherwise, so a plan that arrives passed it); (b) "the undo adds no warning" is here: at once
 * only when the plan breaks no reconciled balance and adds no new ledger error (`warningsOf`, the count a press
 * acknowledges), else the Undo preview with those reasons. Rows on screen do not matter (the person picked the change),
 * and a plan that lists no transactions still acts at once: its toast names the undone change instead. */
export function decideUndo(p: Warned): Decision {
  const reasons: ReviewReason[] = []
  const warned = warningsOf(p)
  if (warned.breaks > 0) reasons.push({ kind: 'breaks', count: warned.breaks })
  if (warned.errors > 0) reasons.push({ kind: 'errors', count: warned.errors })
  if (warned.advice > 0) reasons.push({ kind: 'advice', count: warned.advice })
  return reasons.length === 0 ? { kind: 'direct' } : { kind: 'review', reasons }
}
