# S2501: lane/dashboards' Windows CI red after S2500: short ids for long test parameters, and the node id guard

## Brief
- Goal: The CI run on bc5a1136 (S2500's landing) failed `backend-windows (rest)` with 4 errors `ValueError: the environment variable is longer than 32767 characters` at setup and teardown of two of S2500's parametrized tests (`test_text_that_is_not_json_is_json_syntax_never_a_crash[[[[…`, `test_F18_the_near_miss_distances[kkkk…`): pytest writes a parameter's value into the test id as it is, and on Windows the id goes into `PYTEST_CURRENT_TEST`, capped at 32,767 characters. Give every long parameter in lane/dashboards' backend and engine tests a short id of what it means, test bodies unchanged, collected counts equal before and after; bring lane/import's S1511 collection guard (`tests/node_id_guard.py`, refusing an id over 1,000 characters) here byte for byte, with its tests and wiring, so the merge into `next` is clean.
- Vertical design: none
- Implements: ENGINEERING.md (tests) as amended by S1511 (the long-parameter line, brought here with the guard)
- Capabilities: none (test tooling)
- Invariants touched: none (INV-24 unchanged: the guard reads test ids only)
- Kind: test tooling (runs in every backend and engine pytest run, locally and in CI)
- Risk class / lane: Low / light (tooling, gates; guards no real data)
- Acceptance tests: `backend/tests/test_node_id_guard.py` (new, from S1511: one id over the limit fails the run at collection in one process and under xdist, one at the limit runs, the conftest wires it), `engine/tests/test_node_id_guard.py` (new, the engine conftest wires it), `scripts/tests/test_node_id_guard.py` (new, both copies byte-equal); the five shortened ids run as before.
- Expected doc impact: `design/ENGINEERING.md` gains S1511's line on long parameters (the same words as lane/import's).
- Neighbours: (1) ways in: every backend and engine pytest run, with and without xdist; the fixme marker's inner run copies the backend conftest, so it copies the guard too (S1511's second commit); (2) shared: the conftests' `pytest_collection_modifyitems` (the backend's fixme hook keeps working); (3) silent: a suite whose ids all fit runs as before (the full suites are the test).
- Open questions: none. Not touched here: the Linux job's `tests/importing/test_ofx_hostile.py::test_the_linear_time_guard_fails_a_quadratic_pass` (next's own timing must-not-pass, fixed on next by S1043).

## Decisions
- The guard, its three test files, both conftest hunks, the fixme marker's copy line and the ENGINEERING.md line are taken from lane/import's S1511 (b1c5afa9, 596de0c2) unchanged; `node_id_guard.py` (both copies) and the test files are byte-identical to `origin/lane/import`'s, and the two conftests here had the same base text, so their hunks apply as they are (agent, 2026-12-27).
- `mirror/test_reader.py` and `ops/test_paging.py` had the same long parameters here as on lane/import before S1511 (the files are equal to S1511's base); they get S1511's ids word for word, so the merge sees the same change on both sides. The three other files S1511 changed for long ids do not exist on this lane (agent, 2026-12-27).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test: the node id guard (`tests/node_id_guard.py`, S1511's file unchanged) refuses an id over 1,000 characters at collection → `backend/tests/test_node_id_guard.py::test_an_id_one_character_over_the_limit_fails_the_run_before_any_test[one-process|xdist]` (exit 4, no test runs, no INTERNALERROR) and `test_an_id_at_the_limit_runs` (its edge); the wiring → `test_the_conftest_wires_the_guard` in both packages, which failed on the base before the conftest hunks (1 failed each, run unwired at the base with the new files only); the two copies → `scripts/tests/test_node_id_guard.py`. On the real suite: with the guard wired and before the three recipe ids were shortened, `pytest --collect-only` on the backend ended with exit 4 naming the three ids (100,086, 5,126 and 100,078 characters).
- Self-mutation: not required (test tooling; guards no ledger data, finance, real-data privacy or product security).
- Population: every collected id of both suites, from `pytest --collect-only -q` (the guard's own population, checked on every run from now on). Before: backend 12,703 ids, 5 over 1,000 characters (100,086 `recipes/test_parse.py`, 100,078 `recipes/test_shape.py`, 5,162 `mirror/test_reader.py`, 5,126 `recipes/test_references.py`, 4,181 `ops/test_paging.py`); engine 13,991, none over. After: backend 12,709 (the same tests, five renamed, plus S1511's 6 guard tests), engine 13,992 (plus 1); none over 1,000; the longest is 829 (`content/test_demo_pins.py`, readable, as S1511 noted). The sorted id lists differ only by the five renamed ids and the new guard tests.
- Byte-identity with lane/import: `node_id_guard.py` (both), the three guard test files and both conftests are byte-equal to `origin/lane/import`'s (`cmp`); `test_fixme_marker.py`'s copy line, `mirror/test_reader.py`, `ops/test_paging.py` and the ENGINEERING.md line are S1511's hunks applied with `git apply` (`git diff b1c5afa9^ 596de0c2`).

## Verifier
- Round 1, head c0599496: PASS, no findings (first pass blocked by the heavy gate under load; completed when the machine was quiet). The guard files are byte-identical to origin/lane/import; this lane's conftests only gain lines; the five renamed ids keep their values byte for byte (backend 12,703 → 12,709 collected, engine 13,991 → 13,992: the guard's tests only); no id over 1,000 characters at head (longest 829 backend, 612 engine); a planted 1,200-character id fails collection with exit 4 in both packages (an engine fixture param included).

## Landing (orchestrator)
- Tests and test tooling only. The Linux failure of the same CI run (BL-0521's must-not-pass) is fixed on next by S1043 and reaches this lane at its next merge of next.

## Retro
- One more lane met the Windows env-var cap a day after lane/import did: the guard belongs on next so every lane inherits it (it arrives with lane/import's merge).
