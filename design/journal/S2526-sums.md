# S2526: the functions that sum (BC8): groupBy, appendTotal, runningSum and pivot

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* v0.3's shipped dashboards use `groupBy` (4 times), `appendTotal` (3) and `pivot` (3), and none uses `runningSum`; users' files may. The policies: a sum never crosses currencies (B.8, L5-13), and a column nobody typed is never summed (`functions.py`'s rule for comparing).
  2. *Family history*: the functions (S2513, one fix round); the answer's caps for AI apps (S2520, two). No cap is raised.
  3. *What a rule could infer*, and what it acts on instead:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | That a column holds money, from its name or its text | The column's type alone. An untyped, text, date or yes/no column is `BAD_ARG` with the reason |
| 2 | Which currency a sum is in | The row's own `currency_column`. Rows of two currencies give two sums, each with its currency, whatever `key` or `groupField` says |
| 3 | That amounts of one column may be added | The column's `additive` mark, which the step that made it sets (a balance is never added over days, answer 1; a nested budget: BC14) |
| 4 | What an empty amount is worth | Nothing: it is left out and counted, never zero (answer 2) |
| 5 | v0.3's defaults for a column's name (`account`, `actual`, `year_month`, `amount`) | Those defaults only when the frame has the column; else `BAD_ARG` names the setting to write |
| 6 | Which of a group's rows gives a column that is neither key nor sum | None: `groupBy` answers its keys, the currency column and its sums, as v0.3 did |
| 7 | That percentages add up | They do not: a `percent` column is `NOT_ADDITIVE`; a pivot of percentages has its cells and no totals, and two rows for one cell are an error, never the last one |
| 8 | A month from a text's look | The pivot's column key as written; `monthYear` formats only a `YYYY-MM` text and leaves any other as it is; a column's first and last day come from the step's `period_from` and `period_to` when it has them |

- Goal: the four functions run in `dashboards.run`, exact, on decimals, per currency; a `pivot` frame with its row, column and grand totals per currency reaches the window and, flattened to rows, an AI app.
- Vertical design: `B-dashboards-core.md` B.4 "Columns are typed", B.7 Frames and "For AI callers", B.8 (the pivot's totals), B.15 BC8; the bug rows L5-13 (`appendTotal` across currencies, `pivot` keeps the last duplicate cell).
- Implements: ADR-0029, ADR-0077 (no figure re-derived: these add rows a step gave), ADR-0023.
- Capabilities: CAP-TX-GROUPBY, CAP-TX-APPENDTOTAL, CAP-TX-RUNNINGSUM, CAP-TX-PIVOT.
- Invariants touched: INV-06, INV-08, INV-09, INV-22.
- Kind and weight: product code (shipped); **Full** (computes money): verifier and finance red team; mutants.
- Write path: none. Dependencies added: none. Boards: none (no screen; the pivot's renderer is B-boards').
- Acceptance tests (new): golden vectors from v0.3's own functions, run from `origin/main`'s source over the `ledger` step's typed frames (single currency, where v0.3 was right), with the declared differences (two currencies, duplicate cells, float display) from the spec and Beancount's sums, by hand; a property test that each sum equals bean-query's over the same postings.
- Expected doc impact: B-core B.7 (frames, `additive`), B.8 (as built), the catalog's descriptions, `NOT_BUILT`, capability rows, contracts, roadmap. User docs: none (BC22).
- Neighbours: (1) ways in: `run` whole, partial and `check_only`, over HTTP and MCP. (2) shared: the run's memory for rows (a function's rows count), the answer's room and an AI app's half MiB (a pivot is counted as its flattened rows), 10,000 rows, one card's boundary (S2524): an error of a sum is its card's. (3) silent: a cut input is an error already (`ROWS_CAPPED`), never a sum of a part. `appendTotal`'s `count` cuts after the sum, on purpose.
- Not here: `carry`, `rowOrder`, `totals` of a pivot (BB0); totals of tree tables (BC8b); budgets (BC14).
- Open questions: none; two were asked at this brief.

## Decisions
- **Balances of different days are never added** (owner, 2026-12-31: "Never add them (Recommended)"): a pivot of month-end balances shows every month and each month's total across accounts, and leaves the total across months blank; a total or a running total that would mix days is an error on that card, saying why (`NOT_ADDITIVE`). Balances of one day add up as usual.
- **A total over an unknown amount** (owner, 2026-12-31: "Total what is known, say so (Recommended)"): it adds the known amounts, and the card says how many were not known and left out; if none is known the total is blank, never 0.
