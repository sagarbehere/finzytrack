# S2514: `dashboards.run` in the window (B-core BC6a part 3)

## Brief
Part 3 of `S2512-dashboards-run.md`'s Brief. That Brief settles the split, the policy question, the family history, the caps, the neighbours, the hot files, the weight and the acceptance tests; its Decisions, its "For S2514" notes and S2513's are inputs. This one says only what is new or narrower.

- Policy question: S2512's items 1 to 3. The run writes nothing; a card's outcome is `ok` (its output has rows), `empty` (it ran to its end and gave none) or `error` (at least one located issue). `empty` is never used for something that did not run or was cut to nothing.
- **What may run.** Only the `sql` of a `Passed`: the one function that calls the QueryRunner takes a `Passed`, not a text. Every other answer of the gate is an error on the cards that read the step: a refusal and a mistake in the checker's own words (the check and the run then say one thing, a leading `;` included, BL-2510), one not judged as `SQL_REFUSED` with why (BL-2511).
- **Every place a rule could infer something, and what it acts on instead**: S2512's items 3 to 6, 10 and 14 are built here. New:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 24 | Whether a yes/no column of SQLite's `1` and `0` holds yes/no | Only a column typed `bool`: `1` and `0` become yes and no; anything else is `SHAPE`. An untyped column stays a number |
| 25 | That a whole number, or a number that looks right, is money | A `money` or `units` cell is decimal text in plain notation, or empty; a REAL, a whole number or another text is `SHAPE` until BC7 |
| 26 | The currency when a money cell is empty | None is asked for: there is no amount. With an amount, the named column of the same row must hold a text |
| 27 | Which column a figure (`kpi`) without a named field draws | The frame's one money column, else its one number column. Two are `SHAPE`; a column that says no type decides nothing |
| 28 | Whether a card with unlisted mistakes may run | It may not: when the checker lists fewer errors than it counted, the dashboard is refused as a whole |
| 29 | What `{{params.x:format}}` in a help text shows | The token stays for the window, which has the one formatter (ADR-0023) and the value |
| 30 | The currency of a REAL column nobody typed | It is a `number`, never money (B.1 "Untyped frames") |

- Goal: a person's dashboard with SQL steps gives its figures through one backend operation, or says exactly why a card cannot.
- Vertical design: `B-dashboards-core.md` B.1, B.3 (stage 5, issues), B.5, B.7, B.11, B.15 (BC6a), B.15a (F19); `B-dashboards-boards.md` B.8 items 14, 15, 19 (a), 21, 23.
- Implements: ADR-0016, ADR-0024, ADR-0029, ADR-0038, ADR-0052, ADR-0073.
- Capabilities: CAP-DASH-RUN and CAP-ENGINE-SQLITE go `planned` to `partial`; CAP-DASH-VALIDATION stays `partial`.
- Invariants touched: INV-06, INV-07, INV-08, INV-09, INV-10, INV-11, INV-23, INV-24, INV-31.
- Kind and weight: product code (shipped); Full, Security (S2512's Brief): verifier, security red team, mutants on the gate, the binding, the type checks and the caps.
- Write path: none. Dependencies added: none. Boards: none (no screen).
- **Caps**: S2512's table. Made exact here:
  - *memory for rows*: 64 MiB counts every frame a run keeps, a function's own rows too (10,200 steps may each keep 10,000);
  - *bytes of the answer* (new; a shared step may be drawn by 200 cards): 64 MiB of frames as JSON, counted per card; past it the rows are cut as above;
  - *option lists* (S2513's note): the answer holds each list once and a parameter names it by its place; `yearRange` gives at most 200 (B.1's options limit); all lists together 200,000 options, as sent (one recipe can name 6,000 different ranges: 870 MB of memory before this cap);
  - *a parameter's text*: 1,000 characters, for a recipe's default as for the caller's (a help text repeats it);
  - *a card's issues*: 20 listed, all counted.
- **The thread's stack** (the red team's note): a statement of 96 KB that passes needs 3.1 MB of stack, in the check and in the run alike. A Windows thread has its program's default, about 2 MB, so such a statement would end the sidecar there. Handled by one stated size for the process's threads, and a smaller one for the child's: what fits in the child fits in the run.
- Acceptance tests (new): `backend/tests/recipes/test_frames.py`, `test_run.py`, `test_run_operation.py`, `test_run_bounds.py`: S2512's Part 3 list, and S2512's note on yes/no columns.
- Expected doc impact: S2512's, for part 3; ARCHITECTURE.md §2.5 (the run places). User docs: none (BC22).
- Not here: `help.lines_negated` (BC12a), superseding and cancelling (BC6b), AI apps (BC6c, `agents=False`), SQL over steps (BC16), REAL money (BC7), `pivot` (BC8).
- Neighbours: S2512's.
- Open questions: none.

## Decisions
- **Nothing was split off** (agent): the run, stage 5 and the caps fit the slice.
- **The gate's answers travel with the check** (agent): `Checked.gate` holds what the gate said of each `sql` step, so a stored dashboard's changed parameter starts no child. `stage6` answers `Prepared` values where it answered names.
- **A card with an error known before the run runs none of its steps** (agent): not even the steps the wrong one reads. The spy test found that a harmless step was otherwise run for a card that could show nothing.
- **`RUN_DEADLINE` is the request's fault, not a retry** (agent): `INVALID`, as a query past its time is; a retryable class would have the window ask for the same 60 seconds again.
- **`RECIPE_INVALID` carries its issues in its details** (B.11), in the fields `validate` gives them. It is the only place the count of statements and of options can be said, since they depend on what is asked to run.
- **`kinds` is a list of `{kind, accounts}`** (agent), not a map as B-boards B.8 item 23 writes it: the generated decoder cannot brand a map's texts, and five named fields put the kinds' names into the frontend's code, which its lint refuses (ADR-0024). `ledger_version` is in the envelope's `meta`.
- **Every number is decimal text in the answer** (agent), whole ones too: 64-bit whole numbers do not fit JavaScript's.
- **`units:<commodity column>`** (agent): B.1 names the type `units` and no form for it. An amount without its commodity would be item 6's guess, so it takes its column as `money` does.
- **An amount is recognised by writing it back** (agent): `Decimal(text)` in plain notation equals the text. No new regex on numbers.
- **The cap on options was found by measuring** (agent): a recipe of 5,000 distinct `yearRange` lists of 200 took 870 MB and 6.6 s; it is refused now, in 0.7 s.
- **Not built, with its row**: the run's `LEDGER_ERRORS` and `STALE` (BL-2521, with BC6c).
- **Measured** (agent; HTTP on the mini PC, load about 11, a small mirror; "stall" is the longest another thread waited): 17 cards of 100 rows 0.7 s, 0.1 MB, stall 0.08 s; one card of 10,000 rows of 29 numbers 1.3 s, 2.7 MB, stall 0.15 s; that frame drawn by 200 cards 2.1 s, cut at 61 MB, stall 0.20 s; 100 cards of 49 sorts 1.9 s. The process peaked at 394 MB over all of these.
- **The stack, measured** (agent; Linux x86-64, CPython 3.13.16, SQLite 3.53.1; 15 shapes of CTE chains at their longest text that passes, each on threads of falling size): the most is 3,028 KB, the same in the check's prepare and in the runner; on a stack of 1 MiB the process ends. **Untested here: Windows and macOS.** `tests/mirror/test_stack.py` is the check CI can make: it runs the deepest statement that passes on a thread of the sidecar's size and of 1 MiB, in processes of their own, and that `main` sets the size before it starts a thread. If that shape needs more than 4 MiB on one of them, the child ends and the first assertion says so. A Windows thread may count its whole stack against the machine's commit limit (not measured here): at most 320 MB for the API's 40 worker threads.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept or refuse, each with its must-not-pass test:
  - Only a `Passed` runs (BL-2510, BL-2511) → `test_run.py::test_only_a_passed_statement_reaches_sqlite_in_this_process` (every text SQLite is given in this process, and every text the runner is), `test_the_runner_takes_a_passed_statement_only`, `test_the_run_refuses_what_the_checker_refuses_in_the_same_words` (9 texts, `EXPLAIN`, a byte-order mark and a leading `;` among them), `test_sql_over_a_step_and_a_costly_statement_say_why`.
  - Unlisted mistakes → `test_run_operation.py::test_a_dashboard_with_more_mistakes_than_are_listed_does_not_run`.
  - A cell against its type → `test_frames.py`; a REAL as money → `test_run.py::test_money_summed_as_real_is_a_located_error_never_a_figure`; a yes/no in `where` → `test_steps_run_after_their_inputs_and_a_yes_no_column_compares`.
  - Nothing worked out from a part → `test_a_cut_frame_is_shown_and_says_so_and_nothing_is_worked_out_from_it`.
  - Not built → `test_a_function_not_built_is_an_error_never_empty` (each of `NOT_BUILT`'s functions), `test_a_step_kind_not_built_is_an_error_never_empty`.
  - Values → `test_a_parameter_with_no_value_asks_on_the_cards_that_read_it`, `test_a_fraction_is_never_bound_and_an_argument_is_read_after_substitution` (BL-2506).
  - Each cap → `test_run_bounds.py`; the input's → `test_run_operation.py::test_the_input_is_bounded`; the places → `test_a_third_run_is_refused_and_a_place_comes_back_after_a_failure`; the stack → `tests/mirror/test_stack.py`.
  - The window alone → `test_an_ai_app_has_no_such_tool`. One generation, no byte written, nothing logged → the tests of those names there.
- Tests first, at 8e162a15 (the brief's commit, whose code is 0c62b7a2's): `test_run.py` and `test_run_operation.py` 77 failed, 1 passed (`test_an_ai_app_has_no_such_tool`, which holds what must stay); the other three files fail at import.
- Self-mutation: `scripts/mutants.py`, plan in the session scratchpad: 53 loosening mutants on the gate, the plan's refusals, the types, the caps, the places, the stack and the input. 48 killed at first; the 5 survivors (a shared step's own error, the clock between functions, the memory left for a query, two amounts for one figure, a query's shorter time) each got a test, and are killed.
- Population: none claimed beyond `NOT_BUILT`. New regexes: `frames._AMOUNT_OF` (one fixed word and the rest of the text, matched whole).
- Contracts: the operation `dashboards.run`; the errors `RECIPE_INVALID`, `WIDGET_UNKNOWN`, `PARAM_UNKNOWN`, `RUN_DEADLINE`, `RUN_BUSY` (`outcome` none: a read, S1052); the issue codes `SHAPE`, `RUN_TIMEOUT`, `ROWS_CAPPED`; `dashboard-catalog.json` (`yearRange`'s `count` at most 200, the `sql` step's column types, the version).

## Verifier
- Round 1, head b0fb3d6f: PASS WITH FINDINGS (0 High, 2 Medium, 5 Low). Attacks: 18 probes over HTTP (currencies, periods, binding, every cap, the functions against a second reading of 300 rows, the 0.3 dashboards) and 18 mutants (3 survived).
- Security red team, run 1, head b0fb3d6f: FAIL (3 High, 1 Medium, 3 Low). Attacks: 11 (exponents, column names, one step out of the clock's reach, nested binary JSON, error texts, parameters, two runs at once, quitting, 60 shapes of deep statements, the held heap, four slow checks).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT-H1 | High | e | A money cell `1E+9000000000` was written out in full (8.7 GB, then 500). An amount is judged on its text, at most 128 characters: `test_an_exponent_is_never_written_out`. |
| RT-H2 | High | e | The column names of an empty frame were not counted (720 MB answered). `_Answer` counts every part of the answer: `test_no_answer_is_larger_than_the_limit`. |
| RT-H3 | High | e | One step of SQLite could take 2 s and many could stand between two looks at the clock (a run of 106 s). `recipe_limits` bounds the time between two looks: `test_no_statement_keeps_the_clock_from_being_looked_at`, `test_a_workspace_that_closed_stops_the_run_in_a_query_too`. |
| RT-M1, F1 | Medium | a | `check_only` said `empty` of what it had not read. It says `not_judged`, or the error when no row fits: `test_check_only_never_says_empty_of_what_it_did_not_read`, `test_check_only_with_no_room_for_a_row_is_an_error`. |
| F2 | Medium | b | An untyped extra column unlocked a figure with two candidates. `test_a_column_of_no_type_unlocks_no_choice`. |
| RT-L1 | Low | e | Parameters were read out of the deadline's sight (24.7 s). It is asked before each card: `test_the_parameters_of_each_card_are_read_within_the_time`. |
| RT-L2 | Low | e | Filled help was outside the cap (60 MB). In RT-H2's count, refused past half of it. |
| RT-L3 | Low | d | Values can make a tag of a help text. The answer's schema and BB1b's row say it is plain text, with the test BB1b owes. |
| F3 | Low | d | Messages about a cell name its column: `test_a_money_cell_is_decimal_text_or_refused`. |
| F4 | Low | c | A card's own `period` had no test: `test_a_cards_own_period_and_one_that_makes_no_dates`. |
| F5 | Low | c | Two mutants of the caps survived: `test_the_last_row_fits_exactly_or_not_at_all`. |
| F6 | Low | d | A month of 13 was "names no parameter". It says the values make no dates; the test is F4's. |
| F7 | Low | d | B-boards B.8 item 23 now has the answer as built. |

## Decisions, fix round 1
- **RT-H3 is bounded with SQLite's own limits** (agent), so no option goes to the owner. SQLite asks for the time only where a statement jumps, so what counts is how many steps can stand in a row and what the dearest one costs. A lower step count alone does not help: 374 calls in one expression have no jump between them. Three limits bound the product: the value length (`LENGTH`, 8 KiB), the pattern length (`LIKE_PATTERN_LENGTH`, 100) and the statement's size (`VDBE_OP`, 4,096). They are fields of `QueryLimits`, set by `confine`, so the check and the run cannot differ; `query.sql` keeps its own.
- **What it costs a user**: a query that reads or makes a text over 8 KiB, or compiles to over 2,048 to 4,096 steps (0.3's largest: 777), is refused with a reason. 0.3's 53 queries over 54,000 postings and 2,000 accounts: the same 53 outcomes (47 answers, 6 mistakes against v0.4's schema), 0.341 s for all before and after.
- **The worst found, time between two looks** (agent; Linux x86-64, SQLite 3.53.1; statements built to the size limit; 14 functions, 6 sorts):

| Shape | Before, one step or one row | Now, between two looks |
|---|---|---|
| `LIKE`, `GLOB` | 7.3 s a call | 0.36 s for 654 calls |
| `unhex(x, y)` | not measured alone | 5.2 s for 374 calls |
| `trim(x, y)` | 38 s stopped a row of 255 calls at 32 KiB | 4.0 s for 409 calls |
| `json_patch` | 0.19 s a call | 1.0 s for 314 calls |
| `instr`, `replace` | 0.2 s a call | 0.09 s for 629 calls |
| a sort in memory (one step) | the heap's bound, unchanged | 1.7 s for 8 million rows; 1.4 s with `NOCASE` |

  Over HTTP with the product's limits, two runs of three such cards each end at 61.8 and 62.0 s (the red team's took 106 s), and a workspace closed at 10 s stops both by 11.5 s.
- **Not shortened**: the check before a run (its own 10 s) does not ask whether the workspace closed.
- **Every other place that turns text into a number** (RT-H1's question): a parameter's text is at most 40 characters and compared before it becomes an `int`; `where`'s arguments become a `Decimal` that is only compared; a REAL has at most 309 digits; a recipe's numbers are bounded by the checker (4,300 digits, finite floats). None is written out.
- **`check_only` never says `ok`** (agent): the later rows and the memory of the whole run are not judged, so `not_judged` is a fourth status, for `check_only` alone.

## Hand-off, fix round 1
- Tests first, against b0fb3d6f's code (`app.__file__` in an export of it): in `test_frames.py`, `test_run.py` and `test_run_operation.py` 42 failed, 108 passed; `test_run_bounds.py` fails at import (`recipe_limits`), and RT-H2's and RT-H3's failures there are the red team's own repros, run again: 720 MB is now a refusal, 106 s is 62 s. `test_stack.py`'s two tests of the longest `LIKE` and `GLOB` pattern hold what was right; they are for CI's Windows.
- Mutants on the changed guards: 29. 22 killed at first; 6 of the 7 survivors (the text and pattern limits, their place in `confine` and in the run, the clock before a card's parameters, the parameters in the count) got tests and are killed; the seventh was a line that did nothing (a second look right after a stopped query), removed.
- Contracts: `dashboards.run`'s `status` gains `not_judged`; words of `help`, `issues` and the card.

## Reviews of fix round 1, and the owner's choice
- Verifier round 2, head b22bca29: PASS WITH FINDINGS. V2-F1: one text over 8 KiB breaks every card that reads its column. V2-F2: the 100-byte `LIKE` pattern limit breaks shipped queries with a long Hindi account name. V2-F3: `check_only` gives a false error. V2-F4: wording.
- Security red team, run 2, head b22bca29: FAIL. RT2-H1: up to 47.8 s between two looks at the clock, and quitting the app took 90 s. RT2-H2: `printf` past 8 KiB gives NULL, so a count is silently wrong. RT2-M1: the parameter `1e99999999999999999999999` answers 500. RT2-L1: `where` takes `1_000` and `١٠٠٠` as numbers.
- Options note: the owner was asked, with the simplify option first (2026-12-30). Asked: "How should dashboards run their queries? The current time and size limits break some honest cards, and can still be got round. A. In a separate process that Finzytrack can end (recommended): this stops a runaway dashboard and lets me remove the tight limits. It needs building, then both reviews again. B. Without the tight limits, accepting the overrun: this is the least code, but a hostile dashboard could block other dashboards, and closing the app, for minutes or longer. C. With more patches to the limits: I don't recommend this, because each patch so far has left a new way round or broken something honest." Answer: "A and A" (the second A is this question's; the first is BL-1564's).

## Fix round 2, design (before its code)
The owner's choice A. Before anything else: **what a statement costs is ended from outside it**, by ending its process, never by asking SQLite.

- **One kind of child** (`app.mirror.apart`, its own side `app.mirror.apart_child`): this interpreter, isolated, one request at a time over its pipes. A check's statements are prepared in one, as before; a run's statements run in another, one for the whole run, started at its first `sql` step. They stay two processes: SQLite's heap limit is a process's and is only ever lowered, and preparing needs 16 MiB where running needs 256; and a stored dashboard's check is cached, so its run prepares nothing.
- **The kill.** One thread beside each child looks at the clock and at a stop every 50 ms, whatever the child does, and ends it. It is ended when a statement's or the run's time is up, when the workspace's open ends, and when the app quits (`SqlChildren.close`, called as the server starts its shutdown). Time, memory and the stack go together.
- **No child outlives the sidecar**, by the engine's two ways, not new ones: the end of its input ends it at once, also in the middle of a statement, since the child reads its input on a thread of its own; on Windows it is also in a Job Object with kill-on-close (`windows_job.EngineJob`).
- **What runs**: `QueryRunner` as `query.sql` has it (read-only open, authorizer, 256 MiB of heap, 250,000 bytes a value, no temp file), on the path of the generation the run pinned. A generation's file never changes and its name is never used twice, so every step reads one ledger.
- **What comes back is untrusted**: lines of a bounded length, each read strictly (its place, a known kind, the number of cells, SQLite's own value types, whole numbers of 64 bits, valid text), rows and memory counted again against what was asked, and the number of rows said at the end. Anything else is an error on the cards that read the step.
- **SQLite's silent limit** (RT2-H2). Asked of all 196 function forms of SQLite 3.53.1, by a low length limit against a high one, and by a full heap against an empty one: only `printf` and `format` answer NULL past the length limit; everything else raises, and a full heap always raises. In the run's child those two are SQLite's own, asked on an empty connection, and a NULL that means "too long" becomes an error.
- **`check_only` reads what the run reads** (V2-F3). Every false answer it has given came from one row standing for all of them. It now runs the same steps and leaves out the frames, so it says what the run says; `not_judged` goes.
- **Removed**: `recipe_limits` with its three limits and their fields, `QueryRunner.limited`, `run_user_sql`'s `timeout_s` and `stopped`, `THREAD_STACK` and its call in `main`, the check child's timer and its two pipe threads, `query_step`, `not_judged` and the one-row reads.

## Decisions, fix round 2
- **As designed above**, all agent. The keeper looks every 50 ms (`apart.TICK_S`); an answer read just before its time ran out is kept, and the next statement gets a new child.
- **A check stops at the close and at the quit too**: "Not shortened" of fix round 1 no longer holds. `SqlChildren.until` gives each call the stop of its own workspace.
- **The thread stack** is gone: the sidecar's threads have the system's own size again, as before S2514. No recipe's SQL runs on them; `query.sql` does, as it did before (BL-1151 now says what that means on Windows, and that `printf` is silent there too).
- **A run's child imports only what it runs** (`apart_child`): it is started, asked and answers `SELECT 1` in 0.03 s here; with the module that logs it took 0.1 s more.
- **RT2-M1's cause stood in three more places**: a recipe's text and a dashboard file holding the number `1e99999999999999999999999` answered 500, and such a file made every dashboards operation of the workspace do so. Mended with it.
- **`where` and a text** (RT2-L1): a text is a number only in the plain notation an amount is written in (`frames.is_amount`), so `1e3` as a text is refused too; a JSON number is read as before.
- **Inferences added**: one, removed again in fix round 3: a NULL from `printf` or `format`, for a format that is not empty, was read as "the text is too long", and a conversion SQLite does not know was then called that too. One removed: `check_only` no longer speaks for rows it did not read.

| ID | Severity | Disposition |
|---|---|---|
| RT2-H1 | High | The process is ended from outside: `test_apart.py::test_a_step_that_never_ends_is_ended_at_its_time`, `test_a_child_is_ended_when_the_workspace_closes_or_the_app_quits` (running and preparing), `test_no_child_outlives_a_sidecar_that_was_killed` (both); over HTTP `test_run_operation.py::test_a_run_ends_when_its_workspace_closes_or_the_app_quits`, `test_two_hostile_runs_end_in_their_time_and_other_reads_go_on`; the whole sidecar, one SIGTERM, `test_main.py::test_one_stop_ends_a_dashboards_statement_in_flight`. |
| RT2-H2 | High | `test_run_apart.py::test_a_text_too_long_for_printf_is_an_error_never_a_missing_row`, `test_printf_is_sqlites_own_in_everything_else`; the population, `test_query.py::test_only_printf_is_silent_past_the_length_limit`. |
| V2-F1, V2-F2 | | The limits are gone: `test_a_long_text_in_the_ledger_breaks_no_figure` (to 240,000 characters, a 47-character Hindi account in `LIKE`), `test_run_bounds.py::test_a_long_text_in_the_ledger_breaks_no_card`. |
| RT2-M1 | Medium | `test_run_operation.py::test_a_number_no_decimal_holds_is_no_value`, `test_a_file_with_such_a_number_is_a_mistake_and_stops_no_other_dashboard`. |
| RT2-L1 | Low | `test_functions.py::test_a_text_is_a_number_only_as_an_amount_is_written`. |
| V2-F3 | Low | `test_run_operation.py::test_check_only_says_what_the_run_says_without_its_frame` (9 cards, the verifier's among them). |
| V2-F4 | Low | B.7 and B.3 rewritten; the sentence is gone with the limit it described. |

## Hand-off, fix round 2
- Checks that accept or refuse, beside those in the table:
  - What a child sends → `test_run_apart.py::test_an_answer_that_is_not_ours_is_none` (36 answers; its neighbour `test_an_answer_of_ours_is_read`), `test_more_rows_or_bytes_than_were_asked_for_are_not_taken`, `test_a_child_that_never_stops_talking_is_stopped`, `test_our_longest_line_is_never_longer_than_may_be_read`; the check's → `test_prepare_apart.py::test_an_answer_that_is_not_one_of_ours_is_none` (15).
  - The runner's confinement there → `test_a_statement_outside_the_allowlist_is_refused_here_too` (the 39 of `REFUSED`, passed by force); its answers unchanged → `test_the_answer_is_the_runners_own` (14, by type and `repr`).
  - A failed process → `test_run_bounds.py::test_a_process_that_gives_no_answer_is_its_cards_error_never_empty`, `test_a_statement_that_ends_its_process_is_its_own_error_alone`.
  - Memory → `test_a_statement_that_needs_more_memory_than_a_run_may_use_is_an_error`; the stack → `test_stack.py` (prepared and run in the real children; with 1 MiB the child ends and the card has an error).
  - Only a `Passed` → `test_run.py::test_a_run_asks_for_a_passed_statement_only`, `test_only_a_passed_statement_runs_and_none_in_this_process`.
- Tests first: the new modules do not import at 0a472cf9, so its behaviour is the reviewers' own repros, run again: a `printf` past 8 KiB turned a count of 2 into 1 with nothing said (now 2); a 10,000-byte narration and a long payee in `LIKE` made cards errors (now `ok`); the number of RT2-M1 answered 500 (now `BAD_VALUE`, or the default with `rejected`); `check_only` called a good card an error (now `ok`); one stop took 90 s to end the app (now 0.1 s). `test_functions.py`, which does import there: 8 failed, 15 passed.
- **Measured** (Linux x86-64, 16 threads, 54,000 postings, over HTTP in one process, median of 7; before is 0a472cf9):

| Dashboard | Before | Now |
|---|---|---|
| 17 cards of sums and lists, stored | 0.379 s | 0.453 s |
| the same, a document not saved | 0.415 s | 0.470 s |
| 17 cards of 100 made rows, stored | 0.269 s | 0.359 s |
| one card, stored | 0.261 s | 0.351 s |
| 10,000 rows of 29 numbers, stored | 0.891 s | 1.390 s |

  About 0.25 s of each is the test's own app. 0.3's 53 queries over the verifier's large mirror: the same answers in the child as in the sidecar for 52 of them (46 answers, 6 mistakes), 1.59 s against 1.46 s. The other, number 16, is the dividend query of `investment-holdings`: it reads all postings once for each posting, about 2 to 3 s at 3,000 and not finished in 2 minutes at 108,240, in the sidecar as in the child (BL-2523). The sidecar peaked at 379 MB reading 57 MB of control characters; the worst row found takes it to 596 MB and the child to 535 MB (below).
- **Hostile, now**: two runs of three such cards (the red team's `jsonb_patch` and `trim`, and fifty steps of 12 s) both end at 60.7 s, with 299 other reads beside them answered (the slowest 0.23 s); a workspace closed at 5.2 s ends both within 0.1 s; one stop of the app at 8.0 s ends it at 8.1 s (it was 90 s).
- Mutants on the changed guards (`scripts/mutants.py`, plan in the session scratchpad): 57, on the keeper, the stop, the child's end, each rule of the answer's reading, `printf`, the run's use of it and the small fixes. 52 killed at first; the 5 survivors (what a check's end cut called costly; the stop of three of the four checks; a stop in a run's last seconds called its deadline) each got a test and are killed, the last one by hand. One mutant (an answer line without a bound) made a test take the machine's memory for a minute and a half, so that test's flood now ends by itself.
- Contracts: `dashboards.run`'s `status` loses `not_judged`; its `check_only` words. The log's event `mirror.sql_check_child_failed` is `mirror.sql_child_failed`, with `work` (`prepare` or `run`).
- **Untested here**: Windows and macOS. Every test above is written to run there, but the whole sidecar's stop (POSIX's SIGTERM). The Job Object around a child has only `test_apart.py`'s stand-in here; `windows_job` itself has its own tests on the runner.
- **Stated limits**: `query.sql` still runs in the sidecar, so its own statements can still delay a quit (BL-1151). Four slow checks still hold every check's place for up to 10 s, and an unsaved dashboard's run beside them then says "try again".
- **Suites** (Linux): the whole backend suite at 513ed596 (with `FT_REQUIRE_PROCESS_TESTS`, beside another lane's suite): 15,073 passed, 1 failed, 26 skipped (other systems' tests), 11 xfailed. The one, `test_writes_end_to_end.py::test_a_single_21_mb_file_is_previewed_confirmed_and_saved_byte_for_byte`, waits at most 30 s for the engine's rebuild after a save, which nothing here touches; alone it passes (twice, 26 and 27 s in all). A stop in a run's last seconds was mended after it (0d1df69a, one line and its test); there the mirror, run, operation and architecture tests: 1,591 passed, 1 skipped. pyright for Linux and Windows, ruff, the import contracts, deptry, vue-tsc and the frontend's API tests (191) are green.
- **Mended after the reviews of d60c8c2c** (no new mechanism; what concerns `printf` waits for the owner):
  - RT3-L2: SQLite's message can quote a text that is not UTF-8, and Python then raises where it should give an error; the child ended and the card said "try again". The child reads the message with that text marked, the statement's own `SQL_ERROR`, and lives on: `test_run_apart.py::test_a_text_that_is_not_utf8_is_the_statements_own_mistake`. Its siblings were right already: a cell is refused by SQLite's reader, and a column's name comes from the statement, which is text. `query.sql` still answers 500 for it (BL-1151).
  - RT3-L1, stated: rows are counted as Python holds them, so what crosses can be far larger for a moment. One row of 63 texts of 250,000 bytes, control characters with one emoji each: the sidecar 86 to 596 MB, the child 535 MB; the same without the emoji (4 rows) 408 and 286 MB; plain letters 178 and 148 MB. **Counting the encoded line instead** would cut an answer once its JSON, not its rows, passes 64 MiB: ordinary text is unchanged, a text of control characters is cut up to six times sooner, the longest line falls from 97 to 64 MB, and the sidecar's worst with it by about a third. The child's worst stays, since it must write the line to count it. Not built.
  - RT3-L4, stated: a child taken over could send one line of 97 MB of nested lists, 2.5 GB in the sidecar.
  - V3-F3: `test_a_child_that_waited_is_still_watched`. The packaged self-check starts a run's child too (`app.selfcheck.sql_child_error`): `test_selfcheck.py::test_a_run_child_that_does_not_answer_is_the_reports_error`.
  - V3-F4, V3-F5, RT3-L5: BL-2522, BL-2523, BL-2524, and BL-1151's words on Linux.

## Reviews of fix round 2, and the owner's choice on `printf`
- Verifier round 3, head d60c8c2c: PASS WITH FINDINGS (0 High, 0 Medium, 5 Low). Security red team, run 3, head d60c8c2c: PASS WITH FINDINGS (0 High, 1 Medium, 5 Low). All but the `printf` ones are dealt with at 83c8a9a0.
- Left for the owner, as a second round on one mechanism (round 2 put `query.Printf` in SQLite's place for RT2-H2): RT3-M1 (Medium): 999 arguments that share one 250 KB text make the child take 1.46 GB, outside SQLite's heap; 100 take 165 MB. RT3-L3 and V3-F1: a conversion SQLite does not know is called "too long". V3-F2: a cut Hindi character is "user-defined function raised exception".
- Options note: the owner was asked, with an option to remove it (2026-12-30). Asked: "How should dashboards handle `printf`? A. Keep our version and limit it to 100 values per call (recommended): the worst case drops to about 165 MB for each open dashboard, and a wrong figure is never hidden. B. Remove our version and refuse `printf` in dashboards: this is the simplest and safest code, but the released Month Summary dashboard would have to be rewritten. C. Remove our version and use SQLite's own: this is also simple, but a text over 250,000 characters could again make a figure wrong without telling you." Answer: "keep our printf version and limit it to 100 values".

## Fix round 3, design
- **Policy question.** The mechanism is `query.Printf`, in its second round; the owner kept it and gave its bound (above). What a user meets: v0.3's Month Summary, `printf('%02d', :month)`; nothing shipped gives it more than one value.
- **The bound is SQLite's own refusal** (agent). SQLite's program does not say how many values a call has (`EXPLAIN` gives `printf(-1)` for 1 and for 150), and a check of ours inside the function comes after Python has read every value. But SQLite chooses a function by its name and its number of arguments. So `printf` and `format` are given for no argument and for a format with 0 to 100 values, and SQLite's own, which take any number, are taken away on that connection (`create_window_function(name, -1, None)`, Python's documented way to remove a function). A longer call has no function: SQLite refuses it while it prepares the statement. The check's database and the run's connection are set by the one function `register_printf`, so they cannot differ. `SQLITE_LIMIT_FUNCTION_ARG` was not needed: `json_array`, `json_object`, `coalesce`, `max` and `min` still take 200 values, held by a test.
- **A NULL is asked about, not read** (agent): the call is made again with no length limit. A text then means "too long"; NULL again means that SQLite makes no text of this format: it does not know a conversion, or the conversion is too wide for it. Both are errors; each has its own words. A conversion SQLite does not know after some text (`abc%y`) still gives that text, as SQLite's does.
- **Siblings.** The child has no other Python function: `dsum` and `price_asof` are stubs of the check, never called, and BC7, which brings the real ones, takes one and three arguments. Calls in one another, or many in a row, run one after the other, and what they answer lies in SQLite's heap.

## Hand-off, fix round 3
| ID | Severity | Disposition |
|---|---|---|
| RT3-M1 | Medium | At most 100 values, refused before any is read: `test_run_apart.py::test_a_run_refuses_more_values_than_printf_may_take_in_the_checks_words` (7 places), `test_prepare_apart.py::test_printf_takes_a_hundred_values_and_every_other_function_what_sqlite_gives_it`, `test_run.py::test_the_check_and_the_run_say_the_same_of_printfs_values`. |
| RT3-L1 | Low | Stated with measured peaks (83c8a9a0). |
| RT3-L2 | Low | Fixed (83c8a9a0): `test_a_text_that_is_not_utf8_is_the_statements_own_mistake`. |
| RT3-L3, V3-F1 | Low | The two causes are asked apart: `test_a_format_that_gives_nothing_is_not_called_too_long` (54 conversions), `test_no_number_of_values_reaches_the_silent_one`. |
| RT3-L4 | Low | Stated limit (83c8a9a0). |
| RT3-L5 | Low | BL-1151 names Linux too (83c8a9a0). |
| V3-F2 | Low | Its own words, with `!`: `test_a_text_cut_inside_a_character_says_so`, `test_the_way_the_message_names_counts_characters`. |
| V3-F3 | Low | `test_a_child_that_waited_is_still_watched` (83c8a9a0). |
| V3-F4 | Low | BL-2522. |
| V3-F5 | Low | The line on query 16 corrected; BL-2523, BL-2524 (83c8a9a0). |

- **Measured** (Linux x86-64; the child's peak, 19 MB when it does nothing; texts of 250,000 bytes with an emoji):

| Statement | Child |
|---|---|
| 1 value | 22 MB |
| 100 values (the red team's `pf.py`, watched more closely) | 165 MB |
| 101 or 999 values | 18 MB, refused (999: 1,456 MB before) |
| 20 calls in one another, 100 values each | 175 MB |
| 40 calls in one row, their long answers kept | 178 MB |
| 100 values, each a `printf`'s own 250 KB answer; or a call too long, asked again | 189 MB |
| a call asked again that also fills SQLite's heap (`%200000000d` and 99 texts; the round 4 review) | 378 MB |
| 20 such calls a row over a heap almost full | 459 MB |
| a full heap, one call of 100 values and the widest row (the round 4 review) | 800 MB; 714 MB without `printf` |

  So the owner's "about 165 MB" is one call's cost; calls in one another take it to about 190 MB, and a call asked again that fills the heap to 378 MB. It adds to what a statement may hold anyway: SQLite's heap, the rows, and the widest row while it crosses (528 MB alone, 581 MB with `printf`). All of them in one statement took the child to 800 MB, and two such runs over HTTP the sidecar to 1,136 MB: the most measured, not a bound. Two runs with one hostile `printf` card each (`pf2.py`, 99 values and a number): 355 MB together, ended at their deadline.
- **Inferences added**: none; round 2's is gone. The words are chosen by a message of SQLite's or Python's that has no code (`printf_values`, `Printf.why`); a mismatch leaves the plain message, still an error.
- Tests first, on 196ed2f4's code: 15 failed, 234 passed in the three files; each failure is one of the tests above.
- Mutants on the changed guards (`scripts/mutants.py`, 21: the number, both names, SQLite's own taken away, the check's and the run's use of it, each cause and its words): 20 killed. The survivor set the length limit back after the second question, which does nothing, since the statement ends there: the line is removed.
- **Suites** (Linux, at 36a0042c): mirror, recipes, architecture, operations, API, MCP and the self-check: 5,074 passed, 2 skipped (Windows' own). pyright for Linux and Windows, ruff, the import contracts, the generated contracts, the invariants, capabilities and money checks are green. The rest of the suite was not run again: nothing outside `app.mirror` changed but one text of the state registry.
- **Untested here**: Windows and macOS, as before; taking a function away needs SQLite 3.25, and the app brings its own.

## Reviews of fix round 3
- Fresh review, round 4, head 055dbe29: PASS WITH FINDINGS (0 High, 0 Medium, 6 Low). Closed with words, stated figures, a row and tests; no mechanism changed.

| ID | Severity | Disposition |
|---|---|---|
| V4-F1 | Low | "459 MB is the most seen" was not right: a full heap, a `printf` of 100 values and the widest row in one statement take the child to 800 MB, two such runs the sidecar to 1,136 MB. The state registry, `run_apart`, B.7 and the table above say so, as the most measured. |
| V4-F2 | Low | A call asked again without the limit can fill SQLite's heap: 378 MB. In `Printf`, B.7 and the table. |
| V4-F3 | Low | The words for "no text" name both causes, a conversion SQLite does not know and one too wide: `test_a_conversion_wider_than_sqlite_makes_gives_the_words_that_name_it`. |
| V4-F4 | Low | The words for a text that is not UTF-8 name binary data too: two cases more in `test_a_text_cut_inside_a_character_says_so`. |
| V4-F5 | Low | Seven more readers in BL-2522. |
| V4-F6 | Low | `test_selfcheck.py::test_a_run_child_that_gives_another_reason_is_the_reports_error`. |

BL-2506, BL-2510 and BL-2511 are done; the half of BL-2511 that prepares SQL over a step's tables is BC16's (B-core B.15).

## Retro
- 3 verifier rounds, 3 red-team runs, 3 fix rounds, 1 fresh round (both roles in one). Fix round 1 bounded time from inside SQLite and broke honest cards; the simplify option S2512's brief had already named (a process that can be ended) closed the High findings and removed the limits. Cheaper gate: when a bound on somebody else's engine needs a table of its dearest calls, offer the owner the outside bound before building the inside one.
- Memory figures were too low three times, each measured on one shape at a time. A stated peak needs the shapes combined, and the words "most measured".

## After the landing: CI's Windows
- `gh run view 52707934837` (5cd6015c), red in `backend-windows (large-files)` alone: `test_an_answer_that_is_not_ours_is_none[a deep list]` said `start_failed` for `out_of_step`. The test's stand-in child takes its script on the command line, and this answer made it longer than the 32,767 characters Windows allows, so no child started. The product's own command line is short and fixed. `apart_support.answering` now sends the bytes compressed, and `boot` refuses a script over 30,000 characters on every system, so Linux shows the next one. Every other test of the run's process passed on Windows.
