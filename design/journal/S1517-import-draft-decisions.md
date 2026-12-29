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

  **E9 corrected, 2026-12-30** (fix round 1, V1 and V2). Working "decided" out at each read let a later file clear a flag: candidates that changed and changed back made the old decision hold again, against BL-1542 (4), "never silently cleared", and D1 above. Now the file that changes a line's candidates opens the decision again and that is recorded; only a decision takes the flag away. The digest covers every candidate the matcher counted, not only the five listed; where it stops counting, the next file of the account opens the decision again.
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
- **Candidates that change and change back** (agent; wrong, corrected in fix round 1): the decision holds again, since the line lists exactly what it was made about. Rejected: dropping the decision at the first change, which every writer of a status would have to remember (S1515, item 2).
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

## Verifier
- Round 1, head bbaea864: PASS WITH FINDINGS (0 High, 1 Medium, 2 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | a | Candidates that changed and changed back made an opened decision hold again. Fixed: the change is recorded with the file that brought it (`test_a_file_never_brings_an_opened_decision_back`, `test_a_line_opened_again_stays_open_when_the_same_candidates_come_back`). |
| V2 | Medium | a | F1, below. |
| V3 | Low | b | A file read by an earlier build answered `opening: null` though its statement has one. Fixed: worked out from the figures kept in both signs, else `opening_known: false` (`test_the_opening_of_a_file_read_by_an_earlier_build`). |

## Data-safety red team
- Run 1, head bbaea864: PASS WITH FINDINGS (0 High, 1 Medium).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | a | With more than five candidates, one replaced past the five listed left the decision standing. Fixed: the digest covers all of them (`test_a_replaced_candidate_past_the_five_listed_opens_the_decision_again`), and past what the matcher reads the next file opens it again (`test_a_decision_among_more_candidates_than_are_read_is_opened_by_the_next_file`). |
| Limit | – | d | A candidate's category, flag or tags changed in the ledger open nothing. Stated in A-import B.2. |

## Decisions, fix round 1
- **The fold records the change** (agent), where a line's new status is folded in: a decision whose candidates are others loses its digest, so nothing can match it again. One place for every writer of a status; `parse_file` needs no new edit for it.
- **All candidates in one number** (agent): each candidate gets a mark (a SHA-256 of what names it and of its ids), and a line keeps their sum. The matcher counts a crowd by bisection and never reads it; prefix sums give the sum the same way. Rejected: reading every candidate, which is quadratic on a crowd (S1510 V-5).
- **Past the matcher's count, only a decided line is written again** (agent). An undecided one has nothing to open, and writing each at every file would fill the import.
- **`opening_known` is a field** (agent): null alone reads as "the statement has none". It is false only when the closing and the lines' sum are both zero.
- **No format change:** the stored shape changes within format 5, which has not landed (`status.match.mark`; a decision's `match` can be null).

## Hand-off, fix round 1
- **Seen failing on bbaea864:** the new cases of both files, for the reasons they name; the `mark` part of `test_every_line_lists_its_candidates_by_the_spec` is new with its field.
- **The reviewers' own runs, on this code:** the red team's two scripts and the verifier's change and change back, replaced candidate and earlier build now answer as fixed. The verifier's race case hangs here, and on bbaea864 too, so it says nothing about this round.
- **Mutants:** 15 on the changed rules. 14 killed at first; the survivor, an undecided line written again at every file, was a test that read a folded log: corrected, and killed.
- **Cost:** `test_match_cost.py` passes unchanged.
- **Tests changed because the behaviour did:** the one that held the old decision when the candidates came back. **New regexes:** none. **Population:** none claimed.

## Fresh round (verifier and data safety in one), on fix round 1
- Head 8f3a3ecf: PASS WITH FINDINGS (0 High, 0 Medium, 4 Low), 19 min. Attacks: 6 (6 seeds of 1,500 steps against a plain model; the mark's collisions; false reopening: a next month's statement opened 2 of 48 to 61 decisions, both with real new candidates; openings by hand; imports of formats 1 to 4 made by the older code; 7 mutants, 6 killed).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R1 | Low | a | An import read by a build before S1517 has no marks, so the next file of the account opens its decisions once. A stated limit (A-import B.2): the safe direction, and no released build reads imports. |
| R2 | Low | b | An opening worked out as 0.00 is told as not known. BL-1557. |
| R3 | Low | a | A candidate past the five listed that turns from near to a transfer leaves the decision. BL-1557. |
| R4 | Low | c | No test held a ledger candidate's ids in its mark. `test_a_ledger_candidates_mark_tells_its_ids_apart`. |

## Retro
- 1 verifier round, 1 red-team run, 1 fix round, findings 0H/2M/1L (V2 and F1 are one). Cheaper gate: the brief's own D1 ("a flag is never cleared by a file") had a test for one change and none for two in a row; a property test over random orders of files and decisions would have met V1 before the hand-off.
