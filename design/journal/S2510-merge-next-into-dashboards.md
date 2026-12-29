# S2510: merge `next` (4ed688db) into lane/dashboards

## Brief
- Policy question (PROCESS.md §3.1): none: a merge, no new mechanism and no write outcome.
- Goal: lane/dashboards takes S1045-S1054 (the Transactions page, the DataTable split, each error's write outcome, the seven Windows shards) before BC6a.
- Vertical design: none.
- Implements: PROCESS.md §10.4.
- Capabilities: none changed.
- Invariants touched: INV-22 through S1052's rule, read below.
- Kind and weight: merge; Light.
- Write path: none.
- Dependencies added: none.
- Boards: none.
- Acceptance tests: both sides' suites, run whole by the push.
- Inferences: none made by the merge. The one conflict and the stale files are generated ones.
- Expected doc impact: this journal.
- Neighbours: the places where the sides meet (Decisions).
- Open questions: none.

## Decisions
- `design/capabilities.md` (the only conflict), `contracts/openapi.json`, `errors.gen.ts` and `openapi.ts` were generated again.
- **Error outcomes (S1052).** The lane's seven codes (`RECIPE_TOO_LARGE`, `FORMAT_NEWER`, `CATALOG_SECTION_UNKNOWN`, `CATALOG_ENTRY_UNKNOWN`, `DASHBOARD_UNKNOWN`, `NOT_SHIPPED`, `TOO_MANY_DASHBOARDS`) keep `outcome=None`: only reads answer them and `changes.apply` declares none of them (`gen-api-extras.mjs` and the registry check refuse one that did).
- **`AppPorts.sql_children`** is the lane's one shared-layer addition; `next` did not change that protocol, so it merged as it was.
- **DataTable split (S1049):** the lane has not edited `DataTable.vue`; nothing to reconcile.
- **Windows shards (S1053):** `tests/recipes` runs in `rest`, whose cost S2509 cut.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- `next`'s CI at 4ed688db is red in one tooling test's clean-up (`test_heavy_gate.TheMonitor`, `gh run view 52466945257`; every other job green, nothing under `scripts/` changed since the green 64f3fe24): orchestrator A's.
- Gates on the mini PC run under `umask 022` (BL-2518), with `TMPDIR` on an ext4 RAM disk.
- On the merge (8201b9cd), `tests/recipes`, `ops`, `architecture`, `platform`, `agents`, `api` and `test_apply_outcomes.py`: 6,934 passed, 2 failed: `test_bounds.py` (four calls, bad inputs) past its 600 s and `test_store.py`'s F1 memory test. Cause: the mini PC's kernel read time from the HPET (`tsc=unstable`), and `tracemalloc` reads the clock at each allocation. With the TSC clock both pass (89 s and 50 s); the check itself takes 2.0 s. No code changed for it.
- Checks added: none. Population: `git merge-tree` listed one conflict; `check_generated.py --all` named the three stale files.

## Verifier
- Round 1, heads 8201b9cd to b3573d6b: PASS WITH FINDINGS (0 High, 1 Medium). Attacks: 4 (the 14 files both sides changed, line by line; the files one side changed; the seams; the generated files). The merge lost nothing.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | d | a4561107 wrote into S2504's journal that no options note was needed; that was untrue. The line now says the note was owed and not given, and the note goes to the owner. |

## Retro
- Build about 40 min, fix about 15 min, 1 verifier round, findings 0H/1M/0L. Cheaper gate: read a rule's text before writing that it does not apply. Process checks: check_fix_rounds 1 catch / 0 false positive
