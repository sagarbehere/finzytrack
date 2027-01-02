# S2537: one amount as a percentage of another (BB0b): `ratio`

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* Year Summary's savings rate (C6): savings over income in each currency. The policies are the spec's: never across currencies, no rate over an income of zero or below, one rounding.
  2. *Family history*: the functions (S2513, one fix round), those that sum (S2526, one). No cap is raised.
  3. *What a rule could infer*, and what it acts on instead:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | Which column of an input is divided | Its one column typed `money` or `units`. None, or two (`balance` has two), is an error that says what to do; never the first, never a name, never a `number` (it has no currency to compare) |
| 2 | Which rows belong together | The columns `on` names, by value and kind: text `1` is not the number 1. Keys of two kinds can never meet, so they are an error, not "no income" everywhere |
| 3 | That a divisor row that is not there is zero | The spec's rule (B.8 item 13), kept where it is true: the step answered whole and has nothing for that key. See "When a missing row is zero" |
| 4 | That an empty amount is zero | Never: no rate, and the note `NOT_KNOWN` |
| 5 | Which of two divisor rows of one key is meant | None: an error. Two dividend rows of one key are no choice: each has its own rate (food and rent, each over all spending) |
| 6 | That two amounts are of one currency | Their own currency cells. Two currencies on one row are refused, whatever `on` says |
| 7 | That two amounts are of one period | When both steps say their periods and `on` names no period column, the cells they share must be the same, else an error. March 2026 over March 2025 is asked by `on: ["period_month"]` |
| 8 | That a negative income was meant as a plus | Nothing: `DIVISOR_NEGATIVE`. The step's `sign` is the author's |
| 9 | That a total, or a running total, divides like any amount | Refused: a total row has no keys, and a month without income has no running total, which is not zero |

**When a missing row is zero.** True: a `ledger` step leaves out a row only when its amounts are zero (B.4 `zeros`), so no INR row is no income in INR; a query that answered whole has nothing for that key, and its author wrote what it counts. False, and what happens then:
  - the input was cut (10,000 rows, or the memory): an error before the function runs, for either input (as for every function);
  - a function left rows out (`where`, `limit`, `firstRow`, `firstValue`), or the step left out closed accounts that hold money: the frame says so (`Frame.part`), through every later function, and a missing row is an error that says to leave rows out after `ratio`. With no row missing the rates stand;
  - an amount without a currency is not known (an SQL `NULL`): it may be of the missing currency, so the row is `NOT_KNOWN`;
  - an income not known in its own currency keeps its row, empty: row 4.
- Goal: `ratio` runs in `dashboards.run`, exact, for the window and an AI app.
- Vertical design: `B-dashboards-boards.md` B.8 item 13, B.3 (the recipe), B.6 (the fixture), Finance meaning "Savings rate", B.8b edit 17; `B-dashboards-core.md` B.8 "Entries added for B-boards".
- Implements: ADR-0023 (HALF_EVEN), ADR-0029, ADR-0077 (a composition, not an atom). Capability: CAP-TX-RATIO (new row). Invariants touched: INV-06, INV-08, INV-09, INV-22.
- Kind and weight: product code (shipped); **Full** (a stated ratio): verifier and finance red team; mutants.
- Write path: none. Dependencies added: none. Boards: none (the KPI renderer is BB2a's).
- **Supported setups** (IMP-0157): one GUI window per workspace (EP-34); a local sidecar that answers or stops; one mirror generation for a run.
- Acceptance tests: the spec's fixture (B.6) by hand; the March example through the real engine, its sums by bean-query; every year of the demo ledger, each rate held to the two cards beside it by multiplication, never by a second division.
- Expected doc impact: B-core B.7 "As built", the catalog and its contract, B-boards B.3 (the recipe, if the fixture shows a gap) and BB0b's row, the capability row, the roadmap. User docs: none (BC22).
- Neighbours: (1) ways in: `run`, `check_only`, `validate`, HTTP and MCP. (2) shared: the run's memory and room, the 10,000 rows, one card's boundary (S2524), the functions' one signature, which BB0's `join` will use too. (3) silent: no issue for a note; no note where there is a rate.
- Not here: `join`, `tree`, `pivot`'s new arguments (BB0), the KPI renderer, the seed.
- Open questions: none for the owner.
