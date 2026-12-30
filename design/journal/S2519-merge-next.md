# S2519: lane/dashboards merges `next` (2fa20054)

## Brief
- Policy question (PROCESS.md §3.1): none; a merge adds no mechanism and no write outcome.
- Goal: an integration merge of `origin/next` at 2fa20054 into the lane (135c6c5f), as a merge commit, per shared-layer §7.2, both sides' behaviour kept. It brings lane/import at e3b3eb2c by way of S1069 (its import sessions, drafts and `import.stage_rows`), S1069's own changes to this lane's tests (a shorter chain on macOS, a shorter wait for an orphaned child, 5 s for 30, so one that finishes its statement first fails the test), and the broad review's new cadence (IMP-0150).
- Vertical design: none (a merge). Implements: shared-layer §7.2.
- Capabilities: none changed by the merge. Invariants touched: INV-19 (generated files).
- Kind and weight: an integration of landed work, Light, as S2518.
- Write path: none. Dependencies added: none by the merge's own choice. Boards: none.
- Acceptance tests: both sides' suites.
- Expected doc impact: the roadmap's lane/dashboards line.
- Open questions: none.

## Decisions
- One file conflicted, `design/specs/roadmap.md`, the lane's own line: `next`'s text (it says S1069 merged S2517) with S2518 and this slice added. The generated files, written again from the merged tree, are what git had merged. (agent)

## Inferences
None.

## Hand-off
- The lane's product work was in `next` already (S1069), so the merge's code is `next`'s: the trees of `backend/`, `engine/`, `frontend/`, `scripts/`, `contracts/`, `.github/` and `shell/` are those of 2fa20054. It differs from `next` in two journals and the lane's roadmap line.
- Run on the merge, 657d21be: the backend's importing, recipes, mirror, ops, mcp, api, architecture and transactions tests (9,029 passed, 2 skipped); the scripts' meta-tests (1,440, 4 skipped); ruff, pyright on three platforms and `lint-imports`; the generated files. The rest runs at the push.
- New regexes: none. Population: none claimed.

## Verifier
- Round 1 (Light), head 657d21be: PASS WITH FINDINGS (0 High, 0 Medium, 3 Low). The merge done again; 18,307 backend test IDs, all seven absent ones explained; 315 test files, each in one Windows shard; S1069's orphan test kills a child that finishes its statement.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | d | The brief called S1069's shorter wait longer: corrected |
| V2 | Low | d | The `slice` skill and ADR-0044 still state the old broad-review cadence: `next`'s, told to orchestrator A |
| V3 | Low | d | No hand-off section: added |

## Retro
- Build 25 min, fix 5 min, 1 verifier round, findings 0H/0M/3L. Cheaper gate: compare the merge's code trees with `next`'s first; equal trees need no test run of their own.
