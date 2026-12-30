# S2506: the recipe tests' timing children get their text as UTF-8 bytes (CI `backend-windows (rest)` red since S2503)

## Brief
- Policy question (PROCESS.md §3.1): none: a test-harness defect, no product mechanism and no write outcome. The fix removes an inference (the locale's encoding as the pipe's encoding) and states the fact instead (UTF-8 bytes both sides).
- Goal: CI's `backend-windows (rest)` job is red since S2503 landed (CI runs at `6001a725` and at `7e03af29`, the latter twice): five shapes of `tests/recipes/test_parse.py::test_V1_F1_a_hostile_text_at_the_cap_takes_about_as_long_as_a_plain_one` read `assert inf <= 20 * base` (the hostile child stopped at its limit). Diagnose and fix the real cause; never raise the bound or skip on Windows.
- Vertical design: none.
- Implements: B-core B.3's linear-scan tests (S2500 V1-F1, S2503 V1) as written; no ADR.
- Capabilities: CAP-DASH-VALIDATION (its tests only).
- Invariants touched: none in product code; the owner's rule that no fixed budget or Windows skip makes a test green.
- Kind and weight: test harness (CI on every push); Light.
- Write path: none.
- Dependencies added: none.
- Boards: none (no screen).
- Acceptance tests: new `test_S2506_a_timing_child_gets_every_character_under_a_code_page_locale`; the ten shapes of the existing V1-F1 test, unchanged in bound.
- Expected doc impact: this journal; roadmap's lane row.
- Neighbours: every test that pipes text to a child (inventory below).
- Open questions: none.

## Diagnosis (evidence)
- **Cause, certain from the job log** (the warnings summary of the run at `7e03af29`): for each failing shape, `PytestUnhandledThreadExceptionWarning: Exception in thread (_writerthread)` … `subprocess.py, line 1157, in _stdin_write` … `encodings\cp1252.py` … `UnicodeEncodeError: 'charmap' codec can't encode character '\u2191'`. `_seconds` ran the child with `input=text, text=True`: the parent's pipe encodes with the locale's code page, cp1252 on the Windows runner. On Windows, `communicate` writes stdin in a separate thread; the encode error killed that thread, stdin was never closed, the child waited on `sys.stdin.read()` until `3 * wall + 21 * base`, and `TimeoutExpired` was read as "forever".
- **Why exactly these five**: they build on `month()` (`tests/recipes/support.py`), whose KPI widget has `"icon": "↑"` (U+2191, not in cp1252), written by `text_of` with `ensure_ascii=False`. Measured here (`hostile` texts at the cap, in-process): the five failing texts each hold one non-ASCII character; the five passing ones hold none (`_braces`, `_open_tokens`, `_long_key` do not use `month()`; `_near_theme_token_in_options` and `_spaced_colour` replace the KPI visualization, icon included). The check itself is linear: every shape here takes 1.0-2.9 times the plain text's time.
- **Same cause off Windows**: under an ASCII locale on POSIX (`LANG=C LC_ALL=C PYTHONUTF8=0 PYTHONCOERCECLOCALE=0`) the base harness fails at once with `UnicodeEncodeError: 'ascii' codec can't encode character '\u2191'` (POSIX encodes before the write, in the caller's thread, so it raises instead of hanging). Run as old code: base `backend/tests` exported from `1bc8c86a` into the scratchpad, `PYTHONPATH` at it; `test_parse.__file__` in that tree, `app.__file__` this checkout's `backend/src` (no source changed in this slice).
- Not the cause: argv length (the text goes on stdin), newline translation (the child's text layer reads `\r\n` back as `\n`), a slow check path.

## Decisions
- One harness, `tests/recipes/support.py::run_child`: the text goes as UTF-8 bytes, the child reads `sys.stdin.buffer.read().decode("utf-8")`; a failing child fails the test with its stderr's tail. `_seconds`, `_measured` (test_parse) and `_run` (test_bounds) use it (agent). Bytes rather than `encoding="utf-8"` on both sides: one stated encoding, no text layer between, as `app.mcp.bridge` already does for its stdin (agent).
- The V1-F1 assertion now says which failure it was: "stopped at its limit of N s" or "took N s", with the plain child's times, so a harness fault is not read as a slow scan again (agent; the brief's diagnostic).
- Not done: turning `PytestUnhandledThreadExceptionWarning` into an error suite-wide would have shown this at once, but it is a suite-wide policy beyond this slice (agent).

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test: the harness carries every character → `test_S2506_a_timing_child_gets_every_character_under_a_code_page_locale` (its parent interpreter runs under an ASCII locale on POSIX, the runner's cp1252 on Windows; it asserts that locale is not UTF-8, that the text holds U+2191, that `_measured`'s child counts the same issues as an in-process check, and that `_seconds` is finite). On the base harness the same calls fail with `UnicodeEncodeError` (evidence above).
- Self-mutation: not run; test-harness only (no check guarding ledger data, finance, real-data privacy or product security). The mutant that matters, `run_child` back to `text=True`, is the base run above.
- Population: tests that pipe text to a child process (`grep input=` with `text=True` in `backend/tests`): 6 sites. 3 carry recipe text that may be non-ASCII: fixed (`test_parse._seconds`, `test_parse._measured`, `test_bounds._run`). 3 send `json.dumps` with its default `ensure_ascii=True`, ASCII by construction: left (`tests/test_g1_runner.py`, two in `tests/platform/test_windows_paths.py`). Product code under `app/recipes`, `app/workspaces` and `app/mirror/prepare_apart.py` opens no text-mode pipe (`prepare_apart` writes `.encode("ascii")` of ASCII JSON).
- Windows: cannot be run here; the cause is read from the job log's own traceback, and the fix removes the text layer that raised. CI on the orchestrator's push confirms.

## Verifier
- Round 1, head 2fbbc697: PASS WITH FINDINGS (0 High, 0 Medium, 2 Low). Recorded from the archive's session 12 handover, which keeps the verdict and the two findings and not the report; the IDs are given here.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| L1 | Low | c | `test_bounds.py`'s child decodes its stdin itself, and no test runs that line under another locale: dropped, since it reads bytes and names UTF-8, so no locale reaches it. |
| L2 | Low | d | The hand-off counted 5 sites that pipe text to a child; there are 6 (two in `test_windows_paths.py`). Corrected. |

## Retro
- 1 verifier round, findings 0H/0M/2L. Build and fix times are not in the archive.
