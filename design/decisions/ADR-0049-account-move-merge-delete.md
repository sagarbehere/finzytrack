# ADR-0049: Account rename, merge and delete are built on one move-postings primitive

This record decides how accounts are renamed, merged and deleted without breaking real balances, and how the accounts API is shaped.

- **Status:** Accepted
- **Date:** 2026-10-24
- **Deciders:** owner
- **Area:** accounts, write path

## Context

In v0.3 the delete dialog took its count from the period-filtered table, so it could say nothing about transactions and then delete all of them. Delete removed only `open`, `close` and transactions; other directives stayed, the ledger went from 0 to 5 errors (including a failing assertion on a bank account), and the write gate let it through (review:10 I1, I11).

## Decision

(owner, 2026-10-24)
- **Principle:** an Income or Expenses account is a classification; the economic event lives in the other legs. Deleting a classification must not undo real cash movements. Deleting transactions is valid only when they are wrong (for example a bad import).
- **One primitive, `move_postings(A → B)`:** rewrite the account on every posting of A to B (token edits, ADR-0009), and re-point A's `note` and `document` directives.
  - **Rename:** B is new.
  - **Merge into…:** B exists; its own action.
  - **Delete with reassign:** merge into B, then remove A's `open`, `close`, `balance` and `pad`, and drop A's budget directives.
  - **Delete with delete:** remove every transaction touching A (every leg) and all of A's directives.
- **The delete dialog** uses a backend **all-time preview**, independent of the view's date range: count and date span, and one question with **no default**: "Move them to [account picker]" (existing accounts only) or "Delete them" (wrong data only), which lists the other accounts whose balances change and the assertions that will newly fail, to be acknowledged. It always offers **Close** ("stop using it, keep the history"). An account with no transactions skips the question.
- **Preview rules:** B's currency constraints allow the moved postings; B is open over the whole date span; balance-sheet merges list B's newly failing assertions; merging holdings at cost requires matching booking methods and a warning; A's own `balance`/`pad` are dropped, not moved; a transaction with postings to both A and B keeps two B postings.
- **Subaccounts:** delete and merge are blocked until children are handled.
- **The accounts API is split** into an account catalog and period balances (`accounts`, `accounts/balances?from&to`).
- The write contract catches any remaining new validation error (ADR-0008).

## Alternatives considered and rejected

- **"Also delete N transactions" checkbox** (legacy). Rejected: not a real choice, and the number was wrong.
- **Deleting only the account's own directives.** Rejected: leaves a broken ledger.

## Consequences

- Accounts can promote its multi-entry mutators before Transactions promotes single-entry replace (ADR-0014).


## Amendment (2026-10-25): rename covers the subtree and the values that name the account

Owner: "I accept your recommendations for the four questions in the design/inbox/" (2026-10-25, in session). Covers `design/inbox/answered/20261025-rename-subaccounts-and-metadata.md`.
- **Rename renames the whole subtree:** renaming A to B also renames every `A:…` account to `B:…`, with every reference to each of them.
- **Values that are exactly an account of the subtree follow:** metadata values on any entry, and `custom` values (string or account-typed), when the whole value is the account name. Text that merely contains the name is left alone.
- The preview lists every account renamed and every metadata or `custom` line that changes, before you confirm.

## Amendment (2026-10-25): what a merge leaves behind

Owner: "I accept your recommendations for the four questions in the design/inbox/" (2026-10-25, in session). Covers `design/inbox/answered/20261025-merge-leftover-directives.md`.
- **Merge keeps A's `open` (and `close`)**, so A remains an empty account that can be closed or deleted later; this keeps merge distinct from delete with reassign.
- **Merge drops A's `custom "budget"` directives**, listed in the preview; they are not moved to B. (Replaced by the amendment of 2026-12-25: A's budget entries stay; A's budget ends on the merge day.)
- A's own `balance` and `pad` directives are dropped, as the preview rules above already say.

## Amendment (2026-12-12): a merge offers to move the budget and to close the source; a rename moves an account's folder only on request

The Accounts design v2 (`design/specs/verticals/A-accounts.md`, Reviews, MR3-28, MR4-14, MR4-15: UX-review findings applied by the orchestrator), accepted with its mock-up by the owner, 2026-12-12: "Yes, the boards look rigt to me now. Go ahead with the commits." (S0309).
- **A merge offers to move the source's budget to the target**, ticked when the target has none ("Also move its budget … to <target>"); when the target has one, it offers "Add its budget to the target's", unticked. Left unticked, the source's budget is dropped and listed in the preview, as before. Budgets are lane B's: the move is a budget write in the same change. (How each choice is written: the amendment of 2026-12-25.)
- **A merge offers "Also close <source>"**, unticked; without it the source stays open and empty, as the amendment above says.
- **A rename moves documents found in an account-named folder only when the user ticks "Also move the folder"**; otherwise they stay where they are, and the preview says which move and which stay.

## Amendment (2026-12-25): a merge ends the source's budget on the merge day; no budget entry is rewritten or deleted

The Dashboards part 2 and Budgets design (`design/specs/verticals/B-dashboards-part2.md` B.2 item 1 and B.3; committed by S1034). Owner, 2026-12-20, in question dialogs on its technical re-reads: "Keep Accounts' choices (Rec.)" (Move, Add, Drop, as the amendment of 2026-12-12 offers them), then, when the re-read showed that a token rewrite would move A's whole budget history to B, "Move from merge date". Owner, 2026-12-25, in session, asked "(A) End it on the merge day … or (B) Delete A's budget entries, as ADR-0049 says today?" for Drop, after the recommendation of (A) with its downside (Budget: History shows A's past months with nothing spent, as Move does): "A".
- **The merge's budget write inserts only**, per currency of A's budget in effect on **the merge day** (the day the merge is saved), in the routed insert file, inside the merge's one plan (one change, one Undo), each inserted entry listed in the preview. Budgets' producer writes it (the design's BU5c); `account.merge`'s producer calls it.
- **Move** (ticked when B has no budget in that currency on the merge day): A's budget ends on the merge day (an end entry, `custom "budget" A "none" 0 <CCY>`) and continues on B from that day with A's interval and amount; `goal` and `counts` copied from A's entry.
- **Add** (unticked; offered only when B's budget in effect on the merge day has the same interval and currency, and B is not an ancestor of A): A's budget ends on the merge day, and B gets one new entry dated that day with B's amount plus A's, B's `goal` and `counts` copied.
- **Drop** (both unticked): A's budget ends on the merge day; nothing continues on B. This replaces the amendment of 2026-10-25's "Merge drops A's `custom "budget"` directives".
- **History is unchanged:** A's and B's earlier budget entries, their metadata and every other byte stay as written. A stated limit: the merge moves A's past postings to B, so on Budget: History A's past months show nothing spent and B's show the moved spending, each against its own past budgets.
- **Delete with reassign is unchanged:** A is deleted, so its budget entries go with it.
- **Rejected:** moving A's budget entries to B with the merge's token rewrite (it would rewrite the account on every past entry, so A's whole budget history would move to B, and it cannot rewrite an account written as quoted text); deleting A's budget entries on Drop (the 2026-10-25 rule: it loses A's history, where an end entry keeps it).

## References

review:10 §1a, I1, I11, D10; review:11 L3-06; ADR-0008, ADR-0009, ADR-0014, ADR-0035; INV-01, INV-15, INV-16.
