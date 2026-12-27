# S1039: the engine group's drain test on Linux CI (BL-1005)

## Brief
- Goal: diagnose BL-1005 before fixing it: `backend/tests/platform/test_engine_group.py::test_a_member_forking_in_a_loop_does_not_outlive_the_drain[no lock]` failed twice on Linux CI ("run 4: 1 members outlived the drain", 2026-12-16 on 71d8dfbd; "run 5: …", 2026-12-26 on 89f7b33d) and passed on each rerun. Is it the test's count (`alive_members` counting a member that had already ended) or a real drain gap (the Linux drain missing a member forked during the group's SIGKILL, BL-0190's race)? A real gap is fixed in product code and weighs Full; a test count is fixed in the test, Light, never by retrying or by a wider timeout.
- Vertical design: none (a platform test; no screen).
- Implements: `design/specs/engine-jobs.md` §5.2 (the drain, "no live member" per OS) unchanged; PROCESS.md §9 and IMP-0120 (flakes fixed by cause).
- Capabilities: none changed (CAP-DATA-ENGINE-JOBS's drain test only).
- Invariants touched: none.
- Kind: a test of shipped code; the change is test-only (see Diagnosis). Light, one verifier round (PROCESS.md §3, review budget: test-only changes).
- Risk class / lane: Low / light.
- Bytes it protects: none (the test's own count of live members; the drain it checks is unchanged).
- Which real setup needs this: CI's Linux runner (both sightings); no policy can forbid an init process reaping zombies while the test lists the group.
- Family history: the drain needed S0057's rounds, S0073 and S0075 (BL-0190, BL-0158); this slice changes no drain code, so no options note is due.
- Acceptance tests: new `test_engine_group.py::test_alive_members_counts_neither_a_zombie_nor_a_dead_member` (a `ps` listing with a member in state `X`; fails on the base, whose `alive_members` counts it); the existing `test_a_member_forking_in_a_loop_does_not_outlive_the_drain[lock|no lock]` unchanged in its must-not-pass power (it still fails on the one-signal drain, Hand-off).
- Expected doc impact: BL-1005's row (in-progress at hand-off, done at landing); no ADR, no spec change (the spec's Linux rule is the drain's, which is unchanged), no user docs.
- Neighbours: (1) every way in: `alive_members` is used by the forking test's survivor count, its "started forking" wait and `our_group`'s clean-up (`ended`); each now ignores a dead (`X`) member as it ignored a zombie. (2) shared: `group_members` (every state) still decides the test's final "group cleaned up" wait, unchanged. (3) silent: the drain (`engine_group.live_member_in_proc`) still counts `X` as live, so nothing in the product changes.
- Open questions: none.

## Diagnosis
- **Both sightings name the survivor's state, and it is `X`.** pytest's assertion rewrite printed the list: 2026-12-16 (the manual CI run on 71d8dfbd, attempt 1, backend job) `assert not [(11840, 'X')]`; 2026-12-26 (the CI run on 89f7b33d, attempt 1, backend job) `assert not [(12967, 'X')]`. Logs fetched with `gh api …/actions/jobs/<id>/logs`.
- **`X` is a process that has fully ended.** In Linux `X (dead)` is `EXIT_DEAD`: set when a zombie's parent reaps it (`wait_task_zombie` swaps `exit_state` from `EXIT_ZOMBIE` to `EXIT_DEAD`, then `release_task` unhashes it), or at exit for a child its parent does not wait for. `do_exit` closes the process's files (`exit_files`) before `exit_notify` makes it a zombie, so an `X` process holds no file and no `flock` lock, and cannot fork. It is listed in `/proc` only in the short window between the reap and the unhash.
- **How the test met one.** The forker's workers, SIGKILLed by the drain, become zombies; their parent (the forker) is dead too, so they are re-parented to init (or the runner's subreaper), which reaps them. The drain saw them as `Z` (not live) and ended correctly; the test's `ps` a moment later caught one of them mid-reap, `X`, which `alive_members` (excluding only `Z`) counted. Hundreds of workers are reaped at once after each run, which makes the window reachable on a 2-core runner; macOS `ps` has no `X` state.
- **Not a drain gap.** A member forked during the group's SIGKILL cannot escape on Linux: `copy_process` refuses a fork when a signal to the group arrived during it, so a group signal reaches the parent before the fork or both after it; and the drain signals and lists until no non-`Z` member is left anyway. A survivor of a real gap would show a running state (`S`, `R`, `D`), never `X`. Both sightings were in `[no lock]`; that carries no weight, since both cases' workers are ended and reaped the same way, and the survivor count is asserted before the lock.
- **macOS:** the test was run in a loop on this Mac (Hand-off, odds) on the base code.
- No Linux machine here (no Docker), and `ci.yml` takes no test selection, so no Linux loop was run; the two printed states decide the cause.

## Decisions
- Fix the test's count, not the drain: `alive_members` ignores `X` as it ignores `Z` (both have closed every file). The drain keeps counting `X` as live (it is gone a moment later; counting it costs one more pause), so no product code changes and the slice stays Light. (agent)
- `alive_members`'s parse is not shared with the product's `live_member_in_proc`: the test's `ps` listing is an independent check of the drain's `/proc` reading. (agent)

- The slice moved to the side checkout `finzytrack-s1039` (branch `slice/s1039-drain-flake` at cfe71a05) after its uncommitted edits in next's checkout made a running push gate there refuse ("the tree changed while the checks ran"); the orchestrator lands it by fast-forward. The macOS loop and the mutants below ran in next's checkout on the same content (base cfe71a05, the same test edit). (orchestrator, 2026-12-27)

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - the test's count of live members (`alive_members`, now ignoring `Z` and `X`) → `test_alive_members_counts_neither_a_zombie_nor_a_dead_member` (a `ps` listing with members in `Ss`, `Z`, `X`, `R+`, `D`, `T`, `SE` and one of another group; must count exactly the five live ones). It failed with the base `alive_members` (its answer held `(102, 'X')`) and passes with the fix.
  - the forking test's must-not-pass power over the drain is kept: the one-signal drain mutant below still fails it.
- Self-mutation (optional here: test-only; run anyway since the count is what guards BL-0190's drain test): `scripts/mutants.py`, plan in the session scratchpad, run in copies with `PYTHONPATH=<copy>/backend/src` and the imported `app` checked to lie in the copy (IMP-0128); selection `-k 'forking_in_a_loop or alive_members_counts'`. 3 tried, 3 killed, 0 survived: `one-signal-drain` (the drain reaps after its first signal, BL-0190's must-not-pass; only the forking tests drain in that selection), `count-ignores-sleeping` and `count-ignores-running` (`ENDED_STATES` widened by `S` or `R`).
- Population: none claimed.
- **The odds on macOS** (this Mac, base code, through the heavy gate, load 7.6, free memory 87% at start): 20 of 20 runs of both parameters passed, so 400 drains with no survivor; macOS `ps` has no `X` state, and the sightings were Linux only.
- **Not done:** no Linux loop (no Docker here; `ci.yml` takes no test selection, and no workflow was added). The diagnosis rests on the two states CI printed and on the kernel's exit order, not on a reproduction.

## Verifier
- Round 1, head 76888418: PASS, no findings. Both CI logs fetched again (`assert not [(11840, 'X')]`, `assert not [(12967, 'X')]`), the only "outlived the drain" failures in 149 failed or rerun runs; Linux v6.8 sources: `X` is `EXIT_DEAD`, set only after `exit_files`, so it holds no file or lock and cannot fork; a fork racing a group signal returns `-ERESTARTNOINTR`; the product drain still counts `X` as live (engine-jobs.md §5.2), at most one more pause; the new test fails on the base; a no-wait drain mutant still fails BL-0190's must-not-pass (survivors in state `S`).

## Landing (orchestrator)
- Tests only; rebased onto next for a fast-forward. BL-1005 done.

## Retro
- The printed state in the assertion decided the cause; no Linux reproduction was needed. Lesson: a test that counts processes prints each one's state, so a flake names its own cause.
