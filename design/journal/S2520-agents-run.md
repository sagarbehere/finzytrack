# S2520: `dashboards.run` for AI apps (B-core BC6c)

## Brief
- Policy question: may an AI app run a dashboard, one saved or one it wrote itself, and what may that cost or carry? The design answers it (B.7 "For AI callers", "Agent limits", "Cancellation"; the owner's answers it quotes), so nothing new goes to the owner.
  1. **What runs** is what the window runs, by the same check, the same gate and the same process (S2512, S2514). An AI app can already run its own SQL (`query.sql`), so this opens no new data and no write.
  2. **How many**: `query.sql` and `dashboards.run` share one agent slot; a second call is `BUSY`, nothing started. Counted by a name both state on `Op`, held until the run has really ended.
  3. **How much**: at most 1,000 rows and 1 MiB an answer (T6). The run itself is the window's, so a card is `ok`, `empty` or `error` for an AI app exactly when it is for the person; only the answer is shortened, after it, and each part that is shortened says so.
  4. **Who left** (left open by S2517): B.7 "Cancellation" decides it: "an MCP call dropped" sets the run's one stop "once the edge knows it", and the slot "stays taken until the run has actually stopped". The call itself stays shielded, so a write whose AI app left still runs to its end.
  5. **Family history**: the run had three fix rounds (S2514), all on what a statement costs. That mechanism is used unchanged.
- **Every place a rule could infer something, and what it acts on instead**:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | Which operations are heavy together | The name each states (`agent_heap_group`); the registry refuses a group whose members state different bounds |
| 2 | That an AI app gave up because it is slow or silent, or sent `notifications/cancelled` to the bridge (which drops it) | Only that the answer's stream has ended before the answer: nobody can get it any more |
| 3 | That a figure is out of date because time passed or a file may have changed | `STALE` only when the published mirror's `ledger_version` is no longer the one the run read. When that cannot be read, nothing is said of it |
| 4 | That a ledger error touches a card's figures | `LEDGER_ERRORS` says how many errors the ledger has, on the dashboard, never on a card |
| 5 | That a card whose rows did not fit is empty or wrong | It stays `ok`, with `truncated` and `ROWS_CAPPED` naming how many rows are there, 0 included |
| 6 | Which cards matter when not all rows fit | None: the room is shared evenly, what a small card leaves goes to the larger ones |
| 7 | Whether a text in an answer is ours | Only fields that state it (`UntrustedText`, `x-ft-untrusted-cells`) are read; a test walks every tool's schema and answer for one that states neither |

- Goal: an AI app gets a dashboard's figures, or exactly why there are none, without more memory, rows or trust than its own SQL has.
- Vertical design: `B-dashboards-core.md` B.2 ("For AI callers" is in B.7), B.3 (issues), B.7, B.11, B.15 (BC6c), B.15a (T5, T6, F6, F14), risk 11.
- Implements: ADR-0016, ADR-0029, ADR-0038, ADR-0073; shared-layer §2.1, §4.2, §4.4, §4.6. BL-0631, BL-2521.
- Capabilities: CAP-DASH-RUN stays `partial`; CAP-MCP-SERVER stays `built`.
- Invariants touched: INV-06, INV-09, INV-10, INV-11, INV-22, INV-23.
- Kind and weight: product code (shipped); Full, Security (an AI app's SQL documents are a new input), not batched: verifier, security red team, mutants on the bound, the caps and the marks.
- Write path: none. Dependencies added: none. Boards: none (no screen).
- **The shared layer** (claimed for this slice; the Mac's session uses the same files): one optional field on `Op`, the count by it, and `left` handed from the MCP route to the dispatcher that has it since S2517.
- Acceptance tests: `backend/tests/recipes/test_run_agents.py` (T6, F6, BL-2521), `backend/tests/mcp/test_dashboard_tools.py` (T5, F14: every dashboard tool with hostile names), `backend/tests/ops/test_registry.py` (the group), `backend/tests/api/test_mcp_route.py` (counted by group; the AI app that leaves; a write that runs on).
- Expected doc impact: B.3, B.7, B.11, B.15, BC16's row; shared-layer §2.1, §4.2; capabilities; backlog; roadmap; the contracts. User docs: none (BC22).
- Not here: `query.sql` in its own process (BL-1151); the memo (BC9); pivots (BC8, which flattens them for an AI app); `label_parts` (BC12c); **`steps` tables counted in `QueryLimits`**: SQL over a step is refused until BC16, so there is no such table to count, and BC16's row takes that half of T6.
- Neighbours: (1) ways in: `id`, `document`, `widgets`, `check_only`; the bridge and the route. (2) Shares: the agents' four slots and the one encoder; the workspace's two run places, of which AI apps take at most one, so the window always keeps one. (3) Silent: nothing an AI app sends is logged; a run whose AI app left is no failure.
- Open questions: none.
