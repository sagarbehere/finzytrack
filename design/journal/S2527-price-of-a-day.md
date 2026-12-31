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

## Decisions
- **`today` is the index's, not the question's** (agent; ADR-0025, INV-07): `PriceIndex(written, today)` leaves out every price dated after `today`, so no reader can forget the rule; a day after today gets the last price up to today. A run hands its one civil today to its SQL process as an argument when it starts (`RunSql(mirror, today, …)`); nothing in that process asks for the day. `query.sql` takes the workspace's `civil_today()`; a runner given no today has no `price_asof`, which SQLite says ("no such function").
- **Where the index is made** (agent): in the runner, at the first call that needs a price, once for the runner's life: one run's process, or one `query.sql` request. Nothing is kept after it (INV-10). This replaces B.5's "held in the workspace's state registry": a run's SQL is in a process of its own since S2514. A process that was ended for its time makes it again.
- **What bounds it** (agent): time, the statement's own: SQLite asks the statement's clock while the prices are read, and the run ends the process. Memory: Python's, beside SQLite's heap, one number for each pair and day, so the generation's prices bound it and nothing else does. Measured: 100,000 prices 19 MB and 0.3 s, 1,000,000 prices 168 MB and 3 s, a call about 2 microseconds. No cap on the number of prices was added: a **stated limit**, also for `query.sql`, which stays in the sidecar until BL-1151. The read's sort uses the statement's SQLite heap; with none left the statement is `too_large`, never "the mirror cannot be read", which would end the run (S2524).
- **`query.sql` has it too** (agent, from the brief's neighbour 1): it is registered once, in `QueryRunner`. No operation's text names it yet; `query.schema` and the AI guides can when `dsum` is there (BC7), since that changes the contract.
- **A check's stub** (agent): registered by the same `register_price_asof`, so name, number of values and flags cannot differ (BL-2509's half). It is never called: a check says that three values are needed and nothing of what they are; a bad date is found when the run calls it.
- **A date that is none is an error, NULL included** (agent, from the brief: "a day that is no date is an error of the statement, never a NULL"): only a text YYYY-MM-DD is a date, not `20261231`, a week date or a date with a time. An unset parameter would otherwise make every price NULL and empty a total with nothing said. The date is read first, whatever the other values are.
- **A NULL commodity or currency gives NULL** (agent): `cost_currency` is NULL on every posting without a cost, and no price is asked for there. A number or binary data in either is an error. An unknown code, also a misspelt one, is "no price": NULL.
- **The inverse** has 28 digits, half to even, in a context of its own, whatever the thread's is: Beancount's `ONE / rate`. The oracle test compares numbers exactly, but for a price Beancount inverted twice: within 10^-27 of the number (two roundings, each at most 5 x 10^-28 of it), and there the app's must be the written one.
- **A third difference from Beancount, found here, from the brief's rows 2 and 6**: in a pair written in both directions, Beancount loses a price of 0 written in the direction with fewer lines, so the price before it holds, also one of its own day. The app gives the written 0 and that day has no inverse. Example: `TRI` at 2, then 3 `QUA`, then `QUA` at 0 `TRI`: one QUA is 0 TRI here, 0.333 in Beancount. The brief and I-investments B.2a name two differences; the question is in the hand-off report.
- **Beancount's entry order is `m_prices.id`**, proved on the real engine's mirror for lines in several files, out of date order and a plugin's: `test_prices_real_mirror.py`. On one day the line number decides across files, as Beancount's sort has it.
- **A corpus of its own** (`corpora/vectors/prices/`), beside the `price` family: every pair on every day a price changes, the day before and the day after (1,205 answers), where the family has 26 hand-picked ones. The family is left as it is and answered too.
- **Two false positives of the privacy gate** (PROCESS.md §8.3): the first layout of `prices.json`, one row a line, was refused as a bank statement; it now has the layout every sibling has (`json.dumps(indent=1)`). Two inverses of random 28-digit prices held digits that pass a card number's check; the drawn ledger's prices now have at most nine decimals. The data is synthetic, and no guard, list or exemption was touched.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Tests first: the corpus and the tests need `app.domain.prices` and `price_asof`, which the base commit has not (a run there says "no such function").
- Checks, each with its must-not-pass test:
  - a price dated after today is never used → `test_prices.py::test_a_price_dated_after_today_is_never_used`, `test_run_prices.py::test_a_run_and_a_query_answer_as_of_the_workspaces_today`, `test_price_asof.py::test_the_day_is_the_callers_never_the_systems`;
  - the last of one day in entry order → `test_of_two_prices_of_one_day_the_last_in_entry_order`, `test_the_rows_order_in_the_file_is_not_their_order`, `test_prices_real_mirror.py`;
  - an old direct rate never beats a newer inverse, the direct one on one day → `test_the_newer_of_the_two_directions_and_the_direct_one_on_one_day`;
  - no chain, 0, below 0, a currency in itself → the tests of those names in `test_prices.py`;
  - no difference from Beancount but the declared ones → `test_every_answer_is_beancounts_but_for_the_declared_differences` (counted by kind) and `test_the_price_family_of_the_domain_vectors_is_answered`;
  - a date or a code that is none → `test_what_is_no_question_is_an_error_in_its_own_words_never_a_null`;
  - a row that is no price → `test_a_row_that_is_no_price_is_not_the_builds`;
  - the lookup only in `app/domain/prices` → `tests/architecture/test_one_price_lookup.py` (its limits in its docstring);
  - `surface.toml`'s helpers are the code's → `test_the_spec_lists_the_helpers_the_code_has`, `test_mirror_surface.py::test_helper_fields`.
- Self-mutation: 45 loosening mutants (21 on the choices of `app.domain.prices` or its exactness, 24 on the reader, the function, the runner and `today`'s way), all killed; one more changed nothing (a slip in the plan) and was replaced.
- Population: Beancount's answers on three synthetic ledgers, 1,205 of 1,205 compared: 1,085 the same, 70 both directions on one day, 44 inverted twice, 6 a 0 in a pair of both directions (4 the written 0, 2 the day it takes from the inverse). Of the `price` family 24 of 26, 9 of them declared; the 2 left out are the plugin's, which the corpus's `plugin` ledger and the real mirror cover. A second oracle, the rule's sentence read line by line, on 25 drawn ledgers.
- New regexes: in the architecture test alone, over our own source.
- Contracts: none changed. Dependencies: none.
- Stated limits: no cap on the number of prices; a REAL's 15 digits; a misspelt code reads as "no price"; `query.sql` keeps the index in the sidecar until BL-1151; `dsum` passes a check and has no function in a run until BC7 (as before).
- For the landing: BL-0651 (its BC11 half; M1 has the rest), L3-12 (staleness is M1's), CAP-DASH-SQL-HELPERS (still `planned` here; `dsum` is BC7's), the roadmap row.
