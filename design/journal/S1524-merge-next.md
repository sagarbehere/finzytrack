# S1524: lane/import merges `next` (c269a20f), and the Windows importing shard is split

## Brief
- Policy question (PROCESS.md §3.1): none; a merge adds no mechanism and no write outcome. What a resolution infers that neither side states is under "Inferences".
- Goal: an integration merge of `origin/next` at c269a20f into the lane (a1870b06; merge base 20d9d93e, taken by S1519), as a merge commit, per shared-layer §7.2, both sides' behaviour kept. It brings S1066 (saving the Transactions draft: `SaveBar`, `useProposal`, `transactions.drafts.settle`), S1068 (the test shells) and S2007 (the account details panel). In it, `backend-windows (importing)` is split: 41.9 of its 60 minutes at e3b3eb2c, where the rule is to add a shard near 25 (claimed in the archive's `COORDINATION.md`; offered by orchestrator A).
- Vertical design: none (a merge). Implements: shared-layer §7.2; S1065's growth rule.
- Capabilities: none changed. Invariants touched: INV-19 (generated files).
- Kind and weight: an integration of landed work, Light, as S1519; the shard split is tooling, Light.
- Write path: none. Dependencies added: none; both sides' locks are the same. Boards: none.
- Acceptance tests: both sides' suites; `scripts/tests/test_ci_workflows.py` (each test file in exactly one shard).
- Expected doc impact: the roadmap's lane/import line.
- Open questions: none.

## Decisions
Three files conflicted; no product source did.

| File | Kept |
|---|---|
| `design/specs/shared-layer.md` §2.8 | both: `next`'s new rule (a proposed working state is settled from this run's proof only, S1066), and the lane's text on session formats 4 and 5, which `next` had not changed |
| `contracts/openapi.json`, `frontend/src/api/generated/openapi.ts` | generated again |

- **Semantic conflicts, looked for and not found:** the backend of S1066 touches the Transactions draft only (`draft_operations.py`, `drafts.py`): a new stage, `transactions.drafts.settle`, over the session store the lane changed (S1515 to S1517: segments, format 5, the decision's fold), which is Import's family and leaves the draft's lines alone. Its rig, `DraftRig`, derives from the lane's `SessionRig`; outside `tests/importing` a rig still builds an app per call (S1522), and `client_post_raw` builds its own. `SaveBar` and `useProposal` have no caller on the lane: Import has no page yet (I10, I10b use them). S1068's shells answer the shell's reads; the lane adds no such read. S1066's settle is the window's only, so the tools for AI apps stay the lane's.
- **`ci.yml`: twelve Windows backend shards, from eleven** (agent; only the importing shard and the comment's figures change). `importing-operations` runs most of the files whose tests call Import's operations through an app; `importing` keeps the readers, the email text and `tests/query`, and takes any new file. The figures: the job's own log of lane/import's CI run at e3b3eb2c (40.6 minutes of tests), each file's time cut by what S1522 measured on five of them:

  | Shard | Its files at e3b3eb2c, min | Estimate after S1522, min |
  |---|---|---|
  | `importing-operations` | 26.4 | 14 |
  | `importing` with `query` | 14.2 | 14 |

  The estimates are not runs. `parse_file`, `import_currency` and `caller_rename` are counted uncut, though S1522 made them cheaper too; `drafts_needs` and `one_app_per_test`, new since, are counted with half a minute and a few seconds. `test_parse_match.py` and `test_parse_tabular.py` stay in `api`.
- Backlog IDs: no number twice; `next` adds BL-1164 to BL-1166 and BL-2005 to BL-2008.

## Inferences
None.

## Hand-off
- **Run on the merge, 716a8c95:** `tests/importing`, `transactions`, `ops`, `mcp`, `api`, `architecture` (7,236 passed, 1 skipped, a Windows check); the scripts' meta tests (1,440, 4 skipped), `test_ci_workflows.py` among them; the frontend's type check, lint and unit tests (4,211 passed, 6 expected failures); ruff, pyright for every platform, `lint-imports`, the five check scripts, the generated files. The whole gate runs at the push.
- **Not run here:** the engine's tests, `tests/platform`, the end-to-end specs, and the two Windows shards: their times are read from the push's CI, and the comment's estimates corrected if they are off.
- Files both sides changed that git merged alone, read by hand where they are code: the registries' lists in `tests/architecture`, `tests/mcp` and `tests/ops` (each side's entries side by side).
- New regexes: none. Population: none claimed.

## Verifier
- Round 1 (Light), head 48d87b30: PASS WITH FINDINGS (0 High, 0 Medium, 1 Low). The merge done again; test IDs of both parents explained; drafts of formats 3 and 4 settled by S1066's code for all four plan answers; 307 test files, each in one of 12 Windows shards (26.4 and 14.2 min by the CI log, about 13.5 and 14.2 with S1522).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | d | `importing-operations` runs most, not all, of the files whose tests call the operations. The words are corrected here and in ci.yml. |
