# S0190: Quit anyway's confirmation names the gap after a cut save

## Brief
- **Goal:** replace the last sentence of Quit anyway's save confirmation, "Your ledger stays safe.", with "Open Finzytrack again before you use these files in another program." The old sentence glossed over S0189's RT-F5 gap: a multi-file save Quit anyway cuts past its commit point stays part applied on disk (each file whole, the set mixed) until the next start's recover-all, and other programs and sync clients see that mix meanwhile. Quit anyway itself is unchanged. The sentence shows under the same condition as before (a save running or waiting).
- **Owner's decision:** "For 1, keep quit anyway with the honest version" (owner, 2026-11-30), after the orchestrator explained Quit anyway and proposed the honest sentence. The owner's second point goes to slice 10's mock-up: waiting is the obvious default and Quit anyway is secondary (S0179's "What the switch's mock-up needs", quit row).
- **Implements:** engine-jobs §11 row "quitting during a save", §9.3 "Limit (a part-applied save on disk after Quit anyway)" (the limit stays true; the confirmation now names it; the §15 index entry keeps its name).
- **Capabilities:** CAP-DATA-ENGINE-JOBS (stays `planned`, no note change needed: the text is not named in the row).
- **Invariants touched:** INV-01 and ADR-0063 checked: neither quotes the old sentence, so no amendment. INV-19 (generated texts page regenerated).
- **Kind:** product code (shipped), one user-facing text. **Review row:** the sentence removes an outcome claim ("stays safe") and adds an instruction, so it adds no outcome text; row "Other product code": verifier only (the verifier may raise it to "new write outcome").
- **Risk class / lane:** Low / full lane (UI copy of a write path's confirmation).
- **The bytes it protects:** none; it makes the outcome told truthful (the user learns the files may be mixed until Finzytrack opens again).
- **Mechanism questions:** no mechanism added or hardened.
- **Acceptance tests (changed first, failed on e3cbe43f: 10 failures):** `backend/tests/platform/test_engine_jobs_text.py` (the confirmation sentence by sentence; must-not-pass: "stays safe" anywhere in the save confirmation, the new sentence with no save), `backend/tests/api/test_quit_route.py`, `backend/tests/platform/test_engine_scheduler.py::test_quit_anyway_on_a_confirmation_that_became_untrue_cuts_nothing_and_the_view_asks_again`. Expected strings are written from the owner's sentence, not imported from the code.
- **Expected doc impact:** engine-jobs §9.3 limit and §11 row; `design/generated/engine-job-texts.md` regenerated; S0189 journal (owner's answer, marked answered); S0179 mock-up row. OpenAPI and frontend types: not affected (`check_generated.py --all` clean). User docs: none (no screen yet).
- **Dependencies added:** none. **Keyboard-only flow (INV-33):** no UI.
- **Open questions:** none that hits the rubric. Two wording notes for the orchestrator, not acted on because the owner chose this sentence (Decisions).

## Decisions
- **Constant renamed `QUIT_SAFE` → `QUIT_REOPEN_FIRST` (agent):** the old name claimed safety; the new name says what the sentence asks.
- **Same condition kept (agent, per the request):** the sentence shows with a save running or waiting. With only waiting saves (none running) Quit anyway cuts nothing on disk, so the sentence is not needed there; it is advice, not a false claim, so it stays rather than adding a third branch.
- **Wording notes, not acted on (agent, for the orchestrator):** (1) "these files" has no earlier noun in the confirmation ("Quit now? The change being saved may be undone …"); a non-native reader may not know which files. "your ledger files" would be clearer; the owner's chosen words are kept. (2) The recover-all confirmation ("Finzytrack will finish undoing interrupted saves the next time it starts.") has the same gap (an interrupted save is still mixed on disk until the next start) and does not ask the user to reopen first; outside this slice's decision.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed (one text; `quit_confirm`'s conditions are unchanged).
- Self-mutation: not applicable (no check changed).
- Population: the old sentence's every product use, by `git grep "stays safe\|QUIT_SAFE"`: 1 constant, 1 use in `quit_confirm`, 1 API docstring, 1 generated page row, 2 spec places (§9.3 limit, §11 row), the pins in 3 test files → all changed; journal history (S0189 brief and verifier rows, S0179 cut-table row 21) left as history.

## Verifier

## Retro
