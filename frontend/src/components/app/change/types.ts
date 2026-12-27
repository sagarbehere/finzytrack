// What ChangeView draws (S0263, S-U2 U2-6; Part A "ChangeView", B.4 `components/app/change/`): ChangeView's input, in
// the field names `changes.get` answers. Two answers fill it: a saved change's record (the API's `ChangeRecord`, given
// as it is) and a proposal (`Proposal`, mapped by `features/changes/reviewWords.ts`'s `shownOfProposal`), so it is
// the view's own contract, not a copy of one schema: a type generated from the record would not type the proposal's
// path (BL-1048, R-65; journal S1041). vue-tsc checks both call sites, so a contract change that either answer no
// longer fits fails the build. components/app reaches no API types (the layer map, INV-12). Every text is ledger or caller text, drawn only as text (INV-09); every amount is the server's `Money`,
// drawn as it is (EP-23: nothing here adds, compares or rounds an amount).
import type { Money } from '../../../domain/money'

export interface ShownPosting {
  readonly account: string
  /** null: the record holds no amount for this posting. */
  readonly amount: Money | null
  readonly commodity: string | null
}

/** The fields an entry's `old` can name (BL-0401). */
export type OldField = 'date' | 'flag' | 'payee' | 'narration' | 'tags' | 'links' | 'postings'

/** A changed entry's earlier values: only the fields in `changed` hold one (a payee that was none is `changed` with
 * "payee" and `payee` null). */
export interface ShownOld {
  readonly changed: readonly OldField[]
  readonly date: string | null
  readonly flag: string | null
  readonly payee: string | null
  readonly narration: string | null
  readonly tags: readonly string[] | null
  readonly links: readonly string[] | null
  readonly postings: readonly ShownPosting[] | null
}

export interface ShownEntry {
  readonly change: 'added' | 'changed' | 'removed'
  readonly key_digest: string
  readonly date: string
  readonly flag: string
  readonly payee: string | null
  readonly narration: string
  readonly tags: readonly string[]
  readonly links: readonly string[]
  readonly postings: readonly ShownPosting[]
  readonly old: ShownOld | null
}

export interface ShownBreak {
  readonly key: string
  readonly account: string
  readonly date: string
  readonly commodity: string
  readonly expected: Money | null
  readonly actual: Money | null
  readonly off_by: Money | null
}

interface ShownError {
  readonly key: string
  readonly type: string
  readonly message: string
  readonly account: string | null
  readonly date: string | null
  /** Finzytrack's own advice, not a ledger error (S2000; a proposal's only: a saved record tells it by its type). */
  readonly advice?: boolean
}

export interface ShownDelta {
  readonly account: string
  readonly commodity: string
  readonly delta: Money
}

export interface ShownDiff {
  readonly path: string
  readonly hunks: readonly string[]
}

/** A change as ChangeView draws it. Null fields: the record does not hold them (a format-1 record kept no diff and no
 * error texts; a record may list no transactions). */
export interface ShownChange {
  /** The reconciled balances it breaks, in the server's order (null: its plan was not checked). */
  readonly breaks_reconciled: readonly ShownBreak[] | null
  /** The new ledger errors it was saved with: their keys always; their texts from format 2 on (else null). */
  readonly acknowledged_error_keys: readonly string[]
  readonly acknowledged_errors: readonly ShownError[] | null
  /** Its net effect, in the server's order. */
  readonly net_effect: readonly ShownDelta[]
  readonly entries: readonly ShownEntry[] | null
  readonly entries_total: number | null
  readonly diff: readonly ShownDiff[] | null
  readonly diff_truncated: boolean
}
