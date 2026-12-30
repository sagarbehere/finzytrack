# S1525: lane/import merges `next` (2fa20054), and the Windows importing shards are evened out

## Brief
- Policy question (PROCESS.md §3.1): none; a merge adds no mechanism and no write outcome.
- Goal: an integration merge of `origin/next` at 2fa20054 into the lane (5f738d3e), as a merge commit, per shared-layer §7.2, both sides' behaviour kept. It brings lane/dashboards at db3535ea by way of S1069 (`dashboards.run`, a run that ends when its client left) and the broad review's new cadence (IMP-0150). In it, two test files move between the Windows importing shards: `importing-operations` took 29.4 minutes, where S1065's rule says to act near 25.
- Vertical design: none (a merge). Implements: shared-layer §7.2; S1065's growth rule.
- Capabilities: none changed by the merge. Invariants touched: INV-19 (generated files).
- Kind and weight: an integration of landed work, Light, as S1524; the move is tooling, Light.
- Write path: none. Dependencies added: none by the merge's own choice. Boards: none.
- Acceptance tests: both sides' suites; `scripts/tests/test_ci_workflows.py` (each test file in exactly one shard).
- Expected doc impact: the roadmap's lane/import line.
- Open questions: none.

## Decisions
- No file conflicted. The generated files, written again from the merged tree, are what git had merged.
- **The shards**, from the job logs of the run at 5f738d3e, minutes of tests: `importing-operations` 28.2 (stage_rows 10.8, drafts_decide 4.2, drafts_update 4.0, parse_file 2.6), `importing` 13.7. drafts_decide and parse_file move: about 21.4 and 20.5. I6 P6 adds operation tests, so its slice adds a shard if either nears 25. (agent)

## Inferences
None.

## Hand-off
- Run on the merge, 8781c3eb: the backend's importing, recipes, mirror, ops, mcp, api, architecture and transactions tests (9,087 passed, 2 skipped); the scripts' meta-tests (1,440, 4 skipped); ruff, pyright on three platforms and `lint-imports`; the generated files. The rest runs at the push.
- New regexes: none. Population: none claimed.

## Verifier
- Round 1 (Light), head 8781c3eb: PASS WITH FINDINGS (0 High, 0 Medium, 1 Low). The merge done again; 18,406 backend test IDs, all 25 absent ones explained; 317 test files, each in one Windows shard; the shard times recomputed.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | d | `ENGINEERING.md` and the `slice` skill still state the old broad-review cadence, which IMP-0150 replaced on `next`. Not this merge's: told to orchestrator A |

- Watched on the push's run: the Windows shards `changes` and `api-callers` took 29.2 and 26.8 minutes on `next` at bf6fd30d, 23.9 and 17.9 on the lane before.

## Retro
- Build 40 min, fix 0 min, 1 verifier round, findings 0H/0M/1L. Cheaper gate: none; the finding is `next`'s.
