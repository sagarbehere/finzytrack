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

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that refuse or mark, each with its must-not-pass test (`S` is `tests/recipes/test_sums.py`, `P` `test_pivot.py`, `R` `test_run_sums.py`, `B` `test_run_bounds.py`):
  - one currency a sum → S `test_a_group_of_two_currencies_is_two_rows`, `test_a_total_is_of_one_currency_whatever_the_group_says`, `test_a_running_total_is_of_one_currency`; P `test_a_line_for_each_currency_each_with_its_totals`, `test_totals_of_two_currencies_are_never_compared`;
  - one day a balance → S `test_balances_of_different_days_are_an_error_that_says_why`, `test_a_balance_stays_of_its_day_through_every_function`, `test_a_balance_not_known_is_still_of_its_day`; P `test_balances_have_each_months_total_and_none_across_the_months`, `test_one_cell_of_two_days_is_an_error`; R `test_balances_of_different_days_stop_their_card_alone`;
  - an amount not known → S `test_what_is_known_is_added_and_the_rest_is_told`; P `test_an_amount_not_known_is_a_cell_with_no_figure_and_is_told`; R `test_what_a_sum_leaves_out_is_told_on_the_cards_that_read_it`;
  - a column by its type and its step's word → S `test_a_column_adds_up_by_its_type_alone`, `test_a_querys_numbers_are_added_only_when_its_step_types_them`, `test_totals_are_never_added_again`; P `test_what_does_not_add_up_has_its_cells_and_no_totals`;
  - keys → S `test_keys_are_one_only_when_they_are_equal_and_of_one_kind`, `test_two_accounts_never_merge_by_how_they_are_written`, `test_rows_are_never_put_together_by_an_amount`; P `test_keys_that_look_alike_stay_apart`;
  - names → S `test_a_column_nobody_named_is_v03s_only_when_the_frame_has_it`, `test_a_total_needs_a_place_for_its_word`, `test_no_column_is_given_twice`; P `test_an_argument_that_names_no_fitting_column`, `test_a_column_named_as_the_pivots_own_is_refused`;
  - a part of the rows → R `test_a_part_of_the_rows_is_never_added`; B `test_a_pivot_is_whole_or_an_error_never_cut`, `test_a_pivot_is_whole_or_an_error_at_any_room`, `test_a_pivot_takes_the_memory_of_its_rows_and_its_table`, `test_what_is_sent_of_a_pivot_is_counted`;
  - a pivot's shape → R `test_only_a_pivot_draws_a_pivot_and_no_function_reads_one`.
- Tests first: the functions were `NOT_BUILT_YET` at the base, so every test here fails there for that or for an import. The tests were written beside the code, not before it; their figures are by hand, from v0.3's own run and from bean-query.
- Oracles: v0.3's code (15 calls where it was right, 16 of nine declared differences D1 to D9, each with v0.3's figure and the right one); bean-query over a random ledger of 320 entries (40 steps with a group, a total, a running total and a pivot each, 16 pivots of balances), equal in every currency.
- Self-mutation (`scripts/mutants.py`, 76 loosening mutants on the sums, the marks, the pivot, the run's counting and the wire): 66 killed at first. Of the ten survivors nine got a test; the tenth was a second check of a cell's days that the sum makes anyway, and it was removed. All 76 were then killed.
- `tests/recipes/test_contained.py` has a thirteenth card, a query summed into a pivot: one shard took 48 s where it took 43 s (side by side), and there is one test more.
- New regex: `MONTH`, a fixed 7 characters, by `fullmatch`. No dependency added. No row filed; L5-13 is in progress.
- Contracts: `dashboards.run`'s frame (`shape` `pivot`, `pivot`, a column's `day_column` and `additive`), the catalog's words. No new model name clashes (`app__` stands in `contracts/openapi.json` for `MetaItem` alone, as before).
- **For later slices**: BC3a types every column a summing function adds (M25); BC14 and BB0 mark their own columns; a v0.3 pivot over SQL had its columns' first and last day read off `2026-01`, and now has them only when the query gives `period_from` and `period_to` as dates, so BC3a or BC7 owes the upgraded seeds those columns for their links.
- **Stated limits**: money typed by a query adds up on its author's word, also when it is a balance; a series whose every account has one month only keeps its totals; each function of a chain counts its own unknown amounts; "1" is said as any count.
- Not run: CI, any test on Windows or macOS (pyright alone covers their types), an acceptance flow (no screen).

## Verifier
- Round 1, head 678eadf8: the verifier and the finance red team, each PASS WITH FINDINGS, 0 High, 9 findings (4 Medium, 5 Low).
- Attacks, the verifier (V): 22 names and arguments made to clash; marks through chains of functions, with a healthy card beside each; 200 cards over one large pivot, and running totals of 632 digits; 18 mutants of its own.
- Attacks, the red team (F): random ledgers and chains, every figure worked out again in fractions; 15 cases by hand (money that moved, two years of months, unknown amounts, REALs); balances read by SQL.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | b | An amount typed `number` adds up over two currencies, and our own words sent authors there. The refusals of an untyped column and of a REAL typed as money, the catalog and B-core now say `money:<currency column>` and what a `number` is; the limit is stated: `test_an_untyped_amount_is_sent_to_money_not_to_number`, `test_a_real_typed_as_money_is_not_sent_to_number`, `test_the_catalog_says_what_a_number_is`. |
| F2 | Medium | b | A pivot of balances kept row totals when each line had one month. No total stands across the periods now, whatever a line holds: `test_money_that_moved_is_not_shown_twice`, `test_with_months_as_lines_each_months_total_stands`. |
| F3 | Medium | a | A column's days could span money it does not hold. They are given only when its rows are of one period: `test_a_column_of_two_periods_has_no_days`. |
| F4 | Low | b | `pluck` and `firstValue` dropped `isTotal`. It stays beside the amount: `test_a_total_stays_marked_when_its_amount_is_taken_out`; `pivot` refuses such rows (Decisions). |
| F5 | Low | b | `{{lines.negated}}` listed the totals as lines. They are left out: `test_a_cards_own_lines_are_not_its_totals`. |
| V1 | Medium | e | A pivot with no room was made again for each card. What did not fit is remembered, any frame's, and a table is made only once its rows fit: `test_what_does_not_fit_is_not_made_again_for_each_card`, `test_a_first_row_that_does_not_fit_is_written_once`. |
| V2 | Low | b | Two columns of one name when an amount was another's currency. Refused at the argument: `test_an_amount_is_never_the_currency_of_another`, `test_a_number_is_no_currency_either`. |
| V3 | Low | e | An amount whose currency column was dropped was `INTERNAL`. A located `BAD_ARG`: `test_an_amount_that_lost_its_currency_is_a_located_mistake`. |
| V4 | Low | c | Three mutants lived: `test_a_running_total_keeps_its_currency_in_a_pivot`, V3's test, `test_the_plain_rows_of_a_balance_name_no_column_they_do_not_have`. |

## Decisions, fix round 1
- **Which axis is time, the step says** (agent; F2): from the rows alone, "A in January, B in February" by accounts and by months are the same table turned, so nothing in the data says which totals go across days. The `ledger` step marks its period columns (`Column.period`), as it marks a balance's day, and functions carry the mark. With more than one day, totals stand only for a period's own line or column. When neither axis is a period, or both are, none stands. This replaces the limit stated at the hand-off (a series whose every account has one month only).
- **`pluck` of a balance did shift a chart's columns** (the question asked): it gave [balance, period_to, currency], in the frame's order, where S2513 gave [balance, currency], so a chart whose `encode` names a column by its place read a day as the currency. What is kept beside an amount now comes in one order: the currency, the day, `isTotal`: `test_what_is_kept_beside_an_amount_comes_after_what_was_there`.
- **`pivot` refuses the rows `appendTotal` made** (agent; F4 says "any function that takes an amount out of its row"): it gave a line "Total" in a column with no name. The pivot has its own totals, so the step is written before `appendTotal`.
- **The totals are the lines when they are all a card draws** (agent; F5): `where isTotal` before a KPI is how a card shows a total alone, and an empty sentence would say nothing of it.
- **The refusal of an untyped column has its name cut at 24 characters** (agent; F1), so that no word of ours is cut: an issue's value holds 120.
- **Left as they are, by the instruction**: balances read by an SQL step (the owner is asked), and a zero balance left out, which reads as a blank cell (stated in B.4).

## Hand-off, fix round 1
- Tests first, at 678eadf8: 30 of the first 31 cases of `test_sums_edges.py` failed; the one that passed holds what was right (one day and flows keep every total). Written later: the mutants' tests, `test_a_first_row_that_does_not_fit_is_written_once`, and V4's two in `test_pivot.py`, which hold what was right against the mutants.
- One old expectation changed: `test_a_columns_days_are_its_steps_never_read_off_its_name` said a year's column over three months has the first and the last month's days; by F3 it has none.
- Self-mutation (`scripts/mutants.py`, 45 loosening mutants on the changed lines): 33 killed at first. Of the 12 survivors 11 got a test (both axes a period, a line or column of several days, counts by period, each period column by name, each card's share of the room) and were then killed. One is equivalent: `places.get(name)` for `places[name]` after the check that the name is there; the same without that check is killed.
- The red team's `hand.py` after the fixes: cases 1 to 5 as asked. Its `fuzz.py`, seeds 101 and 202, a minute each: 0 failures, 727 and 726 chains. Its own reading of `row_totals`, `column_totals` and the grand total was the rule F2 replaced, so a copy with the new rule was run (six lines); the unchanged script also gave no failure in 40 s of seed 101.
- The verifier's `bigdeadline.py`: 60 cards 1.0 s with the table made once; 200 cards 1.2 s (27.9 s before). 200 cards over one frame of 10,000 rows that asks for its negated lines: 2.2 to 3.4 s. The answer writes each frame once; what a card repeats is counted in the answer's room.
- Contracts: the catalog's words. New regexes, dependencies, rows filed: none.
- A flake, first sighting: `test_run_bounds.py::test_many_fast_steps_stop_at_the_deadline` failed once in the suites at ddecbdc3 (load 9 to 19) and 3 times in 62 runs alone. It is older than this slice (2 of 59 runs at 2b015d6e): its clock moved to 60 before the 60th query ran, so the thread that ends a slow query could end that one. The clock moves after the query now; the test still wants the same 60 answers.
- Not run: CI, any test on Windows or macOS (pyright covers their types), the backend suites outside those named in the report.

## Verifier, round 2
- Round 2 (fresh, after fix round 1), head 4a97512f: PASS WITH FINDINGS (0 High, 0 Medium, 2 Low). 1,562 random chains and 514 pivots recomputed in fractions (0 mismatches), 890 boards on both trees (the listed fixes alone differ), rooms of 4,000 bytes to 10 MB with cards that fail late, names and types that must be refused with a place, 15 mutants (2 survived, one only frees memory).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V5 | Low | d | A whole number typed as money was called a REAL. "a number" now, true of both: `test_a_real_typed_as_money_is_not_sent_to_number`. |
| V6 | Low | c | No test of totals over two currencies whose days differ: `test_two_currencies_each_of_one_day_leave_no_total_when_their_days_differ`; its mutant is killed. |

- Its question: rows of which `where` left no total are still refused by `pivot` after `appendTotal`, with words untrue there. Kept: the pivot is written before `appendTotal` (Decisions).
- The owner on balances an SQL step reads (the red team's Q1), 2026-12-31: "A", the author can mark an amount as a balance and name its day's column: BL-2537, a slice of its own.

## Retro
- Build 65 min, fix 65 min, 2 verifier rounds, 1 red team, findings 0H/4M/7L. Cheaper gate: one test per function with money that moved between accounts, and one with a period's name over two years, would have found F2 and F3; also, running `check_money_dates.py` and `test_codes.py` before the first commit would have found what the suites did. Process checks: check_staged 0 catch / 1 false positive and privacy_scan 0 catch / 2 false positives (Decisions), check_generated 1 catch / 0 false positive (`decode.gen.ts`), check_money_dates 1 catch / 0 false positive (an unexplained `Decimal(...)`)
