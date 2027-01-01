# S2524: one broken card or dashboard never takes down the rest

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* Every dashboard: an AI app or a person writes one card wrong and loses the others. The owner, 2026-12-31: "one broke dashboard or widget should never take down the rest. see that this is so". Nothing is written, so no outcome is reported.
  2. *Family history*: the run (S2514: two fix rounds on its bounds; S2520: two on the AI answer's caps), the checker (S2500: three on its bounds). So no cap is raised, and none is added beside the old ones without saying which card passes it.
  3. *What a rule could infer*, and what it acts on instead:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | Which part a mistake is in | Its place in the document: `/widgets/i`, `/steps/i` and `/params/i` are parts; every other place is the dashboard's own frame |
| 2 | Which cards read a broken part | The plan (`reads`, `param_deps`), as today |
| 3 | What a card of a wrong shape meant | Nothing. It is set aside whole, answered as an error under its `id` when that is a text, else under none |
| 4 | Which of two parts with one id is the wrong one | Its shape alone: the right one keeps the id. Both right: the first card has it, as today; of two shared steps or parameters none is chosen, and their readers are errors |
| 5 | Which card passes a limit all cards share | The card that asks the most is set aside, the later of two alike, until the others fit. A limit the dashboard's own parts pass alone stays the dashboard's |
| 6 | Which card is slow | Nothing. Cards that run no SQL go first (their steps are our own code); SQL cards follow in the file's order |
| 7 | Whose fault an unexpected exception is | The part whose boundary caught it. One raised outside every boundary is the whole call's, as today |
| 8 | Whether a card that was not finished has no rows | Never `empty`: `error`, saying the time was up |

- Goal: a fault inside one card, step, parameter or file is said there, and every other card, dashboard and theme answers as if it were not.
- Vertical design: `B-dashboards-core.md` Part A 1, B.3, B.7, B.10, B.11; `B-dashboards-boards.md` B.9 (BB1a, BB1b).
- Implements: ADR-0029, ADR-0038, ADR-0073; ENGINEERING.md's "No swallowing" (each new catch-all is a reviewed site of `test_error_model.py`, logged each time).
- Capabilities: CAP-DASH-RUN, CAP-DASH-VALIDATION (both stay `partial`).
- Invariants touched: INV-08, INV-09, INV-11, INV-22, INV-23, INV-31.
- Kind and weight: product code (shipped); **Full**: AI-written documents reach it and it changes what a run answers. Verifier, security red team, mutants on the boundaries.
- Write path: none. Dependencies added: none. Boards: none (no screen).
- Caps: none new for the whole; one card's own steps hold at most half of the run's memory, and one card at most half of the answer.
- Acceptance tests (new): `backend/tests/recipes/test_contained.py` (the general test: one card broken at random, and an exception at random places of its work; every other card equal), `test_contained_named.py` (the named cases, the deadline, the limits, the files of each list).
- Expected doc impact: B-core Part A 1, B.3, B.7, B.11; B-boards BB1a and BB1b; capability rows; backlog; roadmap; generated contracts. User docs: none (BC22).
- Neighbours: (1) ways in: `run` whole, partial, `check_only`, by id and by document, over HTTP and MCP; `get`, `list`, `validate`, `dashboard_themes.list`. (2) shared: the run's one SQL process (an exception must not leave it out of step for the next card), its memory and answer room, the option lists, the checker's list of issues (one card's thousand must not crowd out another's one), the check's time for SQL, the cache (an internal fault is never kept). (3) silent: `Stopped`, no mirror and a client that left end the whole run and are no fault.
- "The same answer": a parameter names its option list by a place in the answer's one table, and that place moves when another card's list is not made. The comparison reads the list, not the place.
- Not here: a screen; SQL retried; `propose_save`.
- Open questions: none.

## Decisions
- **Three kinds of part, one frame** (agent): an entry of `widgets`, `steps` or `params` is a part; the rest is the dashboard's frame, and a mistake there still refuses the dashboard, alone. The owner's words are about a dashboard or a widget, and no card could say a mistake of the frame.
- **The document is answered with `null` in the place of a broken part** (agent), in `get` and `validate`, where it was `null` as a whole. So the window can draw every part that is not `null` without checking it again, and `text` still has what was written. No second field says which are broken. A document sent back with a `null` card is refused by the checker, so nothing is lost by it unseen.
- **A card's `id` may be null in a run's answer** (agent): a card without one must still say its error. The cards stand in the document's order, so its place is known.
- **`RUN_DEADLINE` is now an issue of each card not done, and no error of the call** (agent): the name is B.3's own list of run-time codes, which had it there already. The error code left the registry: nothing gives it any more, and a run in which no card was done answers each card with it.
- **The order: cards without SQL first, then the file's order** (agent). It is the small change that helps: a `ledger` step is our own code, a SQL statement can be anything. A card reads one source of rows (every function that runs reads one step), and a statement has 30 of the 60 seconds, so one slow card leaves the others half. Two slow SQL cards early still leave the later SQL cards nothing: stated, BL-2529 with two ways out. Not done: giving a statement at most half of the time left. It would refuse a statement that has time today, by its place in the file.
- **Which card passed a limit they share: the one that asks the most** (agent), the later of two alike, before anything runs. So a card that grows past the rest is the one that says so, wherever it stands. It cannot be told when several ask alike; then the later ones go, as many as needed.
- **One card takes at most half of the rows' memory and of the answer's room, while others run too** (agent). Without it one card of very large rows left every later one an error. A card asked for alone has all of it, as before.
- **The checker prepares statements in turns** (agent): each card's first before any card's second, so the check's 10 seconds are not used up by one card of many costly statements.
- **An AI app's answer** (agent): past half of the MiB the card with the most text is set aside, where the whole answer was refused. That card is `error` for the AI app and `ok` for the person: the only such place, stated in B.7.
- **With no log, nothing is contained** (agent): `Contained()` lets the exception go on. A unit test or a script that passes none sees the bug. In every test's app the recorder raises on `recipes.part_failed` unless the test says it expects it, so no test passes over a bug of ours as one card's error.
- **What a query's process still held is thrown away with it** (agent): an exception while an answer was read left the rest of it in the pipe, which the next card would have read. `RunSql.query` ends the process then.
- **What "the same answer" leaves out** (agent): the line and column of an issue of a stored dashboard (places in a text whose other lines are the broken card's), and the number by which a parameter names its option list; the list itself is compared.
- **Existing tests changed with the behaviour**: `test_run_bounds.py` (statements, options and the deadline are a card's), `test_run_operation.py`, `test_run_agents.py`, `test_limits.py`, `test_parse.py`, `test_plan.py`: each expected the whole dashboard refused for one part's fault, which the owner's words end.
- **A name over 64 characters is not kept as a broken parameter's name**: `param_deps` would repeat it for each card (S2513 F2).
- **A check's kept issues are weighed in the cache** (agent): with 20 issues kept for each of up to 500 parts, a small file could have held 10 MB unweighed.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept, set aside or refuse, each with its must-not-pass test (`N` is `tests/recipes/test_contained_named.py`, `G` is `tests/recipes/test_contained.py`):
  - A mistake anywhere in one card's text changes no other card's answer, its line of `param_deps` or its part of the document → `G::test_a_card_broken_anywhere_in_its_text_changes_no_other` (every place of eight cards, each once, broken by a seeded choice of 22 values, a missing key or one more).
  - An exception at a place of one card's work changes no other card → `G::test_an_exception_anywhere_in_a_cards_work_changes_no_other` (six kinds of exception, raised in the n-th function that starts inside a boundary of that card, by `sys.monitoring`; the first, the second, the last and nine drawn ones for each card).
  - Each named shape, first and last in the file, in `run`, `check_only`, `validate` and `list` → `N::test_a_wrong_card_says_so_and_the_others_answer`, `test_the_checks_alone_keep_the_others_too`.
  - A shared step or parameter stops its readers alone → `N::test_a_broken_shared_step_...`, `test_a_broken_parameter_...`, `test_an_exception_in_a_dashboard_parameter_...`.
  - The boundary never takes a stop or a missing mirror for a card's fault → `test_run_left.py`, `test_run_operation.py::test_a_run_ends_when_its_workspace_closes_or_the_app_quits`, `test_run_bounds.py::test_the_mirrors_memory_used_up_is_the_runs_and_never_a_cards`.
  - A fault is logged each time, says nothing of the ledger outside its debug field, and is not kept → `N::test_an_exception_in_one_cards_work_is_that_cards`, `test_an_exception_in_the_checker_on_one_card_...`, `test_an_unexpected_failure_that_no_test_expects_fails_it`.
  - The deadline → `N::test_at_the_deadline_...`, `test_a_card_without_sql_never_waits_for_one_with_it`, `test_a_query_that_never_ends_leaves_what_was_done`.
  - The limits → `N::test_too_many_statements_...`, `test_too_many_options_...`, `test_texts_too_long_...`, `test_one_card_never_takes_all_the_room_for_rows`, `test_an_ai_app_gets_the_others_...`.
  - The files → `N::test_one_hostile_file_hides_no_other` (10 files, both lists), `test_an_exception_on_one_file_is_that_files`, `test_a_file_the_system_will_not_describe_hides_no_other`.
  - A number too large to read is its card's, and the file keeps its id → `N::test_a_number_nobody_can_read_is_its_cards`.
  - The check's SQL in turns, the cache's weight, the log's kinds of part → `N::test_the_check_prepares_each_cards_first_statement_before_any_second`, `test_a_check_of_many_mistakes_weighs_them_in_the_cache`, `test_the_log_names_each_kind_of_part`.
  - The frame → `N::test_a_broken_frame_fails_that_dashboard_alone`.
- Tests first: at 2e255ef4 (a copy with this slice's `test_contained_named.py`, `app.__file__` in it) 101 of its first 116 tests failed. 12 of the 20 hostile-file cases among them failed for a mistake of the test itself (a key `name` on a dashboard), put right before the code was judged by them. `test_contained.py` cannot be imported there: the boundary it watches is new.
- Self-mutation: 48 loosening mutants on the boundaries, the parts set aside, the deadline, the order, the shared limits and the files; the unmutated code ran first each time. First plan (47): 32 killed, 15 survived. Of the 15: one was a line that did nothing (`broken |= failed` after `param_deps`) and one a line that could never matter (a frame's written rows thrown away after a failure): both are gone. The other 13, and one new, ran again with new tests or with the suite that owns them: 13 killed; the last, a number too large read on, was hidden by another mistake at the same place, so its test now asks for the reason; then killed too.
- Population: the parts that can fail are the checker's six stages and `param_deps`, each parameter, each step, each card made ready, answered, written out and shortened, and each file of the two lists: every call of `Contained.run` (`grep "contained.run("`). Not inside a boundary, so still the whole call's: the frame's own checks, the reading of the ledger's facts (`choices`), the sharing out of the limits, the answer's JSON.
- New regexes: none.
- Contracts: `WidgetId` of an answer may be null; the issue codes `RUN_DEADLINE` and `INTERNAL`; `unreadable: failed`; the error code `RUN_DEADLINE` is gone.
- Windows: `test_contained.py` and `test_contained_named.py` have a shard of their own, `recipes-contained`.
- Not run here: Windows and macOS (pyright alone covers their types), CI, an acceptance flow (no screen changed).
- Mended from the gates' own finds: `contract.test.ts` listed the removed error code (vue-tsc); a `float` without its "not money" reason (the money check).

## The merge of S2522 (63b20189) and what it changed
- Conflict: the roadmap's lane row alone. S2522 stands as landed, S2524 as in flight.
- **What git could not see**: a balance series is now worked out inside the mirror's read (`held_over` calls back for each period). The read takes any `MemoryError` for SQLite's, so one in a card's own arithmetic had become "no mirror", which ends the whole run. `_Rows._balances` gives it another name; `test_no_memory_for_one_cards_balances_is_no_mirror_that_cannot_be_read`.
- A stop raised inside `held_over` still ends the run, and the time running out there is that card's `RUN_DEADLINE`. S2522's test expected it for the whole answer: it now asks for the card's (`test_a_stop_inside_the_one_pass_ends_the_run_and_the_deadline_the_card`). `RunDeadline` is gone from `run.py`; the test names the private `_TimeUp`.
- Unchanged and held by S2522's own tests: the measured accounts read once for a run, the notes of a card that failed later, the room for negated lines.
- **A broken part never takes a right one's id** (the coordinator, from the owner's rule): cards, shared steps and parameters, `test_a_broken_part_never_takes_the_id_of_a_right_one`, `test_a_broken_shared_step_never_takes_the_id_of_a_cards_own`. Of two right shared steps or parameters none is taken: a figure of the first would be a guess (`test_a_reference_two_right_steps_answer_is_an_error_of_its_cards`).
- The general tests now run over S2522's book with ten cards, two more `ledger` cards among them: a series by week over a year with every key but `self_only`, and one with that; days at the calendar's ends, periods and account names joined the values a place is broken with.
- Mutants on the new lines: 4, all killed.

## Verifier
- Round 1, head 56b9f669: PASS WITH FINDINGS (0 High, 3 Medium, 2 Low). Attacks: 400 random boards, exceptions in every function reached, 150 clock jumps, 80 runs with random small limits, good boards against the old code, 17 mutants (1 survived).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | a | A period whose parameter lost its name refused the whole dashboard. It is an error of the cards that read the period: `test_v1_a_period_of_a_broken_parameter_stops_the_cards_that_read_it`. |
| V2 | Medium | a | A value or a request for a card or parameter that is gone refused the run. It is told (`NOT_THERE`) and passed over: `test_v2_what_is_asked_of_a_part_that_is_not_there_is_told_and_passed_over`, `test_v2_a_card_that_lost_its_id_blanks_no_open_dashboard`. |
| V3 | Medium | a | A shared step stopped each card with a step of its id. The card's own wins inside it, with one warning on the shared step: `test_v3_a_cards_own_step_wins_inside_it_and_the_clash_is_told_once`. |
| V4 | Low | c | The general test broke cards alone. `test_a_shared_part_broken_anywhere_changes_only_the_cards_that_read_it` breaks each parameter and step; all send the page's choices, over a board with a period. |
| V5 | Low | d | B.3 says what still stops an answer, by name. Mended: a body nobody can read is refused with its reason, `test_a_body_nobody_can_read_is_refused_with_a_true_reason`; the fallback theme, `test_a_shipped_theme_that_fails_hides_no_other_and_the_fallback_neither`. |

## Decisions, fix round 1
- **`PARAM_UNKNOWN` left the error registry** (agent): nothing gives it any more. `WIDGET_UNKNOWN` stays for a run of which no asked card is there.
- **The clash's warning stands on the shared step, once** (agent), among the dashboard's issues, so no card's answer changes by it.
- **Nothing is said of a value for a broken card's parameter** (agent): its parameters are not known, so whether it has that one is not either.
- **A body nobody can read** (BL-2502, agent): the framework's 400 became our `INTERNAL`. The edge now says which of three reasons it was; any other cause is still a fault of ours.
- **Found by looking again**: a dashboard parameter whose `minParam`, `maxParam` or `showWhen` named a broken one stopped the cards that read the first, though a bound changes no value; and one shared step could take all of the rows' memory. Both mended, each with its test. Two files with one id, where the broken one opens: the owner's own rule ([OWN-Q2]), so it is a question, BL-2532.
- **Read by name**: a card that names a parameter in a link's `select`, in its own bound or by `inherits` reads it, and is an error when the name is gone. Stated here, not changed.

## Hand-off, fix round 1
- Tests first: 24 failed at 56b9f669, the three of the request's body for a missing import; the 500 itself was seen there by a script.
- Must-not-pass tests: in the table above, and `test_a_parameters_bound_that_names_a_broken_one_stops_no_card`, `test_one_shared_step_never_takes_all_the_memory`.
- Changed expectations: `test_run_operation.py` (an unknown period name and an unknown value refuse nothing), `test_references.py` (a card's step with a shared one's id), `test_run_bounds.py` (a shared step has half of the memory).
- Self-mutation, changed lines only: 17 loosening mutants, the unmutated code first; 14 killed. Of the 3 survivors one was a needless condition (the period's mistakes are now all the period's, markup in it too), and two (a value for a broken card told, a clash with a broken shared step told) got a test and are killed.
- Not run: CI, any test on Windows or macOS, an acceptance flow (no screen changed).

## Verifier, round 2
- Round 2 (fresh), head da277a3e: PASS WITH FINDINGS (0 High, 0 Medium, 5 Low). Attacks: 1,116 breaks of random boards (0 differences in a part that does not read the broken one; the control on 56b9f669 fails), 65 good boards against the old code, 34 routes with 9 bodies each, two dashboards at once, hostile asked names, 17 mutants (6 survived). The orchestrator ran its scripts again on a copy: both of the (a) findings are as reported.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R2-1 | Low | a | A card's own parameter whose bound named a lost one stopped the card. Fixed: `test_r2_1_a_cards_own_parameters_bound_that_names_a_broken_one_does_not_stop_it`. |
| R2-2 | Low | a | A card that makes the period's dates itself was stopped by the dashboard's broken period. Fixed: `test_r2_2_a_card_whose_own_parameters_make_the_period_never_reads_the_broken_one`. |
| R2-3 | Low | d | `NOT_THERE` said "of this dashboard" of a card's parameter. It says of whom, and names the card: `test_r2_3_what_is_not_there_says_of_whom`. |
| R2-4 | Low | e | A very large shared step that was whole is now cut. Stated in BL-2531. |
| R2-5 | Low | c | Six surviving mutants: five have a test now (`NOT_THERE` for an AI app, `maxParam`, a bound of a wrong shape, a shared step under a card with its own period, the first of three clashes). The sixth, `_unread` without its 400, is dropped: nothing of ours raises another status with that cause. |

## The owner, on round 2
- Options note: asked in session, 2026-12-31, three options: "Fix both (Recommended)"; "Simplify, then fix" (a bound that names nothing becomes a warning everywhere, so the exception for it is removed, and such a dashboard could be saved); "Leave both, write them down". The owner: "Fix both (Recommended)".

## Decisions, fix round 2
- **One rule for a bound, wherever the parameter stands** (agent): `check.of_the_control` judges the dashboard's and a card's own alike. The card answers with the mistake listed on it, still an error of the document.
- **Such a mistake is ranked behind a part's other errors** (agent): 20 issues of a part are kept, and 7 parameters with three wrong bounds each would have hidden the one that stops the card, which would then have run.
- **What a card needs of the period is a set of names** (agent; `plan.period_names`), not yes or no: a card with its own year still reads a broken month, and says that one.
- **A parameter called `period_from` or `period_to`** (agent): SQL binds it before the period's day, so neither the run nor `param_deps` counts the period for it. `param_deps` named the period's parameters for such a card before, so it was stopped by one that was broken and still had its name.

## Hand-off, fix round 2
- Tests first: 17 failed at da277a3e (the eleven new cases of R2-1 to R2-3 and the changed words of `NOT_THERE`); the tests of R2-5 but the AI app's pass there, as they should.
- Must-not-pass tests: in round 2's table, and `test_r2_1_many_wrong_bounds_never_hide_what_stops_the_card`, `test_r2_2_a_card_that_makes_a_part_of_the_period_reads_the_rest`, `test_r2_2_a_parameter_called_as_the_periods_day_reads_no_period`, `test_a_bound_of_a_wrong_shape_still_stops_the_cards_that_read_the_parameter`, `test_of_three_parameters_with_one_name_the_first_clash_is_said`.
- Self-mutation, changed lines only: 14 loosening mutants, the unmutated code first; 13 killed. The survivor (a shared step taken to see a card's own `period_from`) got a case in R2-2's test and is killed.
- Contracts: none changed (`check_generated.py --all`). New regexes: none.
- Not run: CI, any test on Windows or macOS, an acceptance flow (no screen changed).

## Verifier, round 3
- Round 3 (fresh), head accc4042: PASS WITH FINDINGS (0 High, 2 Medium, 1 Low). No wrong figure, and no card taken down by another part. Attacks: 101 random boards with each dashboard parameter changed and lost in turn (4,284 cards compared, 0 bad), 45 good boards against da277a3e, 19 made by hand through run, MCP, `validate` and `get`, 19 mutants (7 survived).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R3-1 | Medium | a | `param_deps` left out a dashboard parameter that a card inherits and does not read, though the card waits for its value (older than this slice; round 2 made one more case of it). It names it: `test_r3_1_a_card_depends_on_what_its_parameters_inherit_read_or_not`. |
| R3-2 | Medium | c | Four mutants of whose `period_from` is meant survived. `test_r3_2_a_parameter_called_as_the_periods_day_is_whose_it_is`. |
| R3-3 | Low | c | Three more survivors (order of issues, the second of two cards, both lost names of a period). `test_r3_3_the_order_of_a_cards_issues_and_the_first_of_two_cards`. |

- Options note: not needed: R3-1 is in `param_deps`, what the window runs again, and not in what stops a card, the mechanism of rounds 1 and 2; the change is one term.

## Decisions, fix round 3
- **A card depends on every dashboard parameter it inherits** (agent): not stopping a card for an own parameter it never reads was the other way; it would change what a card shows of its parameters.


## Hand-off, fix round 3
- Tests first: `test_r3_1_…` failed at accc4042; `test_r3_2_…` and `test_r3_3_…` hold code that was right. Mutants: round 3's seven survivors and one on the new term, all 8 killed.
- Run: `test_contained.py` (26 tests, 152 s with six workers), the named, plan, store and run operation tests, pyright on the slice. Not run: CI, Windows, macOS.

## Verifier, round 4
- Round 4 (fresh, short: round 3's fix alone), head 4da27fc8: PASS WITH FINDINGS (0 High, 1 Medium, 3 Low). 84 boards base against head, a fuzz with parameters without defaults, 3 mutants (1 survived).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R4-1 | Medium | a | A card with a value of its own was stopped by the dashboard's broken parameter it inherits from: older for a card that reads it, and round 3 made it so for one that does not. It needs none of the dashboard's then: `test_r4_1_a_card_with_its_own_value_needs_none_of_the_dashboards`. |
| R4-2 | Low | d | A missing value is said at the card's parameter and at the dashboard's. Kept: the second is the cause, where it stands. |
| R4-3 | Low | c | No test that an inherited name the dashboard lacks is not listed: in `test_r3_1_…`. |
| R4-4 | Low | d | The contract's words said "reads" alone: "reads or inherits". |

## Decisions, fix round 4
- Under the owner's answer on round 2 ("Fix both (Recommended)"): R4-1 breaks his rule, so it is fixed and not filed. One condition in `run.py`; no mechanism added.
- **What a card depends on and what it needs a value of are two questions** (agent): `param_deps` keeps the inherited name (the card runs again when it changes), and the run asks only for those the card has no value of. A shared step that reads the dashboard's parameter says so itself when it runs.

## Hand-off, fix round 4
- Tests first: `test_r4_1`'s six cases fail at 4da27fc8 and at accc4042 (there the three of a card that does not read the parameter for the cause alone, which it did not say). Mutants: 3, two killed; the survivor (the cause left out) got an assertion.

## Verifier, round 5
- Round 5 (fresh, round 4's one condition), head d8a8c6ca: PASS WITH FINDINGS (0 High, 0 Medium, 1 Low). 12,114 card answers base against head over a generated matrix: no card answers `ok` with anything of a broken parameter; 696 wrongly stopped cards answer, 396 are errors with another reason; 2 mutants killed.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R5-1 | Low | d | A card rightly in error for the dashboard's period gives a vaguer reason when it has a value of its own. BL-2534: the outcome is right, and a cause is best effort (PROCESS.md §3.5 item 1). |

## Retro
- Five verifier rounds: each fix after round 2 was one condition, and rounds 3 and 4 each found that the condition before it had moved a neighbour (`param_deps`, then what the run asks for). Round 4's matrix of parameter kinds by readers would probably have found them in round 1.
- Build 150 min, fix 170 min, 5 verifier rounds, findings 0H/6M/12L. Cheaper gate: a generated matrix (each kind of parameter, own and shared, by each way of reading it, each broken in turn), run in the slice's own tests; the general test breaks texts, not meanings. Process checks: check_fix_rounds 1 catch / 0 false positive, ruff at commit 3 catches / 0 false positive.
