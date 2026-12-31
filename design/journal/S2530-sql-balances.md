# S2530: the author of an SQL step can say that an amount is a balance of a day (BL-2537)

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* A dashboard whose SQL reads balances (month-end balances of 1,000, 1,100 and 1,200 total 3,300 today, ok and without a word; S2526's finance red team, Q1). The policy is the owner's, 2026-12-31, asked whether "never add balances of different days" also covers balances from someone's own SQL: "A", the author can mark an SQL amount as a balance and name its day's column, then the rule applies; unmarked amounts are still added over all rows, and the help text says so. Not chosen: every SQL amount must say which it is; a stated limit alone.
  2. *Family history*: the sums (S2526, one fix round); the column types (S2513, S2514). The marks (`day_column`, the period mark) exist: this slice gives an SQL column the same ones, and adds no second rule for adding.
  3. *What a rule could infer*, and what it acts on instead:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | That an amount is a balance, from the table it was read from, its name or its values | The author's mark alone |
| 2 | Which column holds its day | The column the mark names; a name the query does not give is an error at its place |
| 3 | That a text is a day | The day column's cells are days written YYYY-MM-DD, else `SHAPE` at the row; a row with an amount and no day is `SHAPE` too |
| 4 | Which columns name a period of that day (a month's name, a year) | The day column alone names one; any other is only a key, so a pivot by a month's text has totals only as S2526's rule gives them without the mark (stated limit, the catalog says to use the day's column) |

- Goal: a marked SQL balance behaves in `groupBy`, `appendTotal`, `runningSum` and `pivot`, and beside a plucked amount, as a balance of the `ledger` step does.
- Vertical design: `B-dashboards-core.md` B.1 `columns`, B.4 "Columns are typed" and "What adds up", B.7 Frames. Implements: ADR-0029, ADR-0077's amendment (a user's recipe keeps its full power: nothing unmarked is refused).
- Capabilities: CAP-TX-GROUPBY, CAP-TX-APPENDTOTAL, CAP-TX-RUNNINGSUM, CAP-TX-PIVOT (built; note only).
- Invariants touched: INV-06, INV-08.
- Kind and weight: product code (shipped); **Full** (what is added): verifier, and the finance red team by S2526's findings; mutants.
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: the owner's example, marked: a total and a running total are `NOT_ADDITIVE` on that card, a pivot shows the months, each month's total across accounts and no total across months; one day adds up. Must not pass: a marked balance added over two days in any of the four functions; a mark that names no column, or one that holds no days, passed over; an unmarked amount refused or changed.
- Expected doc impact: B-core B.1, B.4; the catalog's words for column types and the four functions; contracts; BL-2537. User docs: none (BC22).
- Neighbours: (1) ways in: `run`, `check_only`, `validate` (a type nobody knows is stage 4's `BAD_VALUE`), over HTTP and MCP. (2) shared: S2526's marks and refusals, `is_amount`, the currency column's rules, BC3a's upgrader (it writes no mark). (3) silent: an unmarked amount.
- Not here: other marks for SQL (a percent of a total, a budget: BC14); `r_balances` or any table read as balances by itself.
- Open questions: none.
