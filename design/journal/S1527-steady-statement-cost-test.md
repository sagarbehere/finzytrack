# S1527: the statement check's cost test counts steps, not time

## Brief
- Policy question (PROCESS.md §3.1): none; a test changes, no product code.
- Goal: `test_a_day_of_many_lines_costs_what_its_lines_do` (S1520, V6) gives the same answer on every machine. On CI it read a ratio of 11.42 against its bound of 9 for the linear code (`next` at `3e41673f`, `backend-windows (importing)`), and passed on the run before; reported by orchestrator A.
- Implements: PROCESS.md §9.5; the owner's standing rule against over-tight timing tests. Invariants touched: none.
- Kind and weight: a test-only change, Light.
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: the test itself, failing on the quadratic walk that S1520 mended.
- Expected doc impact: none.
- Open questions: none.

## Decisions
- The test counts the lines of Python the app runs for 500 and 2,000 rows and asks for less than 5 times as many. The walk that was quadratic is a Python loop, so its steps show it exactly; no clock is read. Stated limit, in the helper's docstring: work inside one built-in call is not seen. (agent)
- Not changed: `test_ofx_hostile.py::test_the_linear_time_guard_fails_a_quadratic_pass` failed once in S1526's whole suite under load and passed alone (first sighting there). It measures the timing guard itself, whose odds the owner accepted ("Test states odds (Rec.)", 2026-12-26). The cure for the timing tests as a family is the broad review's BR-1. (agent)

## Hand-off
- Must-not-pass: with `_chains`' root walk without its path halving (the code before S1520's fix round) the test fails; every other test of the file passes.
- New regexes: none. Population: none.

## Verifier
- Round 1 (Light), head de4a14ad: PASS WITH FINDINGS (0 High, 0 Medium, 1 Low). The count is the same between runs, hash seeds and under xdist and coverage: 4 times the rows give 3.985 times the steps; five quadratic mutants killed.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | c | It counted the statement module only, so a quadratic use of `exact_sum` (another module) passed, which the old test failed. Fixed: every line the app runs counts; the verifier's mutant now fails |

- Not covered, as before: a day that does not agree, so the walks of `_breaker` and `_file_end` are not measured.

## Retro
- Build 15 min, fix 5 min, 1 verifier round, findings 0H/0M/1L. Cheaper gate: none.
