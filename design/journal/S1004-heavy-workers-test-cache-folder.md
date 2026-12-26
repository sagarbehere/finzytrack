# S1004: the heavy-run worker test makes its own cache folder

## Brief
- Goal: fix S1002's escape. The manual CI run on `next` at 5bce7b3b failed in the frontend job: `frontend/tests/unit/app/heavyRunWorkers.test.ts` made its scratch folder with `mkdtemp` under `frontend/node_modules/.cache/`, which a fresh CI runner does not have (`ENOENT`); the owner's checkout had it (the perf build makes it), so S1002's local gates passed. The test now creates that parent folder first (`mkdirSync(..., { recursive: true })`). The scratch stays under `node_modules/` (not the run's temp folder): its vitest test files must resolve `vitest` from the frontend's own install.
- Vertical design: none.
- Implements: BL-1002's tests (S1002); ADR-0061 decision 4 (a red CI job is fixed before the next landing).
- Capabilities: none. Invariants touched: none.
- Kind: a test-only change (tooling).
- Risk class / lane: Low / light (PROCESS.md §3: a fix that changes only tests needs no further review round; orchestrator: land without a verifier round unless the table asks for one).
- Acceptance: the file passes in a copy of the tree whose `frontend/node_modules` has no `.cache` (every other entry linked to the checkout's): red at 4106ceb0 (`ENOENT: ... mkdtemp`), green after. The other new S1002 tests checked for the same assumption: `scripts/tests/test_heavy_gate.py` and `test_run_meta_tests.py` make everything under the test's own `tempfile` folder; the Playwright `--list` calls write only to the scratch folder (TMPDIR) this fix covers.
- Expected doc impact: the journal only.
- Bytes it protects: none. Neighbours: the perf build writes `node_modules/.cache/ft-perf-build` (Vite makes its out folder recursively; unaffected).
- Open questions: none.

## Decisions
- Kept the scratch under `node_modules/.cache/` and created the parent, rather than the OS temp folder: a scratch vitest project outside `frontend/` cannot resolve `vitest`. The parent stays after the run (an ignored cache folder inside `node_modules/`, as the perf build leaves it); the test's own folder is removed. (agent)
- No permanent test for "the tree has no cache folder": the check is a copy run recorded here; the cheaper gate is in the retro. (agent)

## Hand-off
- Checks: none added (test-only fix).
- Red/green: the copy tree (scratchpad, `frontend/node_modules` linked entry by entry without `.cache`): at 4106ceb0 `ENOENT ... mkdtemp`, no tests run; with the fix, 4 passed, and `.cache` created by the test.

## Retro
- Build 20 min, 0 verifier rounds (test-only, orchestrator), findings 0. Cheaper gate: a new test that writes under `node_modules/` (or any folder it did not make) is run once from a tree with a fresh install's layout, which S1002's brief could have required; CI on the hand-off commit would also have caught it before the landing.
