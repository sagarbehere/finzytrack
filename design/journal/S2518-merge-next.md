# S2518: lane/dashboards merges `next` (c269a20f)

## Brief
- Policy question (PROCESS.md §3.1): none; a merge adds no mechanism and no write outcome.
- Goal: an integration merge of `origin/next` at c269a20f into lane/dashboards (db3535ea, S2517's landing with 7dc10f38; merge base 20d9d93e, taken in by S2516), as a merge commit, per shared-layer §7.2, both sides' behaviour kept. It brings S1066 (saving the Transactions draft), S2007 (the account details panel) and S1068 (the test shells' one list of per-open reads).
- Vertical design: none (a merge). Implements: shared-layer §7.2.
- Capabilities: none changed by the merge. Invariants touched: INV-19 (generated files).
- Kind and weight: an integration of landed work, Light, as S2510 and S2516. No product code is written here.
- Write path: none. Dependencies added: none (no lockfile changed on either side). Boards: none.
- Acceptance tests: both sides' suites.
- Expected doc impact: the roadmap's lane/dashboards line.
- Open questions: none.

## Decisions
One file conflicted.

| File | Kept |
|---|---|
| `tests/mcp/test_tool_guidance.py` | the window-only operations of both sides in the registry's order: `transactions_drafts_settle` (S1066) first, `dashboards_run` (S2514) last, and both comments; 38 tools for AI apps, as on both sides |

- **Generated files:** written again from the merged tree; every one is what git had merged. `contracts/operations.json` has 58 operations: 56 at the base, `dashboards.run` and `transactions.drafts.settle`; each entry is one side's, unchanged.
- **The request edge (S2517) and the settle (S1066):** `transactions.drafts.settle` is a `stage`, so it neither declares `stops_when_left` nor has a watch: a settle whose client left runs to its end. `next` changed nothing in `app/ops`, `app/api`, `app/workspaces`, `app/mirror` or `app/recipes`, so the run's places and its process meet no change.
- **The frontend's test shells (S1068):** the lane changes generated types and one contract test, and no shell read, so `OPEN_READS` is complete as `next` has it.
- **Backlog:** 806 rows (794 at the base, 5 new on the lane, 7 on `next`), no ID twice, each row one side's text. The merge closes none.

## Inferences
None.

## Hand-off
- Files both sides changed that git merged alone, compared with both sides: `tests/architecture/test_operations.py` and `tests/ops/test_registry.py` (both sides' entries), the contracts, `shared-layer.md`, `ARCHITECTURE.md`, `capabilities.toml` and the backlog (different lines).
- Run on the merged tree before its commit (Linux), 0 failed:
  - the backend's mcp, api, ops, architecture, recipes, mirror, accounts and transactions tests: 6,376 passed, 2 skipped (Windows' own);
  - the check-script meta-tests: 1,440 run, 4 skipped;
  - the frontend's unit tests: 4,211 passed, 6 expected failures; vue-tsc, eslint, prettier, knip;
  - ruff, pyright on three platforms and `lint-imports` for backend and engine; deptry; the check scripts; the generated files.
- Seen, not traced: the full frontend run printed two `ECONNREFUSED 127.0.0.1:3000` traces from a child process and passed. Most of the tests this merge brings print none when run by folder; whether the lane printed them before the merge was not checked.
- Not run: the rest of the backend suite, the engine suite, the oracle tests, the shell's checks and Playwright. The push gate runs all of these but Playwright, which CI runs.
- New regexes: none. Checks added: none. Population: none claimed.

## Verifier
- Round 1 (Light), head 1ec9b17b: PASS WITH FINDINGS (0 High, 0 Medium, 1 Low). The merge done again with `git merge-tree`; 17,897 backend test IDs, every absent one explained; 309 test files, each in one Windows shard.

| ID | Severity | Disposition |
|---|---|---|
| V1 | Low | The two `ECONNREFUSED 127.0.0.1:3000` traces of the frontend's unit run also print on `next` at c269a20f: not from this merge. A child process prints them and no test fails; left to `next`. |
