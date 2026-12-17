# S1009: the retired-terms check drops the bare `R4` term

## Brief
- Goal: the owner's pick of 2026-12-17, answering whether to keep refusing the bare token `R4`: "Drop the bare R4 term (Recommended)". `scripts/check_retired_terms.py` stops refusing a bare `R4` (S0070's `code("R4")`, the removed re-check's name); every specific phrase of the old re-check stays refused (`R4 gate`, `owed R4`, `R4 first`, `R4 queued after a save`, `R4 could not check`, `r4_check`, the `r4` job kind, module and log events, `R4_DIFFERS`, the model's `R4_*` names, ...). Next's four `ALLOW` entries for `R4` (the roadmap's dogfood rule R4 and S1007's three in `B-dashboards-boards.md`) go, since an entry for an unknown term is a problem. A review's own issue numbered R4 then passes with no exemption.
- Vertical design: none.
- Implements: S0068/S0070's retired-terms rule (ADR-0067, ADR-0068 D1); the IMP this slice files (next free after IMP-0132), which supersedes S1502's unnumbered proposal on lane/import's `IMPROVEMENTS.md`.
- Capabilities: none (tooling).
- Invariants touched: INV-19 (docs do not drift: the check keeps the current-state documents from describing the removed re-check).
- Kind: tooling, a gate the pre-commit and meta-tests run on every commit: review row "Tooling, gates, measurement" (Light, one verifier round; the check guards no real data or privacy, so no fresh round).
- Risk class / lane: Low / light.
- Acceptance tests (`scripts/tests/test_check_retired_terms.py`): must-not-pass, each specific old re-check phrase is still refused, in a live spec and through `check()`; must-pass, a review's issue "R4" (`| R4 | ...`, `R4-R10`, `(V 6.3; R4)`, a risk "R4: ...") passes with no `ALLOW` entry; the ADR index status cell test now expects only "R4 gate".
- Expected doc impact: the check's own comment (S0070 block); `IMPROVEMENTS.md` (new IMP); a backlog row in next's block for lane/import's four `ALLOW` lines (stale at its next merge of `next`). No user docs, ADRs or generated docs.
- Neighbours: the check runs in pre-commit, `run_meta_tests.py` and CI; `--source` (a report) counts fewer hits. Stale or racing: lane/import's branch adds four `ALLOW` lines with term `R4` in the hunk next edits, so its merge of `next` conflicts there; after the merge an unresolved entry is reported as "unknown term" and fails the check (test: an `ALLOW` entry for a term not in the list is a problem, existing). Must stay silent: every current line that cites another numbering R4.
- Mechanism questions: which real setup needs this? Every design that cites a review issue or risk numbered R4 (seven `ALLOW` lines in two commits). Fix-round history: none for this term.
- Open questions: none (the owner picked the option).

## Decisions
- The S0070 must-not-pass sentence for the bare term, "the sidecar queues R4 to compare ...", would now pass, so the "R4 queued after a save" term also takes `queues R4` (a tightening within the old re-check's own phrases, so the old line stays refused) (agent).
- Lane/import's four `ALLOW` lines are deleted at its next merge of `next`, as BL-1011 says; this slice does not write on lane/import (one writer per checkout) (agent).
- `--source` report: 62 hits in 719 files before, 54 after (the eight bare `R4` lines in product and model source, all history comments, are no longer listed).
- A backticked `` `R4` `` in a checked document is still refused, by the `` `r4` `` job-kind term (case-insensitive prose): BL-1011's first draft hit it. Left as is: the old job kind was written that way, and a review numbering is not written as code (agent).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - the retired-terms list without `code("R4")` (a loosening) → must-not-pass `BareR4AfterS1009.test_every_old_recheck_phrase_is_still_refused` (22 old re-check phrase terms, each still active and refusing its old line; `@regression-guard`, it passes on the base by design) and `test_old_recheck_lines_in_a_live_spec_fail_the_check_beside_a_numbering_that_passes` (through `check()`); must-pass `test_a_review_or_design_numbering_r4_passes` (7 numberings: S1007's, S1502's, the roadmap's) and `test_the_bare_term_is_gone`;
  - "R4 queued after a save" widened by `queues R4` (a tightening) → `test_the_old_bare_r4_sentence_is_still_refused_by_its_phrase`;
  - the ADR index status cell test now expects "R4 gate" alone (`LiveModelDocsAfterS0068Review.test_the_adr_index_status_cell_is_checked_and_its_title_and_file_name_are_not`).
  - Fail on base: the new tests were run with `python3 -m unittest` before the script was edited, so the imported `scripts/check_retired_terms.py` was b459eb68's (a plain script, no venv): 12 failures, every new or changed test but the `@regression-guard` one.
- Self-mutation: not run (optional on tooling; the check guards no ledger data, finance result, real-data privacy or product security).
- Population: the old re-check's phrase terms, from the check's own S0068-S0072 blocks by what they name (the R4 gate, its records, ops, outcomes, texts, model properties, job, module, log events, code): 22 terms in, the bare `R4` out; next's `ALLOW` entries with term `R4`: 4 in, 4 removed.

## Verifier
- Round 1, head 4cc2c155: PASS WITH FINDINGS (two Low). Attacks: 10 (the tests on a base tree, 4 mutants (M3 survived), a corpus scan of 388 old bare-R4 lines (233 now pass: the stated limit the owner accepted), the lane/import merge, the ALLOW removals, the numbering). The brief's "runs in pre-commit" is wrong: the check runs in the meta-tests (`RealRepository`) and CI, not `.githooks/pre-commit`.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | e | A review numbering written as code, `` `R4` ``, was still refused by the case-insensitive `` `r4` `` job-kind term. Fixed: the term is matched as written (`case=True`); `test_the_job_kind_is_matched_as_written` (must pass `` `R4` ``, must not pass `` `r4` ``). |
| V2 | Low | c | `queues R4` covered one verb form. Fixed: `queu(?:e\|es\|ed\|eing\|ing) R4`; `test_every_form_of_queue_r4_is_refused` (5 forms). |

Fixes are tests and the check's term list only (tooling, Low): no new round (PROCESS.md §3 review budget). The verifier's repro (its V1 and V2 lines) failed at 4cc2c155 and passes at the landing commit.

## Retro
- Build about 35 min, fix about 10 min, 1 verifier round, findings 0H/0M/2L. Cheaper gate: the brief's must-pass list had no code-formatted numbering and the tightening listed one verb form; a must-pass/must-not-pass pair per neighbouring term that matches the dropped token (here the `` `r4` `` job kind) would have found V1 before hand-off. Process checks: the backlog row-shape meta-test 1 catch (BL-1011's escaped pipes), 0 false positives.
