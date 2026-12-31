# S2529: the backend's Linux tests run in shards on separate runners

## Brief
- Policy question (PROCESS.md §3.1): none; CI's jobs change, no product code. Inferences: none.
- Goal: no CI run is cut at the 60-minute backstop. lane/import at a97c0fd6 (`gh run view 53000786269`) was, at 92% of `backend`'s tests, no test failed; other runs of the step took 43, 49 and 50 minutes, and on lane/dashboards at 63b20189 the job took 57.
- Implements: PROCESS.md §6.6 (a red run is the branch's first item); S1065's growth rule. The backstop is not raised (owner rule, S0034). Capabilities: none. Invariants touched: none.
- Kind and weight: tooling (CI), Light. Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: `scripts/tests/test_ci_workflows.py`; CI itself.
- Expected doc impact: GATES.md's T1 line. Open questions: none. Agreed with orchestrator A in COORDINATION.md (ci.yml is a shared file).

## Decisions
- **Four shards, by folder** (agent), each with xdist's workers as before; `backend` keeps format, lint, types, contracts and dependencies, so those still answer in about five minutes.
- `--durations=25` on each, so the next re-balance reads its slow tests. (agent)
- Windows' `recipes-contained` (31 minutes) and `api-callers` (34 at a97c0fd6; A asked for it, 2026-12-31) become two each. (agent)

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks, each with its must-not-pass test: the four Linux shards run each test file once → `test_the_linux_shards_run_each_test_file_once` (on `shard_problems`, whose own cases are S1053's); workers, the process probe and no step switched off or passed over → `test_the_linux_backend_suite_runs_with_workers_in_shards_on_separate_runners`.
- Population: pytest collects 19,016 tests from `tests` and the same 19,016, each once, from the four shards (importing 6,672, recipes 2,399, transactions 3,301, rest 6,644). New regexes: none.
- Not run: CI (its first run is the proof of the times).

## Verifier
- Round 1 (Light), head b510d56a: FAIL, on F1 alone (0 High, 1 Medium, 3 Low). The old step's surroundings against a shard's, the same 19,016 tests collected once each, tests that lean on another folder's (none), consumers of the old job, 14 plants in the workflow (7 passed), the comments' figures against GitHub's.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | c | `test_engine_gates.py` still looked for the engine environment and the tests in `backend`, so the push would have been refused. It reads `backend-tests`; the whole of the meta-tests ran after it. |
| F2 | Low | c | The new check let seven plants pass (a step or the job switched off, `-k`, `true \|\|`, an excluded shard, no engine environment, no history). `linux_shard_problems` refuses each, with the plant in the test. |
| F3 | Low | e | Windows' `importing` (50 minutes at 89a0e729) stays whole here: `next` has it in three (18 minutes), and the lane's next merge of `next` brings that. |
| F4 | Low | d | "43 to 58 minutes": 43 to 56, by the runs named now. |

## Retro
- Build 20 min, fix 15 min, 1 verifier round, findings 0H/1M/3L. Cheaper gate: `run_meta_tests.py` whole before the hand-off of any change to a workflow; the hand-off ran one file of it. Process checks: privacy_scan 0 catch / 1 false positive (CI run numbers in a comment, written as `gh run view <id>` now).
