# S1076: S1070's `filename:` claim tests write the path Beancount reads back, on Windows too

## Brief
- Policy question: none: test-only; no mechanism added or changed. The product compares an older entry's claimed place with the plan's place as the same text, which is the only claim that can be mistaken for the plan's (below).
- Goal: engine-windows CI on next 1062eff07 (`gh run view 53087056857`, job engine-windows (ledger)) is red in `test_pad_fills.py::test_an_older_entry_whose_filename_line_claims_the_plans_line_is_refused[pad]` and `[check]`: the plan prepared where a refusal (`fills_unknown`) was expected. Decide whether the test or the product is wrong, and fix it.
- Vertical design: none
- Implements: S1070's RT1-3 guard (`pads.plan_fills` claim counter), unchanged
- Capabilities: none changed
- Invariants touched: INV-22 (the tests' own mark)
- Kind and weight: tests only; Light
- Write path: none
- Dependencies added: none
- Acceptance tests: the two RT1-3 tests and their near miss `test_an_older_pad_claiming_a_blank_line_inside_the_plan_is_not_the_plans`, now with a root path holding a backslash on every OS
- Expected doc impact: none
- Open questions: none

## Decisions
- Diagnosis (agent, with evidence): the test, not the product. The tests wrote `filename: "{root}"` with the raw path. Beancount's lexer unescapes a string on every OS (`tests/beancount_text.py`, S0133): on Windows a path such as `C:\...\Temp\test_an_...` reads as `C:` ... `Temp` + a tab + `est_an...` (`\T` is `T`, `\t` a tab, `\r` a carriage return), so the claim names no file the plan wrote, nobody claims the plan's line twice, and the plan prepares. Checked with Beancount 3.2.3 on a Windows-shaped path: every backslash is dropped or turned into a control character. Reproduced on macOS by giving the ledger's folder a backslash in its name: the base tests fail there exactly as on Windows (Prepared, not Refused).
- The product is right to compare the claim's text with the plan's place as is (no case or separator folding): Beancount reports the included file's path in the form the plan writes (every other `new_pad`/`new_check` test passes on Windows through the same comparison), and an older entry is mistaken for the plan's only when its claim equals that text exactly; a claim in another form (`c:/users/...`) is not at the plan's place, so it is never counted as the plan's and gives no false advice. So no Full weight, no product change.
- Fix: the claim line is written with `tests.beancount_text.escaped` (backslashes doubled), through a helper `claim` that also checks Beancount reads the path back, so a mis-written claim fails loudly instead of passing or failing by accident. The near-miss test had the same fault (on Windows it passed without its claim ever being read); it uses the helper too. The ledger's folder is now `L\tab` (`claiming_folder`): a character of the name on macOS and Linux, a separator on Windows, so the escape rule is exercised on every OS, not only on Windows CI.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test: no check changed. Must-fail evidence: the base tests with the backslash folder fail on macOS (2 failed: `[pad]`, `[check]`, the same `Prepared` as the Windows log).
- Self-mutation (test-only; run by hand): `escaped(path)` -> `path` in `claim`: 3 of 3 claim tests fail (the helper's read-back check). Product mutant `n > 1` -> `n > 99` in `pads.plan_fills`'s shared-claim set: `[pad]` and `[check]` fail, the near miss passes (correct: it expects no refusal). No survivors.
- Population: none claimed. The other tests that write a path into a Beancount string (`engine/tests`: `include "{...}"` lines) use relative names, `as_posix()` or `escaped`, as before.
- New regexes: none

## Retro
- Build 20 min, fix 0 min, 0 verifier rounds, findings 0H/0M/0L. Cheaper gate: a test writing a path into a Beancount string should go through `escaped` (S0133 already says so); a backslash in a POSIX tmp folder name would have caught it before Windows CI.

## Verifier
- Verifier round 1 (head 1320d0db1): PASS, no findings. Diagnosis confirmed with Beancount 3.2.3 (a Windows path unescaped reads back mangled); the base tests fail on POSIX with a backslash folder; product mutants (shared-claim threshold; only Pads counted) and the test self-check mutant killed; the near miss now reads its claim (entry_heads filter mutant killed); no other unescaped absolute path in a Beancount string in engine/ or backend/ tests. Open: the Windows proof is the CI run on next after landing.

## Landing
Landed on next by the orchestrator; ci.yml run on the landing head is the Windows proof.
