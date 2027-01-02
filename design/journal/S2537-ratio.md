# S2537: one amount as a percentage of another (BB0b): `ratio`

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* Year Summary's savings rate (C6): savings over income in each currency. The policies are the spec's: never across currencies, no rate over an income of zero or below, one rounding.
  2. *Family history*: the functions (S2513, one fix round), those that sum (S2526, one). No cap is raised.
  3. *What a rule could infer*, and what it acts on instead:

(Rows 2, 6 and 7 as the owner decided before fix round 2; rows 1, 3, 4 and 9, and "When a missing row is zero", are replaced by "Decisions, fix round 1".)

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | Which column of an input is divided | Its one column typed `money` or `units`. None, or two (`balance` has two), is an error that says what to do; never the first, never a name, never a `number` (it has no currency to compare) |
| 2 | Which rows belong together | Nobody chooses it (the owner, 2027-01-02: "remove that choice, match by currency and period"): the flow's own currency column and, in a series, its `period`, both named by the step |
| 3 | That a divisor row that is not there is zero | The spec's rule (B.8 item 13), kept where it is true: the step answered whole and has nothing for that key. See "When a missing row is zero" |
| 4 | That an empty amount is zero | Never: no rate, and the note `NOT_KNOWN` |
| 5 | Which of two divisor rows of one key is meant | None: an error. Two dividend rows of one key are no choice: each has its own rate (food and rent, each over all spending) |
| 6 | That two amounts are of one currency | A row is matched by its currency, so two never meet |
| 7 | That two amounts are of one period | Both steps were asked for the same first and last day, `every` and `future`, and a row of a series is matched by its whole `period`. A year over another is not asked for here (BL-2554) |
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

## Decisions
- **A third code, `NOT_KNOWN`** (agent): item 13 names two codes, and neither is true of an empty amount. A blank without a word would read as a fault, and an error would take the other currencies' rates away. A card words it in `noteTexts` as the other two.
- **A missing row that may have been left out is an error, not a note** (agent): it is a mistake of the recipe with one cure, which the words say. The mark is on the frame (`Frame.part`), set where rows are left out, so no reader works out how a frame was made.
- **No argument names the divided columns** (agent): the spec has none. An input with two amounts is refused, and `groupBy` keeps one; `balance` needs that step.
- **Several rows of the first input with one key stand** (agent): each row's rate is its own, so nothing is chosen. Two divisors of one key are a choice, and refused.
- **Two periods on one row are refused only when `on` names no period column** (agent): two monthly steps joined by currency alone could divide March by January when each has one row; `on: ["period_month", …]` is how an author asks for a year over another.
- **The exact quotient is a fraction** (agent): `Fraction`'s own `round` is exact and half to even. In the thread's context 52.85 followed by 56 zeros and a 1, over 100, is 52.85 exactly, a tie that goes down to 52.8; the right figure is 52.9. In `app.domain.money`, beside the exact sum.
- **B.3's recipe keeps its savings' zeros** (agent): a `ledger` step leaves a row of zero out, so a currency whose income was all spent had no line, where 0.0% is the answer. The savings step of the rate says `zeros: "keep"` now. The Savings card itself has the same gap against "one line per currency the ledger holds income or expenses in"; that is the seed's (BB4a).

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks, each with its must-not-pass test (`T` is `tests/recipes/test_ratio.py`, `R` `test_run_ratio.py`):
  - one rate per currency, never converted → T `test_two_currencies_give_two_rates`, `test_two_currencies_on_one_row_are_refused_never_converted`; R `test_the_savings_rate_of_the_specs_example`;
  - no rate over zero or below → T `test_an_income_of_zero_or_below_gives_no_rate_and_says_why`;
  - the rounding → T `test_the_rate`, `test_what_only_looks_like_a_tie_is_none`, `test_a_rate_is_never_rounded_from_a_rounded_one`, `test_random_rates_are_within_half_a_unit_and_ties_are_even`;
  - a missing row → T `test_a_currency_with_no_income_row_is_kept_and_its_income_is_zero`, `test_a_row_a_function_left_out_is_never_read_as_zero`, `test_the_first_value_alone_is_no_whole_income`, `test_an_amount_with_no_currency_may_be_the_one_that_is_missing`; R `test_closed_accounts_left_out_are_not_no_income`, `test_a_mistake_stays_on_its_card` (a cut input, either one);
  - an amount not known → T `test_an_amount_not_known_is_never_zero`;
  - keys → T `test_two_divisors_of_one_key_are_an_error_never_the_last`, `test_keys_meet_by_value_and_kind`, `test_a_key_is_a_column_of_both_and_no_amount`, `test_a_key_the_second_lacks_says_which_input`;
  - periods → T `test_amounts_of_two_periods_are_divided_only_when_on_says_how`, `test_balances_of_two_days_are_held_to_the_same`;
  - what is divided → T `test_only_an_amount_with_its_currency_is_divided`, `test_two_amounts_are_the_authors_to_choose_between`, `test_a_total_and_a_running_total_are_not_divided`; R `test_neither_input_is_a_pivot`;
  - the answer → T `test_a_rate_is_a_percentage_that_never_adds_up`, `test_the_answers_own_columns_are_not_given_twice`; R `test_an_ai_app_gets_the_same`, `test_its_rows_take_the_runs_memory`, `test_what_the_checker_refuses`.
- Tests first: written before the code. On the base commit every one fails, on the import of `percent_of` or because the catalog has no `ratio`.
- Oracle: the March example written as a ledger, asked of bean-query by hand: `SELECT currency, neg(sum(number)) WHERE account ~ '^Income' …` gives CHF -50.00, EUR 80.00, INR 25,000.00, USD 5,312.50, and with `'^(Income|Expenses)'` CHF -50.00, EUR 0.00, INR 21,000.00, JPY -900, USD 2,812.50; the rates from these by hand. The run's tests use a synthetic mirror of the same entries. The demo household goes through the real engine: 13 years, each rate times the income beside it against the savings, so no second division.
- Self-mutation (`scripts/mutants.py`, 45 loosening mutants on the division, the joins, the codes, the marks, the run's inputs and the arguments): 39 killed at first. The six survivors each got a test or a sharper one (a period column only one step marks, twice; a `groupBy` with fewer rows that left nothing out; the memory to the byte; a pivot refused by its own words; an empty `on` refused by the checker) and were then killed. The runs leave out the demo household's test, which needs the engine's environment.
- Old expectations changed: two tests of `test_functions.py` compare a whole frame, which now says that rows were left out.
- Speed: 10,000 rows of 121-digit amounts take 0.15 s. No new regex, dependency or backlog row. Contracts: the catalog and its version.
- **Stated limits**: "zero" is as the second step counts, so steps of different dates, accounts or `every` find no row and say `DIVISOR_ZERO`; an SQL step's missing row is zero on its author's word; over `value`, a currency may have no row because a holding has no price in it, and the card's `NO_PRICE` says so; over a sum that left unknown amounts out, the card's `UNKNOWN_LEFT_OUT` does.
- The one whole run of the backend suite, at `ffce50b6`: 20,448 passed and one failed, `test_globals.py::test_no_unregistered_module_state_in_the_tree` (INV-11): the two new columns stood at module level. They are made in the function now; after that only the tests of what changed were run (IMP-0159).
- Not run: CI, any test on Windows or macOS, an acceptance flow (no screen).

## Verifier
- Round 1, head 62e9d17c: the verifier (V) and the finance red team (F), each PASS WITH FINDINGS, 0 High, 11 findings (4 Medium, 7 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | a | A holding of unknown cost, in a row under its own commodity's code, read as `DIVISOR_ZERO`. Costs are not divided: R `test_what_is_held_is_not_divided`. |
| V2, F4 | Low | b | `future: "exclude"` on one side only was not marked. Both steps say the same: T `test_two_flows_of_other_days_are_never_divided`. |
| V3 | Low | b | An unknown amount summed away by `groupBy` gave a rate of the rest. A flow is never unknown: R `test_a_flow_is_never_empty`. |
| V4 | Low | b | The two-period check ran only for rows that found a divisor. It is made before any row: T `test_a_series_is_divided_only_by_its_whole_period`. |
| V5 | Low | c | Three mutants of the removed rules lived; the rules are gone. |
| V6 | Low | d | Words; the docstring, the catalog and B.7 are written anew. |
| F1 | Medium | b | Any one period column in `on` switched the period check off (25.0% for 50.0%). `on` names `period` itself: the same test as V4. |
| F2 | Medium | b | Without `every`, steps of two years divided with no word (200.0%). Refused: the same test as V2, R `test_steps_of_other_days_are_refused_whatever_they_hold`. |
| F3 | Medium | b | An unknown amount with no currency hid only the missing rows. SQL is not divided: T `test_only_a_flow_its_step_states_is_divided`. |
| F5 | Low | d | After a name written twice the error stood at the wrong index: T `test_a_key_is_a_column_of_both_and_no_amount`. |

## Decisions, fix round 1
These replace the Brief's rows 1, 3, 4, 6, 7 and 9, "When a missing row is zero", and the decisions above on `NOT_KNOWN`, on a missing row that was left out, on the divided columns and on two periods.
- **`ratio` is narrowed to what the savings rate needs** (orchestrator, EP-30: the risk class is removed, not each case): the whole `flow` of a `ledger` step over another's of the same days. What was taken away is BL-2554.
- **One mark, not two** (agent): `Column.flow` says that the amount is a whole flow and holds the days it was asked for (first, last, `every`, `future`, the name of its period column). `Frame.part` and `NOT_KNOWN` are gone, with the currency, period and unknown-amount checks of each row.
- **The mark is lost by what may leave rows out, not by rows that were** (agent; stricter than asked): `where` that kept every row, and `include_closed: false` with no closed account, are refused too, so a card never breaks when the data changes. `pluck` loses it as well: it drops the period a row is of.
- **`on` must name the currency's column** (agent): two currencies then never meet, and the refusal does not wait for a second currency to appear.
- **"A flow is never unknown", looked up before building**: each cell is `per_commodity`'s exact sum of amounts the mirror wrote as decimal text, or 0 for a row without postings (`measures.ledger._cells`, `_written`). The read leaves out postings with no amount, which Beancount's booking never gives: it fills the number in, drops the posting or drops the transaction with an error. 1,944 two- and three-leg transactions with numbers, currencies, costs and prices left blank, under STRICT and NONE, kept none (42 of them Beancount itself failed on). (On a plugin, see fix round 2.) If a cell were ever empty, the card is `INTERNAL`, never a figure.
- **Still judged by the rows**: two divisor rows of one key. It refuses, and never gives a wrong figure.

## Hand-off, fix round 1
- B.3's recipe runs as written, by its period tokens: R `test_the_recipe_of_b3_by_its_period` (a copy, compared with the spec by a script at this hand-off; a test that reads `design/` would need a place in the docs push's reviewed list). Its words needed no change.
- Checks with their tests: those of the table; what may have lost rows → T `test_what_may_have_lost_rows_is_refused_on_both_sides`, R `test_a_step_that_leaves_closed_accounts_out_gives_no_whole_flow`, `test_a_cut_step_is_refused_on_both_sides`; what keeps the flow → T `test_what_keeps_every_flow_may_come_before`, `test_a_total_and_a_running_total_are_no_flow`; periods on one side → T `test_both_have_their_periods_or_neither`; the currency → T `test_the_currency_is_always_a_key`; days as asked, not as written → R `test_what_is_written_and_what_is_meant_are_the_same_days`.
- Self-mutation on the changed lines (31 loosening mutants): 28 killed at first. The other three (a key column no row has beside a number, `every` in the mark, the name of its period column) each got a case and were then killed.
- `test_functions.py` is as it was before the slice. Contracts: the catalog and its version. Row filed: BL-2554.
- **Stated limits**, in place of those above: which accounts and postings each step counts (`accounts`, `where`, `account_level`, `sign`) is its author's choice, and "zero" is of what the second one counts.

## Options note
Options note: the owner was asked, 2027-01-02, before the second fix round, for a card that can choose how the two sides are matched: "A. Remove that choice (simplest, recommended): the sides are always matched by currency, and by period when the card has periods. You lose rates of one account against the same account, but can still show each category as a share of total income. B. Keep it and block the two known cases. C. Keep it and describe the limits in the help text (cheapest): a card can still show a wrong figure." Answer, verbatim: "remove that choice, match by currency and period".

## Verifier, round 2
- Round 2, head 66800212: the verifier (V) and the finance red team (F), each PASS WITH FINDINGS, 0 High; all of round 1 is closed. 7 findings (2 Medium, 5 Low), those that both found counted once.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R2-1, F1 | Medium | b | `on` naming `period_from`, in a series with no first day, said "no income" of a quarter that had some. Nobody names a key now: T `test_a_period_is_known_by_its_name_alone`, R `test_a_quarter_with_no_first_day_has_its_income`. |
| R2-2, F2 | Medium | b | Two `account_level`s met on one account's name (125.0%). The second input has no account: T `test_the_second_has_one_row_a_currency_by_its_columns`. |
| R2-3, F3 | Low | d | "A card never breaks because of the data" was not true of the keys' types and of two rows of one key. Both checks are gone; B.7 names the cap that remains. |
| R2-4, F5 | Low | d | Texts: what differs is named (days, `every`, `future`), `include_closed` its own setting, `every: "year"` where that is the answer, and the catalog sends a filter to the step's own `where`: T `test_two_flows_asked_for_otherwise_are_never_divided`, `test_a_flow_without_closed_accounts_names_its_own_setting`, `test_a_part_of_the_period_names_none`. |
| R2-5 | Low | c | The mark was kept by default, and by `pivot`. It is lost by default: T `test_every_function_is_judged`, `test_a_flow_is_divided_only_after_what_keeps_it_whole`. |
| F4 | Low | c | `test_a_flow_is_never_empty` did not test what the claim rests on. Two tests do: R `test_a_posting_without_an_amount_is_in_no_flow`, `test_beancount_leaves_no_posting_without_an_amount`. |
| R2-6 | Low | e | An amount of more than 4,300 digits is the card's `INTERNAL`: a stated limit (B.7). |

## Decisions, fix round 2
These replace fix round 1's decision that `on` names the currency's column, and its "Still judged by the rows".
- **The argument `on` is removed** (owner, above). A row is divided by the row of its currency and, in a series, of its `period`, both columns named by the flow's own mark.
- **The second input has no other column** (orchestrator): judged from the columns, so by account it is refused with one row as with two. No step and no kept function can then give two rows of one key; if one ever did, the card is `INTERNAL`, never the last row's rate (agent).
- **The mark is kept by `sortBy` and `groupBy` alone** (orchestrator: lost by default; the two are the agent's choice). `runningSum` and `ratio` itself lost it: no card needs a rate of a rate, and the check for two `rate` columns went with it.
- **`include_closed` is a field of the mark** (agent), not a mark withheld, so the refusal can name the setting.
- **A correction of fix round 1's words**: it called a plugin's posting without a number a limit in which nothing is counted. The red team had plugins make eleven kinds of broken postings, those without a number among them, and no such ledger opened at all.
- No old form is kept: nothing released reads `on`, and no shipped recipe and no other test uses `ratio`.

## Hand-off, fix round 2
- Checks with their tests: those of the table; each account as a share of the whole → T `test_each_row_of_the_first_has_its_own_rate`, R `test_each_category_as_a_share_of_the_income`; a period and a currency each by its own → T `test_each_period_is_divided_by_its_own`; periods on one side → T `test_both_have_their_periods_or_neither`; a fault of ours → T `test_two_rows_of_one_currency_are_a_fault_of_ours_never_a_rate`.
- Oracle of the blanks: bean-query gives Income:A -20 USD from three postings, and nothing of Income:B.
- Self-mutation on the changed lines: 31 loosening mutants, all killed.
- B.3's recipe lost `on`, and its test was compared with the spec by a script again. Contracts: the catalog and its version. BL-2554 is widened.

## Verifier, round 3
- Round 3, head d5ef7c6d: the verifier, PASS WITH FINDINGS, 0 High, 0 Medium, 5 Low; no wrong number and no wrong pairing found. An all-Low round lands without a confirming one (IMP-0157).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | d | A second input by `tag` was sent to `groupBy`, which refuses it. The words say to take `tag` out of the step, the catalog's too: T `test_a_second_by_tag_is_told_what_helps`. |
| V2 | Low | d | For a lost period the words named only `every: "year"`. They say to add `period` to the key first, and the year only when the steps are not by year: T `test_a_part_of_the_period_names_none`. |
| V3 | Low | d | `include_closed: false` without `by` account was refused for a false reason. Still refused, since the mark does not say which step it is; the words are "a rate needs every account", and the docstring says both cases. |
| V4 | Low | d | A second measure was called what the rows go by. It is called a second figure: T `test_a_second_figure_is_called_one`. |
| V5 | Low | c | No case but `account` held the second input's columns. T `test_the_second_has_one_row_a_currency_by_its_columns` has four, and kills the verifier's mutant. |

## Retro
- Build 75 min, fix 105 min, 3 verifier rounds, 2 red teams, findings 0H/6M/17L. Cheaper gate: running `concept_counters.py` and `check_money_dates.py` before the first test run would have found the power of ten at once, and `test_globals.py` beside them the two module-level columns before the 46-minute run; and asking at the brief what the savings rate alone needs would have built the narrow function at once. Process checks: concept_counters 1 catch / 0 false positive (a rounding written as a scale), check_money_dates 1 catch / 0 false positive (an unexplained `Decimal(...)`), test_globals 1 catch / 0 false positive
