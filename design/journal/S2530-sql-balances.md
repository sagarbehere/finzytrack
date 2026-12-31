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

## Decisions
- **The form: a list of an amount's type and its day** (agent), `"held": ["money:currency", "day:as_of"]`, or `units:` for the first. Each entry holds one column's name to its end, so a name may hold any character, `:` and `day:` too, and nothing is escaped. `money:<column>` alone means what it meant, to the letter, and the list is exactly these two in this order: one way to write it.
- **Turned down**:
  - *One text with both names* (`money:currency@as_of`, `balance:as_of:currency`): a name that holds the separator could be read two ways, or needs an escape that `money:<column>` never had; and any suffix changes what a column named `currency@as_of` means today.
  - *An object* (`{"type": "money:currency", "day": "as_of"}`): as clear, but a second closed shape with its own keys and mistakes for one more name.
  - *A type on the day's column* (`"as_of": "day-of:held"`): it could name one amount only, and two balances of one row share a day.
  - *A key of the step beside `columns`* (`days: {held: as_of}`): the two could disagree.
- **No second rule** (agent): `frames.typed` gives the column S2526's own marks (`day_column`, and `period` on the day's column), and the functions are as they were. `test_a_marked_balance_is_treated_as_the_ledger_steps_is` runs the same rows from both.
- **A row with no amount and no day** (agent) is what a LEFT JOIN gives for an account with no balance. It is left out and told, as any amount not known, and its empty day is not a second day; else one such row would blank every total of a pivot of one day. The day a sum names is the day of its amounts, never that row's empty cell, or the next function would add over days. The `ledger` step never gives such a row, so nothing of its answers changes. An amount with no day is `SHAPE`.
- **A day has a column of its own** (agent): not the amount's, nor its currency's (`SHAPE`), and never one of numbers (`BAD_ARG`, as S2526's for a currency): an answer would have two columns of one name.
- **One text for every wrong type, and it is not cut** (agent): `BAD_VALUE`'s rule has all the words, the form of a balance and that an unmarked amount is added over all rows, 294 characters. An issue cuts each value at 120, for the recipe's texts; a text of ours that holds none of them is marked (`issues.Words`) and goes out whole.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks, each with its must-not-pass test (all in `tests/recipes/test_sql_balances.py`):
  - two days never added → `test_a_marked_balance_is_never_added_over_two_days` (three functions, `check_only` too), `test_a_pivot_has_each_months_total_and_none_across_the_months`, `test_money_that_moved_is_not_shown_twice`, `test_the_mark_goes_with_the_amount`, `test_a_row_of_no_day_never_joins_two_days`, `test_a_months_name_is_only_a_key`;
  - a mark is never passed over → `test_a_mark_that_names_no_column_is_an_error_at_its_place`, `test_what_is_no_day_is_an_error_at_its_row`, `test_an_amount_without_a_day_is_an_error`, `test_a_number_is_no_day`, `test_a_day_has_a_column_of_its_own`, `test_a_day_column_of_numbers_is_refused`;
  - the form → `test_a_wrong_mark_is_a_located_bad_value_that_says_how`, `test_a_mark_of_a_wrong_shape_is_a_bad_value_too`, `test_any_name_can_be_the_day_or_the_currency`;
  - an unmarked amount is as it was → `test_an_unmarked_amount_is_added_over_all_rows`, `test_a_type_that_was_right_means_what_it_meant`.
- Tests first, at b72ab9ee: 55 of the first 59 cases failed; the 4 that passed are the ones that hold an unmarked amount as it was. Written with the code: the comparison with the `ledger` step and the month's name.
- Self-mutation (`scripts/mutants.py`, 33 loosening mutants on the changed lines): 32 killed. The survivor let an issue repeat a recipe's text uncut; `test_codes.py::test_only_a_text_of_ours_goes_out_whole` kills it. After the two changes below, 7 more on the lines they touched, all killed.
- Two structure checks refused the first hand-off (02c6855a) and are followed: INV-11 takes a call at module level for state, so the text of ours is marked where the issue is made; the concept counters take a prefix test that ends in `:` for an account name's, so `day:<column>` is read by a pattern, as `money:<column>` is.
- Contracts: `recipe.v3.schema.json` (a column's type may be a list of texts) and the catalog's words. The API's are unchanged: a frame's `day_column` was there. New regex: `day:(.+)`, by `fullmatch`, linear. Dependencies, rows filed: none; BL-2537 is in progress.
- **Stated limits** (B.4): an unmarked balance is added over days, on its author's word; a month's name or a year in another column is only a key; SQL over a step (BC16) starts unmarked. The JSON schema allows a list of up to 200 texts, and the checker says which two it takes.
- Not run: CI, any test on Windows or macOS (pyright covers their types).

## Verifier
- Round 1 (Full, the finance side with it), head 135b5600: PASS WITH FINDINGS (0 High, 0 Medium, 2 Low). 60,000 random frames through chains of one to four functions against its own fractions (0 errors), 600 cards of marked SQL against the `ledger` step through a run, 16 forms of a day, 35 wrong marks, the schema against the checker on 20,000 values, 40,000 unmarked cases against the base, 16 mutants (1 survived).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | d | A list with a wrong entry was told "it should be text", which sends an author to an unmarked amount, then added without a word. The form is chosen first and its own mistakes told: `test_a_wrong_entry_is_said_of_the_entry_and_never_of_the_list`. |
| F2 | Low | c | The cut of a long day's name had no test: `test_a_long_name_of_a_day_leaves_what_is_wrong_to_read`. |

- Its question: a row with a day and no amount counts as a day, as for the `ledger` step's rows. Kept.

## Decisions, fix round 1
- F1 was wording, but it led to the outcome the owner's "A" is against, so it is fixed and not filed. (agent)
- The recipe schema says `oneOf` where it said `anyOf`; it accepts and refuses the same, a text and a list being never both. (agent)

## Verifier, round 2
- Round 2 (fresh, the fix alone), head 00cc81c7: PASS, no finding. 2,500 random documents old against new (never another answer than accept or refuse; the false sentence gone, a true one for a list past its cap), places, caps, the schema on 4,000 values, odd inputs, 2 mutants.

## Retro
- Build 75 min, fix 15 min, 2 verifier rounds, findings 0H/0M/2L. Cheaper gate: read each new refusal as the author who gets it, one per wrong place in the form. The clock passed into 2027 during the build and broke a test of another page (S2531, BL-2541).
