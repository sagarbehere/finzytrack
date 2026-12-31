# S3005: the privacy scan's entropy rule sees every line, and unquoted values

## Brief
- Policy question (PROCESS.md §3.1): 1. The mechanism is what `proven_scan.py` hands detect-secrets' detectors. Every push needs it; the owner chose to close the gap (BL-3010). 2. Its family: S0016 took four fix rounds, all on which lines a mark excuses; S3004 one, on the proof of reading. Neither on this. 3. Inferred: that a run of 16 or more letters, digits and `+/_-` after a `=` or `:` is a value. A wrong guess only shows the detectors one more text; whether it is a secret stays their rule's answer, and a false alarm refuses a push, never passes one.
- Goal: a secret is found wherever its line is in a file: in an INI-shaped file's comments and section names, unquoted beside a hit our rules excuse, and unquoted in a file with a line of prose. Hits are only added to those of before.
- Vertical design: none. Implements: BL-3010. Capabilities: none. Invariants touched: INV-23 (its scan and its "Enforced by" list; the rule is unchanged).
- Kind and weight: tooling and gates, run by every commit and push: **Light** (§3.5). It changes a guard of real-data privacy: a must-not-pass test and loosening mutants on each check, and a fresh verifier round after any fix in it.
- Write path: none. The bytes at risk are the repository's privacy.
- Dependencies added: none. Boards: none.
- Acceptance tests: `scripts/tests/test_privacy_batches.py` (`EveryLineChecked`, `SameAsOnePass`, `EveryFileRead`); all of `test_privacy_scan.py` and `test_privacy_cli.py`.
- Expected doc impact: GATES.md, INV-23's list, the backlog.
- Neighbours: (1) ways in: every mode goes through `detect_secrets`; (2) shared: the batches' hang limit (more work per file); the marks and pins, which must excuse as before; (3) silent: today's tracked files give no new finding.
- Open questions: none.

## Decisions
- Asked, 2026-12-30, how far the fix should go, with the third gap found while measuring (an unquoted secret beside a line of prose, or in a comment). owner: "Close all three gaps for now. Is this for the code that makes sure sensitive info does not go to the github repo? If so, if any more gaps are found, just put them into the backlog for now", 2026-12-30. It is that code, so gaps found from here on, by the build or its reviewers, get a row (BL-3011) and no fix in this slice, unless the slice itself made the scan weaker.
- INV-23's "Enforced by" gains `scripts/secrets-scan/proven_scan.py` and `scripts/tests/test_privacy_batches.py`. owner: "Add both", 2026-12-30. A file on that list may switch no test off, so its four `skipIf` marks (Windows, root) are gone: no hook runs the meta-tests there. (agent)
- **The simpler option, plain lines only (no reader of the tool's), loses secrets found today:** 4 of 13 planted against 5 before; unquoted values are found only through the readings that quote them. Dropped. (agent)
- **All readings, whatever the others found:** the plain lines first, then the tool's own two, then each line's unquoted values in quotes. The tool's flow (its file filters, its handling of a failed read) stays in use: its reading hands over the plain lines, and the wrapped detectors go through the rest. The proof of reading is now given after the detectors ended, so an OSError inside one refuses the scan (S3004's V2-2, a stated limit until now). (agent)
- **The value's shape.** A quote as its end was tried and dropped: 661 lock-file hashes inside quoted strings. A lock file's `sha512-` integrity hash is not taken: 575 lines of `pnpm-lock.yaml`. Nothing else in the tracked files is flagged. (agent)
- The hang limit is 240 s per million of load (120 before): the readings double the work on the slowest shape. (agent)

## Measurements (mini PC, `FT_HEAVY_WORKERS=5`)
| | Before | Now |
|---|---|---|
| Secrets found of 13 planted shapes | 5 | 13 |
| All tracked files (2,959 texts), detect-secrets alone | 68 s | 83 s |
| Findings in them | 0 | 0 |
| CPU s per million of load: `k: v` YAML lines; `ki = v` INI lines; empty lines | 4.4; 4.2; 3.8 | 8.8; 8.5; 6.8 |

A line of 20,000 spaces inside an INI value now costs 2 s, as it did in any other text.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Tests first: on the base's `proven_scan.py`, 8 of the 13 shapes first planted were missed (`MISSED` holds them and more).
- Checks and their must-not-pass tests: each reading reaches the detectors → `EveryLineChecked.test_a_secret_is_found_wherever_its_line_is` (18 shapes in 5 file types, one run and batches), and the three tests after it; nothing lost against the tool alone → `SameAsOnePass`; a detector that fails → `EveryFileRead.test_a_file_whose_detectors_fail_on_the_way_is_not_read`; no new false alarm → `test_what_is_no_secret_stays_quiet`.
- Self-mutation: 20 mutants of the changed lines, 17 killed at first; the three survivors (the tool's first reading dropped, any `sha...` value skipped, the plain lines last) each got a test and are killed, the unmutated code passing the same run.
- New regexes: `VALUE`, at 200,000 and 400,000 characters in nine shapes: 0.5 to 5 ms and 1 to 10 ms, so linear; 1 to 6 times a plain search.
- Population: none.

## Verifier
- Round 1, head 02bd7b33: **FAIL** (0 High, 2 Medium, 3 Low). Attacks: 7, among them 18,000 random files against the base and 35 mutants.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | c | A regression: a value also on a marked or pinned line hid the line without the mark, which the base refused. Fixed: every line of a value is a hit (`test_a_mark_or_pin_excuses_the_value_on_its_own_line_only`) |
| F2 | Medium | c | `AUTH=<value>` before a backtick, `.`, `:` and others was missed, one of the three gaps. Fixed: anything but a quote or code ends a value (`MISSED`, one row an end) |
| F3 | Low | c | 16 surviving mutants of `VALUE`: rows for each character, end and prefix; all run again below |
| F4 | Low | c | False alarms: `sha256:<hash>` is no longer taken. A bare commit ID after a `:` still is (GATES.md says to use backticks); four old journals changed so |
| F5 | Low | d | "At most 18 in any shape" was false for one line of thousands of values: reworded; the refusal is in BL-3011 |

- The shapes missed by the base too are in BL-3011, by the owner's answer.

- Round 2, fresh, head 5aeacaf7: **PASS WITH FINDINGS** (0 High, 1 Medium, 2 Low). F1 closed, F2 closed for its ends. 22,000 random files against the base: no hit and no finding lost; 5,933 unmarked lines each reported; 34 mutants.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V2-1 | Medium | c | `Cookie: <long name>=<value>` is missed, by the base too: the name is taken for the value. BL-3011 (4), by the owner's answer; GATES.md states it |
| V2-2 | Low | c | Seven surviving mutants, none loses a secret: dropped, they only add false alarms or are V2-1 |
| V2-3 | Low | d | Broken line wrapping in two comments: fixed |

- Also in BL-3011 now: the tool's own `pragma: allowlist` comments, a value before `.` and a word, names ending in `sha256`. The removed `skipIf`s are meant ("Decisions").

## Decisions, fix round 1
- `proven_scan.py`'s `results` holds every (line, value) its detectors gave, not the tool's one hit a value. `SameAsOnePass` now asks for each of the tool's hits with its line. (agent)

## Hand-off, fix round 1
- Self-mutation: 43 mutants, the verifier's among them, after the unmutated code passed: 42 killed; the survivor (a quote may end a value) flags more, not less.
- The tracked files of this lane, lane/import and lane/dashboards: no finding but the four journals changed here.

- The history: every distinct line any commit on any branch here added that has a `=`, `:` or quote (520,384 lines; the four of over 50,000 characters broken at their commas), each file of them scanned as prose. 5,930 hits, all looked at by kind: package and content hashes, legacy recipe hashes, commit IDs, and made-up passwords and names in tests and code. No secret. Not covered by this: values split over lines, which the tool's own YAML and INI readings see.

## Golden changes
- `scripts/tests/test_privacy_scan.py`, two CSP tests: they counted exactly one finding; the INI reading, now always looked at, escapes the quotes of the same secret on the same line and gives it a second time. What they prove (the line stays flagged) is unchanged.

## Retro
- Build 45 min, fix 35 min, 2 verifier rounds, findings 0H/3M/5L. Process checks: privacy scan 0 catch / 1 false positive (this journal's prose, flagged by the base too); check_invariants 1 catch / 0 false positive (`skipIf` in a listed file). Cheaper gate: the mutant script now runs the unmutated code first; without it a test that failed anyway passed for a kill.

## Landing
- Verified head 5aeacaf7. After it only comments, documents and the backlog changed; `VALUE` and the scan behave as verified.
