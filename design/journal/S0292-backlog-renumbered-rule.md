# S0292: a pushed backlog row may be renumbered, to settle an ID taken on two branches

## Brief
- Goal: BL-0504 is on `next` (S0288's row: undone changes and the flagged filter) and on `lane/import` (S0282 R9V-F1: `debit_sign_mixed` for skipped rows), with different meanings. `check_deferrals.py` refuses a pushed open row that disappears, so neither branch can renumber its copy, and merging lane/import would hit the duplicate-ID refusal. Teach the backlog checks a renumbering rule, apply it to `next`'s BL-0504, and add one Phase S row (the account picker's `aria-activedescendant`, S0287 F1's observation).
- Owner decisions (2026-12-11, relayed by the orchestrator, verbatim): "Yes to the tooling slice"; "add the backlog row".
- Vertical design: none.
- Implements: backlog.md "How this file works"; the deferral check (S0033, PROCESS.md §6) and the record check (`check_invariants.check_backlog`, S0023, S0033).
- Capabilities: none (process tooling).
- Invariants touched: none (INV-19 docs follow: backlog.md's rules, the checks' docstrings, IMPROVEMENTS.md).
- Kind: tooling, gates (the pre-push deferral check and the record check run at every commit and push by agents and the owner). Light: verifier, one round; the stop rule.
- Risk class / lane: Low / light.
- Mechanism questions: which real setup needs this? Two branches that each give out the same next free ID (lane branches open beside `next`; it happened once, S0288 vs S0282); a policy (the "Adding an item" rule, S0288) makes it rarer but cannot undo a clash already pushed. Has the family needed two or more fix rounds? The deferral check: S0033 (verifier F2), S0107 (F4), S0275 (V1-1 to V1-3), each one round.
- Acceptance tests (new, fail on base 9b2a0004): `scripts/tests/test_check_deferrals.py` `Renumbered*` classes (an allowed renumbering, the lane-side merge of a renumbering from `next`, and the refused shapes: the new row missing, closed, already on a row before, on another milestone; a chain; a second claim on one old ID; a row claiming two IDs; a claim dropped later); `scripts/tests/test_check_invariants.py` renumbering record rules (two rows claiming one old ID, a row claiming two, a row claiming itself, a cycle); a merge simulation of the two backlog files in a scratch copy (recorded under Hand-off).
- Expected doc impact: backlog.md (the rule; the renumbered row; the new row); S0288's journal (the ID); IMPROVEMENTS.md (an entry, the check's loosening on the owner's words). No user docs, no generated docs.
- Neighbours: after an internal error: a backlog that does not parse stays refused as today. Stale or racing: lane/import may add rows after this slice reads it; the IDs are re-checked at commit time. Keyboard only: none (no UI). What it shares: `table_rows`, `duplicate_ids` and the citation helpers of `check_invariants.py`, read by `check_deferrals.py`; `check_mirror_surface.py` and `check_failure_modes.py` resolve backlog IDs as citations (a renumbered ID's references are updated in the same commit). What must stay silent: every push today's checks pass (the existing meta-tests).
- Open questions: none for the inbox; the shape of the rule is the decision below (the orchestrator left it to the slice).

## Decisions
- **D1. Renumbering moves the row; the old row is not kept with a `renumbered` status** (agent; the brief allowed this: "If the file's status table and the checks make deletion with a pointer cleaner, decide and justify it."). The brief also asks that lane/import's BL-0504 be the only BL-0504 after the merge. A `renumbered` row kept on `next` under BL-0504 would sit beside lane/import's BL-0504 after the merge, and the duplicate-ID check refuses that (S0033 F2: a reader keeping the first row and one keeping the last disagree; `backlog_state` and `by_id` maps do exactly that). Exempting a tombstone from the duplicate check would make every reader of the backlog skip tombstones, and the merge would still have to delete it. So the row takes its new ID, its text stays, and it says `renumbered from BL-nnnn`: the record of the old ID lives on the row, nothing is lost, no status is added (so nothing can count a tombstone as open at a milestone exit).
- **D2. Pushback: "a renumbered ID is never reused" cannot be checked here, and on this case it must not hold.** The point of renumbering is that the old ID belongs to the other branch's item after the merge, which is a reuse of the ID on `next`. A check that refused an ID that a pushed `renumbered from` names would refuse the very merge this slice exists to allow. The allocation rule ("next free above the highest on `next` and every lane branch") keeps the old ID from being given out again on its own branch; this is a stated limit of the check.
- **D3. Where each rule sits.** The record check (`check_invariants.check_backlog`, any commit) holds what one file can show: one old ID is claimed by one row; a row claims at most one old ID; no row claims its own ID; claims do not form a cycle. The deferral check (each pushed range) holds the act: an open row that is gone at the tip passes only when exactly one tip row claims it, and that row is new in the push (its ID on no row at the base), `open` or `in-progress`, on the gone row's milestone, and the gone row was not itself renumbered (no chains); and a claim, once pushed, stays on its row. A claim whose old ID is still on a row at the tip is not the act of renumbering (it is the other branch's row after a merge) and is not checked as one: this is what lets lane/import merge `next` (it is the lane that merges `next`, shared-layer §7.2).

- **D4. The IDs** (agent, checked at commit time against `origin/lane/import`, `origin/lane/engine` and `origin/lane/shared-fe`; the highest was lane/import's BL-0504): S0288's row is now **BL-0505**; the new Phase S row is **BL-0506**. lane/import's BL-0504 is untouched. Every reference on `next` moved: backlog.md and S0288's journal (three places; its history line about the refused renumbering stays, with a pointer to this slice). No spec, code or capability cited BL-0504 (`git grep`).
- **D5. No `renumbered` status in the "Status values" table** (follows from D1): the brief asked for one on the tombstone model; with the row moved, nothing carries the status, and a status no row may hold would only be a trap for the record check. The rule is in "How this file works" instead, with the refused shapes listed.
- **D6. BL-0506 cites INV-18 beside INV-33** (agent): axe's finding (`aria-activedescendant` naming an element not in the page) is an INV-18 (WCAG) matter; INV-33 is why it matters for keyboard use, as the orchestrator said.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test (all in `scripts/tests/`):
  - `check_deferrals.problems`, a gone open row with no claim: refused as before (`RenumberedRefused.test_no_row_claims_the_gone_row`, loose wordings included; `test_a_review_id_is_never_renumbered`).
  - the new row closed (done, parked, post-v0.4, removed, even with an ADR): `test_the_new_row_is_closed`.
  - the new ID on a row before the push (an open item, a closed one, a swap): `test_the_new_id_was_already_a_row`.
  - a changed milestone, in either direction, even with an owner quote: `test_a_changed_milestone_even_with_a_citation`.
  - a chain (a renumbered row renumbered again; one push through an ID that never was a row): `test_a_chain`.
  - two rows claiming one old ID: `test_two_rows_claim_one_old_id` (deferral) and `RenumberingRecord.test_two_rows_claim_one_old_id` (record).
  - one row claiming two old IDs, or one twice: `test_one_row_claims_two_old_ids` (both files).
  - a row claiming its own ID: `test_a_row_claims_its_own_id` (both files).
  - a cycle (two and three rows): `RenumberingRecord.test_a_cycle`; the swap through the deferral check in `test_the_new_id_was_already_a_row`.
  - a pushed claim dropped or changed: `test_a_pushed_claim_is_dropped_or_changed`.
  - what must pass: `Renumbered.*` (the act; the claim at rest; the lane's merge of `next`, `next`'s fast-forward, a third branch's merge of `next`) and `RenumberingRecord.test_the_merged_shapes_pass`.
  - Tests that pass on the base too are marked `@regression-guard` (the base refuses every gone row, and passes every push with no gone row); the rest fail on base 9b2a0004 (9 failures in a scratch copy of the base's scripts with the new tests).
- Self-mutation: not run (optional on tooling; these checks guard the backlog's records, not ledger data, finance results, real-data privacy or product security).
- Merge simulation (scratch copy; `git merge-file` of `next`'s backlog at this slice, lane/import's at a9c5c5fa and again at 38942c8c, their merge base 5072dfbd): one conflict, the two appended blocks of rows; resolved by keeping both, in ID order. On the result: one BL-0504 (lane/import's, L-A), BL-0505 and BL-0506 on S; `duplicate_ids` empty; `check_backlog` no error; `check_deferrals.problems` passes the lane's push of its merge of `next` and `next`'s fast-forward to it. Control: the same merge from `next` before this slice gives `duplicate_ids` = [BL-0504].
- Population: none claimed.

## Verifier

## Retro
