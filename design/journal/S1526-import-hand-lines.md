# S1526: import lines added by hand, and edits of postings (A-import I6, part P6)

## Brief
Part P6 of `S1515-import-draft-edits.md` ("Parts", E7, E12, E13 and E17, "Shapes decided here", "Caps", "Acceptance tests", "Neighbours"): that brief binds here, and this one adds only what is P6's own. With it BL-1551, which was to be decided with P6.

- **Policy question** (PROCESS.md §3.1):
  1. **The setups:** a row the reader could not read, a cash entry, and a purchase split over two categories; S1515's table has the first two, A-transactions' step table the third. Outcomes reported: a line added, changed or removed; what each line still needs.
  2. **The family's history:** the session store took two fix rounds in S1515 (P1), decisions one in S1517, the matcher seven in S1510. Here: hand lines are the edits P1 already keeps; the matcher's rules are called, not changed; a line's flag follows the one rule there is (`restatus`).
  3. **What a rule could infer that nobody stated.** No inference is kept:

     | # | The guess | The stated fact acted on instead |
     |---|---|---|
     | E7 | The currency of a line by hand | `import.add_blank`'s `currency`; else the one currency the account's `open` lists, which is what the ledger states; else `CURRENCY_NEEDED`. No later edit fills one in |
     | E12 | Which posting an index means after an earlier edit of the same call | Its place at `expected_revision`, for the whole call. Named twice, or not there: refused |
     | E13 | A changed amount changes the other side; a posting's missing amount is "the rest" | No amount is worked out, mirrored or balanced. What is not stated stays empty and is told as missing (`details`) |
     | E17 | Who typed a line | The caller the kernel admitted, kept on the line (`read_by`), null for the window |
     | H1 | A line by hand is of today, or of the source on the screen | Only what the call states. The window may send today's date (Flow 4); the operation fills in none |
     | H2 | An added posting has the line's currency | It states its own; without one it is told as missing |
     | H3 | A line by hand that no longer has a candidate, after its amount or date was corrected, needs no look | A flag is taken away by a decision only (S1510 RT2-3, BL-1542 (4)). The same for a statement's line whose candidate was a line by hand, now changed or removed |
     | H4 | Two alike lines typed by hand are one line | They are lines of one file to the matcher: never each other's candidate (S1515) |
     | H5 | A statement line's own field sent "as it is" is no change | It is refused like any other value: nothing compares it |
     | H6 | An amount whose sign looks wrong for the account | Never judged: a plus is money into the account, as in the ledger |

- **Goal:** finish an import's table by hand: add a line, complete it, take it away; split a line over several postings and put it together again.
- **Vertical design:** A-import B.2 (`import.add_blank`, `import.drafts.update`, "The Draft", "The session", "Matching"), Flow 4, B.3, B.4, B-J11, J-D4, A-J26; A-transactions B.2.3's step table; shared-layer §2.8.
- **Implements:** ADR-0026, ADR-0027, ADR-0033, ADR-0076; BL-1551.
- **Owner's words this brief rests on:** S1515's, and "Whenever we try to do something clever or make a guess about the data, edge cases come back to bite us".
- **Capabilities:** CAP-IMP-BLANK, CAP-IMP-REVIEW, CAP-IMP-DEDUPE, CAP-IMP-SESSION-PERSIST (each in part).
- **Invariants touched:** INV-06, INV-09, INV-10, INV-14, INV-15, INV-17, INV-21, INV-22, INV-23.
- **Kind and weight:** product code (shipped); Full: a new money input, and the user's review work in the store. Verifier, data-safety and finance red teams, mutants.
- **Write path:** no ledger byte. The bytes protected are the user's review work in `local/<key>/import-sessions/`; a line by hand exists nowhere else, not even in a file that could be read again.
- **Session format:** raised to 6 (new kinds of edit; shared-layer §2.8).
- **Caps:** S1515's: the API's 1 MiB request; an account of 1,024 characters, a currency of 24, an amount of 64 digits; the import's 64 MiB. No count of lines or postings.
- **Dependencies added:** none. **Boards:** none (no screen).
- **Not here:** window-only fields (P7), the row file and `from_rejected` (P8), propose (I8), revalidation and the direct transfer's other half (BL-1529).
- **Acceptance tests:** `backend/tests/importing/test_add_blank.py` (a line by hand from empty to complete, its matches, its removal) and `backend/tests/importing/test_drafts_postings.py` (split and un-split). *Must not pass:* a date, currency or amount nobody stated; the statement's own posting edited or removed; an index read after an earlier removal in the same call; the other side changed with the amount; `remove` on a statement line; a line by hand equal to a saved one, or to a later file's, not flagged; a removed line listed, counted, matched or its id used again; amounts of two currencies or accounts added up; an import of lines by hand told as empty; a line by hand lost by a fold, or its loss not noticed; an older build that opens such an import.
- **Neighbours:** a file or a batch added after a line by hand, and before; a decision on either side of the match; a scope over all lines; a page that ends where the sources end; a removal between two pages; an import with no file at all; a held, a proposed and a discarded import; a repeat; a fold.
- **Expected doc impact:** A-import B.2 (the rows, The Draft, As built, the cost table) and B.7; shared-layer §2.8 (format 6, BL-1551); `capabilities.toml`; `mcp/jobs.py`; contracts and the generated client; the backlog; the roadmap.
- **Open questions:** none that blocks.

## Decisions
- **`details` also covers the other postings** (agent; E13): one whose amount or currency nobody stated is told as missing, on any line. S1515 named only a line by hand's own four. Leaving it untold would pass "a missing amount is the rest" on to the save. Whether Beancount may work one out is an owner's choice for I8 and I10: BL-1570.
- **`needs` has a `details` filter and count** (agent), which S1515's list of filters did not have: a line that blocks the save is never counted and not listed (S1521).
- **`import.add_blank` takes `expected_revision` with a session** (agent), as `import.stage_rows`: a call sent again under a new id after a lost answer adds no second line. B.2's row did not have it.
- **A line by hand's own account is `anchor_account`** (agent): `account` in the same input is the category since S1516.
- **Index 0 has no place in the input** (agent): places start at 1, so the statement's own posting cannot be named (`VALIDATION_FAILED`), rather than refused as read-only. The own posting of a line by hand is changed by its fields, one way.
- **A posting that is not there is `VALIDATION_FAILED` with its place** (agent), not a new code (S1515, hot files): the issue's path says which index.
- **`DRAFT_FIELD_READ_ONLY` names the line too** (agent): a call can edit many.
- **Null is not a value to clear with** (S1516, U1), so ⌘Z of a first date, amount, account or currency is `clear`.
- **Payee and narration are read by the matcher too, so an edit of them on a line by hand matches again** (agent). S1515 named the four other fields. Without it the evidence stays stale until the next file changes it, and a decision then opens for no visible reason.
- **The `h:` ordinal counts the lines by hand of one account and currency** (agent), and follows them when one is removed: like a file of that account would.
- **The lines by hand are file 0 to the matcher, the sources 1 and on** (agent): a file added later changes no line's number, so no tie between candidates turns round and opens a decision.
- **An edit that adds a line says so** (`add`; `Family.makes`), which P1 left to P6: such lines are read from the log alone. Telling them apart by reading the sources would make every page of a large import read all of it.
- **BL-1551:** the fold can state the size of the log it leaves, since it knows what it keeps before its commit point; the row thought it could not. The snapshot holds that size and the one before the rewrite, so a crash between the two is no damage.
- **`sessions.get` and `.list` count the lines by hand** (agent): an import of them alone would read "0 lines" beside its Discard. Cost: its edits read once for each import listed.
- **An import discarded while it is read:** the read asks afterwards whether the import is still there, instead of comparing counts, which says nothing of an import without files (agent).
- **`CURRENCY_UNKNOWN.account` can be null** (agent): the code can be of a posting. Whether a posting's account takes its currency is left to the save, as S1516 left a category's.
- **No undo of `remove`** (agent; S1515, "its id is never used again"): adding the line again is a new line.
- **The step table** of A-transactions (lines 684-687) still gives "the opposite decision" for `add`: its lines change on `next` (S1515, G3). Import's side is stated in A-import B.2.
- **Inferences added:** none.

## Hand-off
Built: `import.add_blank`; in `import.drafts.update`'s `edits`, a line by hand's `date`, `anchor_account`, `amount`, `currency` and `remove`, and `postings` for any line (`app.importing.edits`, `app.importing.judging`, `core.session.postings_after`); lines by hand matched (`operations._rematched`), listed, filtered (`details`), counted and summed (`by_hand`); one error code, `DRAFT_FIELD_READ_ONLY`; session format 6 with the log's size after a fold (BL-1551). Tests: `test_add_blank.py` (B) and `test_drafts_postings.py` (P) in `backend/tests/importing/`, `backend/tests/platform/test_session_hand_lines.py` (S).

- **Seen failing on `ce38d39e`** (its own source by `PYTHONPATH`, `app.__file__` checked there): 111 of the first 136 cases. The 25 that pass are shapes refused already as unknown fields. Three tests were added later: the random order of calls, the damaged line and one regrouping of cases.
- **Checks and their must-not-pass tests:**

  | Check | Test |
  |---|---|
  | Nothing is filled in; the currency is stated or the account's only one (E7, H1) | B `test_an_empty_line_states_nothing_nobody_gave`, `test_the_currency_is_the_one_stated_or_the_accounts_only_one` |
  | No other posting follows an amount; what is missing is told (E13, H2) | B `test_a_line_is_completed_and_the_other_side_never_follows`, `test_the_filter_for_missing_details_lists_what_it_counts`; P `test_nothing_is_balanced_or_filled_in` |
  | The anchor check, as the line stands after the call; decimals; both sides on one account | B `test_a_line_that_cannot_be_is_refused_and_nothing_is_made`, `test_what_the_line_cannot_be_is_refused_whole`, `test_the_account_cannot_become_one_the_other_side_has` |
  | A statement's own fields and its removal (H5), in the operation and in the fold | B `test_a_statements_own_fields_are_never_edited`, `test_the_fold_never_changes_a_statements_own_fields`, `test_a_scope_has_no_place_for_a_lines_own_fields` |
  | The statement's own posting; one way, one name (E12) | P `test_an_edit_of_another_shape_is_refused`, `test_the_category_is_given_one_way` |
  | An index is a place as the caller read it (E12) | P `test_every_index_is_the_one_the_caller_read`, `test_a_removed_posting_comes_back_where_it_was`, `test_what_does_not_fit_the_line_is_refused_with_its_place` |
  | A posting's account and currency | P `test_an_account_or_currency_the_books_do_not_know_is_refused` |
  | Flagged like any line (A-J26), by the edit that completes or changes it; the flag stays (H3); never each other (H4) | B `test_a_line_equal_to_a_saved_one_is_flagged_by_the_edit_that_completes_it`, `test_an_edit_matches_the_line_anew_and_opens_its_decision`, `test_a_files_line_and_a_line_by_hand_list_each_other_whichever_came_first`, `test_lines_by_hand_are_never_each_others_candidate_and_have_keys_of_their_own` |
  | In any order of calls, each line's candidates by a brute-force list from the spec | B `test_after_any_calls_each_line_lists_what_the_spec_says` |
  | A removed line is nowhere, its id not used again | B `test_a_removed_line_is_gone_from_every_list_count_and_match` |
  | No line skipped, listed twice, or on an empty page | B `test_pages_hold_the_files_lines_then_those_by_hand_each_once` |
  | No sum over accounts, currencies or with a file | B `test_lines_by_hand_are_a_group_of_their_own_by_account_and_currency` |
  | Never told as empty; discarded or damaged told as such | B `test_an_import_of_lines_by_hand_alone_is_not_told_as_empty`, `…discarded_while_it_is_read_is_gone_never_empty`, `test_a_damaged_line_by_hand_is_damage_never_a_smaller_import` |
  | Who typed it (E17); whose import; stale; held; proposed; a repeat | B `test_an_ai_apps_line_says_who_typed_it_and_no_input_does`, `test_a_line_sent_again_under_a_new_id_adds_nothing`, `test_a_line_in_a_proposed_import_drops_its_plan_and_a_held_one_takes_none`, `tests/architecture/test_stage_request_id.py` |
  | A fold keeps it; a lost kept line is damage, a crash's leftover is not (BL-1551); an older build | S `test_a_lost_line_a_fold_kept_is_damage_to_every_read_and_call`, `test_a_crash_before_the_log_is_written_again_is_no_damage`, `test_an_earlier_builds_folded_session_reads_whatever_its_log_holds`; B `test_folds_change_nothing_that_is_read_of_a_line_by_hand`, `test_an_older_build_finds_an_import_with_a_line_by_hand_not_there` |
- **Mutants:** 67 on these checks, the fold, the matching, the totals and the store's size check. 66 killed, on the first run counted. The survivor, `import.add_blank`'s own look at the revision, is equivalent: the store judges the same revision again before it writes. A first run was stopped and is not counted: tests were edited while it copied the tree.
- **Tests changed because the behaviour did:** the lists and counts of operations, tools and codes; format 6 for 5, and 7 for the later build's; the store's tests make a line by hand with `add`; a statement line's `date` and `amount` left the list of unknown fields of `test_drafts_update.py` (now `DRAFT_FIELD_READ_ONLY`); drafts written out in unit tests state their date and postings; one of the store's tests fails the log's rewrite at the file call.
- **Contracts:** the new operation and code; a draft's `source_id`, `row`, `date`, and its postings' parts can be null, and it has `read_by`; `details` in `needs`, the filter and the counts; `by_hand` and `by_hand_not_summed`; `CURRENCY_UNKNOWN.account` can be null, and its message no longer says "the statement's".
- **Windows minutes:** about 4.2 for the two importing files together (34 s here, where `test_drafts_update.py` and `test_drafts_decide.py` take 67 s and 8.2 min there), seconds for the store's. `importing` would reach about 24.7, so there is a new shard, `importing-drafts`: about 12.4, with `importing` at 16.3 and `importing-operations` at 17.4.
- **Not covered:** a disk that loses more than the store's own power model tests; the price of a line in two currencies (D10).
- **Population:** none claimed. **New regexes:** none. **Dependencies:** none.
- **A pass on rerun:** `test_ofx_hostile.py::test_the_linear_time_guard_fails_a_quadratic_pass`, a timing test of the OFX reader that this slice does not touch, failed once in the whole run beside another push and the mutants (load 10 to 16), and passed alone.

## Verifier
- Round 1, head `c3d56acd`: PASS WITH FINDINGS (0 High, 0 Medium, 7 Low). 26 mutants, 22 killed.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | Low | e | A refusal by the ledger did not say which of several edits it was about. Fixed: its `issues` name the edit or the posting (`test_a_refusal_of_one_edit_of_several_names_it`, `test_an_unknown_currency_is_told_with_its_posting_whichever_it_is`). |
| V-2 | Low | d | Four messages spoke of a statement or a rule a line by hand does not have. One wording for both (`test_a_refusal_speaks_of_no_statement_or_rule_a_line_by_hand_does_not_have`). |
| V-3 | Low | d | A file added while a reader is among the lines by hand is not on the pages that follow. A stated limit (A-import B.2). |
| V-4 | Low | c | No test held a flagged, undecided line out of `to_save`. `test_a_flagged_line_by_hand_is_in_no_sum_to_save_until_it_is_kept`. |
| V-5 | Low | c | No test held the second posting's currency. V-1's second test. |
| V-6 | Low | d | The docstring of `FORMAT` was a format behind. Corrected. |
| V-7 | Low | d | The guide's job for editing did not name splitting, completing or removing. Corrected. |

- Round 2, fresh, head `40e287d4`: PASS WITH FINDINGS (0 High, 0 Medium, 4 Low). Round 1's findings closed. 800 random sequences against its own model of the decisions, 250 of file lines against `ce38d39e`, 400 random stores; 27 mutants, 24 killed, two of the rest equivalent or unreachable.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| W-1 | Low | a | An edit's own `remove: 1` (not `true`) removes the whole line by hand. The same kind of fault as FR-2, so the owner was asked. Fixed: `true` alone removes a line (`test_a_line_is_removed_by_true_alone`) |
| W-2 | Low | b | A read that a call lands in can give one state's revision with the next one's lines; older than the slice but for `sessions.get`. BL-1572 |
| W-3 | Low | d | A-import said every refusal of one edit of several names its place: worded as it is |
| W-4 | Low | c | No test held that a refusal not about the call gets no place in it: `test_a_refusal_that_is_not_about_the_call_gets_no_place_in_it` |

- Round 3, fresh, head `348e0993` (fix round 2 alone): PASS, no finding. 20 wrong values in five places over HTTP and ten over MCP, all refused with nothing applied; the contract unchanged; 4 mutants, 3 killed, one equivalent. Two older loose inputs: BL-1573.

## Data-safety red team
- Run 1, head `c3d56acd`: PASS WITH FINDINGS (0 High, 0 Medium, 3 Low, and one older fault). 1,060 fuzz seeds with faults.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | b | The log was read twice for a whole read, so a call landing between showed half of a scope. Fixed: one pass (`test_a_call_that_lands_while_all_is_read_is_read_whole_or_not_at_all`). |
| F2 | Low | e | At the size bound a line by hand could be neither completed nor removed. Removal goes through (`test_at_the_size_limit_a_line_by_hand_can_still_be_removed`); the rest is a stated limit and BL-1571. |
| F3 | Low | a | `import.sessions.get` and `.list` told an import discarded meanwhile as open with 0 lines. Fixed: asked again after the count (`test_an_import_discarded_while_its_lines_are_counted_is_gone`). |
| P1 | Low | e | Older: a create raises `IndexError` for a failed folder sync. It is BL-1552's first fault, met again; added there. |

## Finance red team
- Run 1, head `c3d56acd`: PASS WITH FINDINGS (0 High, 1 Medium, 2 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| FR-1 | Medium | a | A decision stood when an edit changed the line's match past the five candidates listed. Fixed: a line by hand's mark has its date, amount and payee, and its own date and payee count where not all are listed (`test_a_line_that_becomes_an_unlisted_entrys_equal_opens_its_decision`, `test_an_unlisted_line_by_hand_that_changes_opens_the_others_decision`, `test_a_line_that_moves_to_an_unlisted_entrys_day_opens_its_decision`). |
| FR-2 | Low | a | `{"remove": true}` removed posting 1. Fixed: the three places are strict integers (`test_a_posting_to_remove_is_named_by_a_whole_number`, `test_an_edit_of_another_shape_is_refused`). |
| FR-3 | Low | d | -3 written as -3.00 opened a decision at a later, unrelated edit. Fixed: a line by hand's amount counts by its value (`test_a_decision_stands_while_nothing_of_its_match_changes`, `test_an_amount_written_another_way_opens_no_decision_beyond_the_five_listed`). |

## Decisions, fix round 1
- **A line's own date and payee count only when it has more candidates than are listed** (agent; FR-1). With all of them listed, what is said of each stands in the list and is compared as it is, so a payee that changes nothing opens nothing. With more, the unlisted ones are counted and never read, so the decision opens when the line's own date or payee changes, though none of them may read otherwise: the safe direction, stated. Rejected: counting the same payees over the whole crowd in the matcher, which is exact for `same_details` but not for the days apart, and a new part of the matcher.
- **A file's line keeps its mark** (agent): it is matched as it was read, so its id is enough, and no decision on a file's line is opened by this change but through the next item.
- **A list of candidates is compared without its amounts** (agent; FR-3): the mark holds each one's, a line by hand's by value, so they say nothing more (a mutant showed it). A decision an earlier build made on a line with a candidate is therefore opened once (stated). The amount shown on another line stays as it was written before, until its candidates are listed again: equal, and written another way.
- **A call passes the size bound when every edit in it is a removal** (agent; F2), by the store's own rule for calls that take away: 1 MiB in all.
- **`ACCOUNT_UNKNOWN` gets no place** (agent; V-1): its details name the accounts.
- **Inferences added:** none.

## Hand-off, fix round 1
- **Seen failing on `c3d56acd`:** 18 cases, for the reasons they name. V-4's test passes there: the reviewer's mutant stands for it. Two tests came later, for mutants: a line that moves to an unlisted entry's day, and a posting to remove on a split line.
- **Checks and their must-not-pass tests:** the three tables above.
- **Mutants:** 26 on the changed lines, the reviewers' two among them. 21 killed at first. Of the 5 survivors four got a test (the line's own date; its own facts when a file is added; `remove: true` where another posting would stay; edits a crash left behind a fold, read in the one pass) and are killed; the fifth, the amounts in the compared list, showed code that did nothing: now removed, and the mutant that puts them back is killed.
- **Tests changed because the behaviour did:** none.
- **Contracts:** the words of four codes and of the tool; no shape.
- **New regexes:** none. **Population:** none claimed.

## The owner's options note (2026-12-31)
Options note: the owner was asked: "I6 P6: an AI app can delete a hand-added import line by a small slip. A hand-added line is removed by sending `remove: true`, but the check also accepts `remove: 1`. An app that means "remove posting 1" but puts it in the wrong place would delete the whole line, for good. A. Accept only `true` (recommended): a tiny change with a test and a short review. B. Leave it: land now, with the slip recorded as a known limit. C. Take out permanent removal: a hand-added line could only be left out, like a statement line. That's simpler and can be undone, but unwanted lines stay in the import, and undoing an added line would need a new design." Answer: "A,A,A", the first for this question.
- The third "A" answers BL-1570: an import's line may not leave one amount empty for Beancount to work out; it stays reported as missing ("Keep flagging it as missing (recommended): nothing is saved that nobody saw as a number").

## Decisions, fix round 2
- An edit's `remove` takes the JSON value `true` and nothing else: a check before the type's own, since `Literal[True]` takes what equals it. The contract is unchanged (`const: true`). (owner: "A", 2026-12-31)
- `scope: {"all": 1}` is taken as `true` too, since S1516 (W-1): it says what it means and removes nothing, so it stays. (agent)

## Hand-off, fix round 2
- Tests first: `test_a_line_is_removed_by_true_alone` fails for 1 and 1.0 on 50e39f81.

## Retro
- Build 95 min, fix 65 min, 3 verifier rounds, 2 red teams, findings 0H/1M/16L. Cheaper gate: strict input types by an architecture test (BL-1573) would have found FR-2 and W-1. Process checks: check_fix_rounds 1 catch / 0 false positive (the options note stood under a heading it takes for the round)
