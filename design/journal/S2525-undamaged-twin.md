# S2525: of two dashboard files with one id, the undamaged one opens

## Brief
- Policy question (PROCESS.md §3.1): the policy is the owner's (BL-2532, 2026-12-31: "A"): of two dashboard files with one id the undamaged one opens; his earlier rule ([OWN-Q2]: `<id>.json`, else the first by file name) decides only when both are fine or both damaged. What the rule could infer: which file is meant (by the two rules alone, never by dates or likeness), and what "damaged" is: the checker finds an error in it, or it cannot be shown at all (a newer format, changed during the call, a fault of ours). Family history: the store (S2505), one fix round on its memory; no cap changes.
- Goal: a broken copy never hides a good dashboard of the same id, in `dashboards.list`, `get`, `run` by id and the link targets.
- Vertical design: `B-dashboards-core.md` B.3 "Two files with one `id`", B.10.
- Implements: ADR-0019. Capabilities: CAP-DASH-FILES (stays as it is). Invariants touched: INV-17 (a newer format is never read further).
- Kind and weight: product code, Light (reads only; nothing is written, no figure is worked out).
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: `backend/tests/recipes/test_store.py` (the section "two files with one id"), `test_themes.py::test_the_undamaged_one_of_two_theme_files_with_one_id_counts`.
- Expected doc impact: B-core B.3; BL-2532. User docs: none (BC22).
- Open questions: none.

## Decisions
- **An error in one card is damage too** (agent, from the owner's words "undamaged"): not only a file that cannot open. Of a file with one broken card and one with a broken frame the names still decide: both are damaged, as his rule says.
- **Theme files follow the same rule** (agent): they share [OWN-Q2]'s rule and `store.opens`; a theme with a mistake cannot draw at all.
- **Checked only when needed** (agent): the files of one id in the names' order until one is undamaged, once that id, a list or the link targets are asked for. So the first `validate` or run in a folder with such a pair checks one more file; the cache keeps it.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks, each with its must-not-pass test: a damaged file never opens before an undamaged one → `test_the_undamaged_one_of_two_files_opens_whatever_their_names`; the names decide otherwise, a warning being no damage → `test_of_two_damaged_files_and_of_two_fine_ones_the_name_decides`; several → `test_of_three_files_the_first_undamaged_by_the_names_rule_opens`; shipped, untouched and edited copies → `test_a_damaged_copy_of_a_shipped_one_never_hides_an_untouched_or_an_edited_one`; a fault of ours or a changed file → `test_a_file_that_cannot_be_checked_is_the_damaged_one`; no needless check → `test_only_a_shared_id_costs_a_check_before_it_is_asked_for`, `test_a_flagged_file_is_not_checked`; themes → `test_the_undamaged_one_of_two_theme_files_with_one_id_counts`.
- Self-mutation: 8 loosening mutants, the unmutated code first: 6 killed; the two survivors (a warning taken for damage, an untouched 0.3 file taken for a damaged one) got a case each and are killed.
- Contracts: none changed. New regexes: none. Not run: Windows, macOS, CI.
- Tooling, beside the slice: the Windows shard `recipes` (24.4 minutes at 63b20189, `gh run view 52937649352`) is split: the run's and the store's files, 11.3 of its 23.3 test minutes by the log's stamps, are `recipes-run`. Held by `scripts/tests/test_ci_workflows.py` (each file in exactly one shard).

## Verifier
- Round 1 (Light), head 835a7503: PASS WITH FINDINGS (0 High, 2 Medium, 3 Low). Attacks: 792 mixes of nine kinds of file against its own statement of the rule (0 mismatches, each file listed once), checks left unfinished, cost of up to 255 files of one id, memory (13.6 MB peak), a file changed during the call, a mutant of the link targets.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | a | SQL left unchecked counted as fine, so a damaged file could open while other checks held every place, or be served as an error after a second check. Such a file comes after a fine one and is served with the one check: `test_a_check_that_did_not_end_never_opens_a_file_before_a_fine_one`. |
| F2 | Medium | e | A run or check of any dashboard paid for every shared id. A link target is worked out when a link names it, and the catalog's version once for a call: `test_only_a_shared_id_costs_a_check_and_only_once_it_is_asked_for`. |
| F3 | Low | e | An untouched theme of an older version could count as damaged: `test_an_untouched_theme_of_an_older_version_is_no_damaged_one`. |
| F4 | Low | c | No test of an unfinished check: F1's. |
| F5 | Low | d | T24's row had the old rule alone: mended. |

- Its question (of two damaged files, one that cannot be shown at all against one that can) is BL-2533.

## Decisions, fix round 1
- **Three answers of a check, not two** (agent): no error, not known, an error. With two files whose checks did not end the names decide. Stated limit: such checks are not kept, so which of the two opens may change while other checks hold every place.

## Hand-off, fix round 1
- Tests first: they are the table's; the old code opens the damaged file in F1's and checks every shared id in F2's. Mutants on the changed lines: 6, 5 killed; the survivor (an unfinished check taken for damage) got a case and is killed.
- Run: the store, themes, links, validate, run operation and architecture tests, pyright, `check_generated.py --all` (no contract changed). Not run: CI, Windows, macOS.

## Retro
- Build 40 min, fix 35 min, 1 verifier round, findings 0H/2M/3L. Cheaper gate: a store test with a check that does not end (`settled` false) beside each new reader of a check. Process checks: test_globals 1 catch / 0 false positive (a `nonlocal`).
