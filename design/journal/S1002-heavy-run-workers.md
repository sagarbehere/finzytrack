# S1002: a worker count for each gated heavy run

## Brief
- Goal: BL-1002 (S1000 follow-up; owner, 2026-12-16: "Yes, S1002 first (Recommended)", before K1c). Two gated full suites drove the 1-minute load to 84-138: each run's pytest-xdist (`-n auto`), vitest and Playwright pick their worker count from the machine's cores, so two slots meant twice the machine. The gate now hands each run a worker count, the slot's share of the cores, and the runners read it through their own knobs:
  1. `heavy_gate.py` computes the count, `workers() = max(1, cpus // SLOTS)` (7 on the owner's 14-core Mac; the measurement under Decisions), and gives its command `FT_HEAVY_WORKERS=<n>` plus each tool's native variable: `PYTEST_XDIST_AUTO_NUM_WORKERS` (pytest-xdist 3.8: what `-n auto` and `-n logical` become) and `VITEST_MAX_WORKERS` (vitest 5.0.3: applied after the CLI and the config, so it caps every vitest run). A nested gate (sharing its parent's slot) gives the same.
  2. `heavy_gate.py workers` prints the count; the pre-push hook's heavy part exports the same three variables right after it takes its slot, so its `-n auto` suites, its vitest run and its meta-tests use the slot's count.
  3. Our own readers of `FT_HEAVY_WORKERS`: `frontend/playwright.config.ts` (`workers`, Playwright has no variable of its own; unset keeps its 50% default) and `scripts/run_meta_tests.py` (`-j` default, the CPU count when unset).
  - What it serves: two held slots together use at most the machine's cores in test workers, so the load that two gated runs make stays near the machine's size instead of twice it; the owner's Mac stays responsive while lanes run in parallel.
- Vertical design: none.
- Implements: BL-1002; PROCESS.md §8's load rule and the heavy-run gate (IMP-0130, S1000).
- Capabilities: none (dev tooling).
- Invariants touched: none changed. INV-24 (the gate's folder and the owner's data are untouched; only environment variables are added), INV-23 (no home path written).
- Kind: a tool (the gate and the pre-push hook, every agent and push on the owner's Mac, many times a day).
- Risk class / lane: Low / light (PROCESS.md §3 review table, "Tooling, gates, measurement": one verifier round, the stop rule).
- Acceptance tests (must-not-pass):
  - a gated pytest-xdist run with `-n auto` starts exactly the slot's count of workers (a real xdist session in a temp folder, the count set by the test-only `FT_HEAVY_GATE_WORKERS`); the same run ungated starts xdist's own default;
  - the gate's command gets the three variables at the slot's count, owned or shared; an ungated command gets none (`heavy_gate.py` sets nothing outside `run`);
  - `workers()` is the cores' share per slot, at least one;
  - the pre-push hook exports exactly the gate's variables, from `heavy_gate.py workers`, after the slot and before the first heavy check (`ThePrePushHook`, the hook pin);
  - Playwright resolves `workers` to the count when `FT_HEAVY_WORKERS` is set and keeps its default when not (`playwright test --list --reporter=json`, the resolved config);
  - `run_meta_tests.py`'s default jobs follow `FT_HEAVY_WORKERS` when set, the CPU count when not;
  - CI keeps its own settings: no workflow file sets any of the variables (CI is not gated).
- Expected doc impact: PROCESS.md §8 (the gate hands each run its worker count), the implementer and verifier agent files' load rule line, `heavy_gate.py`'s docstring, IMP-0130 (an amendment line), backlog BL-1002. No user docs.
- Bytes it protects: none (advisory for load). EP-30: the policy "pass `-n 4`" depends on every agent and the hook remembering; the owner chose the mechanism in the row.
- Which real setup needs this, and can a policy forbid the rest: the owner's one Mac with parallel lanes. An explicit count on a command line (`pytest -n 12`, `playwright test --workers 12`) is the caller's choice and is used as given (vitest's variable caps even that): a stated limit, since no doc or hook passes one; agents are told to use `-n auto` under the gate.
- Has this mechanism or its family needed two or more fix rounds before: the gate needed one (S1000 V1, V2); the guard parser needed three (S0139), and this slice does not touch the guard.
- Neighbours: (1) ways in: `run -- CMD` (owned or shared slot), `acquire` + `workers` in the pre-push hook, an ungated run (no variable). (2) What it shares: the gate timer's hang detector (a check over 8 times its median of the last 5 green runs is stopped): fewer workers lengthen the backend and engine suites about twofold, well under 8; the medians follow after five pushes. Nested runs inherit the variables (a test's own `pytest -n auto` subprocess, the engine processes the backend tests spawn: harmless names). CI's `ci.yml` (`-n auto`, ungated: its own default). The Stop hook's meta-tests (ungated: its default). `pyright_platforms.py` keeps its three passes (one per platform, about one core each). (3) Silent: an ungated run sees no change.
- Open questions: none for the owner (the count's formula is an agent decision within the row, from a measurement). BL-1001 (gate fairness) is not folded in: it is a queue in the gate's claim, not adjacent to the worker count.

## Decisions
- The count is the cores divided by the slots, at least one (7 on the owner's 14-core Mac): two held slots then start at most the cores in test workers, which is what "within the machine" means for the row. Measured on the owner's Mac (backend suite alone, gated, load sampled every 5 s; script in the session scratchpad): 14 workers, 162 s, 1-minute load peak 16.3; 7 workers, 286 s, load 11.2 at 110 s, when another run's spike (to 92, not ours: our slot held only the measured suite) made the rest unreadable. So one 7-worker suite sits near 11, two near the cores. The suite takes about 1.8 times as long; the gate timer's hang detector stops a check at 8 times its median of the last five green runs, so there is room, and the medians follow after five pushes. A smaller share (cores / 4) would take the backend suite near 4 times its time for a load the measurement does not show is needed. (agent)
- The observed 84-138 is more than two 14-worker suites make (about 32 by the measurement above): other load was on the machine then (the measured run met a 92 spike from outside its slot). This slice halves what each gated run adds; it cannot bound runs that are not gated. Reported to the orchestrator. (agent)
- Each runner reads the count through its own knob where it has one, so no package needs code to obey the gate: pytest-xdist's `PYTEST_XDIST_AUTO_NUM_WORKERS` (`-n auto` and `-n logical`; xdist 3.8 `plugin.py`), vitest's `VITEST_MAX_WORKERS` (vitest 5.0.3 applies it after the CLI and config, so it caps every run). Playwright 1.64 has none: `playwright.config.ts` reads `FT_HEAVY_WORKERS`. The tests read the runners' own resolution (a real xdist session, Playwright's `--list` config, the pool IDs of a real vitest run), so a renamed knob after an upgrade turns them red. (agent)
- An explicit count on a command line is the caller's (`pytest -n 12`, `playwright test --workers 12`, `run_meta_tests.py -j 12`), except vitest's, which the variable caps: capping xdist's explicit count would need a `pytest_cmdline_main` hook ordered before xdist's in both packages' conftests, for a shape no doc, hook or agent uses; PROCESS.md §8 says to pass `-n auto` under the gate. Stated limit in `heavy_gate.py`'s docstring. (agent)
- The gate overwrites a caller's own values of the three variables: the slot decides. A nested gate sharing a slot gives the same count (same machine). (agent)
- The pre-push hook gets the count from `heavy_gate.py workers` and exports the three names itself, as `run` gives them: its shape rules forbid `eval`, so it cannot take assignments from the gate's output; a test holds its export line equal to the gate's variable list. (agent)
- `pyright_platforms.py` keeps its three passes (one per platform, each about one core): not changed. (agent)
- BL-1001 (the gate's fairness) is not folded in: a queue in the claim is not adjacent to the worker count. (agent)
- Test-only override `FT_HEAVY_GATE_WORKERS`, read only with `FT_HEAVY_GATE_DIR`, like the gate's other test settings (S1000). (agent)

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none is a refusal; the slice sets a count. Each setting with its must-not-pass test:
  - the count (cores / slots, at least one) → `WorkerCount.test_the_count_is_a_slots_share_of_the_cores_at_least_one`, `test_without_an_override_the_count_is_the_machines_share`;
  - the gate's command gets it in all three variables, over a caller's own values, owned or shared → `test_a_gated_command_gets_the_slots_count_in_every_variable`, `test_a_child_sharing_a_slot_gets_the_same_count`, `test_the_variables_are_ours_and_each_runners_own`;
  - a real `-n auto` xdist session under the gate starts the slot's count, ungated xdist's own default → `test_a_gated_xdist_run_starts_the_slots_count_of_workers_and_an_ungated_one_its_default`;
  - the override only with a folder of its own → `test_a_count_override_needs_a_folder_of_its_own`; `workers` prints it → `test_the_workers_command_prints_the_slots_count`;
  - the pre-push hook exports exactly the gate's variables after its slot, before the first heavy check → `ThePrePushHook.test_the_slot_wraps_the_heavy_part`, the hook pin;
  - the meta-test runner's default jobs (the slot's count, else the CPU count; `-j` wins) → `test_run_meta_tests.Fixtures.test_a_gated_run_takes_the_slots_worker_count_and_an_ungated_one_the_cpu_count`;
  - Playwright's workers under the gate, its default otherwise → `frontend/tests/unit/app/heavyRunWorkers.test.ts` (Playwright describe);
  - vitest's own variable caps a run over a larger `--maxWorkers` (`@characterization`: vitest's knob, passes on the base); CI sets none of the variables (`CINotGated`, `@regression-guard`).
- Red on the base (c6e43f62, `git archive` tree in the scratchpad with the new tests copied in; `heavy_gate.__file__` in that tree; the checkout's `backend/.venv` and `frontend/node_modules` linked, which hold no code of ours): `WorkerCount` 8 of 8 fail, `ThePrePushHook` fails, the runner's test fails in 2 of 4 subtests (the ungated and `-j` subtests pass by design); the Playwright gated test fails (`expected 7 to be 2`); the vitest characterization tests and `CINotGated` pass, as tagged.
- Self-mutation (optional on tooling; plan in the session scratchpad, run through the gate): 9 loosening mutants (the variables not given, the caller's values winning, all cores, no floor of one, xdist's variable dropped, the override ignored, the runner ignoring the variable, the variable overriding `-j`, the hook dropping vitest's export): 9 killed, 0 survived. Playwright's reading is covered by the base red (the config without it).
- Population: the runners that pick a worker count from the cores, from the heavy shapes S1000 lists and the pre-push hook's lines: pytest-xdist (`-n auto`: the backend and engine suites, the hook), vitest (the hook, agents), Playwright (`pnpm e2e`; `pnpm perf` is already one worker), `run_meta_tests.py` (the hook, twice); 4 in, 4 handled. Out: `pyright_platforms.py` (three fixed passes), `mutants.py` (one run at a time; its runs inherit the variables), the legacy app and headless browsers (one process tree each).

## Verifier
- Round 1, head 8f70b684: PASS WITH FINDINGS (two Low; Light tooling row, no fresh round). Attacks: runner semantics read from the pinned xdist, vitest and Playwright code; Playwright's resolved config over odd values; the hook's sequence end to end in a temp gate folder; nested slots; the hook's failure path; a mutant tree on a simulated 4-core machine.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | c | The Playwright must-not-pass used 2, Playwright's own default on a 4-core CI runner. It now uses the default plus one; confirmed red on the base config with four cores simulated (`expected 2 to be 3`). |
| F2 | Low | d | PROCESS.md §6's T0 row still said "one worker per CPU"; it now says the heavy part hands its checks the slot's worker count. |
| (optional) | - | e | The ungated half of the xdist test starts xdist's default count (the cores) for four trivial tests: kept, since that default is what it must show; about a second inside the hook's slot. |

## Retro
- Build about 3 h (two suite measurements through the gate included), fix 15 min, 1 verifier round, findings 0H/0M/2L. Cheaper gate: a must-not-pass that sets a count should pick one no runner default can equal (default + 1), which the brief could have said. Process checks: tests-red-on-base 1 catch (the vitest knob tests pass on the base, so they were tagged), docs-gate inventory 1 catch / 0 false positive, the switched-off-test ban 1 catch.
- For the owner: gated runs now start half the cores in test workers each; the 84-138 load spikes were more than two suites make, so if they recur, the cause is load outside the gate.
