# Should a rule refuse `sign: flip` with debit and credit columns or a Dr/Cr indicator column?
- Asked: 2026-12-13 by the orchestrator, in session (S0320/S0321 verifier round 2; BL-0538, verifier V2-3, red team F2 option b)
- blocks: S0321 fix round 2
- Rubric item: 2 (finance semantics a user sees: what a rule setting means)
- ADRs checked: `design/decisions/` searched for sign flip, `negate_amounts`, `dr_cr` and split: no ADR covers it. The earlier answers are `20261212-dr-word-under-flip-text-vs-number.md` (its "Superseded in part" of 2026-12-13, "(b) for F1").

## Context
A rule's `sign: flip` (v0.3: `negate_amounts: true`) turns every amount around; card statements that print purchases as positive numbers need it. Under the owner's "(b) for F1" a Dr or Cr word names its side as written, and the flip turns only amounts with no word.

Two layouts already say each amount's side without a flip:
- **Debit and credit columns** (`amount_debit`, `amount_credit`): the Debit column is money out, the Credit column money in. Under `flip`, a plain 500.00 in the Debit column read as money in, which no known export needs (v0.3 did the same: it negated after the split).
- **A Dr/Cr indicator column** (`columns.dr_cr`): each row's indicator names its side. Under `flip` the ledger amount did not change, but the amount in the file's own sign did, so a bank file whose Balance counts like its amounts (1000 to 960 on a debit row of 40) would break the statement check on every row (verifier V2-3).

No v0.3 seed rule, template or v0.4 fixture combines either layout with a flip. The owner's own rules were not opened (INV-24).

## The question as put
The question was asked in session; this record was written by the S0321 implementer afterwards from the orchestrator's brief and the verifier's report (`reviews/S0320-S0321-verifier-r2.md`, "Choice 2: the facts"). Option B, as the red team (F2 (b)) and BL-0538 framed it: refuse `flip` with either layout at rule validation (`read_rule` returns `RuleInvalid` naming the key); a migrated v0.3 rule with debit and credit columns and `negate_amounts: true` is then refused loudly, never changed silently, until edited (swapped columns are fixed by swapping `amount_debit` and `amount_credit`). The alternative was to keep reading them, with the behaviour above stated in IR13 (c).

## Answer (owner, verbatim, with date)
"Rules should refuse split on flip ie Option B" (owner, 2026-12-13, in session), to the question "Should rules refuse `flip` on split and Dr/Cr-indicator layouts (option B)?"

As built in S0321 fix round 2: `read_rule` refuses `sign: flip` or `negate_amounts: true` with `amount_debit`/`amount_credit` or with `columns.dr_cr`, naming `sign` (or `negate_amounts` when only it asks for the flip); the reader's flip code for those layouts is removed. A-import "Rules", IR12 (c), IR13 (c); BL-0538.
