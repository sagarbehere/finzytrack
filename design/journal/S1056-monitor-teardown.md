# S1056: the heavy-run gate's monitor tests remove their folder only when nothing writes into it

## Brief
- Policy question (PROCESS.md §3.1): none. The slice changes a test rig's teardown order and reports no write outcome; it adds no mechanism to the product. Corrected in fix round 1 (F1, F3): it also changes one line of behaviour in `scripts/heavy_gate.py`, the monitor's last `resume_all` no longer makes a removed folder again (the hand-off brief said `heavy_gate.py` was unchanged). The rig infers nothing the data does not state: it stops only the process the monitor's marker names by PID and start time (never a PID alone), and for a writer it cannot name it acts on a stated fact (the folder is renamed away), not on a guess about which processes write. Family history: `heavy_gate.py` had fix rounds in S1033 (rounds 1 and 2); none on this teardown.
- Goal: `TheMonitor`'s tests stop failing in tearDown. Two first sightings: next's CI run at 4ed688db, `repo-checks`, `test_a_monitor_killed_outright_is_replaced_and_the_pause_still_ends` errored with `OSError: [Errno 39] Directory not empty` on the slot folder (body passed); lane/dashboards' BL-2517, `test_a_paused_run_says_so_resumes_and_the_oldest_runs_on` raised `ProcessLookupError` at `os.kill(mon, SIGKILL)` (the monitor ended between `running(mon)` and the kill). Cause: `TheMonitor.tearDown` ran `super().tearDown()` (which removes the folder) before it stopped the monitor, and the monitor writes into the folder until it ends. Its last log line is written after its marker (`monitor.json`) is removed, so a monitor may also be one the marker no longer names; a monitor a holder launched just before it was killed is another.
- Vertical design: none
- Implements: S1033 (the monitor), BL-0626; no ADR touched
- Capabilities: none (test rig)
- Invariants touched: none (INV-24's hooks still run; no real data)
- Kind and weight: tooling (meta-tests run by every push and CI); Light, one verifier round, no mutants
- Write path: none
- Dependencies added: none
- Boards: none
- Acceptance tests: `scripts/tests/test_heavy_gate.py::TheMonitorRigsTeardown` (new): the named monitor has ended before the folder is removed; a monitor no marker names cannot write into the folder being removed; a monitor that ends just before it is stopped is not an error (BL-2517). All three fail on the base with the CI's own `Directory not empty`.
- Expected doc impact: backlog row BL-1158 (number given by the orchestrator: S1055 holds BL-1155 to BL-1157); no user or generated docs
- Neighbours: (1) ways in: every `Rig` subclass's tearDown goes through the same order now (stop gates, `stop_writers`, rename, remove); only `TheMonitor` names a writer. Other classes checked: `Watchdog` stops its sleepers before `super().tearDown()` (they write nothing); `TheMonitorsEndReason` runs its monitor in process and it has returned; `TheCheckTimer`'s writer is waited before its folder goes; `Reclaim` leaves commands that only poll a stop file. (2) shared: `scripts/heavy_gate.py`: the monitor's write after its marker's removal is right for the shared folder, which is never removed. The hand-off claimed it never makes the folder; that was false (fix round 1, F1): its last `resume_all` took the mutex with `create=True` and could make the removed folder and the rig's temp folder again. Now `resume_all` never makes the folder (a folder gone means nothing held or paused), which is what makes the rename a fence. (3) silent: the rig must not signal a reused PID: the marker's start time is compared with `identity(pid)` first.
- Open questions: none

## Decisions
- The fix is in the test rig, plus (fix round 1, F1) one defect in `heavy_gate.py`: `resume_all` made the folder (`mutex()` defaults to `create=True`), so a monitor ending after its folder was removed made it again, against `mutex`'s own docstring ("a removed folder ends the monitor"). It now takes the mutex with `create=False` and returns nothing when the folder is gone; the same holds for `resume` by hand, where a missing folder has nothing to resume. Every other path a monitor runs after its marker's removal (`mutex(create=False)`, `MachineLog.write`) only opens files in an existing folder. The monitor writing its last line after removing its marker is deliberate: the marker is removed under the mutex so a later claimer starts another monitor. (agent, 2026-12-29)
- Two parts, because killing the named monitor alone cannot cover the monitor no marker names (the likely CI case: the test's holders had ended, so the monitor was ending, its marker already gone): stop the named one and wait (bounded, `wait_until`'s 60 s backstop), then rename the folder before removing it. An unnamed monitor ends by itself within about one step once the folder is gone; the test does not wait for it (it is not the test's child and cannot be named safely). (agent)
- Determinism: the race is reproduced without timing by a stand-in monitor that adds a file every millisecond and by recording, at the moment removal starts, whether it runs and whether its folder is still at the path it writes to; BL-2517 by an `os.kill` that ends the process and then raises `ProcessLookupError`. (agent)
- `stop_writers` is a hook on `Rig` (empty) overridden by `TheMonitor`, replacing `TheMonitor.tearDown`; so the order is written once. (agent)

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks, each with its must-not-pass test (hand mutants of the fix, each run against `TheMonitorRigsTeardown`): drop the `stop_writers()` call → `test_the_named_monitor_has_ended_before_the_folder_is_removed` and the BL-2517 test fail; drop the rename → `test_a_monitor_no_marker_names_cannot_write_into_the_folder_being_removed` errors (`Directory not empty`); drop the `ProcessLookupError` tolerance → `test_a_monitor_that_ends_just_before_it_is_stopped_is_not_an_error` errors. All three killed.
- Self-mutation: not required (tooling, no guard of real data); the three hand mutants above.
- Population: none claimed beyond the `Rig` subclasses listed under Neighbours (all in the one file).
- New regexes: none.

## Verifier
- Round 1, head 37a7306d: PASS WITH FINDINGS (0 High, 1 Medium, 2 Low), 12 wall minutes. Light: the only round; all three fixed in the lands commit.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | c | The rename was no fence: the monitor's last `resume_all` used `mutex()` with `create=True` and could make the removed folder again. `resume_all` now never makes the folder; `test_the_real_monitor_ending_after_the_teardown_makes_no_folder` (the verifier's repro, real monitor) and `TheMonitorNeverMakesItsFolder`. |
| F2 | Low | c | Mutants removing the identity check and the bounded wait survived. `test_a_marker_naming_another_process_start_signals_nothing` and `test_the_rig_waits_for_the_monitor_to_end_after_the_signal` (a late signal) kill them. |
| F3 | Low | d | The brief, the rig's docstring and BL-1158 said `heavy_gate.py` was unchanged and the monitor never makes its folder. Corrected with F1. |

## Hand-off, fix round 1
- Hand mutants, each run against `TheMonitorRigsTeardown` and `TheMonitorNeverMakesItsFolder`, all killed: identity check removed → the wrong-start test; wait after SIGKILL removed → the late-signal test; `resume_all` back to `create=True` → both F1 tests; rename removed → the unnamed-monitor test; `stop_writers` call removed → three tests; `ProcessLookupError` tolerance removed → the BL-2517 test. The named-monitor tests' stand-in now stays until signalled, so removing the stop fails them deterministically (before, the stand-in could end by itself after the rename).
- The verifier's `repro_recreate.py` against the fixed tree: no folder left.

## Retro
- Build 45 min, fix 30 min, 1 verifier rounds, findings 0H/1M/2L. Cheaper gate: a test that runs the real monitor through its end against the rig would have found F1 before the hand-off. Process checks: privacy scan 0 catch / 1 false positive (a CI run ID read as an account number). Owner touches: 0.
