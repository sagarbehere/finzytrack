# S2516: lane/dashboards merges `next` (20d9d93e)

## Brief
- Policy question (PROCESS.md §3.1): none; a merge adds no mechanism and no write outcome. What a resolution infers that neither side states is under "Inferences".
- Goal: an integration merge of `origin/next` at 20d9d93e into lane/dashboards (c1c8626a, S2514's landing; merge base 0c62b7a2, taken into `next` by S1062), as a merge commit, per shared-layer §7.2, both sides' behaviour kept. It brings S1055 to S1065 and lane/import up to S1515.
- Vertical design: none (a merge). Implements: shared-layer §7.2; S1063's rule (no test module imports another).
- Capabilities: none changed. Invariants touched: INV-19 (generated files).
- Kind and weight: an integration of landed work, Light, as S2510 and S1519. No product code is written here.
- Write path: none. Dependencies added: none by the lane; `next`'s locks as they are. Boards: none.
- Acceptance tests: both sides' suites; `scripts/tests/test_test_module_imports.py` over the lane's tests.
- Expected doc impact: the roadmap's lane/dashboards line; BL-2517 done (S1056 fixed it).
- Open questions: none.

## Decisions
Twelve files conflicted; two are product source, each two additions at one place.

| File | Kept |
|---|---|
| `app/main.py` | both imports (`dashboard_runs`, `secrets_ops`) |
| `app/workspaces/containers.py` | both fields (`runs`, `secret_store`) and the lane's `civil_today` |
| `tests/mcp/test_encoder.py` | `next`'s move of the sample helper to `encoder_support.sample_value`; the lane's case for a dict (`RECIPE_INVALID`'s issues) moved there too. 69 free-text fields: `next`'s 68 and S2514's one. The test counts the registry |
| `tests/mcp/test_tool_guidance.py` | the window-only operations of both sides, `dashboards_run` last, in the registry's order; 38 tools for AI apps, as on `next` |
| `tests/mirror/test_query.py`, `test_schema_only.py`, `tests/recipes/test_stage6_sql.py` | `next`'s home of the refused statements, `tests/mirror/query_support.py`. Both sides had moved the list out of `test_query.py`, S2514 into `support.py`; the two were compared and are equal, and the lane's copy is removed (EP-23) |
| `tests/test_main.py` | the lane's `make_mirror` import, `next`'s `instance_lock_support` |
| `design/capabilities.md`, `contracts/openapi.json`, `errors.gen.ts`, `openapi.ts` | generated again |

- **S1063's rule on the lane's tests:** one import found by the meta-test, `tests/recipes/run_support.py` of `Everyone` from `tests.ops.test_dispatcher`; it now comes from `next`'s `tests/ops/dispatcher_support.py`. `tests/mirror/test_run_apart.py` takes the refused statements from `query_support.py`.
- **`ci.yml` is `next`'s, unchanged.** None of the lane's test files is missing from a shard: the new ones in `tests/recipes` run in `mcp-recipes`, those in `tests/mirror` in `large-files`. Both shards get heavier. On `next` at 20d9d93e (`gh run view 52633129582`) they took 18 and 23 minutes, setup included; S2514's new files add about 100 s and 25 s of test time in this machine's parallel run, not measured on Windows, where starting a child process may cost more. The first CI run after the push tells whether one passes 25 minutes (S1065's growth rule).
- **An omission of S2514 settled here:** `scripts/tests/test_push_gate.py`'s inventory of package files that walk folders did not name `tests/recipes/test_run.py`, which walks `backend/src/app/recipes` only. The meta-test refused it; read by hand and added to `NOT_READERS`.
- **BL-2516** (one reader of a workspace's config folders) can be built now, as both readers are on this tree; it changes behaviour for a file name that is not UTF-8, so it stays open and is not done in a merge. **BL-1151** stays open: `query.sql` does not use the lane's child process yet.
- The backlog has every row of both sides (734 at the base, 60 new on `next`, 4 on the lane: 798), no ID twice.

## Inferences
None.

## Hand-off
- Files both sides changed that git merged alone, read by hand where they are code: `api/container.py`, `main.py`, `errors/__init__.py`, `errors/registry.py`, `state_registry.py`, `containers.py`, and the tests' pinned lists (both sides' entries side by side).
- Run on the merge commit 499fcd84: the whole backend suite, 17,788 passed, 27 skipped (tests of another system or file system), 11 expected failures, 0 failed.
- Run on the merged tree before its commit:
  - the check-script meta-tests: 1,440 in 50 modules, 1 failed (the inventory above), 4 skipped; after the fix its class and S1063's meta-test pass; the other modules were not run again;
  - the frontend's unit tests: 4,066 passed, 6 expected failures; vue-tsc, eslint, prettier, knip;
  - ruff, pyright on three platforms and `lint-imports` for backend and engine; deptry; the check scripts; the generated files.
- Not run: the engine suite, the oracle tests, the shell's checks and Playwright. The push gate runs all of these but Playwright, which CI runs.
- New regexes: none. Checks added: none. Population: none claimed.

## Verifier
- Round 1 (Light), head 0377d2c0: PASS WITH FINDINGS (0 High, 0 Medium, 1 Low). The merge done again with `git merge-tree`; tests by ID on the four trees (merge 17,823; every absent ID was removed or renamed by the other side); the `NOT_READERS` line is true and loosens nothing; 306 test files, each in one Windows shard.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | d | BL-2517's evidence cell does not cite S1056, which fixed it. Not changed here: lane/import has the same cell, and a change on one lane would conflict. For `next`, once both lanes are in. |
