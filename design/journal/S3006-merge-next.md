# S3006: lane/investments merges `next` (2fa20054)

## Brief
- Policy question (PROCESS.md §3.1): none; a merge adds no mechanism and no write outcome.
- Goal: an integration merge of `origin/next` at 2fa20054 into the lane (5e9af68a, S3005's landing), as a merge commit, per shared-layer §7.2, both sides' behaviour kept. It brings `next` since 20d9d93e: S1066 (saving the Transactions draft), S1068 (the test shells), S2007 (the account details panel), and S1069 with lane/import at e3b3eb2c and lane/dashboards at db3535ea.
- Vertical design: none (a merge). Implements: shared-layer §7.2.
- Capabilities: none changed by the merge. Invariants touched: INV-19 (generated files); INV-23 (`next`'s files under this lane's stricter scan).
- Kind and weight: an integration of landed work, Light, as S3002.
- Write path: none. Dependencies added: none by the merge's own choice. Boards: none.
- Acceptance tests: both sides' suites.
- Expected doc impact: the roadmap's lane/investments line.
- Open questions: none.

## Decisions
Eleven files conflicted; no product source did.

| File | Kept |
|---|---|
| `tests/architecture/test_operations.py` (three lists), `tests/ops/test_registry.py` | both sides' operations, in the registry's order: `import.stage_rows`, then the three `investments.*` |
| `tests/mcp/test_encoder.py`, `tests/mcp/test_tool_guidance.py` | 44 tools for AI apps: 38 at the base and three from each side; both comments |
| `design/backlog.md` | both sides' new rows |
| `design/specs/roadmap.md` | `next`'s lane/dashboards line, this lane's own line, with S3003 to S3006 added |
| `contracts/openapi.json`, `contracts/operations.json`, three generated files of the frontend | generated again |

- `contracts/operations.json` has 64 operations: 56 at the base, 3 new on the lane, 5 on `next`. (agent)

## Inferences
None.

## Hand-off
- Run on the merge, 5e49e42e: the backend's mcp and architecture tests and `test_registry.py` (1,324 passed, 1 skipped); vue-tsc, pyright on three platforms, `lint-imports`; the generated files; the privacy scan of all 3,043 files (0 findings). The backend's investments, accounts, domain, metadata, mirror, recipes, importing, transactions and api tests (8,772 passed, 1 skipped). The rest runs at the push.
- New regexes: none. Population: none claimed.

## Verifier
- Round 1 (Light), head 5e49e42e: PASS WITH FINDINGS (0 High, 0 Medium, 2 Low). The merge done again and compared three ways, rows and contracts too; 18,600 backend test IDs, all 30 absent ones explained; 326 test files, each in one Windows shard.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | d | A change on screen that only the two sides together make: `institution` shows as "Held at" under "Investment details" on S2007's panel, a credit card's too, because S3001 serves it. The value is right; the group of its own is BL-2005's. The panel's comment and the row now say so |
| F2 | Low | d | A test's comment counted 41 tools: 44 |

- `backend-windows (importing)` takes about 42 minutes here until `next` brings lane/import's split (S1524, S1525): under its 60-minute limit.

## Retro
- Build 35 min, fix 10 min, 1 verifier round, findings 0H/0M/2L. Cheaper gate: a test that gives the details panel the server's own vocabulary (BL-2005) would have shown F1.
