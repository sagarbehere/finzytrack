# S0213: Beancount 3.2.0 to 3.2.3 (M2 plan step 6d)

## Brief
**Status:** landed 2026-12-03 (hand-off 7cf98c1f and 537bfa43; verifier round 1 PASS WITH FINDINGS at 537bfa43, 0H/0M/4L, docs and wording only, no further round). Written at base 5fa5cc17 before any test or code (PROCESS.md §3 step 2), after `orient` on BL-0370, ADR-0004, `use_precise_interpolation` and the oracle environment. Input: the orchestrator's read-only draft brief (line numbers at 1c21fd0e, written from the 3.2.0 and 3.2.3 sdists and cp313 macOS arm64 wheels diffed as data). Every claim of the draft was checked again against the same downloads (`diff` with the `__copyright__` lines removed) and against the repository; what it got wrong is under "What the draft got wrong".

### The owner's answers this slice builds (quoted verbatim)
- ADR-0004 amendment (owner, 2026-12-02, in session, to the options "3.2.3, legacy on 3.2.0 (Recommended)" / "Move legacy too"): **"3.2.3, legacy on 3.2.0 (Recommended)"**. Option text: "Pin v0.4 at exactly 3.2.3; Python stays 3.13 until after v0.4.0; the legacy app and its oracle environment stay on 3.2.0. If any behaviour pinned by our tests turns out to differ, the slice stops and brings you options."
- D2 local run (owner, 2026-12-02, in session, to "Skip it (Recommended)" / "I'll run it"): **"Skip it (Recommended)"**. No `d2_local.py` run on copies of the owner's ledgers in this slice.
- BL-0370 itself (owner, 2026-12-02, in session, to "a small slice to move to 3.2.3 ... after S0212 and before step 7. Want me to add it to the plan?"): "Yes". Roadmap §1 step 6d.

### Goal
- The engine and `scripts/oracle` (v0.4's oracle environment, pinned to the app's version) run Beancount 3.2.3 on Python 3.13.16; every recorded behaviour is re-checked by the suites that pin it; each difference is recorded below.
- The one new Beancount behaviour that reaches the engine's own computation, the option `use_precise_interpolation`, is followed as Beancount follows it: the filled-in check's exact amount (`precision._exact` through `beancount_port.quantize_fill`) uses the finest tolerance when the option is on; the balance check (`check_transaction`) keeps the loosest.
- The legacy app (the legacy worktree's own environment, which `launch_legacy.py` runs) stays on 3.2.0; nothing in this slice touches it.

- **Vertical design:** none.
- **Implements:** BL-0370; roadmap §1 step 6d; ADR-0004 (amended here), ADR-0010 guardrail 2 (the replica's loader functions pinned by hash), ADR-0024 (Beancount is the oracle), ADR-0050 (14-day age rule), ADR-0054 decision 5 (licence lists).
- **Capabilities:** CAP-DATA-ENGINE-JOBS, CAP-DATA-MIRROR (`ledger_options` gains one row per ledger). No status change.
- **Rows:** BL-0370 (open → in-progress).
- **Invariants touched:** INV-02 (Beancount's numbers: the filled-leg replica follows the new option), INV-03 (parity with Beancount's loader: the options population grows by one and the parity corpus sets it), INV-19 (docs that name the pin), INV-21 (goldens' header only; a value change stops the slice).
- **Kind:** product code (shipped): an engine dependency and a one-line engine fix. **Review row:** "Other product code: engine, API": the verifier; a fresh round after any product fix. Not "New finance meaning or input": no number Beancount computes changes on a ledger without the new option, and with it we follow Beancount (ADR-0024); the fix only keeps our advice (the rounding warning) true.
- **Risk class / lane:** Medium / full (roadmap §1 step 6: "Full, engine").
- **The bytes it protects:** none (no write path). The outcome kept truthful: the rounding warning (no false "rounded" warning with a wrong exact amount on a ledger that sets the option).
- **Which real setup needs this, and can a policy forbid the rest?** Every user: the pin moves for all. The option fix serves a ledger that sets `use_precise_interpolation`; forbidding a Beancount option would contradict "support all Beancount features" and ADR-0024, so no policy option.
- **Has this mechanism or its family needed two or more fix rounds before?** The precision detector (S0098: 2 fix rounds; S0211: one round, tests and docs). The change here is one argument on one call, pinned by a test that compares with Beancount's own fill; no new detector logic.
- **Dependencies:** `beancount` 3.2.0 → **3.2.3** exactly (PyPI, cp313 wheels for the six platforms the locks list, uploaded 2026-05-05 at 23:08-23:09 UTC, 212 days before this brief, inside `exclude-newer = "14 days"`; sdist sha256 `f52c4d23…ee220f74`, macOS arm64 cp313 wheel `704ccb11…d0cf9cb8`, both checked against the downloads). Licence `GPL-2.0-only` (METADATA), unchanged; requirements unchanged (`click>=7.0`, `python-dateutil>=2.6.0`, `regex>=2022.9.13`), so each lock moves one package.

### What changed in Beancount, 3.2.0 to 3.2.3, and whether it reaches us (re-checked)
- **`loader._load`, `loader._parse_recursive`:** `loader.py` changes only docstrings (5 places), so the two functions are byte-identical; A1 checks the hashes on the installed 3.2.3. No re-mirror.
- **C parser and lexer:** `grammar.y`, `lexer.l`, `decimal.c`, `decimal.h`, `tokens.h` byte-identical; `parser.c` changes one line (`RELEASE_VERSION` → `BEANCOUNT_VERSION`, the module's `__version__`); `grammar.py`, `lexer.py`, `parser.py` docstrings only. The binary is rebuilt with other flex/bison builds, so the `(10/0) USD` stop is pinned by a run (A4), not by reading.
- **Numbers:** `number.py`, `amount.py`, `inventory.py` docstrings and one `type: ignore`. `position.py` gains one code line: a `Cost` whose number is missing but whose currency is a string now prints the currency (`to_string`); the engine never prints a position (the mirror's rows read fields).
- **`interpolate.infer_tolerances(..., mode="max")`:** new `mode`; with `"max"` the result equals 3.2.0's for every tolerance ≥ 0 (the old `-1024` sentinel only mattered below it). `booking_full._book`: with `use_precise_interpolation` TRUE the blank leg is filled with `mode="min"` tolerances; `__tolerances__` meta and the balance check stay `max`.
- **`parser/options.py`:** the new option (default `False`), and **one message text**: the deprecation of `allow_pipe_separator` now reads "Allowing pipe separator temporarily; ..." (was "temporary"). It reaches the mirror's `ledger_errors` rows of the parity case `options` (a `DeprecatedError`).
- **`DisplayContext.quantize`:** `prec = fractional + 12` (was `+ 9`); only the printer's `DisplayFormatter` calls it. The engine reads only `get_fractional`.
- **Plugins, `validation.py`, the `ops` modules a load runs** (`documents`, `pad`, `balance`, `basicops`, `lifetimes`): docstrings and argument names in docstrings only. `ops/find_prices.py` gains a function (`find_unpriced_currencies`, for `bean-price`), which nothing of ours calls. Outside the load: `bean-check --json`, `tools/treeify`'s pattern (verifier F2).
- **Printer:** tags and links spaced, a zero balance tolerance printed, a currency-only cost printed. Only the oracle harness prints (`semantic_diff.py`, `classify.py`), both sides with one version.
- **`scripts/example.py` (`bean-example`):** an entry on the end date is kept (`<=`), and `LiberalDate.convert` now returns the date. `parity.example_ledger` calls `write_example_file` with fixed dates, so the generated example (and its `EXAMPLE_PIN` hash) may change.

### What the draft got wrong (or left out)
1. "No message text changed in parser, booking, validation, ops or plugins": wrong. The `allow_pipe_separator` deprecation text changed (above); it shows in the mirror rows of `parity/options`.
2. "`ops/validation.py` unchanged": it changes four docstring lines (argument names), no code. Harmless, but the claim was not true as written.
3. "`amount.py`, `inventory.py`, `position.py` number code unchanged": `position.py` changes one rendering line (a currency-only `Cost`). No number code, and the engine does not render; the claim omitted it.
4. Left out: `engine/tests/ledger/test_parity_corpus.py:307` `len(BEANCOUNT_OPTIONS) == 28` must become 29, and `test_an_option_no_case_sets_is_found` lists every option only the options case sets, so it gains `use_precise_interpolation`.
5. Left out: `parity.EXAMPLE_PIN` (`test_the_example_generator_is_pinned`), which the example generator's change can move, and the mirror checksums of `parity/example*` with it.
6. Left out: `scripts/tests/test_check_licences.py` reads the real `licences.allow.toml` in two places: `:768` asserts version `3.2.0`, and `EngineWiring.BEANCOUNT` (`:824`) bundles beancount at the allowlist's version (the draft listed this file's 3.2.0 strings as fakes to leave). Both move with the allowlist; the second was found by the meta-tests at the first hand-off commit (5 failures), not by reading.
7. The draft's decision "Oracle environment moves with the engine" and the owner's option text "the legacy app and its oracle environment stay on 3.2.0" read differently at first sight. Decided below (D1).

### Decisions (agent; the verifier may challenge them)
- **D1. Which "oracle environment" stays on 3.2.0.** Confirmed by the owner (2026-12-03, in session, to "Confirming your ADR-0004 answer "3.2.3, legacy on 3.2.0": we read "its oracle environment" as the legacy app's own environment, which stays on 3.2.0. v0.4's own oracle scripts (scripts/oracle ...) move to 3.2.3 with the engine; a test requires the two to match. Is that what you meant?"): **"Yes, as read (Recommended)"**. The owner's words keep "the legacy app and its oracle environment" on 3.2.0. The legacy app's environment is the legacy worktree's own `venv` (`launch_legacy.py` runs `venv/bin/python`); this slice never touches it (INV-24). `scripts/oracle` is v0.4's oracle environment: its `pyproject.toml` says "Beancount is pinned to the app's version (ADR-0004) so the harness parses exactly as the new app will", and the engine's `test_vectors.py:88` requires `vectors.json`'s Beancount to equal the engine's. Keeping `scripts/oracle` on 3.2.0 would fail that test and check the write corpus with a Beancount the app does not run. So `scripts/oracle` moves with the engine; the legacy app's environment stays. Raised to the orchestrator in the hand-off report for confirmation with the owner, since the words can be read the other way.
- **D2. Follow the new option** (ADR-0024; owner preference "support all Beancount features"): `quantize_fill` passes `mode="min"` when `options["use_precise_interpolation"]` is true; `check_transaction` stays `max`. No escalation: Beancount's numbers are loaded either way; the fix keeps our advice true.
- **D3. Python stays 3.13.16** (owner's answer). ADR-0004's move to 3.14 stays after v0.4.0.
- **D4. Not 3.2.1 or 3.2.2:** they fill blank legs with the finer tolerance by default, which would change filled-in amounts of existing ledgers.
- **D5. Pin the `(10/0) USD` stop with a test** (A4), so a later upgrade that fixes or changes it shows up and the S0210 text can be revisited (BL-0236). If 3.2.3 no longer stops, the slice stops and the orchestrator brings it to the owner.
- **D6. Wording of docs that name the pin:** where a sentence is about the current version it says "the pinned Beancount (ADR-0004)" or 3.2.3; where it records a past check (journals, ADR context, recordings such as `fava_insert_vectors.json`, ADR-0031/0054/0059) it keeps 3.2.0. Fakes that only carry a version string (`test_health_route.py`, `mirror/support.py`, `test_engine_client.py`'s canned replies, `smoke.rs`, `test_build_sidecar.py`, `test_check_licences.py`'s synthetic cases, `test_contracts.py:234`'s planted text) stay: they claim nothing about the pin.

### Neighbours (IMP-0100)
**After an internal error.** (1) Ways in: the C parser's stop on `(10/0) USD` (A4); a raising load (`test_load_failure.py`, unchanged, rerun); a plugin's `sys.exit()` (unchanged code). (2) Shared: `quantize_fill` is called by `precision._exact` and `filled_amount` only; `check_transaction` (the balance check, `grammar`) must keep `max` (A2b). The deprecation text is shared by every ledger with `allow_pipe_separator` (Beancount's text; we show it as Beancount words it). (3) Silent: no new text of ours; `ledger_errors` changes only where Beancount's own message changed.
**Stale or racing.** Nothing new: no new read, wait or thread. The fingerprint's disk-read inventory (S0051: loader, `ops`, built-in plugins) is unchanged, since those modules change docstrings only.
**Keyboard only.** No screen change.

### Acceptance tests (each fails on base 5fa5cc17 unless tagged `@regression-guard`)
- **A1** `engine/tests/ledger/test_overlay.py::test_the_mirrored_loader_functions_are_unchanged`: version 3.2.3, hashes unchanged (fails on base by the version; the hashes are the guard).
- **A2a** `engine/tests/ledger/test_precision.py::test_a_ledger_with_precise_interpolation_gets_no_false_rounding_warning`: the option on, a transaction whose sum needs 28 digits and whose legs mix precisions; Beancount fills to the finer tolerance, `filled_amount` gives exactly that number, no warning. Fails on base ("Invalid option", the coarser fill) and on 3.2.3 without the fix (a false warning).
- **A2b** `test_precision.py::test_the_balance_check_keeps_the_loosest_tolerance_with_precise_interpolation` (`@regression-guard`): with the option on, a transaction inside the loosest tolerance and outside the finest: Beancount reports no error and `check_transaction` says balanced.
- **A3** `engine/tests/ledger/test_parity_corpus.py`: the options population is 29; `corpora/ledgers/parity/options/main.beancount` sets `use_precise_interpolation`; the case's error counts unchanged; `test_an_option_no_case_sets_is_found` lists it.
- **A4** `engine/tests/ledger/test_load_failure.py::test_beancounts_parser_still_stops_the_process_on_a_division_by_zero` (`@regression-guard`): a fresh `python -I` process parses `(10/0) USD` with the pinned Beancount and ends by a signal, with no Python traceback.
- **A5** the pins: `test_protocol.py`, backend's `test_engine_client.py:208`, `test_engine_packaged.py`, `test_main.py`, `test_selfcheck.py`, `scripts/oracle/vectors.py` and `inv21.py` with their tests, `test_check_licences.py:768`, `test_hook_pins.py` (the hook comments).
- **A6** unchanged and green: the engine suite, `scripts/check_write_corpus.py`, the oracle tests in 3.2.3 (write corpus, INV-21 goldens, domain vectors, demo generator), `check_generated.py`, `check_licences.py`.
- **Golden changes** (each with a line under "Golden changes"): `mirror-checksums.json`, `vectors.json` and both INV-21 `goldens.json` (header only; any value change stops the slice), `parity.EXAMPLE_PIN` if it moves, `THIRD_PARTY_NOTICES`, the contract schema's handshake example.
- **Not in the slice:** `d2_local.py` on copies of the owner's ledgers (owner: "Skip it (Recommended)").

### Expected doc impact
- ADR-0004: a dated amendment with the owner's words; index row in `design/decisions/README.md`.
- `design/ARCHITECTURE.md` §10 rows and the tree line; `engine/CLAUDE.md`; `engine/typings/` (README, stub headers, `interpolate.pyi` gains `mode`); the docstrings and spec lines that state the current pin (D6); `design/specs/mirror/README.md` "Exact numbers": a ledger with `use_precise_interpolation` is judged with Beancount's finer fill; `design/specs/engine-jobs.md` row of the open's engine stop (3.2.3 pinned by A4).
- `.githooks/pre-push` comments and their pinned copy.
- `design/backlog.md` BL-0370 in-progress (done at landing); roadmap step 6d at landing. No user docs (none name the version).

### Open questions
- None for the inbox. D1's reading goes to the orchestrator with the hand-off.

## Decisions (during the build)
- D7. The option goes into the parity case `options` at line 17 (after the other parser options), not at the file's end: options belong at the top of a ledger. Its cost is a one-line shift of every later line number in that case's mirror rows; the review below separates the shift from real changes (agent).
- D8. `infer_tolerances`' stub takes `mode: Literal["max", "min"]`, narrower than the source's untyped `"max"` default: a typo is a type error, and Beancount asserts the same two values (agent).
- Privacy-scan workaround (PROCESS.md §8: the rules are frozen, each workaround is one line): the pre-commit scan read the brief's upload time and date (`… 23:08-23:09 UTC: 212 days old on <date>`) as a 10-character account number (`20…3`); the sentence now says "212 days before this brief" (a false positive of the account-number rule on dates).
- D9. The vectors' `about` text for AVERAGE now says "Beancount (3.2.0, 3.2.3)": a description field, regenerated, no computed value (agent).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- **Checks that accept, tag or refuse, each with its must-not-pass test:**
  - `beancount_port.quantize_fill` (feeds `precision.filled_in`, which tags a filled-in leg as rounded): with the option on, no false warning and `filled_amount` equals Beancount's fill: `test_precision.py::test_a_ledger_with_precise_interpolation_gets_no_false_rounding_warning`; with the option off, unchanged: `test_the_fill_the_check_reproduces_is_beancounts_own` and the existing warn/no-warn cases.
  - `beancount_port.check_transaction` (the balance check) keeps `max`: `test_the_balance_check_keeps_the_loosest_tolerance_with_precise_interpolation`.
  - The overlay pin (`test_the_mirrored_loader_functions_are_unchanged`): version and hashes.
  - The pin checks of the oracle (`vectors.check`: `cases.toml`, `vectors.json` and the environment against `PINNED`; `inv21.check`: the goldens' header against `BEANCOUNT`): their must-not-pass tests in `test_domain_vectors.py` now use 3.2.0 as the other version.
  - The `(10/0) USD` stop: `test_load_failure.py::test_beancounts_parser_still_stops_the_process_on_a_division_by_zero` (`@regression-guard`; passes on base and on 3.2.3).
- **Self-mutation** (`scripts/mutants.py`, plan `s0213/mutants.toml` in the session scratchpad; the copy runs the checkout's `engine/.venv` with `PYTHONPATH=src` after asserting `ledger_engine` is imported from the copy; command: `test_precision.py`, `test_vectors.py`): 5 tried, 5 killed, 0 survived (mode always max, always min, inverted, `mode` dropped at the call, the balance check made to follow the option).
- **Tests on base:** A1, A2a, A3 and the version asserts fail on base 5fa5cc17 with 3.2.0 installed (run before the lock moved: "assert '3.2.0' == '3.2.3'", "assert 28 == 29", "Invalid option: 'use_precise_interpolation'"); A2a also fails on 3.2.3 before the fix (`filled_amount` gave `-…45.68`, Beancount `-…45.675`); A2b and A4 pass on base (regression guards).
- **Population (the Beancount 3.2.3 source, compared with 3.2.0 as data):** every non-test `.py`, C, header, grammar and lexer file under `beancount/` in the two sdists, `diff` with `__copyright__` lines removed: 47 files differ; by reading each diff, code changed only in `interpolate.py` (`mode`), `booking_full.py` (the option), `options.py` (the option and one message text), `position.py` (one rendering line), `display_context.py` (`+12`), `printer.py`, `scripts/example.py`, `scripts/check.py` (`--json`), `ops/find_prices.py`, `parser.c` (one macro), `tools/treeify.py`; the rest are docstrings. **The S0051 disk-read inventory** (the loader, `ops`, the built-in plugins, `utils/encryption.py`): no code line changed in any of them, so `fingerprint.observe` needs no new question. **Stub re-read:** the 10 stubbed modules' function signatures compared by syntax tree: only `infer_tolerances` changed. **Error classes:** 32 in both versions, the same names (`test_intent_table.py`'s list holds). **Options:** 28 → 29 (`test_parity_corpus.py`).

## Verifier
- Round 1, head 537bfa43: PASS WITH FINDINGS, 0H/0M/4L. The pin, the locks, the loader hashes, the `(10/0) USD` guard and the precise-interpolation fix hold; no golden value moved. Docs and wording only, so no further round (PROCESS.md §3 step 7).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | d | Four spec lines still stated 3.2.0 as current (`kernel/vectors.md:6`, `mirror/surface.toml:546` and its generated `surface.md`, `engine-jobs.md:299`). Reworded to 3.2.3 or to "3.2.0 and 3.2.3" where the fact holds for both; `surface.md` regenerated. |
| F2 | Low | d | The ADR-0004 amendment's "Two texts differ" overclaimed, and the brief's "ops/* docstrings only" was wrong (`find_prices` gains a function). The amendment now lists every change outside the load and says none is used by the engine or `scripts/oracle` beyond Beancount's message and the harness's printer; the brief is corrected. |
| F3 | Low | e | D1's reading of "its oracle environment" needed the owner's word. The owner confirmed it (2026-12-03, in session): "Yes, as read (Recommended)", now quoted in D1 and in the ADR-0004 amendment. |
| F4 | Low | d | A2a's docstring called the rounding steps 0.001 and 0.01 "tolerance". It now names the tolerances (0.0005, 0.005) and the steps they round to, as A2b does. |

## Golden changes
- `corpora/ledgers/mirror-checksums.json`: `ledger_options` of 46 of 52 cases gains exactly one row (`["use_precise_interpolation", "false"]`, or `"true"` in `parity/options`), checked with `--rows` on two cases on a scratch copy of the base tree with 3.2.0 and on the head; the 6 other cases are encrypted refusals with no tables. `parity/options`: `postings`, `accounts`, `notes`, `ledger_errors` compared base against head with every line number after line 16 moved back by one (the added option line): identical, except the `DeprecatedError` text "Allowing pipe separator temporary; …" → "temporarily; …" (Beancount's own reworded message). No other table of any case changed. Why: the new option and Beancount's text, nothing of ours.
- `corpora/vectors/vectors.json`: the header `"beancount"` 3.2.0 → 3.2.3 and D9's `about` text; every computed value the same (regenerated in 3.2.3).
- `corpora/ledgers/inv21/goldens.json`, `corpora/workspaces/legacy/goldens.json`: the header `"beancount"` only; every value the same (regenerated in 3.2.3 from the `v0.2.2` tag's functions).
- `contracts/engine-protocol.schema.json`: the handshake example's `beancount_version`.
- `THIRD_PARTY_NOTICES`: `beancount 3.2.3  GPL-2.0-only`.
- `parity.EXAMPLE_PIN`: unchanged (the generated example ledger is the same text with the fixed dates; `test_the_example_generator_is_pinned` green on 3.2.3).

## Retro
- Build about 150 min, fix about 20 min, 1 verifier round, findings 0H/0M/4L. Cheaper gate: grepping the old version over `design/specs/` and the tests that read the committed allowlist, and judging each hit as "current fact or history" instead of dismissing the specs as history, would have caught F1 and the 5 meta-test failures at 7cf98c1f before the hand-off. Process checks: meta-tests 1 catch / 0 false positive (EngineWiring at the allowlist's version); privacy scan 0 catch / 1 false positive (an upload time read as an account number, recorded above); generated-file guard 0 catch / 1 false positive (a redirect into `surface.md`; the generator's own write mode is the way); invariants, capabilities, generated, push gate 0 / 0.
- Daily batch: Beancount 3.2.3 is pinned in v0.4 (legacy stays on 3.2.0); the `(10/0) USD` crash is unchanged and now pinned by a test.
