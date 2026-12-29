# S2509: the XSS corpus walks start no SQL child per check (CI `backend-windows (rest)` cut at 60 minutes)

## Brief
- Policy question (PROCESS.md §3.1): none: test cost, no product mechanism and no write outcome.
- Goal: CI on `19b11de1` (`gh run view 52397212191`) cancelled `backend-windows (rest)` at its 60-minute backstop with no failure; three tests of `tests/recipes/test_xss_corpus.py` took 564, 370 and 193 s of it. Make them cheap without checking less; never raise the backstop (S2507 verifier F1; COORDINATION.md, 2026-12-29).
- Vertical design: none.
- Implements: B-core B.6 and B.15 BC5's "the XSS corpus" (S2503) as written; no ADR.
- Capabilities: CAP-DASH-OPTIONS-SAFE (its tests only).
- Invariants touched: INV-09 (its corpus test: the same places, payloads and assertions).
- Kind and weight: test harness (CI on every push); Light.
- Write path: none.
- Dependencies added: none.
- Boards: none (no screen).
- Acceptance tests: the five tests of `test_xss_corpus.py`, with their counts unchanged; loosened scanners still fail them.
- Inferences: that a statement's SQL answer cannot change whether a text elsewhere is markup. The scan runs before stage 6 and reads none of its answers (`check._check`).
- Expected doc impact: this journal; roadmap's lane row.
- Neighbours: `test_stage6_sql.py` and `test_prepare_apart.py` keep testing the child; `test_scan.py` the scan alone.
- Open questions: none.

## Diagnosis (evidence)
- Profile of every eighth text value (98 checks) on the mini PC: 12.9 s, of which 9.3 s waits in `prepare_apart`: each `check_value` starts a Python child to prepare the widget's one SQL statement (since S2504). The scan takes 1.0 s; copying the document (`focus`) 0.9 ms a place. The three walks make about 4,600 checks.
- So checking a payload against only its widget, the first idea, was already done (`focus`) and was not the cost.

## Decisions
- `no_sql_child`, a fixture of the three walks, answers every statement as one that prepares (as `test_store.py` replaces the same function); `test_every_markup_payload_is_refused_in_a_title_and_an_option` keeps the real child, so the corpus still goes through the whole checker there (agent).
- Not done: a shard for `tests/recipes` (the cost was waste, not work) (agent).

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks, each with its must-not-pass test: none added; the walks' places, payloads, counts and assertions are unchanged.
- Time on the mini PC: the file's five tests in about 10 s (one process, four at once). Before, about 0.1 s a check over about 4,600 checks (the profile above). Windows: CI on the push shows it.
- Self-mutation: six loosened scanners (`core/scan.py`, each in a tree of its own, `app.__file__` in that tree), 6 killed, 0 survived: keys skipped; SQL and BQL left out at any depth; `url(` refused outside options; `helpText` skipped; places deeper than 8 skipped; `image://` not looked for. The unchanged tree passes.
- Population: unchanged (780 values, 1,516 keys, 34 code places).

## Verifier
- Round 1, head bae5d2ab: PASS, no findings; 26 min. Attacks: 5 (322 mutated documents checked with the real child and without it: every other issue identical; the children started, counted; 8 scan mutants, 6 killed; the cost, base against head; the order of the scan and stage 6). Base 486 s, head 10 s on the mini PC, under load.
- Its two surviving mutants are in code this slice did not touch: `sql`/`bql` on a widget's step always code (by reading, `test_scan.py`'s R2-F3 test covers it) and `_in_options` needing depth 6 (open question for BC6a's brief: does the options allow-list permit a text that shallow?).

## Retro
- Build about 25 min, fix 0 min, 1 verifier round, findings 0H/0M/0L. Cheaper gate: a slice that makes the checker start a process measures the suites that call it. Process checks: privacy scan 0 catch / 1 false positive (a CI run number outside `gh run view`)
