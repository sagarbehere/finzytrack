# S2528: of two damaged dashboard files with one id, the one that can still be shown opens

## Brief
- Policy question (PROCESS.md §3.1): the policy is the owner's (BL-2533, 2026-12-31, asked "When two dashboard files share an id and both are damaged, should the one that can still be shown open?": "Yes"). What the rule could infer: nothing new; "can be shown" is what a run asks of a dashboard (a document and no error in its frame), never how many of its cards are broken. Family history: S2525, one fix round.
- Goal: a file nobody can show never hides one whose other cards can be.
- Vertical design: `B-dashboards-core.md` B.3 "Two files with one `id`". Implements: ADR-0019. Capabilities: CAP-DASH-FILES (as it is). Invariants touched: INV-17.
- Kind and weight: product code, Light (reads only).
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: `backend/tests/recipes/test_store.py::test_of_two_damaged_files_the_one_that_can_still_be_shown_opens` and the three after it.
- Expected doc impact: B-core B.3; BL-2533. User docs: none (BC22). Open questions: none.

## Decisions
- **Four ranks**: fine, its check did not end, damaged and shown, not to be shown; the names decide within one (agent, from the owner's two answers).
- **A theme with a mistake is one nobody can show** (agent): it has no document, so its rule stays what it was.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Must-not-pass tests: a file nobody can show opened by its name over one with a broken card → `test_of_two_damaged_files_the_one_that_can_still_be_shown_opens` (a broken frame, a token in the title, a newer format) and `test_a_file_that_changed_during_the_call_opens_after_one_with_a_broken_card`, each failing at 89a0e729. The rest holds: an undamaged file first → `test_an_undamaged_file_still_opens_before_one_that_can_only_be_shown`; two of one rank by name → `test_of_two_files_nobody_can_show_the_name_decides` and S2525's.
- Changed expectation: none. `test_a_check_that_did_not_end_…` starts its count afresh for each call: it carried over, so its slow file had a broken frame by the second line, and the new rule rightly took the other.
- Self-mutation: 4 loosening mutants, 3 killed; the survivor (a frame's error taken for shown when a document is left) got the token's case and is killed.
- Contracts: none changed (`check_generated.py --all`). New regexes: none. Not run: Windows, macOS, CI.

## Verifier
- Round 1 (Light), head d86305c6: PASS WITH FINDINGS (0 High, 0 Medium, 2 Low). 47 kinds of file through a real run against the store's rank (0 mismatches), 600 random folders of 2 to 5 files (the right one opened, each listed once, its own check served), shipped ids, unfinished checks, 256 files of 157 KB, 10 mutants (4 survived, one equivalent).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | c | Three wrong versions passed the tests. Three tests, by its proposal: `test_the_check_served_is_the_opening_files_own`, `test_a_file_our_own_code_fails_on_opens_after_one_with_a_broken_card`, `test_a_damaged_file_whose_check_did_not_end_is_served_with_that_check`. |
| F2 | Low | e | The store's words on its memory left out the checks a call holds (since S2525): mended; 68 MB for 128 pairs of 157 KB files. |

- Its question (a dashboard whose own lists are too long, which only a run can tell) is a stated limit in B.3.

## Retro
- Build 20 min, fix 5 min, 1 verifier round, findings 0H/0M/2L. Cheaper gate: none.
