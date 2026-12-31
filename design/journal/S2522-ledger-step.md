# S2522: the dashboards' `ledger` step: `balance` and `flow` (B-core BC12a, its first part)

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* Every shipped dashboard needs `flow` or `balance` by account, kind, currency and period. The facts of a transaction and metadata (`payee`, `tag`, `meta.<key>`, `where`, `accounts.meta`) are used by no Year or Month Summary card: they are refused by name (`NOT_BUILT_YET`) and are the next slice's (see *The split*). Nothing is written, so no outcome is reported.
  2. *Family history*: the run (S2514: two fix rounds on its bounds; S2520: two on the AI answer's caps). So a step's rows go through the run's own room and caps (`_Steps._kept`), with no new accounting beside it. The balances (S0324, S2521): no fix round on the arithmetic.
  3. *What a rule could infer*, and what it acts on instead:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | An amount's direction from its account's kind | Nothing. The figure is as stored; only a written `sign: "negated"` turns it, for the whole step (conventions §3) |
| 2 | An account's kind from its name | The mirror's `account_kind` (ADR-0024). An account the mirror gives no kind belongs to no kind, and shows as null |
| 3 | The figure's basis from the kind | The measure named: `balance` is always the sum up to a day, `flow` always the sum over a period, for every kind |
| 4 | Whether a pending (`!`) transaction counts | It counts, as in Beancount's balances (B.4); no key changes that here |
| 5 | What "closed" means at a past day | A `close` at any date, as `accounts.balances` answers it (S0324, "closed now") |
| 6 | Whether a closed account's money may be left out | Never silently. Each account has its row unless the recipe writes `include_closed: false`; then the card says how many closed accounts with money have no row. The default follows from B-boards B.8 item 5: rows by account add up to the kind's total, and its seeds write no such key |
| 7 | Entries after today | ADR-0025 as amended: counted up to the step's end; `future: "exclude"` leaves them out. Both are named with their count, but for a flow's own period, which is meant whole |
| 8 | "Lines" and "entries" in the two notes | A line is a posting (conventions §3, "a ledger line are postings"); an entry is a transaction. Counted in the accounts the step counts |
| 9 | A step with no dates | `as_of` is the run's today, `to` is `as_of`, and with no `from` a flow counts from the start, as `accounts.balances` does without `period_from` |
| 10 | Which day a series' last balance is of | The earlier of the period's end and `as_of` (Part 2: "its last point is that day") |
| 11 | A cut period's dates (a range from 10 March) | `period_from` and `period_to` are the days counted, so a bar's link gives the bar's figure |
| 12 | Where a week starts | Monday, ISO 8601, as the date picker (S0314) |
| 13 | What `account_level` counts from | The step's own word `level`: 1 is a root's child (B.4 `tree`). An account above that depth stays itself. The depth is counted along the mirror's parents, never by a split at `:` |
| 14 | An account name the ledger does not have (`under`, `not_under`) | It is an error at its place, never a figure of nothing or money counted that the author wanted out |
| 15 | A zero | A row whose figures are all zero is left out unless `zeros: "keep"`; with `keep`, a row stands for a group that has a posting of its own in the range, never for an account nobody posted to |
| 16 | A dates key a measure does not read | Refused: `to`, or `from` without `every`, on a step with no flow |
| 17 | The card's lines for `help.lines_negated` | The money cells the card draws: the named field, else the one money column; the first row only for a `kpi` without `multiCurrency`; a column that is not typed money gives none |
| 18 | The order of currencies | The ledger's `operating_currency` options in their order, then A to Z (B-boards [UX4-D6]) |

- **The split** (the orchestrator's rule: over two agent days, build the part that stands alone). B.15 sized BC12a at 1.5-2 d before `lines_negated` joined it, and metadata typed by `metadata.vocabulary` needs that vocabulary moved out of a slice first (`app/measures` may import none). Built here: the spec, `balance`, `flow`, the dimensions `account` (with `account_level`), `account_kind`, `currency` and `period`, the filters `kind`, `under`, `not_under`, `self_only` and `include_closed`, dates, `future`, `every`, `zeros`, `sign`, the notes, `help.lines_negated`, `app/measures/`, the oracle. Next slice (BC12e, BL-2527): `payee`, `tag`, `meta.<key>`, `where`, `accounts.meta`. It holds one question for the owner (a posting with two tags), so it does not block this part.
- Goal: a dashboard states a balance or a flow through the domain's one home, equal to `accounts.balances` and to Beancount.
- Vertical design: `B-dashboards-core.md` Part A "Finance meaning" (balance, flow), B.1, B.3, B.4, B.7, B.11, B.15 (BC12a), B.15a (T10, T13's entry half, F9, D21, D22); `B-dashboards-boards.md` B.3, B.8 items 4, 5, 7, 14, 16.
- Implements: ADR-0024, ADR-0025 (as amended 2026-12-17), ADR-0029, ADR-0077; BL-0630's agreement test.
- Capabilities: CAP-DASH-LEDGER-STEP, CAP-FN-LEDGER-MEASURES `planned` to `partial`.
- Invariants touched: INV-02, INV-06, INV-07, INV-08, INV-09, INV-10, INV-11, INV-12.
- Kind and weight: product code (shipped); **Full** (money: a new finance meaning in dashboards): verifier and finance red team, mutants.
- Write path: none. Dependencies added: none. Boards: none (no screen).
- Caps: a spec's lists 200 entries and objects 100 keys (`TOO_MANY`, before the shape); 1,000 periods in a step; its rows the run's 10,000 (`ROWS_CAPPED`); the run's 60 s, looked at before each period's balances; 50 negated lines for a card.
- Acceptance tests (new): `backend/tests/measures/test_periods.py`, `backend/tests/domain/test_balances.py` (own figures under a told basis), `backend/tests/recipes/test_ledger_step.py` (the run, the check, notes, `lines_negated`, an AI app's answer), `backend/tests/recipes/test_ledger_oracle.py` (bean-query's figures and `accounts.balances`, on the real engine), the import contract in `tests/architecture/test_contracts.py`.
- Expected doc impact: B-core B.1 (count limits), B.3 (codes), B.4, B.7, B.15; B-boards B.8 item 8; ARCHITECTURE §2.2 and §2.4; capability rows; backlog BL-0630, BL-2527; roadmap; generated contracts. User docs: none (BC22).
- Neighbours: (1) ways in: `dashboards.run` over HTTP and MCP, whole, partial and `check_only`; `dashboards.validate`, `get` and `list` (stage 4 on the spec). (2) shared: the run's room, clock, stop and two places; `accounts.balances`' home and its private helpers in `mirror/listing.py`; the notes reach every card that reads the step, also through a function. (3) silent: a flow's own future entries; a balance at today; a step that leaves nothing out.
- Not here: labels (BC12c), `balance_check` (BC12d), prices and `convert` (BC11, BC12b), value and cost (BC13), summing functions (BC8), `tree` (BB0), the seeds.
- Open questions: none for this part. BL-2527's (a posting with two tags) was answered on 2026-12-31 and stands in its row.

## Decisions
- **`flow` is the exact sum of the period's postings (`per_commodity`), `balance` is read off the engine's running sums** (agent; deviates from B.4's note, which had both come off the running sums). Both are functions of the one home, `app.domain.balances`. A flow by account needs each account's own postings; the running sums hold subtrees, so they cannot say whether a parent has a posting of its own that nets to zero, a series would read them at every cut for every account, and the next slice's filters need the postings anyway. The two ways check each other: the agreement test holds `flow` equal to `accounts.balances`, which reads the running sums.
- **Tests seen failing first** (agent, base 35c510c8): all 79 of `test_ledger_step.py` as first written, each with `NOT_BUILT_YET` or no such figure.
- **`closed_accounts` beside `closed_included`** (agent): the words "incl. 50.00 USD in 1 closed account" need the count, and a card may not count.
- **`CLOSED_LEFT_OUT`** (agent; a code B.3 did not list): `include_closed: false` would otherwise drop money from a list of accounts with nothing said, against conventions §3 ("Count it and say so").
- **A misspelt account is an error** (agent), not an empty card: "nothing under Assets:Bnak" reads as a zero balance.
- **`account_level` starts at a root's child** (agent): the one step has the word `level` for the tree already, with that meaning. Nothing is released, so it can still change.
- **What other slices build is named in the spec's model** (`Later`), so the checker takes the key and the run refuses it by name; one list, `NOT_BUILT`, held equal to the catalog and the model.
- **The measures and dimensions sections of the catalog** (agent) list B-core's own names, built or not, as the functions section does. The Investments atoms come with their slices.
- **The mirror's reads** (shared with the Mac's session): four functions at the end of `mirror/listing.py`, under their own heading, and four methods in `mirror/reader.py`; no existing function changed. They use the module's private `_parents`, `_held`, `_day_cuts` and `_last_by`.
- **`test_bounds.py`'s plain recipe is no longer valid** (agent): it was a flat list in a `ledger` spec, the last uncounted part. It stays the yardstick, now refused by one count: 19.7 MB of Python memory where it was 22.1, so the bounds are a little tighter. A new shape fills the limits with specs of unknown names.
- **What it costs** (measured on the 54,000-transaction household, through `dashboards.run`): a year's flow 0.2 s, a flow by account over 20 years 0.6 s, a balance by account for each day of a year 0.8 s.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept, tag, cut or refuse, each with its must-not-pass test (`L` is `tests/recipes/test_ledger_step.py`):
  - T10, F9 (one home; closed and pending count) → `test_ledger_oracle.py::test_the_step_and_the_accounts_page_say_the_same`, `test_they_say_the_same_on_the_demo_household` (demo and 54k), `L::test_a_pending_transaction_counts`; the import contract → `test_contracts.py`, `app.measures` importing `app.accounts` or `app.recipes`, and `app.ops` importing `app.measures`.
  - T13's entry half → `L::test_a_balance_after_today_counts_the_scheduled_lines_and_says_how_many`, `test_with_no_dates_the_step_says_today`, `test_a_flow_counts_its_whole_period_and_notes_nothing`, `test_exclude_leaves_the_later_entries_out_of_a_balance_and_says_so`, `test_exclude_counts_only_what_the_range_and_the_accounts_would_have_counted`.
  - D21 → `L::test_a_balance_holds_the_account_and_all_below_it_closed_ones_too`, `test_self_only_counts_the_named_account_alone`; D22 → `L::test_a_refund_lowers_the_flow`.
  - The sign → `L::test_the_sign_is_as_stored_unless_the_step_negates_it`; no conversion → `L::test_each_currency_has_its_own_row_and_nothing_is_converted`.
  - The checker on the spec → `L::test_a_spec_that_says_something_else_is_located` (18 specs, by the run and by `dashboards.validate`); what later slices build → `test_what_later_slices_build_is_refused_by_name_never_ignored` (9), `test_plan.py::test_not_built_is_the_catalog_minus_what_runs`.
  - An unknown account, a day that is none, a range turned round, too many periods → `L::test_an_account_the_ledger_does_not_have_is_an_error_never_a_figure`, `test_dates_that_make_no_range_are_errors`.
  - The caps → `test_limits.py::test_a_ledger_steps_spec_is_counted_as_a_functions_arguments_are`, `L::test_the_rows_are_cut_at_the_runs_cap_and_nothing_is_worked_out_from_a_part`, `test_lines_that_do_not_fit_are_not_given_never_a_part_of_them`.
  - `help.lines_negated` → `L::test_a_cards_help_has_its_own_lines_negated`, `test_only_help_that_asks_gets_the_lines_and_only_of_money`; its currency marked for an AI app → `test_dashboard_tools.py::test_a_cards_negated_lines_mark_their_currency_and_give_the_amount_bare`.
- Self-mutation (`scripts/mutants.py`, the unmutated code first): 60 loosening mutants on the figures, signs, date cuts, the pending rule, the filters, the notes and the refusals. 52 killed at first. The eight survivors (an account first posted on the day itself, a flow's note at a later `as_of`, a closed account that holds nothing, one left out that holds nothing, a closed parent with an open account in its row, a closed account's flow, a balance series before its first posting, the order of the negated lines) each got a test and are killed.
- Population: the accounts of `accounts.balances`, every page of it, on three oracle ledgers at three dates each and on two sizes of the demo household: all in, none out. The bean-query cases (13) are written from B.4, and their queries by hand.
- New regexes: none.
- Contracts: `help.lines_negated`, three issue codes, the catalog's two sections and the `ledger` step kind's `args`, `maxProperties` on a `ledger` spec.
- Deviations from the design: the split (BC12e); `flow` from the postings, not the running sums; `closed_accounts` and `CLOSED_LEFT_OUT` added.
- **Untested here**: Windows and macOS; a real AI app.
- **Stated limits**: the notes say "1 scheduled lines" for one, since a code's words have one form; a step reads on to its end or its next period before it looks at the clock.

## Verifier
- Round 1 (Full), head 7987f583: PASS WITH FINDINGS (0 High, 3 Medium, 6 Low), no wrong amount. Mutants: 25, 11 killed.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | e | A shared `ledger` step with `accounts` a number or yes made the run a 500. A step with an error is no longer read for names: `test_a_shared_step_of_any_wrong_shape_fails_its_card_alone`, `test_accounts_that_are_no_object_are_located`. |
| V2 | Medium | b | A flow series left out a closed account's rows and said nothing when they came to zero over the range. Counted per period: `test_a_flow_series_says_what_it_leaves_out_of_any_period`. |
| V3 | Medium | e | A balance series read every sum again for each period. It is one read now: `test_a_balance_series_is_read_once_whatever_its_periods`. |
| V4 | Low | b | `FUTURE_EXCLUDED` counted entries in neither range. It counts the two ranges, each entry once: `test_the_entries_left_out_are_those_of_the_two_ranges`. |
| V5 | Low | b | Two counts with `include_closed: false`. `test_the_count_of_closed_accounts_left_out_does_not_stop_where_the_rows_are_cut`, `test_lines_of_an_account_with_no_row_are_not_said_to_be_included`. |
| V6 | Low | d | A period could end later than what it counts. With `exclude` a series ends today: `test_a_series_without_later_entries_ends_today`. |
| V7 | Low | d | The negated lines looked at the frame, not at what a table shows: `test_a_tables_lines_are_of_the_money_column_it_draws`. |
| V8 | Low | d | The catalog did not say that a run refuses four keys: `test_the_catalog_says_which_keys_of_a_ledger_spec_a_run_refuses`. |
| V9 | Low | c | Twelve surviving mutants, each with a test in `test_ledger_edges.py`. |

- Round 2, fresh, head `2e255ef4`: PASS WITH FINDINGS (0 High, 1 Medium, 3 Low), no wrong amount in 7.24 million rows of 48 random ledgers against the reviewer's own model.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V10 | Medium | e | An `as_of` of 9999-12-31 with `exclude` and both measures was a 500: a day was added to the last date. No sum passes the end now: `test_the_calendars_two_ends_are_days_as_others`. |
| V11 | Low | e | A balance series held a row for each account, commodity and date at once. It reads row by row and holds one period's: `test_a_series_holds_one_period_and_looks_at_the_stop_while_it_reads`. |
| V12 | Low | b | A hidden column of a tree table counted as shown for the negated lines: `test_a_column_that_is_not_shown_gives_no_lines`. |
| V13 | Low | c | Three survivors, each with a test: `test_an_entry_on_the_balances_own_day_is_left_out_once`, `test_a_running_sum_that_is_no_amount_is_no_mirror`, `test_postings_out_of_date_order_are_no_mirror`. |

- Round 3, fresh, head `80c09a9d`: PASS WITH FINDINGS (0 High, 0 Medium, 2 Low), both test gaps. 11,000 random steps equal to 2e255ef4 and to an independent model (12.28 million rows). Mutants: 22, 16 killed.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V14 | Low | c | No test had the stop or the deadline fall inside the one pass: `test_a_stop_or_the_deadline_inside_the_one_pass_ends_the_run`. |
| V15 | Low | c | No test held the early stop: `test_a_series_stops_reading_once_no_period_is_wanted` (three places), `test_a_balance_series_whose_rows_are_full_is_read_no_further`, `test_a_flow_series_whose_rows_are_full_goes_through_no_more_periods`. |

## Finance red team
- Head 7987f583: PASS WITH FINDINGS (0 High, 1 Medium, 2 Low). 22 random ledgers, about 6,430 steps, over a million rows equal to an independent model.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| FR-1 | Medium | b | V2. |
| FR-2 | Low | b | V4. |
| FR-3 | Low | b | V7. |

## Decisions, fix round 1
- **One pass for a series, the index for one day** (agent): the sums after the last posting of each account and date, in one statement, then carried from period to period. For a single day it stays a few index steps an account: the one pass made 20 balance cards of today take 6.8 s where they take 1.3. The figures are the same function's (`own_figures`), and the bean-query and Accounts tests hold them.
- Measured with about 280 accounts and 40,000 transactions: a day series of 2.5 years 3.3 s (31 s before, by the verifier), five such cards 13.5 s (over the run's 60 s before).
- **With `exclude` a series ends today** (agent; V6's two ways): naming the exception would leave a bar whose link shows more than the bar. So `zeros: "keep"` gives no period after today there.
- **Two money columns in a table give no negated lines** (agent): the help text has one sentence, and nothing says which column it means.
- **A step's own key of a wrong shape** (`"inputs": 5`, `"ledger": 5`) refuses the whole dashboard, as before (S2514): the format did not read the step at all. What the format leaves to the catalog fails its card alone.
- **The owner's answer to BL-2527's question** (2026-12-31, "For 2, I want A") stands in that row and in B.15's BC12e.

## Hand-off, fix round 1
- Tests first, on 7987f583's code (with lane/dashboards merged, which changes no product code): 15 of the 32 cases of `test_ledger_edges.py` failed, 14 for V1 to V7 and one for its own mistake (a folder not made). The 17 others are V9's, which hold what was right. V8's test was written after its fix.
- V1's population: the 20 keys of a `ledger` spec and of its `accounts` and one argument of a function, each with 14 wrong values, in a shared step beside a healthy card: 294 shapes, `check_only` too. Three gave a 500 before, all of them `accounts`. A step's own keys were tried once by hand: each wrong value refuses the dashboard, none is a 500.
- Self-mutation, on the changed lines and the reviewers' survivors, the unmutated code first: 36 mutants, 29 killed at first. Six of the seven survivors got a test and are killed. The seventh, a single day read by the one pass, is equivalent: it gives the same figures and is only slower.
- Not covered by a mutant of theirs: the notes of a card that failed for another reason, and the room for the negated lines in a full answer (the verifier's two others of fourteen); both stay as they are.
- The Windows shards: `tests/recipes` is expected at 21.3 minutes of its 25 (16.8 by S2523, and 4.5 for the ledger step's files: 135 s of 647 s on Linux, `test_bounds.py` left out, which Windows skips); `tests/measures` is under a second, in `rest`.
- Contracts: the catalog's words on four keys. New regexes: none. Rows filed: none.
- **Stated limits**: "1 closed accounts" and "1 scheduled lines" for one; a balance series is one read that a stop waits for.

## The owner's choice on V10 and V11
- Options note: the owner was asked, with a simplify option (2026-12-31). Asked: "A. Read the ledger in small pieces (recommended). The new way stays, but only the latest balance of each period is held in memory. That keeps daily charts fast and should bring memory down to a few MB. The help text is fixed too. It then needs another short review. B. Leave both as known limits. It lands sooner. Everyday ledgers are fine, but a very large one could use over 1 GB for a chart. C. Go back to the old, simpler way. It uses almost no memory, but long daily charts are slow again, and five of them hit the 60-second limit." Answer: "A".
- On V10, the owner the same day: "one broke dashboard or widget should never take down the rest. see that this is so". The step's own fault is fixed here; that no fault of one card reaches another is S2524's.

## Decisions, fix round 2
- **The read gives, the measure takes** (agent): `held_over` hands each period's last sums to the measure as it reads, so nothing of an earlier or later period is held. The rows come in the order the build wrote them, the load's, so SQLite sorts nothing; a row out of that order is refused (`not_a_mirror`), never a wrong last.
- **One rule for the two reads** (agent): up to 12 periods by the index, more by the one pass. A year of months is the longest common series of few periods.
- **It stops when the rows are full**, unless closed accounts must still be counted.
- **No date of the step passes the calendar's end** (V10): the days after a day are asked for only when the range goes past it. The periods and the reads had no other such sum; the two ends are tested for each length of period and each measure.
- Measured by hand, before and after, on invented ledgers in the reviewer's shape (120 accounts and 54,000 transactions; 600 accounts, 30 commodities and 250,000), every account counted in one row; more memory than at the start:

| Series | 54,000, before | after | 250,000, before | after |
|---|---|---|---|---|
| by year | 1.6 s, 157 MB | 0.4 s, 1 MB | 13 s, 1,074 MB | 7.9 s, 42 MB |
| by month | 2.0 s, 183 MB | 1.1 s, 1 MB | 40 s, 1,289 MB | 27 s, 24 MB |
| by day, 988 days | 3.4 s, 64 MB | 3.1 s, 1 MB | 92 s, 289 MB | 81 s, 22 MB |
| longest without a look at the stop | 1.6 s | 0.06 s | 11.8 s | 0.9 s |

- **Stated limit**: what is left on the large ledger is the exact sums themselves, 18,000 for each period, so a day series there meets the run's 60 s, as before.

## Hand-off, fix round 2
- Tests first, on 2e255ef4's code: V10's one case (`exclude` with both measures) and V12's test failed. V11's tests give the read a consumer, which the old one has no place for, so they fail for that; its memory and time before are in the table above. V13's three and the two mutants of round 1 hold what was right: an entry on `as_of` itself, an amount that is none, postings out of date order; `test_a_card_that_failed_later_still_says_what_its_step_counted`, `test_lines_the_answer_has_no_room_for_are_not_given`.
- Self-mutation, on the changed lines, the unmutated code first: 27 mutants, 21 killed at first. Three survivors got a test and are killed: a currency that did not move forgotten, a cut at a period's end not said, a read that failed taken for no figure. Three are equivalent: a period given again what did not change (twice), and every series read by the one pass, which is only slower.
- Two tests of round 1 were lost while this round's were written and are back (`test_a_series_has_every_posting_of_a_day_its_last_day_too`, `test_rows_that_just_fit_are_not_cut`), compared by name with 2e255ef4.
- Contracts, new regexes, rows filed: none. The run's error handling is not touched (S2524).
- **Stated limits**: B.7 "What a balance series reads"; a flow's postings are still fetched at once (`dated_amounts`), and one index read of a very large ledger looks at no stop for up to 0.9 s.

## Retro
- A test that failed once and passed on its rerun, first sighting: `tests/api/test_client_left.py::test_a_watch_that_fails_says_nothing_of_the_client_and_is_not_logged`, in the eleven suites at 2e255ef4 (load 5 to 8): asyncio's debug mode warned of a step of 0.546 s, and the test allows no warning. Three passes alone.
- Fix after round 3, tests only: five mutants of V14 and V15, the unmutated code first, 5 killed.
- Build 80 min, fix 155 min, 3 verifier rounds, 1 red team, findings 0H/5M/13L. Cheaper gate: feeding a step every wrong value and the calendar's two ends in the slice's own tests would have found V1 and V10. Process checks: check_generated 1 catch / 0 false positive (contracts of a half-staged commit), concept_counters 1 catch / 0 false positive (a list of root names in the catalog)
