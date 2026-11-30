# S0190: Quit anyway's confirmation names the gap after a cut save

## Brief
- **Goal:** replace the last sentence of Quit anyway's save confirmation, "Your ledger stays safe.", with "Open Finzytrack again before you use your ledger files in another program." (round of owner answers below: first proposed as "… use these files …"). The old sentence glossed over S0189's RT-F5 gap: a multi-file save Quit anyway cuts past its commit point stays part applied on disk (each file whole, the set mixed) until the next start's recover-all, and other programs and sync clients see that mix meanwhile. Quit anyway itself is unchanged. The sentence shows only while a save runs, and also ends the recover-all confirmation (owner's answers below); with both facts it is said once, last.
- **Owner's decision:** "For 1, keep quit anyway with the honest version" (owner, 2026-11-30), after the orchestrator explained Quit anyway and proposed the honest sentence. The owner's second point goes to slice 10's mock-up: waiting is the obvious default and Quit anyway is secondary (S0179's "What the switch's mock-up needs", quit row). **The owner's answers to the hand-off's three notes** (owner, 2026-11-30, in this session): (1) wording: '"your ledger files" (Recommended)'; (2) when shown: "Only while a save runs (Recommended)"; (3) the recover-all confirmation: "Add it there too (Recommended)". Applied in the follow-up commit on this hand-off range.
- **Implements:** engine-jobs §11 row "quitting during a save", §9.3 "Limit (a part-applied save on disk after Quit anyway)" (the limit stays true; the confirmation now names it; the §15 index entry keeps its name).
- **Capabilities:** CAP-DATA-ENGINE-JOBS (stays `planned`, no note change needed: the text is not named in the row).
- **Invariants touched:** INV-01 and ADR-0063 checked: neither quotes the old sentence, so no amendment. INV-19 (generated texts page regenerated).
- **Kind:** product code (shipped), one user-facing text. **Review row:** the sentence removes an outcome claim ("stays safe") and adds an instruction, so it adds no outcome text; row "Other product code": verifier only (the verifier may raise it to "new write outcome").
- **Risk class / lane:** Low / full lane (UI copy of a write path's confirmation).
- **The bytes it protects:** none; it makes the outcome told truthful (the user learns the files may be mixed until Finzytrack opens again).
- **Mechanism questions:** no mechanism added or hardened.
- **Acceptance tests (changed first, failed on e3cbe43f: 10 failures):** `backend/tests/platform/test_engine_jobs_text.py` (the confirmation sentence by sentence; must-not-pass: "stays safe" anywhere in the save confirmation, the reopen sentence when saves only wait and none runs; the sentence once, last, with a save and a recover-all; the follow-up's changed tests failed on 322a4ccd: 16 failures), `backend/tests/api/test_quit_route.py`, `backend/tests/platform/test_engine_scheduler.py::test_quit_anyway_on_a_confirmation_that_became_untrue_cuts_nothing_and_the_view_asks_again`. Expected strings are written from the owner's sentence, not imported from the code.
- **Expected doc impact:** engine-jobs §9.3 limit and §11 row; `design/generated/engine-job-texts.md` regenerated; S0189 journal (owner's answer, marked answered); S0179 mock-up row. OpenAPI and frontend types: not affected (`check_generated.py --all` clean). User docs: none (no screen yet).
- **Dependencies added:** none. **Keyboard-only flow (INV-33):** no UI.
- **Open questions:** none that hits the rubric. Two wording notes for the orchestrator, not acted on because the owner chose this sentence (Decisions).

## Decisions
- **Constant renamed `QUIT_SAFE` → `QUIT_REOPEN_FIRST` (agent):** the old name claimed safety; the new name says what the sentence asks.
- ~~**Same condition kept (agent, per the request):** the sentence shows with a save running or waiting.~~ Replaced by the owner's answer (2): "Only while a save runs (Recommended)" (owner, 2026-11-30): with only waiting saves Quit anyway removes them before they write, so nothing can be left partly done.
- **Wording notes (agent, at the hand-off; answered by the owner, 2026-11-30):** (1) "these files" had no earlier noun in the confirmation; owner: '"your ledger files" (Recommended)'. (2) The recover-all confirmation had the same gap (an interrupted save stays mixed on disk until the next start runs recover-all again) without the reopen sentence; owner: "Add it there too (Recommended)".
- **Order (agent):** the reopen sentence comes last, once, after the save, waiting and recovery sentences, so it reads as the one thing to do next.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none (texts only). The reopen sentence's condition changed (`facts.saving or facts.recovering`); pinned by `test_with_no_save_running_…` (must-not-pass: no reopen sentence when saves only wait), the recover-all tests and `test_a_save_running_beside_a_waiting_recover_all_says_the_reopen_sentence_once_at_the_end`.
- Self-mutation: not applicable (no check changed).
- Population: the old sentence's every product use, by `git grep "stays safe\|QUIT_SAFE"`: 1 constant, 1 use in `quit_confirm`, 1 API docstring, 1 generated page row, 2 spec places (§9.3 limit, §11 row), the pins in 3 test files, the generator's row description → all changed; journal history (S0189 brief and verifier rows, S0179 cut-table row 21) left as history.

## Verifier
- Round 1, verifier head 6cf80acb: PASS WITH FINDINGS, risk Low unchanged; backend suite 4553 passed. Three Lows, tests and docstrings only; no further round (review budget).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | c | Fixed: `test_engine_jobs_text.py::test_a_create_alone_never_asks_to_reopen_first` (running and queued; the verifier's proposed test in the file's style). It kills the surviving mutant `if facts.saving or facts.recovering or facts.making:` (seeded by hand: 2 failed, 41 passed; restored: 43 passed). |
| F2 | Low | d | Fixed: the group string "§11's two Quit anyway confirmations …" follows the four confirmation constants again; the reopen sentence's reason is a comment above `QUIT_REOPEN_FIRST` (`text.py`). |
| F3 | Low | d | Fixed: `quit.py`'s module docstring paragraph reflowed. |

- **The orchestrator's question (verifier's answer):** the reopen sentence is right for a waiting recover-all too: the interrupted saves it was queued to undo are already mixed on disk, so the files stay mixed until the next start's recover-all.
- **Landing gates:** `test_engine_jobs_text.py` 43 passed; ruff format/check and pyright on the touched files; the push gate runs the rest.

## Retro
- One honest sentence took a hand-off, an owner round and a review round; the surviving mutant shows a condition's negative case (a create alone) needs its own pin even in a text-only slice.
