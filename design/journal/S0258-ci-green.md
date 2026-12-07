# S0258: the manual CI run green again after S0254's landing (a Windows test's fault injection)

## Brief
- Goal: the `ci` run on S0254's landing (94c53ce0) and on the integration merge (edc0be49) was red on `backend-windows`: `tests/changes/test_mark_reviewed_operation.py::test_a_trim_that_failed_part_way_never_leaves_a_change_told_marked_but_listed_not_reviewed` failed "DID NOT RAISE TrailUnavailableError". Its `partial_trim` failed the folder's sync through `FileCalls.sync`, the POSIX form's call; the Windows form of the trail syncs a folder by opening it again and flushing it (`WinCalls.reopen_for_flush`, `flush`; S0246), so on Windows nothing failed and the trim finished. Make the fault reach the form the OS runs, so the same assertion holds on both.
- Vertical design: none (a test's fault injection).
- Implements: PROCESS.md §3 step 7 (CI after each landing; a red job fixed before the next landing; a write-path safety test is never skipped or quarantined), §9 (flakes named at first sighting, IMP-0095).
- Capabilities: none changed (CAP-ACT-REVIEWED's test, unchanged in what it asserts).
- Invariants touched: INV-13 (the test is S0254's must-not-pass: a change told marked while the list says "Not reviewed"); INV-22.
- Kind: tests only (product code unchanged). Weight: Light, tooling/tests; one verifier round.
- Risk class / lane: Low / light.
- The bytes it protects: none of its own (a test); it keeps a write-path safety test running on Windows.
- Mechanism questions: no mechanism added; the test helper `tests/platform/trail_faults.trail_with` (S0247, made for this class: a test that hooked only `FileCalls`) gains `folder_sync`, hooking POSIX's `fsync` of a folder and Windows' `reopen_for_flush` (the Windows form's only call made for a folder's sync, `trail_files._WindowsFolders.sync`; its order in the trim is pinned by `test_trail_windows_fake.py::test_the_trim_removes_outcomes_and_markers_flushes_then_pending_records_then_leftovers`).
- Acceptance tests: the changed test on macOS (POSIX form) here; on Windows, the orchestrator's `ci` run on the hand-off (not runnable locally).
- Neighbours: the helper's other hooks (`before_open`, `write`) unchanged; no other test hooks `FileCalls.sync` for a folder (`grep` over `backend/tests`: the trail's own POSIX tests, `test_trail_files.py` and `test_trail_marks.py`, hook it deliberately and are skipped on Windows with `TRAIL_POSIX`).
- Expected doc impact: the helper's docstring; this journal.
- Dependencies added: none. Open questions: none.

## Decisions
- The fix is the injection, not the test's assertion: S0254's rule holds on both forms (agent).

## Flakes, first sightings (IMP-0095; a second sighting of any is a fault)
- engine Linux, `tests/fs/test_linux.py::test_a_save_its_crash_and_its_recovery_on_a_real_scratch_volume[…vol-exfat]`: `assert kept == [b"X\n", b"Y\n"]` got `[]` (`real_volume.py:163`); passed on 94c53ce0, failed on edc0be49 with no engine change between; passed on the next CI run (on a5822bb9, the engine job), so a first-sighting flake, not yet a fault. To diagnose a second sighting (tests only, the assertions unchanged): the `out6` and `kept` assertions in `engine/tests/fs/real_volume.py` now also print the try's outcome and the ledger folder's names and sizes, so a failure tells kept, left at the `.tmp` names, or gone. Load: CI, unknown.
- frontend chromium, `e2e/shell.spec.ts:103` "⌘1-⌘8 and ⌘, open every page": "request failed: …/ops/accounts.list?limit=1000 net::ERR_ABORTED". Load: CI, unknown.
- frontend gallery-webkit, `e2e/gallery/accounts.spec.ts:286` "End and Home in a long list reach its last and first choice": ArrowUp did not move the highlight from "Expenses:Invented:Item 1491". Load: CI, unknown.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added (a test's fault injection). The changed test's must-not-pass is S0254's (`marked` for change 1 while the list says "Not reviewed"); on the POSIX form it passes as before; the trim's failure is asserted (`pytest.raises(TrailUnavailableError)`), so a hook that failed nothing fails the test on either form.
- Self-mutation: optional on tests; none.
- Population: tests that hook `FileCalls.sync` (`grep` of `sync=` beside `FileCalls`/`calls=` in `backend/tests`): 3 files in, `test_mark_reviewed_operation.py` the only one that runs on Windows (fixed); `test_trail_files.py` and `test_trail_marks.py` are POSIX-only by design (0 changed).

## Verifier
- Round 1, head a5822bb9bff070992138506365e2d07ab69f6c3a: PASS, no findings (the assertion unchanged; the POSIX injection fires at the same point, `trail_files.py:731`; a POSIX mutant killed; the Windows form emulated over its fake: it raises at the same point, root cause confirmed; the other `FileCalls.sync` hooks POSIX-only). CI on a5822bb9: every job green, `backend-windows` passing the fixed test.
- Q1 (the exFAT entry is an integrity-core crash-recovery test; `kept == []` alone cannot tell "stopped before renaming, bytes still at the `.tmp` names" from lost bytes): the two assertions now print the outcome and the folder's names and sizes (Flakes, above); it passed on the next run, so it stays a first sighting.
- Q2 ("CI, unknown" carries no information): CI loads are unknown by nature (a shared runner reports none); the entry says where it ran instead. No rule change.

## Retro
- Build 25 min, fix 10 min (the landing's diagnostics), 1 verifier round, findings 0H/0M/0L. Cheaper gate: none beyond S0247's own (`trail_faults.trail_with` exists for exactly this class: a test hooking only `FileCalls`); S0254's test predated using it for a sync. Process checks: none fired.
