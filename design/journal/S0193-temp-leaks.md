# S0193: test runs leave nothing in the temp folder

## Brief
- Goal: BL-0346. The user's temp folder held about 58,000 entries, about 7,000 new per day, almost all `tmp*` folders made by this repo's test runs; `fseventsd` was pinned and the gates took about double their time. Find every test that leaves a temp entry, make it clean up, and add a check that fails a run that leaves an entry behind, counting only what that run made.
- Implements: owner, 2026-11-30: "Clean up + fix the leak (Recommended)" (BL-0346). No ADR or spec covers the test harness's temp use; EP-28 (test design) is where the rule goes.
- Capabilities: none (test harness only).
- Invariants touched: none. INV-24 holds: the check deletes only the folder its own run made.
- Kind: tooling (tests and test harness; nothing shipped). Run by every agent session (the Stop hook's meta-tests), every suite run and the push gate, many times a day. Review row "Tooling, gates, measurement": one verifier round, the stop rule.
- Risk class / lane: Low / light.
- The bytes it protects: none (no ledger or user data). It protects the machine's temp folder and gate time.
- Which real setup needs this, and can a policy forbid the rest? Every developer machine running the suites. A policy ("tests clean up", EP-28) is the rule; the check is how the rule is held, since 14 sites broke it unnoticed.
- Has this mechanism or its family needed two or more fix rounds before? No (a new check).
- Dependencies added: none.
- Design (from the orchestrator's suggestion, taken first because it is simpler): each runner makes one folder of its own inside the temp folder it was started in and points `TMPDIR` at it before any test runs, so every process inherits it; at the end the folder is listed (entries that are not a test's are named and allowed: pytest's own `pytest-of-*`, uv's `uv-<hash>.lock`, Node's `node-compile-cache`), the run fails on any other entry, and the folder is removed whether the run passed or not. Only entries in the run's own folder count, so other programs, parallel xdist workers and concurrent runs cannot fail it.
- Acceptance tests (new, fail on base): `backend/tests/test_temp_guard.py` (own folder; hooks wired; a clean run passes and leaves nothing; must-not-pass: a left folder, a left `NamedTemporaryFile(delete=False)` and a read-only folder fail the run, in one process and with xdist workers, and are removed; a failing run stays failed), `engine/tests/test_temp_guard.py` (own folder; hooks wired), `scripts/tests/test_temp_guard.py` (the two guard files are identical), `scripts/tests/test_run_meta_tests.py::OwnTempFolder` (same three shapes for the meta runner, uv's lock allowed, a look-alike `uv-x.lock.txt` refused), `scripts/tests/test_mutants.py::test_each_run_has_its_own_temp_folder_removed_with_its_copy`, `frontend/tests/unit/tempGuard.test.ts`.
- Expected doc impact: EP-28 rule and enforcement line; the runner's docstring; backlog row. No user docs.
- Open questions: none (nothing hits the escalation rubric).

## Decisions
- One mechanism per runner, a per-run `TMPDIR` folder, rather than a before/after snapshot of the shared temp folder: a snapshot cannot tell this run's entries from other programs' (the inventory below saw another session's meta-test run land 51 entries in the shared folder during a backend run), and the folder also keeps a leak from reaching the shared folder at all (agent).
- pytest's own `tmp_path` folders stay where pytest put them before, with pytest's own retention (the newest three runs), by setting `PYTEST_DEBUG_TEMPROOT` (pytest's documented variable) to the starting temp folder unless already set. The first build kept them inside the run's folder and removed them at the end: that added 4.6 s to every backend run (55,201 entries removed at the end; measured). Consequence, stated as a limit: what a test leaves inside its `tmp_path` is pytest's to prune, never reported (agent).
- The two pytest suites share one guard file, kept as two identical copies (`backend/tests/temp_guard.py`, `engine/tests/temp_guard.py`) with a meta-test holding them equal, rather than one file imported across the two environments: each suite's pyright and import rules stay as they are (ADR-0054 keeps the environments apart). Its behaviour is tested once, in the backend (agent).
- The conftests wire the guard by naming its three hook functions (`pytest_configure = temp_guard.pytest_configure`, …), not with `pytest_plugins` (refused in a conftest below the rootdir); a test checks that each hook is registered (agent).
- On Windows the guards also set `TEMP` and `TMP` (Python reads `TMPDIR` first; other programs read `TEMP`/`TMP`) (agent).
- `scripts/mutants.py` already removed its copies; it now also gives each run's command a temp folder beside its copy, removed with it, so a timed-out (SIGKILLed) test run's leftovers go with the copy instead of to the shared folder (agent).
- vitest gets the same guard through its global setup, which runs in the main process before any worker starts (checked: the workers see the run's folder, and a teardown that throws makes `vitest run` exit 1). Its three temp users already cleaned up; the guard keeps it so (agent).
- The pre-push hook's own `mktemp -d` report folder is removed at its end already; the hook itself gets no folder of its own (its suites have theirs; the other checks left nothing in the inventory) (agent).
- The rule lives in EP-28 (test design, a tightening agents may approve), not in PROCESS.md (agent).

## Inventory (by behaviour; base 02575f36)
Each suite ran once with `TMPDIR` pointed at a fresh empty folder (everything in it is that run's), with a snapshot of the shared temp folder before and after for anything that escaped through an environment without `TMPDIR`.

| Suite (command as the gate runs it) | Entries left per run | Escaped to the shared folder | Source |
|---|---|---|---|
| backend pytest (5,522 passed) | 0 (pytest's own folder only) | 0 attributable (51 seen, all another session's meta-test fixtures, by content and timestamps) | none |
| engine pytest (12,632 passed) | 1 | 0 | `tests/mirror/test_checksums.py::test_the_generator_hashes_…`: a child's `tempfile.mkdtemp()` (now `tmp_path`) |
| meta-tests (1,083 tests) | 52 | 0 | 38: `test_build_sidecar.py` (10 `mkdtemp` sites), 13: `test_check_cargo_age.py` (4 sites), both now `scratch(self)` with `addCleanup`; 1: uv's lock file (not a test's) |
| oracle tests (343) | 1 (uv's lock file) | 0 | none |
| vitest (606) | 1 (`node-compile-cache`, Node's cache) | 0 | none |
| cargo tests, pyright, knip, vue-tsc, eslint | 0 | 0 | none |

Per module, the meta-tests were also run one module at a time (41 modules) to attribute: only the two modules above left entries (plus uv's lock from the four that run uv). The 7,000 a day fit the Stop hook running the meta-tests about 135 times a day (51 each). After the fix every suite left 0 entries (the guards would have failed otherwise) and 0 reached the shared folder.

A static list (every `mkdtemp`, `mkstemp`, `NamedTemporaryFile`, `TemporaryDirectory`, `mktemp`, `mkdtempSync` in the test folders, scripts and hooks: about 120 sites) found no other test site without cleanup: the rest are context managers, `addCleanup`, `tmp_path_factory`, inside a test's own temporary folder, or tools that are not run by a suite (measurement and oracle scripts, run by hand or by tests with their own `TMPDIR`).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - pytest guard (`tests/temp_guard.py`, backend and engine) → `backend/tests/test_temp_guard.py::test_must_not_pass_a_run_that_leaves_an_entry` (one process and xdist workers; folder, file, read-only folder), `test_a_failing_run_stays_failed_and_its_folder_is_removed`; wiring in each suite → `test_the_conftest_wires_every_hook`, `test_this_run_has_its_own_temp_folder` (both suites); copies equal → `scripts/tests/test_temp_guard.py`.
  - meta runner guard (`scripts/run_meta_tests.py`) → `test_run_meta_tests.py::OwnTempFolder::test_must_not_pass_a_run_that_leaves_an_entry` (incl. a name that only looks like uv's lock).
  - vitest guard (`frontend/tests/tempGuard.ts`) → `tempGuard.test.ts` "fails a run that leaves an entry, and removes the folder".
  - Must-fail on base: each new test fails on 02575f36 (missing module, or base runner/mutants: 2 of 3 `OwnTempFolder` tests and the mutants test fail; the third, a failing run, is a companion). The three fixed leaky tests pass on base by themselves; their evidence is the guard: with the base versions, the engine's test run exits 1 with "left 1 entries" and the cargo-age module under the new runner fails with "left 13 entries".
- Self-mutation: not run (optional on tooling; the guards protect no ledger data, finance result, real-data privacy or product security).
- Population: the suites the gate runs (backend, engine, meta-tests, oracle tests, vitest, plus the gate's tools), each run by behaviour as above; counts in: 6 suites/tool groups, 41 meta-test modules; out: 3 leaking test sites groups (14 call sites in 2 meta-test modules, 1 engine test), all fixed.
- Gate time (wall, same commands, same machine, one run each): backend 52 s → 51.6 s; engine 57 s → 58.6 s; meta-tests 45 s → 55.7 s and 54.9 s, bound by `test_push_gate:HookModes` (55 s, a unit this slice does not touch; the gate timer's last 20 meta-test times range 41-72 s), so within the usual spread; oracle 11 s → 10.9 s; vitest 7 s → 6.8 s. The guards' own work is one `mkdtemp`, one listing and the removal of a near-empty folder per run.
- Stated limits: a process started with an environment without `TMPDIR` writes to the shared temp folder, unseen (none found); a run killed outright (SIGKILL, power loss) leaves its one folder; what a test leaves inside its pytest `tmp_path` is pytest's to prune; a nested pytest run inside a meta-test would put its `pytest-of-*` in the meta run's folder and be reported (none exists); Playwright's acceptance runs are not guarded (not in the push gate; their launcher removes its own roots); `python3 -m unittest` run directly has no guard (the runner is the gate's and the Stop hook's way).

## Verifier
### Round 1 (head f0fa4316): PASS WITH FINDINGS, risk Low
Tooling row (PROCESS.md §3): one round; the orchestrator judged that none of the fixes makes a guard riskier, so they land in one landing commit without a fresh round.

| # | Sev | Finding | Disposition |
|---|---|---|---|
| F1 | Medium (c) | `test_push_gate.py::DocsSelectionInventory` failed: the three guard files reach `design/` by the scan's rule (an `os.walk` / `readdirSync`) and were in neither list; the hand-off's "meta-tests green" was false | Fixed: each reviewed (each walks only the run's own temp folder) and added to `NOT_READERS`; meta-tests run green on a clean tree before the commit |
| F2 | Low (c) | vitest teardown's `rmSync` threw ENOTEMPTY on a read-only folder a test left: the run folder escaped and the error hid the "left entries" message | Fixed: folders made writable first (folders only, links not followed), the leftovers named first, then a removal failure added to the message; test "names what a test left read-only, and still removes the folder" (failed on f0fa4316 with ENOTEMPTY) |
| F3 | Low (a) | `temp_guard.remove()` (both copies) and `run_meta_tests.end_temp_folder()` chmodded every non-link file, changing a hard-linked file outside the run folder | Fixed: only folders are made writable (removing an entry needs write permission on its folder, not on the entry); on Windows a read-only file is cleared only when it has one link (the owner's rule of 2026-11-19 for the read-only attribute), so a read-only file with a second link stays there (stated limit). Tests `test_the_removal_never_changes_a_file_outside_through_a_hard_link` in `backend/tests/test_temp_guard.py` and `test_run_meta_tests.py::OwnTempFolder` (both failed on f0fa4316: mode 0o444 became 0o700); the two guard copies byte-identical |
| F4 | Low (c) | `checksums.forget_copied_modules()` keyed on `tempfile.gettempdir()`, which no longer holds pytest's `tmp_path` | Fixed, not removed: the conftest's after-test drop covers modules a test imports but not between the loads of one test or of a wider-scoped fixture, and `parity.fresh_plugins` only after a load it wraps; it now keys on both the temp folder `tempfile` answers (the generator's copies) and `PYTEST_DEBUG_TEMPROOT` (pytest's, set by the guard), which is what it saw before S0193. Test `test_a_module_imported_from_another_copy_is_forgotten_before_a_load` (failed on f0fa4316). Limit: a run with `--basetemp` outside both is not seen (as before) |
| F5 | Low (c) | no test of the `pytest-of-` allowance | Added `test_only_pytests_own_folders_are_not_a_tests_entry` (`pytest-of-x` allowed; `pytest-ofx`, `a-pytest-of-x` refused); it passes on f0fa4316 too: a coverage test, the code was right |
| F6 | Low (d) | vitest guard on Windows: Node's `os.tmpdir()` reads TEMP/TMP | Fixed (the cheap way, as the Python guards): on Windows the guard sets and restores TEMP and TMP too; header updated. Not run on Windows (vitest runs on ubuntu only in CI) |

Stated limit (not fixed): the inner runs of `backend/tests/test_temp_guard.py` rely on the outer conftest having exported `PYTEST_DEBUG_TEMPROOT`; run alone with another plugin set, their `pytest-of-*` would land in the inner run's folder (allowed by name, so not reported).

## Retro
The hand-off said the meta-tests were green; they were not (F1), most likely because the last whole meta-test run predated the three guard files and was not repeated on the final tree; the lesson is to run `run_meta_tests.py` on the exact hand-off tree, last.
