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
