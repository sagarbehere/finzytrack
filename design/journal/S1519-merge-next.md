# S1519: lane/import merges `next` (20d9d93e)

## Brief
- Policy question (PROCESS.md §3.1): none; a merge adds no mechanism and no write outcome. What a resolution infers that neither side states is under "Inferences".
- Goal: an integration merge of `origin/next` at 20d9d93e into `lane/import` (29cec24e; merge base eccb2e7c, taken into `next` by S1064), as a merge commit, per shared-layer §7.2, both sides' behaviour kept. It brings S1055 to S1065 and lane/dashboards; needed now for S1065, since the lane's `backend-windows (mcp-importing)` job met its 60-minute limit at dbea25fa (`gh run view 52616544906`), and for S1063's rule.
- Vertical design: none (a merge). Implements: shared-layer §7.2; S1063's rule (no test module imports another).
- Capabilities: none changed. Invariants touched: INV-19 (generated files).
- Kind and weight: an integration of landed work, Light, as S1513. No product code is written here.
- Write path: none. Dependencies added: none by the lane; `next`'s locks as they are. Boards: none.
- Acceptance tests: both sides' suites; `scripts/tests/test_test_module_imports.py` over the lane's tests.
- Expected doc impact: the roadmap's lane/import lines; BL-2517 done (S1056 fixed it).
- Open questions: none.

## Decisions
Seven files conflicted; no product source did.

| File | Kept |
|---|---|
| `tests/mcp/test_encoder.py`, `test_tool_guidance.py` | 41 tools for AI apps: `next`'s 38 and the lane's three since eccb2e7c (`import_drafts_update`, `import_drafts_totals`, `import_stage_rows`). The tests count the registry |
| `tests/platform/test_session_segments.py`, `test_session_store_power.py` | `next`'s move of the helpers to `session_segments_support.py`; the lane's cases for formats 3 and 4, whose helper (`as_format`) moved there too |
| `design/backlog.md` | every row of both sides |
| `contracts/openapi.json`, `frontend/src/api/generated/openapi.ts` | generated again |

- **S1063's rule on the lane's tests:** ten imports of a test module, in five modules. What they share stands in `tests/importing/drafts_support.py` (`Import`, `add`, `decide`) and `stage_rows_support.py` (`Rows` and its balances), moved as it was; `parse_file`'s helpers come from `next`'s `parse_file_support.py`.
- **`ci.yml` is `next`'s, unchanged.** The `importing` shard now also runs the lane's `test_drafts_update.py`, `test_drafts_decide.py`, `test_drafts_totals.py` and `test_stage_rows.py`; its time is read from this push's CI, and it is split again if it passes about 25 minutes (S1065's growth rule).

## Inferences
None.

## Hand-off
- Files both sides changed that git merged alone, read by hand where they are code: `mcp/jobs.py`, `errors/registry.py` (both sides' entries side by side).
- Run on the merge: `tests/importing`, `platform`, `mcp`, `ops`, `api`, `architecture`, `query`, `recipes` (11,361 passed, 14 skipped); ruff, pyright, `lint-imports`, the six check scripts, S1063's and the shards' meta-tests. The whole gate runs at the push.
- New regexes: none. Population: none claimed.

## Verifier
- Round 1, head 5cfb9846: PASS WITH FINDINGS (0 High, 0 Medium, 1 Low). Attacks: 5 (git's own merge made again and compared; both sides' collected test ids: 16,286 and 17,418 into 17,797, the seven absent all renamed; `next`'s new rules on the lane's three operations; a mutant on formats 3 and 4, killed; each of 303 test files in exactly one CI shard).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | d | The journal counted seven moved imports; there are ten. Corrected above. |

## Retro
- 1 verifier round, findings 0H/0M/1L. Cheaper gate: S1063's meta-test already lists the imports; count from its output, not from a search.
