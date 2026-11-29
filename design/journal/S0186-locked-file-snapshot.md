# S0186: A snapshot that can stand a locked file on Windows

## Brief
- Goal: BL-0343. Four S0176 tests fail on the Windows runner because `backend/tests/tree_state.py` reads every file's bytes and Windows refuses a read of `locks/instance.lock` while `LockFileEx` holds it (the lock covers the whole file, `windows_files.WHOLE_FILE`, so no unlocked range is left to read). Give the snapshot a Windows form for that one file: a caller names the files a byte-range lock may hold (`held=`); for such a file, on Windows only and only when the read fails with `ERROR_LOCK_VIOLATION`, the entry is an explicit `Locked(size, dev, ino)` with its mtime and mode, never a skip. Every other file, every other error and every caller that names no file keep the full byte comparison.
- Implements: BL-0343; S0176's tests of ADR-0062 decision 3 ("changes nothing").
- Capabilities: none (test tooling; the lock's CAP rows are unchanged).
- Invariants touched: none. The helper backs tests of "changes nothing" (INV-29/INV-30 style) on test folders only; it touches no real data and no privacy guard, so INV-23/INV-24 are not touched.
- Kind: tests only (test tooling, ships nothing; runs in every backend suite run). Review row: "Tooling, gates, measurement", one verifier round.
- Risk class / lane: Low / light.
- Acceptance tests: the four BL-0343 tests green on the Windows runner (they pass `held=` for the instance lock); new `backend/tests/test_tree_state.py`: a held file that is readable keeps its bytes; must-not-pass: a held file unreadable for another reason (POSIX: mode 000; Windows: a sharing violation) still raises; a locked file not named in `held` still raises (Windows); a locked held file is recorded as `Locked` and a change to its size or mtime is seen (Windows).
- Expected doc impact: the helper's docstring; the backlog row; no user docs, no ADR.
- EP-23 reuse: the engine's `tests/test_copy_ops.py::_digest` stands a locked file by its size on any `PermissionError` on Windows (S0146). Same approach (metadata in place of bytes), made narrower here: only named files, only `ERROR_LOCK_VIOLATION` (read again through the sidecar's own `windows_files.read_shared`, which reports the Win32 code; Python's own read maps it to a bare `EACCES`), and identity added. No engine import (ADR-0054).
- Dependencies added: none.
- Which real setup needs this / can a policy forbid it: the Windows runner's suite (BL-0290); not a product mechanism. Fix-round history of this family: none (tree_state is new in S0176).
- Open questions: none.

## Decisions
- `held` is an opt-in list of relative names, not a blanket tolerance: callers that name nothing get exactly the old behaviour (agent).
- The lock is told apart by its Win32 code, not by `PermissionError`: Python's `FileIO` reads through the C runtime, which maps `ERROR_LOCK_VIOLATION` (33) and `ERROR_ACCESS_DENIED` (5) both to `EACCES`, so the bytes are read again through `windows_files.read_shared` (a `ReadFile` whose `OSError` carries `winerror`) only after the plain read failed (agent).
- A file read once as bytes and once as `Locked` compares unequal: a held lock that comes or goes between snapshots shows as a change (conservative) (agent).
- The engine's `_digest` (S0146) is left as it is: it guards a different file (the legacy app's lock during a copy) in the engine's own tests, outside this slice; narrowing it would be a separate change (agent).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - `tree_state` accepts a file whose bytes it cannot read only when it is named in `held`, the OS is Windows and the re-read fails with `ERROR_LOCK_VIOLATION` → `test_must_not_pass_a_locked_file_not_named_held_still_fails` (named-ness), `test_must_not_pass_a_held_file_another_program_opened_unshared_still_fails` (a sharing violation is not the lock), `test_must_not_pass_a_held_file_unreadable_for_another_reason_still_fails` (POSIX mode 000), `test_a_held_file_that_can_be_read_keeps_its_bytes` (a named readable file keeps its full bytes);
  - the `Locked` form still sees a change → `test_a_change_to_a_locked_held_file_is_seen` (mtime alone, then size alone), `test_a_locked_held_file_is_recorded_as_locked_with_its_size_and_identity`.
- Self-mutation: not run (optional on tooling; the helper guards tests on test folders, not ledger data, finance results, privacy or security). The Windows-only branches cannot be exercised on macOS; they are proven by the runner (see Windows proof).
- Population: the callers of `tree_state` (`grep -rln tree_state backend/tests`): `tests/platform/test_instance_lock.py` (3 snapshots name the instance lock; the link test names nothing), `tests/test_main.py` (the held-app-folder test names it for the app folder only, not the cache; the argument test names nothing), `tests/workspaces/test_registry.py` (names nothing: full byte comparison). 3 callers, 2 changed.
- Gates (macOS): backend suite 4108 passed, 14 skipped, 22 xfailed (`FT_REQUIRE_PROCESS_TESTS=1`, `-n auto`); `scripts/pyright_platforms.py backend` 0 errors on Darwin, Linux, Windows; ruff check and format clean.
- Base-commit failure: every new test calls `tree_state(..., held=...)` or imports `Locked`, neither of which exists on the base (collection fails with `ImportError` there); the four BL-0343 tests fail on the base on the Windows runner (S0185's run).

## Windows proof
- Run 1 (manual `ci.yml` on the hand-off `33449ba9`): `backend-windows` success, 3875 passed, 69 skipped, 22 xfailed; the four BL-0343 tests PASSED; of the new module, five PASSED and the POSIX mode-000 test skipped with `NO_MODE_BITS`. `repo-checks`, `frontend`, `engine`, `oracle-unit`, `shell` success. `backend` (Linux) failed on one test S0186 does not touch, `test_engine_client.py::test_an_engine_that_died_between_requests_is_restarted` (`crashed` where `Pong()` was expected); 25 of 25 local reruns pass; not a known flake, so it is a new row, BL-0344. `engine-windows` was still running at the report (engine untouched).

## Verifier
- Round 1, head fa4db356: **PASS WITH FINDINGS**, risk Low, no High or Medium. Tooling row, so no fix round (PROCESS.md §3 step 7; IMP-0066); both findings are handled in the landing commit (docs only). The verifier confirmed that S0186 cannot have caused CI run 1's Linux `backend` failure (it touches neither that test nor anything it imports) and that BL-0344's row describes it accurately.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | d | `tree_state`'s first docstring paragraph said without condition that two equal states mean nothing was written. Fixed: the qualifier for a file recorded `Locked` (its size, identity, mtime and mode; the lock keeps every other writer out). |
| F2 | Low | c | No Windows test for a named file refused with access denied (an ACL deny); the code re-raises it (winerror 5 is not `ERROR_LOCK_VIOLATION`). Dropped as one line in the helper's stated limits (tooling row, IMP-0066). |

## Retro
- Build about 10 min, fix 0 min (landing docstring only), by commit times; 1 verifier round, findings 0H/0M/2L. Cheaper gate: none needed; the Windows runner was the only place the branch could be proven, and run 1 proved it. Process checks: the Windows runner 1 catch (S0185's run found BL-0343) / 0 false positive; the Linux `backend` job 1 catch outside the slice (BL-0344) / 0 false positive.
