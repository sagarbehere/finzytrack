# S2527: the price of a day (BC11): `PriceIndex` and SQL's `price_asof`

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* Every ledger with `price` lines: each value, gain and conversion reads one lookup (L5-01's cause: one fact, several folds). The policies are the owner's: a price dated after today is never used (ADR-0025); of a pair written in both directions the newer rate wins (2026-12-20: "Newer wins (Rec.)"); no price is no figure, never 0.
  2. *Family history*: a new atom; the run's SQL process (S2514, two fix rounds on its bounds; S2504, two on the check's) gets one more function: no cap is raised.
  3. *What a rule could infer*, and what it acts on instead:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | A price between two days | Nothing: the last price on or before the day, with its date (`price_date`) given beside it |
| 2 | Which of two prices of one day holds | Beancount's: the last in entry order |
| 3 | A rate through a third currency | Nothing: no chains. Direct, or the inverse of a price written the other way |
| 4 | Whether a price is too old | Nothing here: `stale` and `source` are Investments' M1 |
| 5 | On one day with a rate in both directions, which source is higher | Nothing here: the direct one. The source's rank (typed > statement > fetched) comes with `source` in M1, on BL-0651 |
| 6 | What a price of 0 or below means | As written, for the direct one; a rate of 0 has no inverse, so none is given |
| 7 | What the price of a currency in itself is | 1, as Beancount's `get_price`, with no date |

- Goal: one pure lookup in `app/domain/prices`, exact on decimals, equal to Beancount's price map but for the two declared differences; `price_asof(base, quote, date)` for a dashboard's SQL reads it.
- Vertical design: `I-investments.md` B.2a (the table's first row), Finance meaning 2; `B-dashboards-core.md` B.5 "Helpers", B.15 BC11 and T14; `B-dashboards-part2.md` "The exchange-rate fetch" (which rate is read; Against Beancount); `design/specs/kernel/vectors.md` "Prices in both directions".
- Implements: ADR-0077 (4), ADR-0025 with its amendment of 2026-12-20, ADR-0016.
- Capabilities: CAP-DASH-SQL-HELPERS (`price_asof`). Backlog: BL-0651 (its BC11 half), L3-12.
- Invariants touched: INV-06, INV-07 (today is the caller's), INV-10, INV-22.
- Kind and weight: product code (shipped); **Full** (a new finance input): verifier and finance red team; mutants.
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: L3-12's price-map vectors; a future price; two prices of one day; both directions; must not pass: the lookup's code outside `app/domain/prices`; a future price used; the first of two same-day prices; an old direct rate over a newer inverse.
- Expected doc impact: B-core B.5 as built, `surface.toml` and its generated surface, the capability row, the backlog, the roadmap. User docs: none (BC22).
- Neighbours: (1) ways in: a run's SQL process, the checker's prepare (a stub there today), `query.sql` (A's BL-1151 moves it into the child; this slice adds the function where user SQL's functions are registered, once). (2) shared: the memory and time of the SQL process: an index built once for a run, only when a statement calls it, bounded by the generation's prices. (3) silent: no price is SQL's NULL; a day that is no date is an error of the statement, never a NULL.
- REAL: `price_asof` gives a REAL (ADR-0016), exact to about 15 digits, a stated limit; the domain's lookup is exact, and nothing in `app/` reads a price through SQL's helper.
- Not here: `stale`, `source` (M1); `convert` (BC12b); `value`, `cost`, `unrealized_gain` (BC13); I Bond prices (P5); `dsum` (BC7).
- Open questions: none.
