# S0266: the status-look tests wait for the exit the parent can see (BL-0472)

## Brief
- Goal: fix the fault behind `backend/tests/platform/test_engine_client.py::test_a_look_while_the_call_lock_is_held_never_says_ready_for_a_dead_engine` ("a contended look said Ready for a dead engine"), seen twice on the `ci` workflow's Linux `backend` job: first in S0248 (CI on e655a049, passed on re-run; S0248 journal, Verifier notes), second on lane/engine's 31ecd329 (2026-12-08; 1 failed, 8795 passed). By IMP-0095 the second sighting is a fault, fixed here.
- Diagnosis (evidence below, Decisions): **the test, not the product.** The test waits for `ps` to show the killed engine as a zombie (`wait_until(lambda: not alive(pid))`), then looks. The look (`EngineClient.fresh_state` → `_projected`, and uncontended `_settle`) asks what the client defines as an observed death: the reaper's `group.exited` or the parent's `waitid(WEXITED | WNOWAIT | WNOHANG)` (`PosixGroupOps.leader_exited`). Linux holds back a thread-group leader's exit from its parent's `waitid` until every thread of the group has ended (kernel `delay_group_leader`), while `ps` already shows the leader as `Z`; the engine has a second thread (its parent watchdog). In that gap the look answers `Ready`, the state the client can know. This is BL-0344's rule (S0210), which fixed the shared helper `stopped(pid)` but left three tests waiting on `ps` alone; S0210's verifier judged them unexposed, which was wrong for two of them.
- Why the product is correct: "dead" for the client is the OS's report to the parent, the one source the reaper, the drain, the call path and the look share; before it, no part of the client can act on the death (the group id stays held, the drain cannot start). A `Ready` answered in that gap is a status read, not a write outcome: `fresh_state` has one caller, `GET /health` (`app.api.health`), which shows it; it is no write path's input (no write, gate or job reads it; every call goes through `call`, which answers a request racing an unseen death `crashed` once, ADR-0054 "never resent"). An engine can also die a moment after any look, so no look can promise more than "as last reported". Reading `/proc/<pid>/stat` for `Z` would add a second, Linux-only source of truth that the rest of the client could not act on.
- Implements: failure-modes E1 ("Between requests"), engine-jobs §5 "The status the user is shown" (S0177, BL-0094); BL-0344's helper (S0210).
- Capabilities: none changes (test-only).
- Invariants touched: none (no product code).
- Kind: test-only change to the backend suite (product code unchanged). Weight: Light ("test-only changes", Low class): verifier, one round.
- Risk class / lane: Low / light.
- Acceptance tests: the two status-look tests that waited on `ps` alone now wait on `stopped(pid)` and play Linux's held-back report on every POSIX OS (`HeldExitReport`: the armed child's exit is not reported to a non-waiting `waitid` for its first three asks, and a waiting `waitid` returns only after that):
  - `test_a_look_while_the_call_lock_is_held_never_says_ready_for_a_dead_engine` (the failing test);
  - `test_a_fresh_state_never_says_ready_for_an_engine_killed_between_requests` (same exposure: its uncontended `_settle` asks `leader_exited` while `SlowToNotice` holds the reaper);
  - `test_the_held_exit_report_plays_linuxs_rule` (the double itself: a zombie by `ps`, "not yet" three times, then the real report).
  Tests first: product code is unchanged, so no new test can fail on the base's product. The evidence instead is that each changed test, with its old wait (`ps` alone) and the played delay, fails on this Mac with the CI's message (Hand-off).
- Expected doc impact: BL-0472 row (new, closed by this slice); BL-0344's row and S0210's journal unchanged (history), this journal corrects S0210's "none is exposed".
- Neighbours (test helper only, no product mechanism): (1) ways in: the two looks (contended, uncontended) after a SIGKILL; (2) shares: `stopped(pid)` is the helper about 20 tests use (unchanged); `os.waitid` is patched for the test's duration only, and only for the armed pid; the reaper thread's waiting `waitid` is held until release, which every test releases before `close()` (the hang guard names a test that would not); (3) silent: the third `ps`-only wait, `test_a_job_call_on_an_engine_killed_while_idle_carries_its_signal`, stays: under the gap its call goes the request path instead of the settle and still ends `crashed` with `-SIGKILL` (the reply's end, then `EXIT_GRACE` reads the exit), so it is not exposed (Decisions).
- Bytes it protects: none (test-only).
- Mechanism questions: no mechanism added or hardened.
- Dependencies: none.
- Open questions: none.

## Decisions
- **The fault is the test** (agent). Evidence: (1) the CI assertion is the first after the contended look (line 3064 on 31ecd329): the `ps` wait had passed, so `ps` showed `Z`, yet both `group.exited` and the non-waiting `waitid` said "not exited"; the only path to `Ready` in `_projected` is `not (run.group.exited.is_set() or run.group.leader_exited())`. (2) Linux's `wait_consider_task` skips a zombie leader while `delay_group_leader` holds (thread group not empty); macOS has no such delay, which is why it never reproduced here and is Linux-only in CI. (3) With that delay played on this Mac (`HeldExitReport`), the test with its old `ps` wait fails with the CI's exact message, and with `stopped(pid)` it passes.
- **Play the delay in the tests, not only fix the wait** (agent): the played report makes both tests deterministic guards on every POSIX run, so a future wait on `ps` alone fails on the developer's Mac, not once in a while on Linux CI. Rejected: waiting on `fresh_state()` before the look (it settles the death and the test would stop testing the contended look; S0210 rejected it for the same reason); changing the client to read `/proc` (a second source the rest of the client cannot act on; nothing wrong in the product).
- **`test_a_job_call_on_an_engine_killed_while_idle_carries_its_signal` keeps its `ps` wait** (agent): exposed to the gap only in which path it takes (request vs settle), with the same outcome on both; S0210's verifier repro covered it.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none in product code. The test double `HeldExitReport` is pinned by `test_the_held_exit_report_plays_linuxs_rule`.
- Self-mutation: not applicable (no check guarding ledger data, finance, privacy or security changes).
- Tests-first evidence (product unchanged, so the base's product passes every test; the evidence is the old wait under the played rule): with `HeldExitReport` armed and the old `wait_until(lambda: not alive(pid))`, on this Mac (load 2.08, free 73%): `2 failed`, the contended test with the CI's exact message "a contended look said Ready for a dead engine", the uncontended one "a dead engine was reported Ready". With `stopped(pid)`: `3 passed` (the double's own test included), then 15 of 15 loops of the three. The double's test fails on the base commit (its fixture does not exist there).
- Population: the tests in `test_engine_client.py` that kill a real engine and then wait on `ps` alone (`grep "not alive(pid)"`): 3 found (the two changed, the one kept, Decisions); every other kill waits on `stopped(pid)` (20 places).

## Verifier

## Retro
