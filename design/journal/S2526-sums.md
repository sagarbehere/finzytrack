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
- **How a balance says it is of one day** (agent): its column names the column with its day (`day_column`, the series' `period_to`), as money names its currency's, and each function that takes an amount out of its row (`pluck`, `firstValue`, `groupBy`) keeps both beside it. So the mark survives any chain, and the rows themselves are asked, never the name of a key: balances grouped by month add up, grouped by account they do not, one month kept by `where` does. A step without `every` has one day, and no such column.
- **Why a column does not add up** (agent) is one word on it (`adds`): `never` (`period_year`, `period_month`, `closed_accounts`), `totalled` (after `appendTotal`, and a running total: v0.3 would count each figure twice), `unstated` (no `columns` for it). `additive` on the wire is the yes or no of it.
- **An untyped query's numbers are refused** (agent, by the Brief's items 1 and 2). B-core B.1 said such a column is summed for each value of a column named `currency`; that is a guess from a name, so the Brief won and B.1 is amended. What it costs: the version 2 upgrader (BC3a) must type every column a summing function adds, not only `amount` (M25 says so now).
- **`UNKNOWN_LEFT_OUT` is a new code, a note** (agent; the spec's list has it): `NOT_COUNTED`'s spec'd meaning is spending in another currency than its budget, whose amount and currency are known and listed. A note, as the other lines that say what a card's figures count.
- **A row without a currency** (agent) can only be one whose amount is not known; it makes a group of its own with a blank sum, never part of another currency's.
- **A pivot has a line for each row key and currency** (agent), its lines sorted within a currency, for totals of two are never compared. When the row or column field is the currency itself, nothing differs but that the plain rows have no second column of it.
- **The totals of an axis are all given or all blank** (agent): with month-end balances an account that has one month only would else show a "total" beside the others' blanks. **Stated limit**: when every account of a series has one month only, no total adds two days, and the totals stand.
- **A pivot is whole or an error** (agent), where other frames are cut and say so: a cell left out would read as "nothing there". An AI app's rows are cut and say so, as every frame of its.
- **The table lists the cells there are** (agent), each with its column's place: 10,000 rows that share no key would make 100 million cells as a grid. No new cap.
- **Sorting without totals** (agent): `total_desc` over percentages or balances keeps the input's order; it is v0.3's default, so refusing it would break a card nobody asked to sort.
- **A total's word needs a column of text** (agent): `labelField` may not be the summed column, its currency, its day or `groupField`. v0.3 wrote over them, or was written over.
- **v0.3's vectors are run by hand** (agent): `scripts/oracle/gen_v03_sums.mjs` needs `origin/main` and decimal.js 10.6.0 (v0.3's lockfile), which a clone may lack, so `check_generated.py` does not rerun it. The commit and the version are in the file.
- **Two guards asked for another form** (agent; both false positives on invented data): the staged-file guard took the first layout of `sums.json`, a case on a line, for a bank statement, so it is written as its sibling vectors are, a value on a line; the privacy scan took the 40 letters of `origin/main`'s commit for a secret, so `v03_sums.json` has its first 8.
- **The property test is random calls held as vectors** (agent): the backend's environment has no Beancount, so bean-query's answers behind 56 random steps over a random ledger are generated (`corpora/vectors/sums/`, one seed) and `check_generated.py` reruns them.
