# S1072: merge lane/import (edfaf6c1), lane/dashboards (451705ec) and lane/investments (d63d3099) into `next`

## Brief
- Policy question (PROCESS.md §3.1): none: an integration merge, no new mechanism and no write outcome; it infers
  nothing from data.
- Goal: `next` (6bf6e840: S1067, S2006, S2008, S1071) takes lane/import's S1521-S1528 (`import.drafts.list`'s
  filters, I6 P6 `import.add_blank` and posting edits, session format 6, the step-counting cost test, the
  `LinePostingEdit` rename, three Windows importing shards), lane/dashboards' S2518-S2523 (`dashboards.run` for AI
  apps with `agent_heap_group` and `ANSWER_TOO_LARGE`, the exact balance functions moved to `app.domain.balances`,
  the Windows file-name fix and the `mcp`/`recipes` shards) and lane/investments' S3002-S3007 (`investments.layouts`,
  `cash-position`, the privacy scan in batches and its stricter detectors, the history baseline). Each lane head is
  green on CI (orchestrator B's log in COORDINATION.md, 2026-12-31).
- Vertical design: none.
- Implements: PROCESS.md §10.4 (weekly lane merge), §6.4-6.5, §9.3 (the reflection), §4.4 (the broad review count,
  IMP-0150); shared-layer §7.2 as amended by S1071 (each branch's own roadmap §1 row).
- Capabilities: none changed by the merge (each lane's rows come in as the lane wrote them).
- Invariants touched: INV-19 (generated files regenerated, never hand-merged); INV-22 through S1052's outcome rule;
  INV-23 (the lane's stricter privacy scan meets next's tree).
- Kind and weight: merge; Light.
- Write path: none changed by the merge.
- Dependencies added: none by the merge itself; lockfiles checked with `uv sync --locked` and
  `pnpm install --frozen-lockfile` (Decisions).
- Boards: none (no lane changed a screen).
- Acceptance tests: every side's suites and the full gate (GATES.md full mode) at the merge, with the whole
  Playwright suite.
- Inferences: none made by the merge.
- Expected doc impact: this journal; a reflection in `design/process/reflections/`; roadmap §1 next's row.
- Neighbours: the places where the sides meet (Decisions).
- Open questions: none.

## Decisions
Merge base of all four heads `2fa20054` (S1069's records commit; each lane merged `next` there: S1525, S2519, S3006).
Since it, `next` 22 commits and 103 files, lane/import 33 and 65, lane/dashboards 18 and 56, lane/investments 50 and 83
(its count reaches back past S3006 through its earlier history). **Three merge commits, lane/import, then
lane/dashboards, then lane/investments**, one per lane as in S1069: each lane's resolutions stay readable and
bisectable. Conflicts: 4, 6 and 7 (17 in all). Files changed on two sides (`comm` of the changed-file lists since the
base): `next` with lane/import 21, with lane/dashboards 22, with lane/investments 22; lane/import with lane/dashboards
18, with lane/investments 17; lane/dashboards with lane/investments 16. Each is read below.

**Rules used for every merge.** Generated files: each path of `check_generated.GENERATORS` generated again, in order,
twice (the second pass a no-op); `check_generated.py --all` is clean. `backlog.md`, `capabilities.toml`: union, a
same-ID row taking the side that changed it from the base (none was changed by both). `roadmap.md` §1 (owner OQ-5 B,
shared-layer §7.2 as amended by S1071): S1071 moved the current table above the history (§1.1), so git placed each
lane's edit of its own row on the old copy in §1.1; each lane's row in the current table is now the lane's version,
§1.1 keeps `next`'s text. `next`'s own row is brought to this merge (this slice's commit).

**First merge: lane/import (`ad5e9f57`)**
- `backend/tests/mcp/test_encoder.py` (conflict, two counts): the wrapped details 72 at the base, `next` +3 (S2006's
  PAD_AMBIGUOUS), lane/import +1 (S1526's DRAFT_FIELD_READ_ONLY), so 76; the tools 41 at the base, `next` +2
  (S2006's `reconcile_propose_check_edit`, `_delete`), the lane +1 (`import_add_blank`), so 44; the population comment
  says 44.
- `backend/tests/mcp/test_tool_guidance.py` (conflict): the offered tools, 44, as above.
- `design/specs/roadmap.md` (conflict): the lane's row (rule above).
- `frontend/src/api/generated/openapi.ts` (conflict, generated): regenerated.
- Merged by text, read: `mcp/jobs.py` (`next`'s two reconcile jobs beside the lane's `import.add_line`),
  `platform/errors/{__init__,registry}.py` and `tests/api/test_error_registry.py` (`next`'s PAD_AMBIGUOUS beside the
  lane's DRAFT_FIELD_READ_ONLY and its reworded anchor and currency texts), `tests/architecture/test_operations.py`,
  `tests/mcp/{test_levels,test_tools}.py`, `tests/ops/test_registry.py` (both sides' operations), `contract.test.ts`
  (the union of codes), `shared-layer.md` (the lane's §2.1 session-format 6 text; `next` changed other lines),
  `capabilities.toml`, `backlog.md` (the lane's BL-1567..1573; no ID twice).
- **Session format 6 against `next`**: `next` since the base (S1067, S2006, S2008, S1071) changed nothing in
  `app.platform.sessions` or the import session's edits, so the lane's format rule (a new edit kind raises the format)
  meets no new edit from `next`.
- **`LinePostingEdit`** (S1528): the contract holds `next`'s `PostingEdit` (`app.transactions.steps`) and the lane's
  `LinePostingEdit`, each once (`check_generated.py --all` clean, so the generated schema names differ).

**Second merge: lane/dashboards (`74d32f13`)**
- `.github/workflows/ci.yml` (conflict, the shard comment only): both sides' lines kept (lane/import's S1524-S1526
  importing shards, lane/dashboards' S2523 split of `mcp-recipes`); the shard list itself merged by text and holds
  both: `importing`, `importing-operations`, `importing-drafts`, `mcp`, `recipes`. Nothing else changed in ci.yml.
- `backend/src/app/accounts/operations.py` (conflict, imports): S2521 moved `app.accounts.balances` to
  `app.domain.balances`; `next`'s S2006 added `from app.builders.balance import day_before` beside the old import.
  Both kept, `balances` from `app.domain`. No other module of the merged tree imports `app.accounts.balances`,
  `listing.HeldAt`, `listing.PostingAmount`, `listing.Sums` or `totals.per_commodity` (grep); `next`'s S2006 modules
  (`accounts/check_edits.py`, `checks.py`) import none of them.
- `test_encoder.py`, `test_tool_guidance.py` (conflicts): 45 tools (S2520 offers `dashboards_run` to AI apps; it left
  the hidden list, which keeps `next`'s `transactions_of_targets` and `transactions_drafts_settle`). The wrapped
  details stay 76 (S2520's ANSWER_TOO_LARGE wraps none).
- `roadmap.md`, `openapi.ts` (conflicts): as above.
- **S2520's shared edge** (`ops/op.py`, `ops/registry.py`'s `agent_heap_group`, `mcp/server.py`, `mcp/encoding.py`,
  `api/mcp_route.py`, `domain/errors.py`'s `pointer`): `next` changed none of these files since the base; lane/import
  added one line to `encoding.py` (merged by text). Read from the merged registry: `agent_heap_group` is `sql` on
  `query.sql` and `dashboards.run` only; `stops_when_left` on `dashboards.run` only; the ops registry's
  `registry_problems` over the 68 operations is empty.
- Merged by text, read: `mirror/listing.py`, `mirror/reader.py` (S2521's imports from `app.domain.balances`; `next`'s
  S1067 `of_targets` and S2006 `check_targets`, `padding_of`, `pad_count`), `transactions/operations.py` (`next`'s
  `transactions.of_targets` beside the lane's `balances.per_commodity`), `ARCHITECTURE.md`, `A-accounts.md`,
  `errors/registry.py` (ANSWER_TOO_LARGE), `contract.test.ts`, the MCP and registry tests.

**Third merge: lane/investments (`bd824d1d`)**
- `backend/.importlinter` (conflict, the kernel layers): the lane's `| app.investments` on the features' line, with
  `next`'s `app.builders` layer (S2006) below it.
- `backend/src/app/mirror/listing.py`, `reader.py` (conflicts): both sides' imports (`app.domain.balances` from
  S2521, `app.domain.investments.lots.AtCost` from the lane); in `listing.py` both appended sections, `next`'s S2006
  balance-check section first, then the lane's S3001 holdings section. One `_amount` reader (S3001's merge fix
  d4acac7c stays). S2521's moved names are not used by the lane's new code (grep).
- `test_encoder.py`, `test_tool_guidance.py` (conflicts): 48 tools (the lane's `investments_holdings`,
  `investments_get`, `investments_layouts`).
- `design/backlog.md` (conflict): union; BL-2004 changed only by `next` (S1071's widened note), BL-2005 only by the
  lane (S3006's note); the lane's BL-3000..3012 after lane/dashboards' BL-2526, BL-2528. No BL ID twice.
- `roadmap.md` (conflict): the lane's row.
- **Privacy scan (S3004, S3005, S3007)**: the stricter detectors and the history baseline come in with the lane.
  `privacy_scan.py --all` over the merged tree: result in the hand-off. **For the orchestrator, before the first full
  push of this checkout:** clear the `privacy scan (all tracked files)` entry from the git-path
  `times-pre-push.json` (COORDINATION.md, B's note of 2026-12-30), or the push may be stopped as hung.

**Fixed in the merge: four of lane/investments' S3004/S3005 meta-tests fail on this Mac.** `run_meta_tests.py` at
`2db47d7d` failed `test_privacy_batches.EveryFileRead`: `test_a_tool_that_reads_another_way_proves_nothing`,
`test_a_file_whose_text_the_tool_does_not_get_whole_is_not_read` and both cases of
`test_a_file_whose_detectors_fail_on_the_way_is_not_read` (the proof listed `b.py` as read, or both files). Not the
merge's: the same four fail on the lane's own tree at `d63d3099`, run as old code (`git archive` into the scratch
folder, `privacy_scan.__file__` in that tree; 4 of 9 failed). The cause: `run_as` puts each test's change to
detect-secrets (`before`) in the main process only; with more than one file `proven_scan.py` reads in a pool, and on
macOS (and Windows) a pool spawns its processes, which run the script again but never `before`, so the files were
read unharmed and the proof was right to list them. Linux forks and copies the change, so the lane's CI, whose
meta-tests run on Linux only, could not see it. The product is not at fault (`test_the_proof_holds_however_a_pool_starts_its_processes`
passes for every start method here). Test-only: `run_as(..., workers=True)` writes `before` as a `sitecustomize` on
`PYTHONPATH`, so every process of the run makes the change, and the three tests above use it; the rest keep
`before` in the main process (the start-method test must set it there alone). `EveryFileRead` here: 9 passed.
**For B:** a test that changes a pool's code must change it in the pool's processes too.

**All three merges**
- S1052's rule (every code `changes.apply` declares has an outcome): `registry_problems(specs())` over the merged
  error registry is empty; the lanes' new codes (DRAFT_FIELD_READ_ONLY, ANSWER_TOO_LARGE) are not declared by
  `changes.apply`.
- S1063's rule (no test module imports another): the meta-test passes (gates).
- IDs: no BL ID twice in the merged backlog, no IMP ID twice in `IMPROVEMENTS.md` (`next`'s IMP-0150, 0152-0154; B's
  IMP-0151 not yet written), no capability ID twice, no journal slice ID twice. No renumbering needed.
- Dependencies: no lockfile, `pyproject.toml` or `package.json` changed on any side since the base; `uv sync --locked`
  in `backend/` and `engine/` and `pnpm install --frozen-lockfile` in `frontend/` ran clean.

**§4.4 broad review: not due.** The last broad review ran on `next` at `bf6fd30d` (2026-12-30). Lands since then on
any branch (lands commits after `bf6fd30d`'s time, from `next`, the three lane heads and `origin/lane/investments`):
16 (`next` S1067, S2006, S2008, S1071; lane/import S1525-S1528; lane/dashboards S2519-S2521, S2523; lane/investments
S3005-S3008, S3008 not in this merge). Counting also the lane slices that landed before that time but were on no tree
the review read (S1521-S1524, S2518, S3000-S3004: 10) gives 26. Either way below 60.

**Reflection (PROCESS.md §9.3):** `design/process/reflections/2026-12-31-S1067-S3007.md`, from `retro_tally.py`.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks added: none; no product code changed beyond the conflicts' imports (Decisions). Tests changed: the MCP counts,
  and `run_as(workers=True)` in `scripts/tests/test_privacy_batches.py` (Decisions, "Fixed in the merge"): its three
  tests fail if a harmed read in a pool process is still listed as read, now on every start method.
- Population: `git merge` listed 4, 6 and 7 conflicts; `comm` of the four sides' changed files since `2fa20054` listed
  21 + 22 + 22 + 18 + 17 + 16 pairs, each read above.
- Self-mutation: none (no check changed).
- The gates at the final head are reported in the hand-off to the orchestrator.

## Verifier
- Round 1, head 8923b8d4: PASS WITH FINDINGS (0 High, 0 Medium, 2 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | d | ci.yml's Windows-shard comment named S2523's split but not the result; it now says fourteen shards (S1526's thirteen with `mcp-recipes` in two). |
| V2 | Low | c | The three `workers=True` tests ran only under the system's default start method; `run_as(method=...)` now sets each of `multiprocessing.get_all_start_methods()` in the main process and the tests loop over them. With `before` in the main process only (the old behaviour) they fail under `spawn` and `forkserver` (8 failures), and pass under all three as fixed. |

## Retro
- Build 150 min, fix 20 min, 1 verifier round, findings 0H/0M/2L. Cheaper gate: three lanes in one merge cost one full gate run instead of three; it holds because all three had merged the same `next` (`2fa20054`). Process checks: meta-tests 1 catch / 0 false positive (lane/investments' privacy-proof tests red on macOS, which CI's Linux-only meta-tests cannot see)
