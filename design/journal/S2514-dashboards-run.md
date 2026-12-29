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
