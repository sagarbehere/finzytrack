# S1062: merge lane/dashboards (0c62b7a2) into `next`

## Brief
- Policy question (PROCESS.md §3.1): none: an integration merge, no new mechanism and no write outcome.
- Goal: `next` takes lane/dashboards' S2500-S2515 (BC2, BC4, BC5, BC5b, the SQL gate, the Windows harness fixes, release history as committed data, the engine tests on Linux kernel 6.8, the named one-system skips of `check_invariants.py`, the XSS corpus speed-up) beside `next`'s S1055-S1060 (the commodities list, the S1053 Windows shards, S1057's `trail` scope and `afterWrite` lint, S1060's `CHANGE_TOO_LARGE`). The lane's CI at 0c62b7a2 is green (orchestrator B).
- Vertical design: none.
- Implements: PROCESS.md §10.4 (weekly lane merge), §6.4-6.5.
- Capabilities: none changed by the merge.
- Invariants touched: INV-19 (generated files regenerated, never hand-merged); INV-22 through S1052's outcome rule, read below.
- Kind and weight: merge; Light.
- Write path: none.
- Dependencies added: none (both lockfiles merged without conflict).
- Boards: none (the lane changed no screen).
- Acceptance tests: both sides' suites and the full gate (GATES.md full mode) at the merge.
- Inferences: none made by the merge.
- Expected doc impact: this journal.
- Neighbours: the places where the sides meet (Decisions).
- Open questions: none.

## Decisions
Merge base 4ed688db; the lane 71 commits ahead, `next` 27. `git merge` stopped on 11 files; 14 more files both sides changed merged by text, each read below.

**Conflicts and their resolutions**
- `backend/.importlinter` (the edge's slice line): both slices, `app.commodities` (S1055) and `app.recipes` (S2500). The other contracts already named both.
- `backend/src/app/mirror/listing.py` (`__all__`): both names, `choices` (S2513) and `commodities_page` (S1055), sorted.
- `backend/tests/architecture/test_contracts.py` (T9's planted line): the merged `.importlinter` line, so the plant still finds it.
- `backend/tests/architecture/test_operations.py` (three lists), `backend/tests/mcp/test_levels.py`, `backend/tests/ops/test_registry.py`: both sides' operation names, sorted (`commodities.list`, then the five dashboards ones).
- `backend/tests/mcp/test_tool_guidance.py`, `backend/tests/mcp/test_encoder.py` (the counts of tools): 31 (`next`) and 35 (the lane) from 30 at the base, so 36 merged; each comment names both sides' additions. The lane's "33 in" comment in the encoder's population was stale (its own `offered` was 35); the merged comment says 36.
- `contracts/operations.json`, `frontend/src/api/generated/openapi.ts`, `frontend/src/api/generated/limits.gen.ts` (generated): the lane's side taken, then every path of `check_generated.GENERATORS` generated again in order; these three were rewritten, every other generated file (`contracts/openapi.json`, `errors.gen.ts`, `keys.gen.ts`, `design/capabilities.md`, ...) already matched its fresh generation. `check_generated.py --all` is clean.

**Merged by text, read for meaning**
- `design/backlog.md`: the union (the lane's BL-25xx, `next`'s BL-11xx); no ID appears twice.
- `backend/src/app/platform/errors/registry.py` (S1052's rule): the lane's eight codes (`RECIPE_TOO_LARGE`, `FORMAT_NEWER`, `CATALOG_SECTION_UNKNOWN`, `CATALOG_ENTRY_UNKNOWN`, `DASHBOARD_UNKNOWN`, `NOT_SHIPPED`, `TOO_MANY_DASHBOARDS`, `TOO_MANY_THEMES`) keep `outcome=None`: only the dashboards reads answer them, and `changes.apply` declares none of them. `next`'s `CHANGE_TOO_LARGE` (S1060) is kept with its own reasoning.
- `backend/src/app/main.py`, `mcp/jobs.py`, `mirror/reader.py`, `tests/api/test_error_registry.py`, `capabilities.toml`, `ARCHITECTURE.md` (the commodities and recipes slices both in the tree; S1057's `trail` text untouched), `scripts/check_generated.py` (the lane's three new generators), `scripts/tests/test_push_gate.py`, `frontend/tests/unit/api/contract.test.ts` (the union of error codes now holds `CHANGE_TOO_LARGE` and the lane's eight): both sides' additions, in different places.
- `.github/workflows/ci.yml`: the lane did not change it. `next`'s seven backend-windows shards stay; `tests/recipes` runs in `rest` (no `--ignore` names it), as S2510 found; the engine-windows job is untouched (S1061 works on it).
- S1057's lint: the lane changed no frontend source outside `src/api/generated` (its other frontend file is a unit test), so no `invalidateQueries`, `.refetch()` or write without `afterWrite` came in. The lane's five operations are queries.
- The shell: the lane did not touch it.
- `tests/architecture/test_contracts.py`: my first resolution wrote the planted line's `\n` as a real line break (a
  regex replacement read the escape); pytest's collection refused the file before the commit, and the line was
  written again.

**Second merge: `next` at 422cce08 (S1061)** (the coordinator's request, after the first merge commit 27aad338):
no conflict, since the lane did not change `ci.yml`. engine-windows keeps S1061's three shards, backend-windows
`next`'s seven; the lane's engine tests run in `ledger` (`tests/ledger/test_save.py`) and `rest` (the others), and
`tests/recipes` in backend-windows `rest`. `scripts/tests/test_ci_workflows.py` (S1061's shard checks over the merged
tree) passes.

**Reflection (PROCESS.md §9.3):** `design/process/reflections/2026-12-29-S1028-S2515.md`, from `retro_tally.py`; it
offers nothing to cut.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- A first gate run at 27aad338 (doc checks, ruff, import contracts, pyright on both packages, backend suite: 14,808
  passed, 16 skipped, 11 xfailed) was stopped during the engine suite once S1061 had to come in; every gate is run
  again at the final head and reported in the hand-off.
- Checks added: none. Population: `git merge` listed 11 conflicts; `comm` of both sides' changed files since 4ed688db listed 25 files changed on both sides, each read above.

## Retro
- Build about 60 min, fix 5 min, 0 verifier rounds, findings 0H/0M/0L. Cheaper gate: merge the newest `next` before the first gate run, so one full run serves. Process checks: pytest collection 1 catch / 0 false positive (my own merge edit)
