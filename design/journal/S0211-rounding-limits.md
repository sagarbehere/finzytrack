# S0211: the rounding warnings' limits, the `@@` prefilter and the include filter (M2 plan step 6b)

## Brief
**Status:** landed 2026-12-02 (hand-off 94c90763; verifier round 1 PASS WITH FINDINGS, 0H/0M/4L, tests and docs only, no further round). Written at base 64fd0c74 before any test or code (PROCESS.md §3 step 2), after `orient` on BL-0239, BL-0240, `precision`, `real_load` and "Exact numbers". Input: the orchestrator's read-only draft brief (line numbers at 5d6e2477); what it got wrong is listed under "The draft, checked" below.

### The owner's answers this slice builds (quoted verbatim)
- BL-0239 and BL-0240 (owner, 2026-12-02, in session, to the options "State as limits (Recommended)" / "Limits + two small fixes" / "Fix every gap"; recorded on both rows): **"Limits + two small fixes"**. So: each detector gap becomes a stated limit in the mirror README; the missing multi-file/glob refusal test is added; BL-0240 F3's `@@` prefilter; BL-0240 F1's include filter.
- The include filter (owner, 2026-12-02, in session, to the options "(a) build as drafted / (b) the one-line variant / (c) state it as a limit only", after the orchestrator disclosed that the `parsed` list's family (S0149) had three fix rounds): **"Let's go with (a)."** So: on a load that returns, `parsed` is cut to the outer parse's include list, taken before any plugin runs; a load that raises keeps `parsed` as today (S0149's cloud cause and S0098's second look unchanged).

### Goal
- Every gap of the rounding-warning detector is a stated limit in `design/specs/mirror/README.md` "Exact numbers".
- F3: a line is lexed for a candidate only when its raw bytes can hold the number asked for, so an `@@`-heavy ledger lexes almost no line. No warning changes.
- F1: on a load that returns, the rebuild's warnings read only the ledger's include closure as Beancount's outer parse recorded it, never a file a plugin's own `loader.load_file` parsed. The rebuild's warnings then equal the open's.
- The multi-file/glob refusal test BL-0240 names.
- No number, no outcome and no message text changes on any ledger without a plugin's nested load.

- **Vertical design:** none (M2 robustness rows).
- **Implements:** the answered inbox `design/inbox/answered/20261110-numbers-beyond-28-digits-divisions.md` (option 3, "Follow Beancount": the warnings are advice); ADR-0067 (integrity blocks, accounting advises); ADR-0024 (Beancount is the oracle); ADR-0004 (Beancount 3.2.0 pinned: the filter wraps the private `loader._parse_recursive`, as `real_load` already calls the private `loader._load`, BL-0118); ADR-0015 (the mirror is a rebuildable cache). Specs: mirror README "Exact numbers"; engine-jobs §6.7 (the rebuild's warnings).
- **Capabilities:** CAP-DATA-MIRROR (the warnings in `ledger_errors`), CAP-DATA-ENGINE-JOBS (the rebuild). No status change.
- **Rows:** BL-0239, BL-0240 (open → in-progress). One mechanism (the detector's inputs), not batched with anything else (IMP-0072: the family has fix-round history).
- **Invariants touched:** INV-02 (Beancount's numbers: no load runs in another context; `test_the_fill_the_check_reproduces_is_beancounts_own` stays green), INV-05 (the mirror is a rebuildable cache), INV-22 (a fault refuses, never writes: every refusal path keeps today's `parsed`).
- **Kind:** product code (shipped), engine. **Review row:** "Other product code: engine, API": the verifier, a fresh round after any product fix. Not "New finance meaning or input": no number Beancount loads changes, no message text changes, only which candidate lines are lexed (exact by construction) and which files a returning rebuild reads for its warnings.
- **Risk class / lane:** Medium / full (roadmap §1 step 6).
- **The bytes it protects:** none (no write path; advisory). The outcome kept truthful: the advice; no false warning on a file the ledger never includes, no warning lost. EP-30's policy question went to the owner first (answers above).
- **Which real setup needs this, and can a policy forbid the rest?** F3: common (BL-0240's 54k demo: 18k lines of `@@` buys with a blank cash leg; the warnings were 27% of the load). F1: rare (a plugin that calls `beancount.loader.load_file` on another ledger). The policy option ("state as limits") went to the owner; the owner chose the two fixes.
- **Has this mechanism or its family needed two or more fix rounds before?** Yes. S0098 (the detector and the load refusal): 2 fix rounds, 3 verifier rounds plus the data-safety and finance red teams; these rows are its round 2 and 3 leftovers. S0149 (the rebuild's `parsed` list, which names a cloud-only file): 3 fix rounds and a tests-and-docs round 4; IMP-0078 came from its round 3. Hence the owner's question on the include filter before coding, and the filter touches `parsed` only on a load that returns.
- **Dependencies:** none added.

### The limits, as the README will state them (each reproduced at base 64fd0c74, scratch scripts, Beancount 3.2.0)
After "...is cut at 28 digits by every tool and is not warned.", a paragraph "Limits of the warnings" (advice only; the numbers are Beancount's either way):
- unwarned: a `pad` amount; a balance assertion's sum; an expression whose result has all 28 digits (already in `precision`'s docstring);
- unwarned (BL-0239 F4): the sale's filled-in leg when a lot bought at a per-unit cost written with 28 digits is sold with `{}`. Reproduced: `9 TOK {1.234567890123456789012345678 USD}` with a blank leg, then `-9 TOK {}` with a blank leg: the buy warns (`-11.11111101111111110111111110 USD`, exactly `-11.111111011111111101111111102`), the sale fills `11.11111101111111110111111110 USD` with no warning; written `{1.234… USD}` on the sale, it warns;
- unwarned (BL-0239 M3, which the draft had from the code only): a negative number written with trailing zeros past 28 digits loses one trailing zero (Beancount negates it in 28 digits; same value, one decimal fewer), so Beancount infers a coarser tolerance for its currency and a leg it fills in that currency is quantized to it. Reproduced: `-1.0000000000000000000000000000 X`, `0.0000000000000000000000000005 X` and a blank leg: Beancount fills `1.000000000000000000000000000 X`; from the numbers as written the fill is `0.9999999999999999999999999995 X`; no warning. The positive mirror image fills `-0.9999999999999999999999999995` exactly. Cause: `_as_written` (`precision.py:232`) compares values (`written == number`), so the scale the cut lost is never put back;
- false (BL-0239 L1): "The exact amount has more than 64 significant digits" on a filled-in leg Beancount did not round, when another currency's postings in the same transaction sum to more than 64 digits (`fill_weight` sums every currency's residual under `_SUM`'s `Inexact` trap). Reproduced: EUR legs of `1E+40` and `-1E-27` beside `1.5 USD` and a blank USD leg: Beancount fills `-1.5 USD` (exact) and the leg warns "more than 64";
- false (BL-0240 F2): "Number longer than 28 digits" on a line inside a string that spans lines (a narration of several lines) holding a run of more than 28 digits that is no number: each line is lexed alone. Reproduced: the narration's second line `12345678901234567890123456789012 not a number` warns.

BL-0239 L2 is not a detector gap (a plugin's import-time change to the decimal context runs once per process, so "as in bean-check" holds for the first load in a process; the sidecar retires an engine after every job that ran user code, so every product load is a first one: `preview.py:31`, `rebuild.py:8`, `opening.py:9`). Two docstrings say it: `beancount_port.beancount_context` and `test_a_plugin_that_changes_the_context_changes_only_its_own_load`.

### The two fixes
**F3, the prefilter** (`precision.Lexed.as_written`): before lexing the line `meta` names, its raw bytes are scanned once (cached per file and line) for the longest run of digits, separators and points, counted in digits; when it is shorter than `_significant(target)`, the answer is None with no lexing. Exact: a value-equal written number has at least `_significant(target)` digits in one run, and a written number Beancount's 28-digit `plus` turns into `target` without being equal has more than 28 digits (≥ `_significant(target)`); the lexer's NUMBER token is a substring of such a run. The threshold is the target's significant digits, not a fixed 28: a 28-digit number with trailing zeros (`1.000000000000000000000000000`, a quotient Beancount cut) is matched today by a `1` written on its line. Both callers go through it (the cut-quotient test in `filled_in` and `_as_written`); `written` keeps its own per-file prefilter (`long_lines`).

**F1, the include filter** (`beancount_port._recording`, used by `real_load`): the same module-attribute swap as today's `parse_file` record, now also on `loader._parse_recursive`; the first call's returned `options_map["include"]` (Beancount's `sorted(filenames_seen)`, taken before `run_transformations`, so before any plugin runs) is kept. On a load that returns, `parsed` is cut to the files in that list (parse order kept, each once). On a load that raises, the cut never runs: `parsed` is every `parse_file` call, as today. Both swaps restored in `finally`. Callers: the rebuild reads `parsed` on success only for `ports.warnings` (`rebuild.py:294`); its failure paths (`:256`, `:265`, `:272`) see today's list. `Ports.load`'s signature is unchanged; `create` calls `real_load` without `parsed` (no swap).

### Decisions (agent; the verifier may challenge them)
- **The cut keeps the parse order of `parsed` and filters by the outer include list** rather than replacing `parsed` with that sorted list: `test_the_real_load_reports_the_files_it_parsed` pins the order and stays as is, and the authority on which files are the closure is Beancount's own list.
- **The refusal path keeps the full list** (the owner's (a)): a refused load whose plugin loaded another ledger still takes one extra `moved` try, which converges. Stated as a limit in engine-jobs §6.7 and pinned by a test.
- **The prefilter's threshold is `_significant(target)`, not 28** (exactness, above).
- The rejected one-line variant (intersect `parsed` with the final `options["include"]` in `of_disk`) is the owner's option (b), not taken: a plugin that removes or replaces entries of `options["include"]` would drop real warnings, and one that appends its nested ledger's path would still be warned on.

### Neighbours (IMP-0100)
**After an internal error**
1. Ways in:
   - The load raises during the parse (an `OSError`, the offline C parser's `SystemError`, a decimal failure, `EncryptedFileMet`): no closure taken, `parsed` is every call. Test: `test_a_load_that_raises_still_reports_every_file_it_parsed` (new, `@regression-guard`); S0149's `test_cloud_unavailable.py::test_the_file_whose_read_failed_is_named_the_last_one_the_load_opened` and `::test_the_rebuild_tells_a_cloud_only_file_at_its_warnings_read` unchanged.
   - Beancount's checks raise after a plugin's nested `load_file` (a plugin's `document` entry its checks cannot read): `parsed` holds the nested file, the second look widens by it, as today. Test: `test_a_refusal_after_a_plugins_own_load_takes_one_moved_try_then_is_refused` (new, `@regression-guard`, pins the stated limit).
   - Both swaps restored after a load that returns and after one that raises; a nested load goes through the same swaps and does not replace the closure. Test: `test_the_loaders_parse_is_restored_after_every_load` (new, `@regression-guard`).
   - `of_disk` meets a closure file it cannot read or that is gone: still a moved disk (`test_a_file_gone_or_unreadable_right_after_the_load_is_a_moved_disk`).
2. Shared:
   - `real_load` with `parsed` is called only by the rebuild (`create` passes none), so the overlay's open, preview and copy are untouched by F1.
   - `Lexed` is shared by the overlay (open, copy, preview: `overlay.py:197`) and the rebuild (`of_disk`): F3 changes both alike; `warned()` in `test_precision.py` compares the two on every case.
   - No new wait, pool or thread. The engine runs one job at a time on one thread (why the module swaps are safe, as for `_never_decrypt`); a stop or a switch ends the engine as before.
3. Silent: no new text; the error count unchanged; `ledger_errors` byte-identical for every ledger without a plugin's nested load (`check_generated.py`: `corpora/ledgers/mirror-checksums.json`).

**Stale or racing**
1. Ways in:
   - An unchanged refusal on a ledger of several files, or with a glob include, answers `refused` on the first try. Test: `test_an_unchanged_refusal_on_a_ledger_of_several_files_or_a_glob_is_refused_not_moved` (new, `@regression-guard`; BL-0240's test gap).
   - A closure file changed between the load and the warnings' read: moved (existing test above).
   - A plugin's nested ledger deleted after a successful load: `loaded` before and after the fix (`of_disk` skips a path that is no regular file; the draft's claim that base answers `moved` is wrong). Not a new test.
2. Shared: the sidecar's three tries (engine-jobs §7) unchanged.
3. Silent: a successful rebuild with a plugin's nested load answers `loaded` on the first try (the set never observes the nested file), pinned in the new plugin test.

**Keyboard only:** no screen, text or focus change; the warnings reach the band's load-errors notice and its dialog (S0207) with the same words. Nothing new to test.

### Acceptance tests (each fails on base 64fd0c74 unless tagged `@regression-guard`)
- `engine/tests/ledger/test_rebuild.py`:
  - `test_a_ledger_a_plugin_loads_gives_no_warning_and_the_open_agrees`: a plugin calls `beancount.loader.load_file` on `other.bean` (a 29-digit number, not included); the included `inc.bean` has a long number too. The rebuild loads on the first try; its `ledger_errors` warnings are the included file's only, equal to `overlay.load`'s. Fails on base (base warns on `other.bean`).
  - `test_the_real_load_reports_its_include_closure_not_a_plugins_own_load`. Fails on base.
  - `test_a_load_that_raises_still_reports_every_file_it_parsed` (`@regression-guard`).
  - `test_the_loaders_parse_is_restored_after_every_load` (`@regression-guard`).
  - `test_an_unchanged_refusal_on_a_ledger_of_several_files_or_a_glob_is_refused_not_moved`, cases "several files" and "a glob" (`@regression-guard`).
  - `test_a_refusal_after_a_plugins_own_load_takes_one_moved_try_then_is_refused` (`@regression-guard`).
- `engine/tests/ledger/test_precision.py`:
  - `test_only_the_lines_needed_are_lexed`: the count goes from `300 + 1` to `1` (only the comment's line). Fails on base. A golden change: the old count encoded the missing prefilter.
  - `test_the_prefilter_never_changes_what_a_line_is_read_as` (`@regression-guard`): population below; `Lexed.as_written` against a reference that lexes the line with no prefilter.
- Unchanged and green: all of `test_precision.py`, `test_rebuild.py`, `test_cloud_unavailable.py`, `check_generated.py`.

### Expected doc impact
- `design/specs/mirror/README.md` "Exact numbers": the limits paragraph.
- `design/specs/engine-jobs.md` §6.7: "the files Beancount's loader parsed as ledger text" becomes the include closure of the outer parse on a load that returns (S0211); the stated limit on a refused load whose plugin loaded another ledger.
- Docstrings: `precision` (module limits point to the README; `Lexed`; `as_written`; `of_disk`), `beancount_port` (`_recording`, `real_load`, `beancount_context`), the L2 test docstring.
- `design/backlog.md` BL-0239, BL-0240 in-progress (done at landing); `design/specs/roadmap.md` step 6b at landing; `design/capabilities.toml` CAP-DATA-MIRROR `v04_note` one clause, map regenerated.
- No ADR, schema, OpenAPI or generated-text change; no user docs now (BL-0186).

### Open questions
None for the owner: both answers are above.

### The draft, checked (what it got wrong)
- Line numbers in `beancount_port.py` moved with S0210: `beancount_context` is :356-362 (draft :326-331), `_recording` :516-534 (draft :485-503), `real_load` :537-547 (draft :506-515), `fill_weight` :630-638 (draft :599-607). In `precision.py`: the cut-quotient test is :262-266 (draft :261-265), `_as_written`'s `written == number` is :232 (draft :231), `of_disk` :298-315 (draft :297-305). The rest checked as cited (`precision.py:30-31`, :55-56, :58, :88-93, :135-150, :146; `rebuild.py:89`, :256, :265, :272, :294; `overlay.py:197`; `loader.py:524`; `test_precision.py:90-91`; the two S0149 tests at :387 and :455). CAP-DATA-MIRROR's row starts at `capabilities.toml:5513`.
- "A plugin's nested ledger deleted after a successful load: today the warnings' read fails and the answer is `moved`": wrong. `of_disk` skips a path that is no regular file, so base answers `loaded` too; the subcase does not fail on base and is dropped.
- M3's wording "keeps one decimal fewer" holds; reproduced above (the draft had it from the code only).

## Decisions
- See the brief's Decisions.
- The stub `engine/typings/beancount/loader.pyi` declares `_parse_recursive` (ADR-0004 pin: an upgrade re-checks it with `_load`). (agent)
- `test_the_prefilter_never_changes_what_a_line_is_read_as` is not tagged `@regression-guard`: its equality part holds on the base, its count part (fewer lines lexed than the unfiltered reading) fails there (339 < 339). (agent)
- The README paragraph sits at the end of "Exact numbers", not inside it after the "not warned" sentence, so the paragraph's own flow (sums, refusals, sign convention) is not cut. (agent)

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - `Lexed.as_written`'s prefilter (skips a candidate line) → must not skip a line where lexing matches: `test_the_prefilter_never_changes_what_a_line_is_read_as` (every target form against the unfiltered reading); its effect: `test_only_the_lines_needed_are_lexed` (1 line lexed, was 301).
  - `_recording`'s cut of `parsed` (drops files from the warnings' read) → must not drop an included file: `test_a_ledger_a_plugin_loads_gives_no_warning_and_the_open_agrees` (the included `inc.bean` warning kept, equal to the open's), `test_the_real_load_reports_the_files_it_parsed`; must not run on a raising load: `test_a_load_that_raises_still_reports_every_file_it_parsed`, `test_a_refusal_after_a_plugins_own_load_takes_one_moved_try_then_is_refused`; must restore Beancount: `test_the_loaders_parse_is_restored_after_every_load`.
  - No refusal changed; BL-0240's gap pinned: `test_an_unchanged_refusal_on_a_ledger_of_several_files_or_a_glob_is_refused_not_moved[several files|a glob]`.
- Self-mutation (`scripts/mutants.py`, plan `s0211/mutants.toml` in the session scratchpad; the copy runs the checkout's `engine/.venv` with `PYTHONPATH=src`, after asserting `ledger_engine` is imported from the copy; command: `test_precision.py`, `test_rebuild.py`, `test_cloud_unavailable.py`): 8 tried, 8 killed, 0 survived (prefilter: threshold 28, off by one, cache keyed by line only, a run counted one digit short; filter: the last parse's list instead of the first, cut on a raising load too, `_parse_recursive` not restored, cut dropped).
- Population (the prefilter's equality): every posting number (units, cost, price) and every number written on its line, of the 36 ledger texts this module's parametrized `body`/`posting` cases load (read from their marks; 35 load, booked by the overlay load) and of the 65 `.beancount`/`.bean` files of `corpora/ledgers` (parsed from a temp copy), each in up to 5 forms (itself, its 28-digit form, negated, plus one, padded to 28 digits when shorter): 3526 readings compared, on 339 lines the unfiltered reading lexes; 0 differ.

## Verifier
- Round 1, head 94c90763: PASS WITH FINDINGS (0H/0M/4L); "advice only" holds. Attacks: the cut's alternatives (option (b), nested and glob includes, a plugin reloading the root, editing the include list, raising, merging its load's entries, `load_string`), prefilter mutants, the limits' reproductions, further 64-digit shapes.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | c | The owner-rejected option (b), the cut by the final `options["include"]`, passed every test. Added `test_a_plugin_that_appends_its_own_ledger_to_the_include_option_is_still_not_read`; it kills that mutant (the closure kept as the live list). |
| F2 | Low | c | A `_RUN` without separators survived and loses a real warning. Added `test_a_cut_negative_number_written_with_separators_is_found_on_its_line`; it kills that mutant. |
| F3 | Low | d | The README's "never on a file a plugin reads or loads by itself" held for written numbers only; a plugin that merges its load's entries gets their filled-in legs judged. Reworded: a number written in such a file is never warned; an entry a plugin adds is judged in the open and the rebuild alike. |
| F4 | Low | d | A false "more than 64 digits" also comes from a partial sum in written order whose total fits. The README limit now names both shapes, with the example. |

Mutants on the round's test-only fixes (plan `s0211/mutants-r1.toml`): 2 tried, 2 killed.

## Golden changes
- `engine/tests/ledger/test_precision.py::test_only_the_lines_needed_are_lexed`: `300 + 1` → `1`; the old count encoded the missing prefilter (BL-0240 F3); verifier verdict: no finding (round 1).

## Retro
- Build 30 min, fix 15 min, 1 verifier round, findings 0H/0M/4L. Cheaper gate: the brief's Decisions named option (b) as rejected but no test pinned the difference; a must-not-pass test per rejected alternative of a check would have caught F1 at hand-off. Process checks: the engine-jobs §15 index meta-test 1 catch (the new limit unlisted) / 0 false positive.
