# Editing the first occurrence of a plugin's series: how should Finzytrack refuse it?
- Asked: 2026-12-14 by the orchestrator (S0330 = TS2, verifier round 2, V2-1)
- blocks: S0330 (landing); TS3 onward wait behind it
- Rubric item: 1 (ledger writes: the wrong entry edited); also ADR-0068 D6 (a second fix round on one mechanism needs the owner's options note)
- ADRs checked: ADR-0008 (entry keys), ADR-0009 (splicing): neither covers plugin-made copies. The spec already decides the policy (A-transactions B.2.4: "a plugin-generated target refused"); this note is about how far the check must go after two rounds.

## Context (plain language, a concrete example first)
A recurrence plugin turns one written entry, "Lunch 2024-01-05", into twelve monthly rows. All twelve point back to the one written line. Round 1 found that editing "lunch month 2" moved the written entry and so the whole series; fix round 1 now refuses a row whose date, flag, payee or narration differ from the written entry. But the **first** occurrence falls on the written entry's own date with the same text, so it passes that check: editing its date or narration from the Transactions page still moves or renames every occurrence. The write's own safety check accepts it (no byte outside the entry changes). Likelihood: low-medium; only ledgers using recurrence, forecast or spread plugins.

## Options (cheapest first; mark Cheapest and Cleanest; PROCESS.md §5, IMP-0114)
1. **State it as a limit (Cheapest).** Correct the design's sentence ("can never move or end the series") and let the change list say "this edits the source entry". A one-row edit can still silently rewrite a series.
2. **Refuse when the written entry stands behind more than one differing loaded row (Cleanest; Recommended).** One more read in the same snapshot: if any other loaded transaction claims the same written place with a different date, flag, payee or narration, every occurrence is refused ("this transaction is made by a plugin from …; edit the written entry in its file"), the first one included. An exact copy (a plugin that re-emits the same row) stays editable.
3. **Refuse any edit of a written entry that a plugin copies at all, by policy.** Simplest rule to explain, but it also refuses exact re-emits, which round 1 showed are common with decorating plugins.

## Recommendation
Option 2: it enforces what the spec already says, for every occurrence, without over-refusing harmless copies; it costs one extra read. Mechanism history (the plugin-target check, S0330): hand-off (no check); verifier round 1 V1 High (a) and red team F3; fix round 1 (four-field rule) → verifier round 2 V2-1 High (a), first occurrence. Report: finzytrack-design session-1213/reviews/S0330-verifier-r2.md (repros in reviews/s0330-v2/). The other round-2 findings (a slow bulk removal near `pushtag`, a test gap, a docs disagreement) are fixed in the same round whatever you choose.

## Answer (owner, verbatim, with date)
The owner, 2026-12-14, in session, verbatim: **"As recommended for all 5 open questions."** For this question: option 2 (one more read in the same pinned snapshot: when any other loaded transaction stands at the same written place with a different date, flag, payee or narration, every transaction at that place is refused `target_not_editable` (why: plugin), the first occurrence included; an exact copy stays editable). Built in S0330 fix round 2 (journal `design/journal/S0330-txn-batch-1.md`, "Fix round 2").
