# TS19b was dispatched before Θ9a and Θ9b; your approved plan puts them first. Which order?
- Asked: 2026-12-31 by the implementer of S1073 (A-transactions TS19b, BL-1167)
- blocks: S1073 (TS19b) as dispatched. Options 1 and 2 keep your plan of 2026-12-31 and the orchestrator may pick either; option 3 changes your plan and needs your yes.
- Rubric item: 4 (changing an owner decision: the broad review's triage plan, "Yes", 2026-12-31) and 8 (two plausible orders, costly to reverse once the fold is changed twice).
- ADRs checked: ADR-0073 (screens are thin clients), ADR-0072 d5, ADR-0014. None orders these slices; the order is your triage answer, recorded in `design/journal/BR-2026-12-30-broad-review.md` (Θ9 row: "Θ9a and Θ9b before the next draft slice after TS19a (TS19b, BL-1167)"), in `design/specs/roadmap.md` (`next`'s row and Next actions item 2) and in BL-1178 and BL-1179 ("Before TS19b").

## Context (plain language, a concrete example first)
Example: after TS19b you press ⌥N, type "Corner Bakery", 38.00, pick `Assets:Bank:Checking`, press ⌘S, and the toast says "Saved 1 transaction.". To get there, TS19b must teach the draft two new things: (a) a step can change a transaction that exists only in the draft (today a step can only name a transaction already in the ledger, so typing the payee into the new row has no step to become), and (b) a new transaction may wait in the draft with a line that has no account yet (your Q2 answer). Both change "the fold": the rule that says what pending edits do to a row. The fold exists twice, in the server and in the window (`draft/view.ts`).

On 2026-12-31 you asked "What's the chance that we keep finding endless edge cases for A?" and chose OQ-1 "C": first make the two copies of the fold provably equal (the server's tests generate random edit sequences, the window's tests replay them; BL-1178, Θ9a), and move the edit refusals to the server only. You also approved the triage plan, which puts Θ9a and Θ9b (BL-1179: one state machine for the save, replacing two mechanisms joined by a watcher) **before** the next draft slice, which is TS19b.

The dispatch for S1073 asks for all of TS19b now, without Θ9a or Θ9b. Built in that order, (a) and (b) go into both copies of the fold by hand, with no shared cases checking that they agree: the exact risk OQ-1 was chosen to stop. Θ9a would then have to cover them afterwards, and Θ9b would rewrite the save code that TS19b's "not shown by these filters" toast hooks into.

Not every part of TS19b touches the fold or the save machine. These do not: the small read that says whether this workspace is a test copy and which writers are promoted, with the bar's warning (BL-1164, your Q3); the Date cell editor (BL-1155); and the server's choice of writer for a draft that holds exactly one new transaction (your Q1). Agents' drafts can already hold a new transaction, so that server part can be built and tested now.

## Options (cheapest first; PROCESS.md §5, IMP-0114)
1. **Split TS19b along that line** (**Cheapest** now). TS19b1 now: BL-1164's read and the warning, the Date cell editor, and the server picking `txn.add` for a draft of exactly one fitting new transaction (Full: a write path, with the same-bytes test and mutants). TS19b2 after Θ9a and Θ9b: ⌥N, steps on the new row, unfinished new transactions in the draft, the "not shown" toast. Nothing built now is reworked later. Cost: adding from the page arrives with TS19b2, about 4-5 agent days later (Θ9a about 2.5-3 days, Θ9b with BR-5 about 1.5-2.5).
2. **Keep your plan as it is: Θ9a and Θ9b first, then TS19b whole** (**Cleanest**). The same end state as option 1, in fewer, larger steps; nothing of TS19b starts until Θ9b lands.
3. **TS19b whole now, as dispatched** (changes your triage plan). Fastest to adding from the page. Cost: the new-row step and the unfinished add go into both folds by hand; Θ9a must then generate cases for them too, and Θ9b reworks TS19b's toast wiring. This is the family that needed the most fix rounds (below).

## Recommendation
**Option 1.** It keeps everything your plan protects (no fold or save-machine change before Θ9a and Θ9b) and still moves the parts that do not touch them, with no rework; option 2 only waits longer for the same result.

Review history of the mechanisms touched: the window save S0263 two rounds, S0264 four; the kept draft S1012 three (1 High), S1013 three (3 Highs); the draft model S1059 four rounds (3 Highs); the settle S1066 four rounds; TS19a S1067 two rounds (1 High). The server's writer choice is new.

## Answer (the orchestrator's, verbatim, with date; within the owner's approved triage, so no owner decision)
Decided by the orchestrator (2026-12-31): option 1, within the owner's approved triage; no owner decision needed. Its words: "I choose your option 1 (split; keeps the owner's plan, no owner question). S1073 = the part that touches neither the fold nor the save machine: BL-1164's promotion read with R2-D11's warning, the Date cell editor (BL-1155), and the server choosing txn.add for a draft holding exactly one new transaction that fits it (Full). The rest of TS19b (⌥N, steps on a new row with scope kind "new", unfinished adds, the "not shown" toast) becomes a later slice after Θ9a (BL-1178) and Θ9b (BL-1179)."
