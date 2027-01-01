# S2535: the broad review's small rows for the dashboards

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* Each row is a finding of the broad review of 2026-12-30 (`BR-2026-12-30-broad-review.md`, "For B", `lane/dashboards`). No new mechanism but one cap: all the SQL checks of one `list`, `get` or `validate` have 30 seconds (IMP-0146). No new outcome.
  2. *Family history*: the checker's gate (S2504, one fix round; S2512), the store (S2505, one; S2524, S2525, S2528). None of it is rebuilt here.
  3. *What a rule could infer*, and what it acts on instead:

| # | What is inferred | What it acts on |
|---|---|---|
| 1 | `sortBy`: that an amount of one currency is more than an amount of another because its number is larger (9,000 JPY above 100 USD) | **Kept** here and said in the catalog; the owner's answer below, built by S2536 |
| 2 | `where` on an amount (`equals`, `notEquals`, `in`): that 100 EUR is the 100 asked for in USD | **Kept**, and said in the catalog; S2536 |
| 3 | What reads the rows after them: `limit` ("top 5"), `firstRow` and `firstValue` ("the largest") take the order as it is | Follows 1. A `pivot` does not: it orders each currency's rows by themselves |
| 4 | The same of `units`: 5 of one holding against 10 of another | **Kept**, the same words |
| 5 | That SQLite's lack of memory is the statement's, and not the computer's | Asked: the process must be able to take its whole heap just then, or the statement is `not_checked` and asked again |
| 6 | That a statement out of time is too costly | Nothing is concluded: it is asked again at the next check |
| 7 | That a file with a statement that needs too much memory is an undamaged one (of two files with one id) | It is not: it opens after a fine one and before a damaged one, as before. One whose SQL reads another step still counts as fine, as before |
| 8 | That the client left | The server's own word that the connection closed (S2517) |

- Goal: each row done, or closed with its evidence, or filed with the reason.
- Vertical design: `B-dashboards-core.md` B.1, B.3, B.7, B.8, B.11.
- Implements: ADR-0029, ADR-0038, ADR-0023. Capabilities: CAP-DASH-VALIDATION, CAP-DASH-FILES, CAP-DASH-SCHEMA. Invariants touched: INV-06 (one definition), INV-07 (one date rule), INV-10.
- Kind and weight: product code (shipped); **Light**, each row: a resource bound of a local input (BR-13, BR-14), words and records, a refusal of a date that is none (BR-30). No amount is computed and no bound of user SQL changes: the gate still lets only a `Passed` through, with the same heap and times. BR-45's last part would change how such a bound reaches the process: Full, left out (BL-2546).
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: must not pass: `2026-02-30` anywhere the catalog has a date; a second check that prepares again a statement refused for memory; a kept refusal that outlives a change of the file or the catalog; a time refusal kept; a message that names a limit the code does not have.
- Expected doc impact: B.1, B.3, B.7, B.8, B.11, ARCHITECTURE (the cache), shared-layer §2.1, the catalog's words and the contracts. User docs: none (BC22).
- Neighbours: (1) ways in: `list`, `get`, `validate`, `run` (its checks have the run's own stop); (2) shared: the cache, `SqlChildren`, the twins' rule, `is_amount`'s other callers; (3) silent: a list whose client left.
- Open questions: none (BR-28's was answered, below).

## The rows

| Row | Found today | Done |
|---|---|---|
| BR-13 | Worked out once a call since S2505, 20 to 50 ms each (S2535's own measurement, on a busy machine: 54 ms; building the catalog itself: 0.3 ms) | The version is generated for the build, `catalog/version_gen.py`; a kept check never looks at the catalog |
| BR-14 | Open | `too_costly` is `needs_memory` (kept) and `needs_time` (asked again); `CHECKS_S`, 30 s for a call's SQL checks; `list` ends when its client leaves |
| BR-28 | Open | The sentence in the catalog; the owner's choice is S2536 |
| BR-30, the catalog's half | Open in the checker; the run already refused such a day in a `ledger` step (S2522), and no other function with a date is built | Every date of the catalog is held to `is_date`; the run's own second test of it is gone |
| BR-36 | Done by S2520: an AI app's connection that closes sets `left` (B.7 "As built, for AI apps"); `notifications/cancelled` is BL-2526 | Closed |
| BR-44 | `is_amount` and its cap had moved to `app.domain.money` (S2533), still a second reading of the notation and a second 128 | `is_amount` reads `PLAIN_NOTATION`; one `MAX_AMOUNT`, twice `MAX_AMOUNT_DIGITS`, also the operations' |
| BR-45 | "60 seconds" is the issue's own `{seconds}` since S2524; "64 MB" is Import's and the drafts' (orchestrator A's, each with its details) | `RUN_BUSY` names no number; 512 KiB and 128 characters are written from their constants; each other number in our words is held to its constant by a test. The process's own `QueryLimits()`: BL-2546 |
| BR-69 | Open | B.7 says what is built: one step after the other |
| BR-74 | Open | `RecipeProblem.code` is a closed list, held equal to the registry; the contract names the codes |
| BR-75 | Open | One shape in B.11's table, the built one |

## Decisions
- **A date or a statement is judged where it was** (agent): no new code, no new severity. A statement that needs too much memory stays the note `SQL_UNCHECKED`, though the run always refuses it. An error would be the plainer word, but it would also refuse the save: not this batch's to change.
- **The list's bound is on SQL** (agent): it is what could take 10 seconds a file. The rest of a check takes about 0.1 s for a fair file of 512 KiB, and up to 0.9 s for one made of 18,000 mistakes, so a folder of 256 such files still costs a `list` some minutes, unless its client leaves. To end there too, `list` would need a word for a file it did not reach, which its contract does not have: a stated limit (B.3), and BL-2547 for the area's red team (IMP-0146).
- **BR-28: sort each currency by itself, as a `pivot` does** (owner: "as recommended for all 3", 2027-01-01; relayed by the orchestrator: this was the third question, and this option the answer). Built by S2536; until then the catalog's sentence stands. Why it was asked: of 100 USD, 9,000 JPY (about 60 USD) and 80 EUR, `sortBy` largest first with `limit` 1 gives 9,000 JPY: each figure is right, the order is not. Not chosen: the catalog's sentence alone; refusing an amount column of several currencies, which this slice's hand-off had recommended.

## Golden changes
- `test_ledger_facts.py::test_a_day_no_calendar_has_is_an_error_at_its_place`, `test_ledger_step.py::test_dates_that_make_no_range_are_errors` (its day that is none): `BAD_ARG` is `BAD_VALUE`: the arguments' model says it now, as it does of every other wrong value.
- `test_run.py::test_sql_over_a_step_and_a_costly_statement_say_why`: the words name memory alone.
- `contracts/dashboard-catalog.json` (two functions' words), `contracts/openapi.json` and the window's types (the codes of `RecipeProblem`).

## Hand-off (PROCESS.md §3.4; ADR-0057)
- What accepts, refuses or keeps, each with its must-not-pass test (`St` is `tests/recipes/test_store.py`, `So` `test_store_operations.py`, `P` `tests/mirror/test_prepare_apart.py`):
  - a statement refused for memory is prepared once in three reads → `St::test_a_statement_refused_for_memory_is_prepared_once`; one out of time, or not reached, is asked each time, also beside one refused for memory → `test_a_statement_that_ran_out_of_time_is_asked_again`;
  - a kept refusal ends with the file's bytes or the catalog's version → `test_a_kept_refusal_ends_with_the_file_or_the_catalog`;
  - the computer's own lack of memory is not the statement's → `P::test_a_lack_of_the_machines_own_memory_is_not_the_statements`;
  - a file with a statement that needs too much memory opens after a fine one and before a damaged one → `St::test_a_file_whose_sql_no_run_takes_opens_after_a_fine_one_and_before_a_damaged_one`;
  - a kept check builds no catalog and no version → `test_a_kept_check_costs_no_look_at_the_catalog`; the generated version is the catalog's → `test_catalog.py::test_the_generated_catalog_is_the_catalog`, `check_generated.py`;
  - a list past its time starts no process, leaves no file out, keeps nothing unchecked, and the next one goes on → `So::test_a_lists_sql_checks_end_after_their_time_and_the_next_list_goes_on`; a list whose client left ends, over HTTP → `test_a_list_whose_client_left_checks_no_further_file`, `St::test_a_list_told_to_stop_reads_no_further_dashboard`;
  - a day the calendar does not have → `test_stage4.py::test_a_day_the_calendar_does_not_have_is_refused_wherever_the_catalog_has_a_date`;
  - an amount's text by one rule → `tests/domain/test_amount_text.py`; the codes → `test_codes.py::test_a_refused_runs_issues_have_the_registrys_codes`; the limits named in words → `test_stated_limits.py`.
- Tests first: against 880ececc's code (run as old code, `app.__file__` in that tree) the tests of the dates, the two reasons and the list's stop fail; `test_store.py`, `test_codes.py` and `test_catalog.py` cannot be imported there (`version_gen`, `RecipeCode`). `test_amount_text.py` and the comparison of two currencies pass there: they pin what stays.
- Self-mutation (on the first commit's product code): 15 loosening mutants (each reason kept or not, the catalog out of the key, the twins' rank, the time, the client, both loops of the list, any day, an amount's start and length), 15 killed.
- Population: the dates are the catalog's own, by its entries' JSON Schemas: 13 (6 arguments of functions, `as_of`, `from`, `to`, the 4 bounds of a date key), each tested, and the plain values of a date key. **Out**, since the catalog gives them no date type: a page link's query values (the Transactions page reads them), and a parameter's `default` (the format's; the run refuses it, the checker judges no default by its type).
- New regexes: none. `is_amount` now matches `PLAIN_NOTATION`: at its cap of 128 characters 0.7 µs, and 3.4 µs for a text wrong at its end (by hand: 0.6 and 0.5).
- `scripts/concept_counters.py`: one more named site, `is_amount`, which reads the wire's shape and no number, as the two beside it.
- Rows filed: BL-2546, BL-2547, and after the verifier BL-2549. Contracts: as under "Golden changes".
- Not run: CI, any test on Windows or macOS (pyright covers their types), a real AI app.

## Verifier
- Round 1 (Light), head ba7f1922: PASS WITH FINDINGS, 0 High, 0 Medium, 3 Low. 19 attacks: among them the old `is_amount` against the new on 6.3 million texts (no difference), the kept and the unkept refusals, a clock of its own over the real list, the dates, and 7 mutants, one of which lived (F2).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | d | "The next call goes on from there" is false when the files before use up the time at every call. B.3 and `CHECKS_S` say it as a stated limit; the case is in BL-2547. |
| F2 | Low | c | Nothing held the 30 seconds of `get` and `validate`. `So::test_the_files_checks_of_a_get_and_a_validate_end_after_their_time`; the verifier's mutant is killed. |
| F3 | Low | d | "A statement no run takes" is also one that reads another step, whose file counts as fine. The store's docstring and the Brief's row 7 name the memory. |

- Its question: a `validate`'s own recipe has its 10 seconds besides the 30; B.3 says so. This slice's own note on a run's 60 seconds is BL-2549.

## Retro
- Build 75 min, fix 15 min, 1 verifier round, findings 0H/0M/3L. Cheaper gate: one test for each operation a shared bound is promised for would have found F2. Process checks: concept counter 0 catch / 1 false positive; globals check 1 catch / 0 false positive.
