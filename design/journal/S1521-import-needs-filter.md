# S1521: the `needs` filter and the chips' counts (A-import I6, part P4), and two small gaps in decisions and totals

## Brief
Part P4 of `S1515-import-draft-edits.md` ("Parts", "Shapes decided here", "Caps", "Acceptance tests", "Neighbours"): that brief binds here, and this one adds only what is P4's own. With it BL-1557 (S1517's fresh round, R2 and R3).

- **Policy question** (PROCESS.md §3.1):
  1. **The setup:** every import with a flagged line or a line without a category: the chips above the table, and an AI app that reads "what needs review" (A-import, "The AI path", step 2). A filter shows lines and decides none. Outcomes reported: a count per filter, each the length of the list it stands for.
  2. **The family's history:** S1517 (decisions) took one fix round, S1510 (the matcher) seven, S1515 P1 (the store) two. Here: no store change, no new stored fact but one more fact in a candidate's mark, and one function that says which filters a line is under, read by the filter, the chips' counts and the footer's counts, and by the Save gate later (I8).
  3. **What a rule could infer that nobody stated.** No inference is kept:

     | # | The guess | The stated fact acted on instead |
     |---|---|---|
     | F1 | A line with a candidate is a copy | `duplicate` is "has a candidate, decided or not" (S1515): `status.match` is there. The field's text says that it is no verdict |
     | F2 | A line whose candidates went away needs no look | `review` is "flagged and not decided" as `shown_status` says it: such a line is under `review` (its decision was opened again) and not under `duplicate` |
     | F3 | A line left out without a category still needs one | "A line left out needs nothing" (S1515; S1517): it is under `left_out`, and under `duplicate` when it has a candidate |
     | F4 | A line on the uncategorised account named in Settings "needs a category" | "'Needs a category' means that side is still empty" (A-import, "Finance meaning"): only a posting without an account |
     | F5 | A line an AI read needs review | [A-J4]'s set "also holds lines an AI read" is placed in EM12 (A-email-import B.3, item 5), whose lines are in the window's import. Until then `review` is S1515's: flagged and not decided. Nothing in the answer says an AI-read line was checked |
     | F6 | Where the next page starts, from how many lines were listed | The cursor names a place in the import (a source and a place in it), never a place in the filtered list, which moves when a line is decided |
     | F7 | "No more lines" from a page that came back short | Every page reads the import to its end: there is a next page exactly when a later line is under the filter in that same read |
     | F8 | A candidate past the five listed is the same as before (BL-1557 (2)) | Its mark also holds whether another leg of its transaction carries another account's key, the stated fact that makes it "the other half of a transfer" |
     | F9 | An opening of 0.00 has a sign (BL-1557 (1)) | Zero has none: it is answered as 0.00 |

- **Goal:** list only the lines that need review, need a category, have a candidate, or are left out, and say how many there are of each.
- **Vertical design:** `design/specs/verticals/A-import.md` B.2 (`import.drafts.list`, `import.drafts.totals`, "The Draft"), Part A items 1 (A-J4), 4 (the chips) and 5 (A-J23, B-J17), "The AI path".
- **Implements:** BL-1503, BL-1557; B-J17.
- **What each filter means** is stated in S1515, "Shapes decided here": `review` = flagged and undecided; `category` = a posting without an account; `duplicate` = has candidates, decided or not; `left_out`; "A line left out needs nothing."
- **Not here:** the chips by evidence ("Same bank ID", "Possible other half of a transfer", "Possible duplicate" apart; Part A item 4). B.2 states no filter for them, and a count without its list is what this slice must not give. A backlog row for I10, with the question. Also not here: `details` (hand lines, P6), the Save gate (I8), [A-J4]'s AI-read lines (EM12).
- **Capabilities:** CAP-IMP-REVIEW, CAP-IMP-DEDUPE (in part).
- **Invariants touched:** INV-06, INV-14.
- **Kind and weight:** product code (shipped). The filter and the counts are **Light** (S1515; PROCESS.md §3.5, "Other product code"): they read, and write and compute no money. **BL-1557 (2) makes the slice Full** by the same table: the mark settles whether a decision stands, and so which lines are saved, and S1517 weighed that mechanism Full; this hardens it, on a class (a) finding (R3). By §3.5 item 5 each part takes its own row: P4 the verifier; BL-1557 (2) the verifier, the data-safety red team and mutants. BL-1557 (1) corrects a figure told as "not known"; it is no new finance meaning or input.
- **Write path:** no ledger byte. BL-1557 (2) protects the user's decision in `local/<key>/import-sessions/`: never applied to other candidates than those it was made about.
- **Session format:** unchanged (5). The mark is another number for a ledger candidate, not another shape.
- **Caps:** `needs` is one of four words; the page limit. A filtered page reads the import once (at most 64 MiB), as the totals do.
- **Dependencies added:** none. **Boards:** none (no screen).
- **Acceptance tests:** `backend/tests/importing/test_drafts_needs.py`; cases in `test_drafts_totals.py` and `test_drafts_decide.py`. *Must not pass:* a line skipped or listed twice when another is decided between two pages; a line counted and not listed, or listed and not counted; a filter that differs from a brute-force list; a cursor of one filter read under another; another caller's import; an empty list for an import discarded meanwhile; a statement with closing and sum of 0.00 whose opening of 0.00 is "not known"; a sixth candidate whose other leg gains an import key and leaves the decision standing.
- **Neighbours:** a decision, a decision taken back, a category given and a file added between two pages; a source given with the filter; a page that ends on the last line under the filter; no line under it; a read that stops, meets damage or meets a discard; a cursor kept from before this slice (`parse_file`'s stored answer holds one).
- **Expected doc impact:** A-import B.2 (the two rows, As built, the cost table) and B.7; `capabilities.toml`; contracts and the generated client; the backlog.
- **Open questions:** none that blocks; the chips by evidence go to the orchestrator with their row.

## Decisions
- **The counts are in `import.drafts.totals`, as `needs`** (agent): the spec's row for it said they come there with P4, and the totals already read the import once (B-J17). Named by the filter's values, so a chip and its list are asked for with one word.
- **`total` of a filtered page is the lines under the filter** (agent), as `Page` defines it.
- **A filtered page reads the import once, through the store's `drafts`** (agent): the page, its total and "is there another" are then of one state. Rejected: a filtered read in the store, which would make P4 a change of the store (Full); two reads, one to find the lines and one to fetch them, between which a decision can land; page after page until one is full, which reads the edit log each time.
- **The cursor keeps its shape without `needs`** (agent): `import.parse_file`'s stored answer holds one, and a repeat of that request gives it out again. With `needs`, its filter field is `<needs>:<source or nothing>`; a source's id is a UUID, so no two filters write the same.
- **An import discarded while a filtered page is read is `SESSION_UNKNOWN`** (agent), as for the totals: "no line needs review" would be a false outcome.
- **The mark takes the fact the matcher reads** (agent; BL-1557): `other_leg_keyed` as the candidate has it, by a key on another leg or by a legacy id that `source_account` gives to that leg. A change of a ledger candidate's mark opens decided lines once in an import an earlier build read; the limit S1517 already states (R1), and no released build reads imports.
- **The chips by evidence are BL-1567**, not built (agent): their meaning is not stated where two kinds of evidence meet on one line, or for a decided one.

## Hand-off
Built: `needs` on `import.drafts.list`, `needs` in `import.drafts.totals`, `filters_of` (`app.importing.core.session`), BL-1557. Tests: `backend/tests/importing/test_drafts_needs.py`, unless another file is named.

- **Seen failing on 0f49724f's source:** 13 of the 15 in the new file (the input has no `needs`), and BL-1557's three cases for the reason each names. The two that pass are guards: a cursor from before the filter, and a word that is no filter.
- **Checks and their must-not-pass tests:**

  | Check | Test |
  |---|---|
  | Each filter against a brute-force list written from the spec's words; the counts; page sizes 1, 3 and all; one source | `test_each_filter_lists_and_counts_what_a_brute_force_list_does` |
  | No line skipped or listed twice while others change between pages | `test_no_line_is_skipped_or_listed_twice_while_others_change_between_pages` (each filter), `test_each_line_decided_as_it_is_listed_leaves_none_unlisted` (and a file added) |
  | Opened again with no candidate: `review`, not `duplicate` (F2) | `test_a_line_opened_again_with_no_candidate_left_needs_review_and_is_no_duplicate` |
  | A cursor under its own filter only; one from before still reads on | `test_a_cursor_is_read_only_under_its_own_filter`, `test_a_cursor_kept_from_before_the_filter_still_reads_on` |
  | The caller's own import; an unknown source; a word that is no filter | `test_an_ai_app_filters_its_own_import_and_no_other`, `test_a_filter_is_one_of_the_four_words` |
  | A stop, damage, a discard during the read | `test_a_read_that_stops_or_meets_damage_lists_nothing`, `test_an_import_discarded_while_it_is_read_is_gone_never_empty` |
  | A sixth candidate that becomes a transfer's other half (BL-1557) | `test_drafts_decide.py`: `test_a_candidate_past_the_five_listed_that_becomes_a_transfer_opens_the_decision_again`, `test_a_ledger_candidates_mark_tells_a_transfers_other_half_apart` |
  | An opening of 0.00 (BL-1557) | `test_drafts_totals.py`: `test_the_opening_of_a_file_read_by_an_earlier_build`, its fourth case |
- **Mutants:** 20 on the filters, the cursor and paging, the counts, the discard, the mark and the opening: all killed (one by its time limit, a page that never moved on; the tests now stop at the first line listed twice).
- **Cost:** on 20,000 lines a filtered page takes 0.1 to 0.3 s, the totals 0.16 s (one run on this machine); on 200 lines 0.01 s.
- **Tests changed because the behaviour did:** the totals' set of keys, and the encoder's example of the totals, have `needs`.
- **Seen while building:** the tests of `import.drafts.*` build the app anew at every call, which is most of their time: the new file took 170 s of test time so and 6 s with one app kept per test (its `OneApp`). The same change in `tests/transactions/support.py` and `session_support.py` would shorten the Windows import group.
- **Population:** none claimed. **New regexes:** none.

## Verifier
- Round 1, head 17174eed: PASS WITH FINDINGS (0 High, 0 Medium, 4 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | e | RT-L4, below. |
| V2 | Low | c | The test's `review` left out a line flagged, never decided, whose candidate went. `test_a_line_flagged_and_never_decided_stays_under_review_when_its_candidate_goes`. |
| V3 | Low | c | No test held a filtered page's `session_revision`. `test_a_pages_revision_is_never_later_than_its_lines`. |
| V4 | Low | d | BL-1567 asked what the spec already said (Flow 1 step 3 and "Finance meaning": "Possible duplicate" is not `duplicate`). The row is corrected and holds the owner's answer; Flow 1 step 3 follows it. |

## Data-safety red team
- Run 1, head 17174eed: PASS WITH FINDINGS (0 High, 0 Medium, 4 Low). Among its attacks: the full list of candidates against the digest, over 75,000 random changes.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT-L1 | Low | a | A candidate past the five listed whose id the bank now repeats left the decision standing. Fixed: the mark holds the matcher's answer (`test_a_candidate_past_the_five_listed_whose_id_the_bank_now_repeats_opens_the_decision_again`). |
| RT-L2 | Low | a | Every count is 0 while unread rows still block the save. Said in `filters_of`, B.2 and the fields' texts; the totals give each file's `unread_rows`; I8's row has the must-not-pass test. |
| RT-L3 | Low | b | `filters_of` trusted the stored flags. Fixed: `shown_status` derives both from the match, the decision and the postings (`test_a_flag_a_writer_forgot_clears_nothing`). |
| RT-L4 | Low | e | The other leg's key entered the mark of a candidate with a key of its own, and opened a decision though nothing changed. Fixed with RT-L1 (`test_another_legs_key_opens_nothing_where_the_matcher_does_not_read_it`). |

## Decisions, fix round 1
- **The mark is made from the matcher's own answer** (agent): `app.domain.match` adds to a line's sum, beside each candidate's own mark, a digest of what it finds that candidate by. A candidate that shares an id is always read, so its `_evidence` goes in as answered; a transfer's other half is one fact of the candidate, in the prefix sums; what is left (`same_details`, `nearby`) follows from the candidate's date and payee, which its own mark stands for. Import adds no fact of its own any more. Rejected: a second patch in Import for the repeated id, which would work the matcher's rule out twice.
- **A candidate's ids left its own mark** (agent): an id the line shares is in the matcher's answer; one it does not share says nothing of the line and opened decisions for nothing. S1517's R4 is held at the line's mark now (`test_a_lines_mark_tells_a_ledger_candidates_ids_apart`).
- **`review` and `category` are derived in `shown_status`**, not only in `filters_of` (agent), so a line's `needs` and the filter it is under cannot differ. The stored flags stand beside them: nothing else tells a line that was flagged and lost its candidate undecided, and JB-10's category that is no longer open will be such a flag.
- **`unread_rows` comes from what each source already keeps** (agent; `buckets.counts.rejected`, over all its batches). When "Leave these out" for a file's unread rows exists (S1515, G2), it must be told apart there.

## Hand-off, fix round 1
- **The red team's comparison again** (its `fuzz_mark.py`, seeds 1 to 3, 25,000 changes each): 34,426 changes of a fact, no decision left standing; no change of a fact, no decision opened. Before the ids left the marks, 3,057 were opened for nothing.
- **Checks and their must-not-pass tests:** the two tables; the mark against the spec's own list, both ways and across examples: `tests/domain/test_match.py`, `test_every_line_lists_its_candidates_by_the_spec`; the unread rows: `test_drafts_totals.py`, `test_rows_that_could_not_be_read_are_told_beside_counts_of_nothing_left_to_do`.
- **Mutants:** 17 on the mark, the derived flags, the unread rows and the page's revision. 16 killed at first; the survivor, a digest that does not say whose evidence it is, got a test (`test_a_lines_mark_tells_which_candidate_is_the_transfers_other_half`) and is killed.
- **Tests changed because the behaviour did:** the mark's two unit tests of S1517 and S1521 are asked through the matcher; the totals' examples have `unread_rows`.
- **New regexes:** none. **Population:** none claimed.

## Fresh round (verifier and data safety in one), on fix round 1
- Head bd1fa72a: PASS WITH FINDINGS (0 High, 0 Medium, 4 Low, and 1 Low older than the range). Closed on S1523's branch, in a commit of its own, with tests, words and rows; the mark itself is not changed again.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R2-1 | Low | a | `content_hash` joins its texts with `\|` unescaped, so one moved between payee and narration changes no mark, and a candidate past the five listed can turn from `nearby` to `same_details`. A stated limit (`matching._mark`, A-import B.2), and BL-1569 with the fix; the hash's format is frozen (INV-21). |
| R2-2 | Low | c | Two mutants of `_mark` survived, without the content and without the amount. `test_an_unlisted_candidate_that_changes_in_place_opens_the_decision_again` (payee, date, amount) kills both. |
| R2-3 | Low | d | The words of `needs` and both tools' summaries say that unread rows are under no filter, and that the totals count them. |
| R2-4 | Low | d | A-import still said that no filter is stated for the chips by evidence. S1523 builds them, and its commit corrected the text. |
| R2-5 | Low | e | Older than the range: an import staged before S1510 answers `INTERNAL` in `import.drafts.list` and `.totals`. A stated limit, since no released build reads imports: BL-1555, which now names both; `matching.earlier_line` no longer reads as support. |

## Retro
- 2 verifier rounds, 1 red-team run (the fresh round for both in one), 1 fix round, findings 0H/0M/12L (V1 and RT-L4 are one). Cheaper gate: the red team's comparison of the full candidate list with the digest; a property test that compares the two would have met RT-L1, RT-L4 and R2-1 at S1517, where the mark was made.

## Landing
- Verified heads: 17174eed (verifier round 1 and red-team run 1, 0 High, 0 Medium); bd1fa72a (fresh round on fix round 1, 0 High, 0 Medium); e39366c3 closes its five Low findings with words, rows and tests, and was read again with S1523. Landed with S1522 and S1523 as one stack.
