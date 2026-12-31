# S3002: lane/investments merges `next` (20d9d93e)

## Brief
- Policy question (PROCESS.md §3.1): none; a merge adds no mechanism and no write outcome. What a resolution infers that neither side states is under "Inferences".
- Goal: an integration merge of `origin/next` at 20d9d93e into lane/investments (8c38ff14, S3001's landing; merge base dbc8b2da), as a merge commit, per shared-layer §7.2, both sides' behaviour kept. It brings 325 commits: `next`'s S1038 to S1065, lane/import up to S1515 and lane/dashboards up to S2515.
- Vertical design: none (a merge). Implements: shared-layer §7.2; S1063's rule (no test module imports another).
- Capabilities: none changed. Invariants touched: INV-19 (generated files).
- Kind and weight: an integration of landed work, Light, as S1519 and S2516. No product code is written here.
- Write path: none. Dependencies added: none by the lane; `next`'s locks as they are. Boards: none.
- Acceptance tests: both sides' suites; `scripts/tests/test_test_module_imports.py` over the lane's tests.
- Expected doc impact: the roadmap's lane/investments line; BL-3004.
- Open questions: none.

## Decisions
Ten files conflicted; one is product source, two additions at one place.

| File | Kept |
|---|---|
| `backend/.importlinter` | `next`'s slices line and the two lists that repeat it, with `app.investments` last; `next`'s new contract `llm-in-one-adapter` |
| `app/mirror/listing.py` | both imports (`AtCost`, `KINDS`) and both sides' exports |
| `tests/architecture/test_contracts.py` | the same slices line as `.importlinter` |
| `tests/mcp/test_encoder.py`, `test_tool_guidance.py` | 40 tools for AI apps: `next`'s 38 and S3001's two. The tests count the registry. The window-only operations are `next`'s list; the lane has none |
| `scripts/check_generated.py` | both vector files (`lots.json`, `per_unit.json`) |
| `design/backlog.md` | every row of both sides; BL-2004, beside the conflict, as `next` has it (the lane never changed it) |
| `design/specs/shared-layer.md` | the lane's "As built" paragraph; `next`'s section number for PROCESS.md (§3.2) |
| `contracts/openapi.json`, `frontend/src/api/generated/openapi.ts` | generated again; every other generated file equals its generator's output as git merged it |

- **S1063's rule on the lane's tests:** three imports found by the meta-test. `test_units_oracle.py` took the corpus, its vectors and the publishing helper from `test_lots_oracle.py`: they move, unchanged, to `tests/investments/lots_oracle_support.py`, which both now use. `LINEAGE` and `running` come from `next`'s `tests/ops/operations_real_engine_support.py` and `tests/transactions/totals_oracle_support.py`.
- **`ci.yml` is `next`'s, unchanged.** The lane's test files each run in one `backend-windows` shard: `tests/investments` and `tests/domain` in `rest`, `tests/mirror/test_lot_postings.py` in `large-files`, `tests/metadata` in `transactions-list`. In the lane's last CI run (of 8c38ff14) `tests/investments` took about 75 s on Windows and `test_lot_postings.py` 11 s, so no shard is made heavy.
- **Backlog:** 691 rows at the base, 103 new on `next`, 4 on the lane: 798, no ID twice; each row is the side's that changed it (no row was changed by both). This merge closes none; its own run files BL-3004 (Hand-off).
- **`next`'s newer rules on the lane's two operations:** both are queries an AI may call, so the rules for a config or change-log write (S1038, S1057) and for `changes.apply`'s error outcomes (S1052) do not reach them; the lane adds no error code. No engine source is changed by the lane.

## Inferences
None.

## Hand-off
- Files both sides changed that git merged alone, read by hand where they are code: `main.py`, `mcp/jobs.py`, `mirror/reader.py`, `mirror/listing.py`'s other parts, and the tests' pinned lists (both sides' entries side by side; no name defined twice).
- Run on the merge commit 0ef22c40:
  - the whole backend suite: 17,528 passed, 1 failed, 27 skipped (tests of another system or file system), 11 expected failures. The failure is `tests/importing/test_match_cost.py` `editlog_same`, a CPU-time bound (5.6 times its twin, at most 5) at load 13 to 15; its file then passed three runs of three on the same tree (3.5 and 4.1 times measured alone). The code it measures is `next`'s, unchanged here: BL-3004;
  - the whole engine suite: 14,045 passed, 44 skipped (macOS's and Windows' own tests; Linux's that need scratch volumes, a share or sudo);
  - the oracle's meta-tests: 373 passed.
- Run on the merged tree before its commit (the same tree):
  - the check-script meta-tests: 1,440 in 50 modules, 4 skipped, 0 failed;
  - the frontend's unit tests: 4,066 passed, 6 expected failures; vue-tsc, eslint, prettier, knip;
  - ruff, pyright on three platforms and `lint-imports` for backend and engine; deptry; the check scripts; every generated file.
- Not run: the shell's checks (the push gate runs them) and Playwright (CI runs it).
- New regexes: none. Checks added: none. Population: none claimed.

## Verifier
- Round 1 (Light), head 978b7daa: PASS WITH FINDINGS (0 High, 0 Medium, 2 Low). The merge done again with `git merge-tree`; tests by ID (merge 17,564, exactly the expected set); no semantic conflict found; 306 test files, each in one Windows shard.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | d | BL-3004 named system time as the cause; it is user CPU time on both sides, measured once each. The row is corrected. |
| V2 | Low | d | `editlog_same` read 4.82 on `next` too. The test now measures a pair over the bound again, up to three pairs in turn, and holds the least of each side to the same bound of 5. Its must-not-pass, run by hand with the bound at 1.5: three pairs measured, and it fails. |
