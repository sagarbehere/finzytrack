# S0298: The trim's race test runs on every OS

## Brief
- Goal: `backend/tests/platform/test_trim_race.py` (INV-13; S0244's V1) runs on every OS through the trail form that OS uses, with no `TRAIL_POSIX` skip: on Windows the trim's removals are held at `WinCalls.remove` and the read's steps at `WinCalls.open_read`; on macOS and Linux at `FileCalls.unlink` and the POSIX `_read`, as today. Then the file joins INV-13's Enforced-by line (its planned sentence on BL-0492 removed) and BL-0492 closes at landing.
- Base: 03030522.
- Vertical design: none.
- Implements: BL-0492 (S0283 verifier F2); shared-layer §3.2's stated limit (a read racing the trim sees a change whole, its pending record alone, or nothing); S0246's two forms; S0283's pattern (`trail_logged`, `test_trail_trim_windows_fake.py`).
- Capabilities: none changed.
- Invariants touched: INV-13 (Enforced-by line only; status stays `enforced`); INV-24 (every folder is the test's own).
- Kind: tests and docs only, no product code; Light, verifier one round. If product code has to change, the slice stops and reports.
- Risk class / lane: Low / light.
- Acceptance tests: `test_trim_race.py`'s two parametrized tests (10 schedules each), rewritten to hold the trim and step the read through this OS's form; the same tests over the Windows form's model off Windows (`test_trim_race_windows_fake.py`, over `FakeWin`, as S0283 F1). Base-failing check: on the base, `check_invariants.py` with `test_trim_race.py` on INV-13's Enforced-by line refuses it (a Windows skip in an enforcement file), and `test_trim_race_windows_fake.py` does not exist; after, both pass. The POSIX half is `@regression-guard` by nature (S0244's behaviour); the real Windows half runs only on the Windows runner, so CI's `backend-windows` job is its proof (the orchestrator runs CI).
- Expected doc impact: INVARIANTS.md INV-13 (Enforced-by gains the race test; the planned BL-0492 clause removed); backlog BL-0492 done at landing; `TRAIL_POSIX` stays (other files use it).
- Neighbours: test-only, no product mechanism; (1) ways in: each schedule on each form (this OS's, the Windows model); (2) shared: `FakeWin` (unchanged), `trail_files._read` monkeypatched on POSIX only for the test; (3) silent: no product module, no gate script.
- Which real setup needs this, and can a policy forbid the rest? Windows, a supported OS; nothing to forbid. Has this family needed two or more fix rounds? The Windows trail hooks (S0246/S0247/S0258: S0258 was a red Windows job from a hook that covered only the POSIX call); so the Windows mapping is checked off Windows over `FakeWin` as a committed test, and CI's Windows job is named as the proof.
- The bytes it protects: none (tests); the outcome kept truthful is INV-13's Enforced-by line.
- Open questions: none.

## Decisions
- D1 (agent): one file, each OS's own form, no platform branch in the test bodies: `forms()` builds the trimming trail (each removal held until the schedule releases it) and the reading trail (stepped before each record it reads) over the form the product picks for this OS: `FileCalls.unlink` and the POSIX `trail_files._read` (the POSIX form reads records outside `FileCalls`, so the read is still stepped there by a monkeypatch, as before), or `WinCalls.remove` and `WinCalls.open_read` over `real_win_calls()` on Windows. Rejected: reusing `trail_logged`'s `before` hook for the removals (it runs before a call only, so the stepper could learn a removal finished only from the next logged step, an indirect order the test would silently depend on).
- D2 (agent): the Windows mapping is a committed test off Windows (S0283's retro: a scratch run belonged in the hand-off as a test): `test_trim_race_windows_fake.py` collects the two tests again and overrides the `windows_model` fixture with a fresh `FakeWin` per trail; it checks that both removals went through the model's `remove`, that the read opened records through its `open_read` (when a record was left to list), and that every handle closed. It is not on INV-13's line: it skips on Windows (a module-level skip, which `check_invariants` refuses in an enforcement file, as S0283 D1).
- D3 (agent; widened by fix round 1, V2): whatever the trim answers or raises in its thread is kept and asserted after the join (`(1, 0)`, nothing raised), so a Windows refusal at a removal or at the folder's flush after it fails the test by name instead of as a thread warning.
- D4 (agent): the real Windows calls run only on the Windows runner; there is no platform reason they cannot: the reader's record handles share deletion (`open_in`, `FILE_SHARE_ALL`), the two folder handles share reading and writing, and the schedule never holds a record open across a removal (the read's step runs before its open, and each read closes before the next step). CI's `backend-windows` job is the proof (the orchestrator runs CI).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed in product code or gates (`check_invariants.py` untouched). The slice's gate fact: on the base (03030522) `check_invariants.py` with `test_trim_race.py` on INV-13's line refuses it (`test_trim_race.py:30: skipif switches a test off in an enforcement file`); at the hand-off it accepts.
- Self-mutation (tests only; optional; `scripts/mutants.py`, plans `s0298-posix.toml` and `s0298-model.toml` in the session scratchpad; the copy runs the checkout's backend venv with `PYTHONPATH=src`, after asserting `app` is imported from the copy): the reader's half of the rule, on both forms: `TrailFiles.read` reading the outcome before the pending record, and `scan` doing the same: 2 tried, 2 killed on the POSIX form (`test_trim_race.py`); 2 tried, 2 killed over the Windows model (`test_trim_race_windows_fake.py`).
- Population: the tests of `test_trim_race.py`: 2 functions (20 items with their schedules), all run on every OS after, 0 skips in the file (`grep -c TRAIL_POSIX` = 0); the same 20 items over the model off Windows.

## Verifier
- Round 1, head cf205e8a: PASS WITH FINDINGS, 1M/2L. Attacks: 11 (base-failing check, four spec mutants killed on both forms, fixture override, cross-thread state, real Windows semantics). The CI run on cf205e8a: `backend-windows (rest)` green, all 20 `test_trim_race.py` items passed on the real Windows calls, none skipped.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | c | The race passed vacuously when the read hook never fired (every schedule became "after the read"). `raced` now takes the records the reader opens (2 for `read`, those left listed for `scan`) and asserts each was stepped through the form and every schedule point up to them was reached; the verifier's `hook_dead_win` and `hook_dead_posix` mutants now fail. |
| V2 | Low | c | A trim raising after its removals was only a thread warning. The trim's answer or exception is kept and asserted after the join; `trim_raises_after` now fails all 40 items. |
| V3 | Low | d | The model file's skip reason named `test_trail_windows.py`. It has its own reason, `TRIM_RACE_WINDOWS_MODEL`, naming `test_trim_race.py`; S0283's `TRAIL_WINDOWS_MODEL` stays for its two files. |

## Fix round 1
- Tests only (`test_trim_race.py`, `test_trim_race_windows_fake.py`, `tests/windows_pending.py`); no further review round needed (PROCESS.md §3 step 7: a fix that changes only tests needs none). Proof: with the verifier's plugin at the fix, `hook_dead_win` 19 failed and 18 errors, `hook_dead_posix` 19 failed, `trim_raises_after` 40 failed, the spec mutants still killed (`read_swap` 2, `scan_swap` 2, `trim_swap` 10, `win_read_none` 3 failed); at cf205e8a the first three passed all 40.

## Retro
- Build ~15 min, fix ~10 min, rounds 1, findings H0/M1/L2. Cheaper gate: none; the verifier's dead-hook mutant (a race test that passes without racing) is the useful shape for every hook-scheduled test. verifier 3 catch / 0 false positive; privacy scan 0 catch / 1 false positive (a CI run number read as an account number).
