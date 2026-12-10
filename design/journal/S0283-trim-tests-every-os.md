# S0283: The trim's file tests run on every OS; INV-13 enforced

## Brief
- Goal: `backend/tests/platform/test_trail_trim.py` (on INV-13's Enforced-by line) runs its file tests on every OS through the trail form that OS uses (POSIX `FileCalls`, Windows `WinCalls`), with no skip, as `trail_with` does since S0247; then INV-13 becomes `enforced` (its planned parts listed), BL-0491 and BL-0013 close. `check_invariants.py` is not loosened (owner, 2026-12-10, in session: "Small test slice (Recommended)"; BL-0491).
- Vertical design: none.
- Implements: BL-0491 (S0281 journal D3); ADR-0073 (the trail), S0244's trim spec (shared-layer §3.2 "Bound"), S0246's two forms, S0247's `trail_with`.
- Capabilities: none changed (CAP-AI-PROPOSALS keeps its row; no behaviour changes).
- Invariants touched: INV-13 (status `pending` to `enforced`); INV-24 (every folder is the test's own).
- Kind: tests and docs only (no product code); Light, verifier one round. If product code has to change, the slice stops and reports.
- Risk class / lane: Low / light.
- Acceptance tests: the twelve `@posix` file tests of `test_trail_trim.py`, rewritten to run on each OS's own form: the order and failure tests through a new OS-neutral call log in `tests/platform/trail_faults.py` (`trail_logged`: every call the trail makes, in the same words on both forms, with a `before(step)` hook that may fail it), the symbolic-link test through `folder_link` (a junction on Windows, which needs no privilege). The slice's base-failing check is the gate itself: on the base, `check_invariants.py` with INV-13 `enforced` refuses `test_trail_trim.py` (a Windows skip in an enforcement file); after, it accepts. The tests themselves hold on the base on macOS and Linux (they are `@regression-guard` by nature: the behaviour is S0244's); their Windows half runs only on the Windows runner, so CI's `backend-windows` job is the real proof of it (the orchestrator runs CI).
- Expected doc impact: INVARIANTS.md INV-13 (status, the Still-pending sentence replaced by where the Windows half runs); backlog BL-0491, BL-0013 done; `backend/CLAUDE.md` names `trail_logged` beside `trail_with`; `tests/windows_pending.py`'s `TRAIL_POSIX` stays (other files use it).
- Neighbours: the helper is test-only and adds no mechanism to the product; (1) ways in: each trim test on each form; (2) shared: `trail_faults.py`'s existing `trail_with` and `unreadable` (unchanged), `test_trail_files.Recording` (no longer imported here, unchanged); (3) silent: no product module, no gate script changes.
- Which real setup needs this, and can a policy forbid the rest? Windows, a supported OS; nothing to forbid. Has this family needed two or more fix rounds? S0246/S0247/S0258 (the Windows trail hooks: S0258 was a red Windows job from a hook that covered only `FileCalls.sync`); so the Windows mapping is checked locally against the Windows-form model (`FakeWin`) before hand-off, and CI's Windows job is named as the proof.
- The bytes it protects: none directly (tests); the outcome kept truthful is INV-13's status line.
- Open questions: none.

## Decisions
- D1 (agent): one file, each OS's own form, no platform switch in the tests: the twelve file tests take the trail from `TrailFiles(app)` (the product picks the form by its OS) or from `trail_faults.trail_logged`, a log of the trail's calls in the same words on both forms (`remove <name>`, `sync <folder>`, `list <folder>`, ...) with a `before(step)` hook that may fail or stop a call. Rejected: moving the Windows trim tests into this file under a platform branch (two bodies per rule, the Windows half never run locally) and naming `test_trail_windows.py` as a second enforcement file (it skips its whole module off Windows with `pytest.skip`, a skip `check_invariants` refuses in an enforcement file just the same). `test_trail_files.Recording` (POSIX only) is no longer used here; it stays for `test_trail_files.py`.
- D2 (agent): the symbolic-link test (a folder that cannot be opened) uses `folder_link`: a junction on Windows (no privilege needed, as `test_trail_windows.py`), a symbolic link elsewhere; both are refused by the trail's form (`O_NOFOLLOW`; the reparse-point attribute, `ELOOP`).
- D3 (agent): the Windows mapping of `trail_logged` was checked locally over the Windows form's model (`FakeWin` of `test_trail_windows_fake.py`) with a scratch pytest plugin that swaps every trail in the file for the model (44 passed; every handle closed after each test; the order test's model log shows the outcomes' and markers' removals, the folder flush, then the pending records'), and with the `before` hook disabled 5 tests fail on both forms. The scratch plugin is not committed: the model's own trim tests already run everywhere (`test_trail_windows_fake.py`), and the real Windows calls run only on the Windows runner. **CI's `backend-windows` job is the real proof of the Windows half** (the orchestrator runs CI).
- D4 (agent): INV-13's Enforced-by line names `trail_logged` without its path: `check_invariants` holds every path on the line to mention the invariant, and the helper module is shared by tests of other invariants.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed in product code or gates (`check_invariants.py` untouched). The slice's gate fact: on the base (01bce238) `check_invariants.py` with INV-13 `enforced` refuses `test_trail_trim.py:183` (`skipif` in an enforcement file); at the hand-off it accepts.
- Self-mutation (tests only; optional): with `trail_logged`'s `before` hook removed, 5 of the file tests fail on the POSIX form and 5 on the Windows model (the four failure and stop tests and the listing failure).
- Population: the file tests of `test_trail_trim.py` marked `@posix` at the base: 12 functions (18 test items with their parameters); 12 unmarked after, 0 skips left in the file (`grep -c posix` = 0).

## Verifier
- Round 1, head 3e9d9bf3: PASS, 3 Low. The CI run on 3e9d9bf3: its `backend-windows` job is the proof of the Windows half: green, `test_trail_trim.py` 44 passed and none skipped on the Windows runner (8631 passed, 212 skipped in the job). The run's `frontend` job was red on one WebKit gallery test (`e2e/gallery/notices.spec.ts:142`, "the notices fit a phone"); no frontend file changed since 01bce238, whose CI run was green; reported to the orchestrator.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | c | No committed test ran `trail_logged`'s Windows mapping off Windows. Added `test_trail_trim_windows_fake.py`: the five tests that log or fail calls rerun over `FakeWin` (7 items); it kills H3 (the `remove` step dropped from `_logged_win`: 4 fail). |
| F2 | Low | c | `test_trim_race.py` (INV-13) still skips on Windows and no Windows-form race test exists: BL-0492 (lane S), listed as planned on INV-13's line. |
| F3 | Low | d | (a) INV-13's planned AI rule and dashboard changes now cite L6-03 (open, L-Assistant), noted in its row; (b) `trail_faults`' docstring says which calls `trail_logged` logs and which it does not. |

## Retro
- Build 45 min, fix 15 min, 1 verifier round, findings 0H/0M/3L. Cheaper gate: the Windows model run belonged in the hand-off as a committed test, not a scratch plugin (F1). Process checks: check_invariants 1 catch (the enforcement line's path rule, D4) / 0 false positives; pyright on Windows 1 catch (3e9d9bf3).
