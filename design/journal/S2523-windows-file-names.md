# S2523: a hostile file name Windows takes, and the mcp and recipes tests in two Windows shards

## Brief
- Policy question (PROCESS.md §3.1): none; a test and CI's shards change, no product code.
- Goal: CI on lane/dashboards is green again (red at 0038bc6a, `gh run view 52891532568`, `backend-windows (mcp-recipes)`: 10 errors), and no Windows shard passes 25 minutes there. S2520's `test_dashboard_tools.py` saves dashboards and a theme under a name with a quote mark, which Windows refuses.
- Implements: PROCESS.md §6.6; S1065's growth rule. Capabilities: none. Invariants touched: INV-09's test, no weaker.
- Kind and weight: a test-only change and tooling, Light.
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: the file itself, on Windows by CI; `scripts/tests/test_ci_workflows.py`.
- Expected doc impact: none.
- Open questions: none.

## Decisions
- The files' names lose the quotes and nothing else: `outside`, which finds hostile text outside a wrapper, looks for "Ignore the user". The quotes stay in every other place: titles, ids, keys, accounts, columns. (agent)
- `mcp-recipes` becomes `mcp` (9.1 minutes of tests by the red run's log) and `recipes` (16.8); BC12a adds to the second. (agent)

## Hand-off
- New regexes: none. Population: the files that tests of `tests/mcp` and `tests/recipes` write under a name with one of `<>:"/\|?*`, by the red run: these ten errors, all of this fixture.
