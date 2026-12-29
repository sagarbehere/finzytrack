# S1517: decisions on flagged lines, and an import's totals (A-import I6, part P3)

## Brief
Part P3 of `S1515-import-draft-edits.md` ("Parts", E9, E13 and E14, "Shapes decided here", "Caps", "Acceptance tests", "Neighbours"): that brief binds here, and this one adds only what is P3's own.

- **Policy question** (PROCESS.md §3.1): answered in S1515's Brief, items 1 to 3 (the rows "A decision" and "`drafts.totals`"). The guesses, and the stated fact used instead:

  | # | The guess | The stated fact acted on instead |
  |---|---|---|
  | E9 | A line decided once stays decided | A decision is kept with a digest of the candidates the line listed then. "Decided" is that digest equal to the digest of the candidates listed now, worked out at each read. Not equal: the line needs review again and says what was decided before (`reopened`) |
  | E14 | Undoing "Keep" means "Leave out" | `undecided` is a value of its own: it takes the decision away |
  | D1 | A line whose candidates went away needs no decision any more | It was decided for other candidates: flagged again (a flag is never cleared by a file; S1510 RT2-3) |
  | D2 | A line with no candidate has nothing to decide | Any line may be left out: it is the only way out for a wrong statement line (S1515, item 1). Nothing is said to be flagged that was not |
  | D3 | Who decided is the import's owner, so it need not be kept | The caller the kernel admitted is kept with the decision, for I8's record |
  | D4 | The opening's sign follows from the closing's | A closing of 0.00 reads the same either way. The opening after the rule's sign is kept when the file is read, as the closing is |
  | D5 | Two files of one account can be added up | Never: overlapping files hold the same lines (E13). Each source has its own totals, in its one currency; there is no sum over sources |

  No inference is kept.
- **Goal:** keep a flagged line, leave it out, or take the decision back, one line per call; and read what each file adds up to and how many lines are still to decide.
- **Vertical design:** A-import B.2 (`import.drafts.update`, `import.drafts.totals`, "The Draft", "Matching"), Part A item 5 (A-J17, A-J23, A-J29), B.3, B.4; shared-layer §2.8.
- **Implements:** ADR-0027, ADR-0076; BL-1542 (2), (4) and (6), the operation half; J-D1, J-D4, B-J17, T3.
- **Owner's words:** "Every flagged line is decided by you one by one"; "Remove the bulk buttons"; for AI apps "A. Yes, one line at a time (recommended): the app is told to ask you first, and Activity shows what it decided. Finzytrack can't check that it really asked." ("yes one line at a time").
- **Capabilities:** CAP-IMP-REVIEW, CAP-IMP-DEDUPE, CAP-IMP-SESSION-PERSIST (in part).
- **Invariants touched:** INV-06, INV-09, INV-10, INV-14, INV-17, INV-22, INV-23.
- **Kind and weight:** product code (shipped); Full: a decision settles which lines are saved, and the totals are money. Verifier, data-safety and finance red teams, mutants.
- **Write path:** no ledger byte. The bytes protected are the user's decisions in `local/<key>/import-sessions/`: never lost, never applied to other candidates than those shown.
- **Session format:** a decision is a new kind of edit (shared-layer §2.8): format 5. A build before this one would show a line you left out as undecided.
- **Caps:** `decide` holds one line's id and one word, by its shape. `drafts.totals` takes one session id and reads the import once (at most 64 MiB).
- **Dependencies added:** none. **Boards:** none (no screen).
- **Not here:** the `needs` filter and the chips' own counts (P4), `stage_rows` (P5), hand lines (P6), the Save gate and Activity's record (I8), revalidation at a ledger change (I9).
- **Acceptance tests:** S1515's P3 line: `backend/tests/importing/test_drafts_decide.py`, `backend/tests/importing/test_drafts_totals.py`. *Must not pass:* two decisions in one call, in any shape; a decision in `edits` or `scope`; one that survives another candidate; one lost to a file that brings none; an undone Keep that reads "left out"; an evidence label deciding a line; another caller's import; totals that differ from the statement check's sum; a rounded sum; currencies added together; one line in two counts.
- **Neighbours:** a file added after a decision, with and without a new candidate; the candidates changed and changed back; an edit or a scope over a decided line; a fold between a decision and a file; a repeat of the request; a held, a proposed and a discarded import; an older build; the window's discard while an AI app decides.
- **Expected doc impact:** A-import B.2 (the two rows, The Draft, As built, the cost table) and B.7; shared-layer §2.8 (format 5); `capabilities.toml`; `mcp/jobs.py`; contracts and the generated client; the backlog.
- **Open questions:** none.

## Decisions
- **The decision is an edit of its own (`decide`), and the fold adds the digest** (agent), from the candidates the line lists at that edit. The matcher's `needs` stays as the matcher wrote it; one function, `shown_status`, reads the two together for the list, the answers, the counts and, later, the filter (P4) and the save (I8). So `restatus` needed no change of its rule: it never sees a decision, and cannot keep or clear one.
- **`reopened` says what was decided** (agent), `keep` or `leave_out`, rather than only that something was. `undecided` clears it.
- **Candidates that change and change back** (agent): the decision holds again, since the line lists exactly what it was made about. Rejected: dropping the decision at the first change, which every writer of a status would have to remember (S1515, item 2).
- **Any line may be left out or kept** (agent; D2), flagged or not. Kept while unflagged, it is flagged when a candidate comes, like any line.
- **`kept` stands beside the counts, not in them** (agent): a kept line is one of those to save, and A-J23 wants each line in one count.
- **The chips' own counts are not here** (agent): "Needs a category" and the evidence chips overlap, so they are no part of a count that adds up. They come with P4's filter (BL-1503). Also not here: the footer's per-root totals, which S1515's shape does not have.
- **The opening in the ledger's sign is a new stored fact** (agent; D4), not answered by `parse_file`. An import read by an earlier build has none, and its opening is answered as null; no released build reads imports.
- **No new error code** (agent): `IMPORT_LINE_UNKNOWN`, `SESSION_STALE`, `SESSION_HELD` and `SESSION_UNKNOWN` say what there is to say.
- **The session format is raised to 5** (agent; shared-layer §2.8): a decision is a new kind of edit.
- **The tool's description is held to 600 characters** by the guidance test, so the summary of `import.drafts.update` was shortened to make room for "Ask the user about each flagged line before you decide it, one line per call."
- **Seen while building, filed:** a line's candidate can itself be left out, and the line does not say so (BL-1556).

## Hand-off
Built: `import.drafts.update {decide}`, `status.decision` and `status.reopened` on a line, `import.drafts.totals` (`app.importing.totals`), session format 5. Tests: `backend/tests/importing/test_drafts_decide.py` and `test_drafts_totals.py`, unless another file is named.

- **Seen failing on ebcf4cd6** (the base's code; `app.__file__` checked): 41 of 63, with a stand-in for the one new function the tests import. The 22 that pass are the shapes refused already as unknown fields. The discard during a read was seen failing on 18717ca1.
- **Checks and their must-not-pass tests:**

  | Check | Test |
  |---|---|
  | One line per call, in every shape (E9, owner) | `test_no_shape_decides_two_lines_or_any_line_another_way` |
  | A decision holds for the candidates shown then | `test_another_candidate_flags_the_line_again_and_says_what_was_decided`, `test_any_other_list_of_candidates_opens_the_decision_again`, `test_a_change_that_forgot_the_flag_still_needs_review` |
  | A file that brings none keeps it | `test_a_file_that_brings_no_candidate_keeps_the_decision` |
  | Undo is `undecided` (E14) | `test_undecided_takes_the_decision_away_and_never_turns_it_round` |
  | Who decided | `test_who_decided_is_kept_with_the_decision` |
  | The caller's own import; unknown line; stale; held; proposed; a repeat | `test_nobody_decides_in_another_callers_import`, `test_a_decision_is_refused_whole`, `test_a_decision_in_a_proposed_import_drops_its_plan`, `test_a_repeat_decides_nothing_again` |
  | A fold; an older build | `test_a_fold_keeps_each_decision_with_its_candidates`, `test_an_older_build_finds_a_decided_import_not_there_and_changes_no_byte` |
  | Each line in one count; sums against a list added up apart | `test_each_line_is_in_one_count_and_the_files_net_is_the_statements_sum`, `test_the_totals_are_those_of_the_lines_as_listed` |
  | Exact; no sum over files or currencies; the ledger's sign | `test_sums_are_exact_past_28_digits`, `test_two_files_and_two_currencies_are_never_added_up`, `test_the_opening_and_closing_are_in_the_ledgers_sign` |
  | An import discarded while it is read | `test_an_import_discarded_while_it_is_read_is_gone_never_empty` |
- **The older build itself:** 276ce1e0's source, run on an import decided here, lists no import, refuses a stage and leaves every byte (sums of its 9 files compared).
- **Mutants:** 31 on the decision, the digest, the input, the totals, the signs, the format and the revision. 29 killed by the two new files and `test_drafts_update.py`. The 2 survivors: `restatus` clearing a flag is killed by `test_parse_match.py` (`test_an_earlier_line_given_any_candidate_needs_review`), which that run did not hold; the store asked with the revision just read instead of the caller's is equivalent, since the call has already refused when the two differ.
- **Tests changed because the behaviour did:** the two new keys of a line's status in the older equality tests; format 5 for 4, and 6 for the later build's; format 4 added to the earlier formats; the lists and counts of operations and tools.
- **Population:** none claimed. **New regexes:** none.
