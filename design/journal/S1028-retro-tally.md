# S1028: the retro tally (BL-1025, the process rewrite's P5) and the first reflection since S0197-S0205

## Brief
- **Goal:** (1) `scripts/retro_tally.py`: reads the slice journals' `## Retro` sections and tallies, per slice and in
  total, build and fix minutes, verifier rounds, findings H/M/L and each process check's `<n> catch / <n> false
  positive`. It is tolerant of the older free-form lines: it counts what parses and lists what does not, by file,
  with the counts in and out (the inventory of journals in range, those with a Retro section, those fully, partly or
  not parsed, and every fragment that names a catch or false positive but does not parse). Meta-tests in
  `scripts/tests/test_retro_tally.py`. (2) From its output, the first periodic reflection since S0197-S0205 (PROCESS.md
  §9 "Periodic reflection"; IMP-0103's cost-against-reward table), recorded where that one was:
  `design/process/reflections/<date>-<range>.md`, with proposals for the owner (loosenings listed, not applied).
- **Vertical design:** none.
- **Implements:** BL-1025 (owner: "Yes to all", 2026-12-18, OQ-4 B; Q3 B; G2 broad review R-28); PROCESS.md §9
  (retro line, periodic reflection, cost against reward; IMP-0073, IMP-0093, IMP-0103); `rewrite-2026-12.md` P9.4 /
  N-R1 (reflection at each weekly lane merge and milestone exit via `retro_tally.py`); roadmap §1 pace gate (re-project
  after the tally lands).
- **Capabilities:** none (developer tooling; no user-visible capability; no row needed).
- **Invariants touched:** INV-19 (docs in the same change), INV-23 (the reflection carries no private data: counts,
  slice IDs and finding IDs only).
- **Kind:** a tool the orchestrator runs at each reflection (each weekly lane merge and milestone exit), on the repo's
  own journals; not shipped, reads only `design/journal/`. Row: Light, "Tooling, gates, measurement": one verifier
  round, the stop rule. Plus a process record (docs).
- **Risk class / lane:** Low / Platform (the `next` lane).
- **The two mechanism questions:** "Which real setup needs this, and can a policy forbid the rest?" The only input is
  this repo's journals; a policy already fixes the retro line's shape (§9), so the tool parses that shape and the
  older spellings seen in the inventory, and lists the rest instead of guessing. "Has this mechanism or its family
  needed two or more fix rounds before?" No: it is new; no prior tally script.
- **Acceptance tests (meta-tests, must-not-pass first):** a malformed check clause (`invariants 1 catch / false
  positive`, a word for a number, words after a lone catch count) is listed as not parsed and never counted; a
  clause with one number only (`pyright 1 catch`) is **half-stated**: that number is counted and the clause listed,
  the other number never guessed (amended during the build, D1);
  a check-name typo (`invarients`) stays its own name, flagged unknown, never merged into `invariants`; a field given
  twice with different values in one retro is listed as ambiguous, not counted; a journal without a Retro section is
  counted out by name; the counts in and out add up to the inventory; the known spellings (`0H/1M/7L`, `H0/M1/L4`,
  `about 6 h`, `~49 min`, `rounds 1`, `no verifier round`, `deferrals 0 / 0` after a "checks" label, parentheticals
  inside a clause) parse to the right numbers; non-slice journals (exit records, reviews) are outside the inventory
  and named; `--json` gives the same numbers. A final test runs the tool on the real `design/journal/` and checks
  that every file is accounted for.
- **Expected doc impact:** PROCESS.md §9 names the tool in "Periodic reflection" (one clause); the journal README's
  Retro note points to it; `design/process/reflections/2026-12-19-S0206-S1027.md`; IMPROVEMENTS.md entry for the
  tool's adoption in the reflection (IMP next free); backlog BL-1025 stays `in-progress` until the landing.
- **Neighbours:** a tool with no write path and no shared state; it reads files only. (1) Ways in: the CLI with a
  range (`--from`/`--to`), explicit files, or the default folder; a missing folder or an unreadable file is an error
  that names it. (2) Shares: nothing (no pool, no lock, no cache). (3) Silent: nothing is written.
- **Dependencies added:** none (stdlib only).
- **Open questions:** none for the rubric. Any proposal that loosens a step goes to the owner in the reflection,
  with options marked, not applied.
- **The bytes it protects:** none; the tool is advisory and reads only.

## Decisions
- **D1, half-stated check clauses are counted on their stated side and listed** (agent). The brief first listed "a
  catch with no false-positive count" as not parsed. The inventory has 36 such clauses in 22 slices (30 in 19 after the round-1 fixes), most of them
  mutant catches ("mutants 4 catches"); refusing them would drop about 30 real catches from the reflection. The
  tool counts the stated number, never guesses the other, and lists each clause under "Half-stated" by file, so
  nothing is counted silently. The must-not-pass cases kept: words after a lone count ("1 catch so far"), a missing
  or word number, a third number. Tests: `test_a_half_stated_clause_counts_one_number_and_is_listed`,
  `test_a_malformed_check_clause_is_reported_and_not_counted`.
- **D2, check names merge only through an explicit alias table** (agent). Each alias was read from the S0206-S1027
  inventory by hand and judged the same check (for example `check_invariants`, `check-invariants`); a near name
  ("invariant", "privacy scans") stays its own row marked unknown. No fuzzy matching.
- **D3, findings by severity and class come from the Verifier tables in this reflection, by a scratch count** (agent):
  the retro lines undercount Highs (18 against the tables' 39). Reading the tables in the tool is BL-1073, not this
  slice (the brief's scope is the retro line).
- **D4, the reflection is recorded as the previous one was**: `design/process/reflections/2026-12-19-S0206-S1027.md`
  (the 2026-12-02 one is `reflections/2026-12-02-S0197-S0205.md`, copied there by S0206 and applied by S0208).
  Its offers O1-O3 (loosenings) and tightenings T1-T2 are listed, not applied; A1 (the retro line's countable forms)
  is applied, a one-sentence tightening (IMP-0141).
- **D5, the reflection's cadence text in PROCESS.md is not changed**: ADR-0044's amendment puts it in force with
  BL-1022 (the rulebook rewrite); §9 only names the tool and the record's folder.
- **D6, pyright and ruff:** `scripts/` is in no pyright package (`pyright_platforms.py` takes `backend` or
  `engine`), and the pre-commit hook lints only `backend/` and `engine/` files; the two new files were formatted with
  `ruff format --config backend/ruff.toml` for consistency. Deviation from the implementer's "pyright on every
  platform when Python changed": not applicable to `scripts/`.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test (`scripts/tests/test_retro_tally.py`):
  - a check clause that does not parse is listed and not counted → `MustNotPass.test_a_malformed_check_clause_is_reported_and_not_counted`
    (six shapes), `test_a_shorthand_clause_after_a_checks_label_that_does_not_parse_is_reported`,
    `test_a_long_prose_clause_is_not_a_check_name`;
  - a name typo is not merged → `test_a_check_name_typo_is_not_merged_into_another`, `test_near_names_stay_apart`;
  - a field stated twice with different values is not counted → `test_a_field_stated_twice_with_different_values_is_ambiguous`
    (and `test_the_same_value_twice_is_not_ambiguous` for the allowed side);
  - a half-stated clause counts one side and is listed → `test_a_half_stated_clause_counts_one_number_and_is_listed`;
  - the template's parenthesised note is not read → `test_the_template_comment_line_is_not_read`;
  - a short form outside a checks label is not read as a check (`1/0/3/2/5`) →
    `test_a_check_clause_outside_a_checks_label_counts_only_in_full_form`;
  - the inventory adds up, by file → `Inventory.test_counts_in_and_out_add_up`, `TheRealJournals.test_every_journal_is_accounted_for`.
- Round-1 fix checks (each with its must-not-pass test): a prose round number is not counted (F-1 tests above); a
  name list takes the count only after a checks label or a check clause, never prose before a count
  (`test_a_name_list_starts_only_at_the_label_or_after_a_count`,
  `test_prose_before_a_count_outside_a_checks_label_is_not_a_name_list`); a shared non-zero false-positive count is
  never split (`test_a_shared_nonzero_false_positive_count_is_listed_not_split`); a `=` pointer row is not a distinct
  High and an ID twice in one journal counts once (`test_finding_table_rows`).
- Self-mutation: not run (optional on tooling; the tool guards no ledger data, finance result, real-data privacy or
  product security; it reads the repo's own journals and writes nothing).
- Population: the inventory is every `*.md` in `design/journal/` at 24a070dc plus this journal: 365 files, 7 outside
  the slice inventory (G1-evidence, G2-broad-review, M0/M1a/M1b/PhaseS exits, README), 151 slices in S0206-S1027
  (after the round-1 fixes: 99 full, 41 partial, 9 unparsed, 2 with no Retro), 207 outside the range. Counted out by name in the tool's output.
- Base-commit failure: `python3 -m unittest scripts/tests/test_retro_tally.py` at the base fails (the module
  `retro_tally` does not exist; one import error), run after the load rule's gate.

## Verifier
- Round 1, head d719d7ea: PASS WITH FINDINGS, no High (3 Medium, 3 Low). Wall time: not given to the implementer
  (T1 starts with the orchestrator's records). Repros adopted into `scripts/tests/test_retro_tally.py`
  (`VerifierRoundOne`); the reflection's numbers recomputed from the tool after the fixes.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F-1 | Medium | b | A bare `rounds <n>` in prose was read as verifier rounds (S0264, S0282, S0290, "red team rounds 2"). Read now only as a whole clause, `verifier rounds <n>` only with the number ending its clause; tests `test_prose_rounds_are_not_verifier_rounds`, `test_real_journals_with_prose_round_numbers`; reflection §2 and §8 recomputed, the S0197-S0205 comparison replaced by the difference between the two measures. |
| F-2 | Low | b | The build median was S02xx's 150, not the period's 120. Fixed in §2 with each block's median. |
| F-3 | Medium | b | The finding-table counts were a scratch count. The tool now reads every row (`finding_rows`, `Tally.table_counts`): 50H/223M/664L, 45 distinct Highs, matching the verifier's read; test `test_finding_table_rows`; §4's High lists completed; BL-1073 narrowed to telling the reviewer. |
| F-4 | Medium | d | O2 said each check can fail only when its own file changes; the failure-modes check also reads the backlog, cited tests and the statechart. O2 corrected; the owner, asked again, chose "Workflows only (Rec.)"; both answers recorded in order (reflection, IMP-0142); BL-1074 is the workflow parse only. |
| F-5 | Low | c | Bare check names sharing one count ("invariants, capabilities, gate timer 0 / 0") counted only the last name. Each name in such a list (after a checks label or a check clause, at most four words) now takes the count; tests `test_a_name_list_shares_the_next_count`, `test_a_name_list_starts_only_at_the_label_or_after_a_count`; gate timer now 10 slices. |
| F-6 | Low | d | A trailing shared "0 false positives" over catch-only clauses was not read. A shared 0 is each one's 0; a non-zero one is listed, not split; tests `test_a_shared_zero_false_positive_count`, `test_a_shared_nonzero_false_positive_count_is_listed_not_split`; A1's baseline corrected (99 full, 30 half-stated, 12 not counted). |

- Owner records at landing (orchestrator's relay, 2026-12-19, session 9, question dialog, verbatim): O1 "Keep
  (Rec.)"; O2 "Only when touched", then after F-4's correction "Workflows only (Rec.)"; O3 "Keep (Rec.)"; T1 (B)
  by the orchestrator. Recorded in the reflection, IMP-0142, IMP-0143; BL-1074 filed.

## Notes
- **CI flake, first sighting (orchestrator's note):** CI on `next` at abec5589 (S1026's landing, docs only), job
  backend-windows (rest): `tests/mcp/test_keys_gate.py::test_a_uses_write_still_waiting_for_its_worker_when_the_answer_is_complete_is_made`
  failed with `PermissionError: [Errno 13] Permission denied: ...\agent_keys.json` on the Windows runner; the job was
  rerun (the rerun's result is the orchestrator's). The key-rig family (S1001 fixed a sibling). A second sighting is
  a fault, fixed or quarantined with a backlog ID in that slice (PROCESS.md §9, IMP-0095).

## Retro
- Build about 150 min, fix about 60 min, 1 verifier round, findings 0H/3M/3L. Cheaper gate: running the tool's own
  numbers against a plain hand read of five real retros with prose round counts and name lists before hand-off would
  have caught F-1, F-5 and F-6; F-4 needed reading the check's own inputs before stating what an option costs.
  Process checks: push gate 1 catch / 0 false positive (the tree changed during the push); invariants 0 / 0,
  capabilities 0 / 0, generated 0 / 0, retired terms 0 / 0.
- For the owner: the retro tally exists, the first reflection since 2026-12-02 is recorded with your three answers,
  and the workflow parse will run only when a workflow file is pushed (BL-1074).
