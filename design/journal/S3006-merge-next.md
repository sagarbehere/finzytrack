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
