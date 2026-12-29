# S2508: the tests that replace a folder wait for the kernel's clock to move on (engine suite red on kernel 6.8)

## Brief
- Policy question (PROCESS.md §3.1): none: a test-harness defect, no product mechanism and no write outcome. The fix removes an inference (a folder made again at once always has a later creation time) and states the fact (the time moves with the kernel's clock).
- Goal: on the Linux mini PC (kernel 6.8.0-139, `CONFIG_HZ=1000`, ext4) three engine tests fail at `19b11de1`: `tests/fs/test_linux.py::test_a_folder_made_again_at_the_same_path_…` and `…::test_the_app_folders_identity_carries_its_creation_time_…`, and `tests/test_engine_lock.py::test_S0102_the_lock_refuses_…[replaced]`. CI (kernel 7.0.0-1020-azure) passes them. Every full push from this machine runs them.
- Vertical design: none.
- Implements: BL-0262's folder identity as built; no ADR.
- Capabilities: none changed.
- Invariants touched: none in product code. The changed tests guard the app folder's identity (INV-01's area).
- Kind and weight: test harness and one docstring; Light.
- Write path: none.
- Dependencies added: none.
- Boards: none (no screen).
- Acceptance tests: the three above, and every other test that removes a real folder and makes it again at its path (inventory below), pass repeatedly on kernel 6.8.
- Inferences: that a scratch file's change time and a new folder's creation time come from one clock (Linux's file timestamps). On another platform the helper waits for nothing.
- Expected doc impact: `port.FolderId`'s docstring states the limit; this journal.
- Neighbours: the identity's callers (`server.hold_engine_lock`, the save's step 8, the copy's folder mark, `app_folder`): unchanged.
- Open questions: none.

## Diagnosis (evidence)
- A script that makes, removes and makes again a folder at one path, 400 times per gap, on this machine: identical (inode number, creation time) in 385 tries with no gap, 143 with 0.5 ms, 0 with 1, 2 and 5 ms (`/tmp`; the home folder the same: 388, 155, 0, 0, 0). The failing test's own three times lie 1 ms apart: the kernel's tick.
- Consequence for the product: two folders are taken for one only when both were made within one tick, so the folder recorded at the start must be younger than a tick when it is replaced. Stated as a limit; no product change.

## Decisions
- A helper, `tests/clock_tick.py::wait_past_a_tick`, touches a scratch file until its change time differs from its first: a condition, not a sleep (EP-28). One copy in each package's tests, which share no code (agent).
- Not done: skipping the tests on old kernels (Kubuntu 24.04 is a platform users have) (agent).

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks, each with its must-not-pass test: none added; no assertion changed. The replaced-folder cases now wait before the folder is made again.
- Self-mutation: not run; test harness only.
- Population: tests that remove a real folder and make it again at its path, from `grep` of `rmtree(` and `.rmdir(` in both packages' tests, each read: `replace_folder` in `test_engine_lock.py`, `test_save_ops.py`, `test_app_folder_identity.py`; `_replace_folder` and the deleted copy's folder in `test_save.py`; the two in `test_linux.py`; and, missed at the hand-off (V1), one each in `test_instance_lock.py`, `test_agent_access.py`, `test_writes_end_to_end.py` and `test_recover_ops.py`. Left: `moved aside` (another inode number while the old folder exists), the fakes, Windows (the file ID), and removals with nothing made again.

## Verifier
- Round 1, head 5bf671de: FAIL (0 High, 1 Medium, 1 Low); 7 min. Attacks: 5 (base against head, the helper's clock over 3,000 remakes, 3 mutants of the identity all killed, an inventory sweep, the spec). A Light slice with no High takes no second round (PROCESS.md §3.5); both findings fixed here.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | c | Two tests with the same pattern had no wait and failed in 14 and 21 of 40 runs. Fixed in `test_instance_lock.py` and `test_agent_access.py`, and in two more that had not failed. |
| V2 | Low | d | engine-jobs.md §6.1 step 8, limit (4), said the creation time tells the two apart there. It now names the tick. |

- After the fix: the two missed tests and `test_app_folder_identity.py`'s replaced cases pass 40 of 40 runs each on kernel 6.8.

## Retro
- Build about 30 min, fix about 10 min, 1 verifier round, findings 0H/1M/1L. Cheaper gate: the inventory read each `rmtree` and `rmdir` hit's next lines instead of its name; the verifier's sweep did. Process checks: ruff's sleep ban 1 catch / 0 false positive
