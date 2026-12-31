// The bar's promotion line (S1073, A-transactions R2-D11, BL-1164; the owner's Q3 of 2026-12-30, "Add a small read
// (Rec.)"). Pure. "Before `txn.batch` is promoted, on a real ledger (not a test copy) the bar says from the first edit
// that needs it": the facts are `changes.save_guard`'s, the save guard's own (the workspace's test-copy mark and the
// promoted writers); the edit that needs `txn.batch` is a step that is not a new transaction (a step on a ledger row:
// every action but `add`). Whether a new transaction fits `txn.add` is the server's to say at Save (Δ6), so a draft of
// adds alone shows no line. Facts not read yet show no line (never a guess). Save stays enabled: the server's refusal
// says why at ⌘S (OQ-1 "C": refusals live on the server). Stated limit (S1073 round 1, V4): a draft of adds only
// that the server will plan with `txn.batch` (two adds; an add with metadata, a cost or a price) shows no line; the
// window holds no add before TS19c, which takes the planned writer from the server (BL-1191).

export const PROMOTION_NOTICE =
  'Edits to existing transactions cannot be saved to this ledger yet. Adding one new transaction works.'
/** The writer of every edit and delete of a ledger transaction (A-transactions B.2.4). */
const EDIT_WRITER = 'txn.batch'

/** `changes.save_guard`'s answer. */
export interface SaveGuardFacts {
  readonly test_copy: boolean
  readonly promoted: readonly string[]
}

/** R2-D11's line for the draft's steps, or null. */
export function promotionNotice(
  facts: SaveGuardFacts | undefined,
  steps: readonly { readonly action: { readonly kind: string } }[],
): string | null {
  if (facts === undefined || facts.test_copy || facts.promoted.includes(EDIT_WRITER)) return null
  return steps.some((s) => s.action.kind !== 'add') ? PROMOTION_NOTICE : null
}
