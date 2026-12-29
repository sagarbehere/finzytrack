# S1516: an import's drafts take texts and categories (A-import I6, part P2)

## Brief
Part P2 of `S1515-import-draft-edits.md` ("Parts", "Shapes decided here", "Caps", "Acceptance tests", "Neighbours"): that brief binds here, and this one adds only what is P2's own.

- **Policy question** (PROCESS.md §3.1): answered in S1515's Brief, items 1 to 3 (the rows "`drafts.update`, one line" and "`drafts.update`, `scope`"; E11 and E15). The guesses met while building, and the stated fact used instead:

  | # | The guess | The stated fact acted on instead |
  |---|---|---|
  | E11 | Which posting is "the category" | The only one besides the statement's own; with several, `SEVERAL_CATEGORIES` and nothing changes |
  | E15 | The payee you typed is the payee the bank wrote | The text as read is kept beside the edit (`as_read`), and matching reads that |
  | U1 | A field sent as null means "empty it" (AI apps often fill unused fields with null) | Null is "not given", as in a Transactions step. Taking a category away is asked by name: `clear: ["account"]` |
  | U2 | An `excluded` line the import does not hold can be ignored | The whole call is refused (`IMPORT_LINE_UNKNOWN`): the caller meant a line, and it would have been changed |
  | U3 | "All" means the lines still without a category | `all` is every line, as it says. "The remaining 40" is sent as those 40 ids |
  | U4 | Two edits of one line in one call: the later wins | Refused; each line is named once |

  No inference is kept.
- **Goal:** give categories, payees, narrations, tags, links and a flag to an import's lines, one by one or many in one call.
- **Vertical design:** A-import B.2 (`import.drafts.update`), B.3, B.4; shared-layer §2.8.
- **Implements:** ADR-0027, ADR-0033; J-D1, J-D3, J-D4, B-J11, T2, T3.
- **Capabilities:** CAP-IMP-REVIEW, CAP-IMP-SESSION-PERSIST (in part).
- **Invariants touched:** INV-09, INV-10, INV-14, INV-15, INV-22, INV-23.
- **Kind and weight:** product code (shipped); Light by S1515's table; checked again at the diff (Decisions).
- **Write path:** no ledger byte. The user's review work in the session store, which is called as it is.
- **Dependencies added:** none. **Boards:** none (no screen).
- **Not here:** decisions (P3), `needs` filter (P4), `stage_rows` (P5), hand lines and posting edits (P6), window-only fields (P7); the matches a category edit brings (BL-1529).
- **Acceptance tests:** S1515's P2 line, `backend/tests/importing/test_drafts_update.py`. Also must not pass: a proposed import that keeps its plan; a call at the size limit told as "file not added"; a scope whose text times its lines is built in memory past the limit.
- **Neighbours:** a file added after the edits (its matches read the text as read, and the edits stay); a repeat of the request; the window's discard of an AI app's import; a held import; a fold between two edits.
- **Expected doc impact:** A-import B.2 (the row, As built, the cost table) and B.7; `capabilities.toml`; `mcp/jobs.py`; contracts and the generated client; the backlog.
- **Open questions:** none.

## Decisions
- **`DRAFT_FIELD_READ_ONLY` moves to P6** (agent). S1515 lists it under P2. A statement line's date, amount, currency and account have no field in P2's input, so they are refused as unknown fields (`VALIDATION_FAILED`). The code would need fields every line refuses. P6 brings the first field some lines take and others refuse.
- **`except` is named `excluded`** (agent), as Transactions' scope already names it. A-transactions' step table still says `except`; its lines are changed on `next` (S1515, Expected doc impact).
- **`clear: ["account"]`** (agent; U1), as a Transactions posting edit clears a part. ⌘Z of a first category needs it. Rejected: `account: null`, which an app that fills unused fields with null would send by accident, and which the request digest cannot tell from a field left out.
- **The edit is stored as its own small operation** (agent; S1515, "`fold_draft` knows only `set`"). Rejected: the resolved fields as a plain `set`. It copies each line's candidates (about 2 KB) into every category edit, so "all" on a large flagged import could pass the 64 MiB.
- **`as_read` is stored and not answered** (agent). It is what matching reads; no screen or tool needs it yet. A line's evidence can then say "same payee" beside a payee the user changed. I10 answers it if its comparison shows that.
- **The import is read once per call** (agent): the store finds a line by place, not by id, and the store was not to change. Measured: a one-line edit takes about 0.3 s on 100 lines (the test client included) and 0.4 to 0.5 s on 20,000. BL-1553.
- **Two older messages changed** (agent): `IMPORT_TOO_LARGE` said "this file was not added" and `SESSION_HELD` "cannot be discarded"; both would be false for an edit.
- **No session format change** (agent; wrong, corrected in fix round 1): a build before this one reads an edit's new operations as nothing, so it would show the import without its new categories, and drop them if it folds. The format number is in `sessions.py`, which was not to change, and no released build reads imports. Stated in A-import B.2.
- **Weight, checked at the diff:** Light for the operation, its input and the error codes. **One part is on a Full row by its letter:** A-import B.3's "Session store" row asks Full with mutants "on the fold and the revision check", and P2 adds operations to Import's fold (`core.session.fold_draft`), which decides how stored review work reads. The store itself is unchanged. Mutants were run on both; whether the data-safety red team looks at the fold too is the orchestrator's call.

## Hand-off
Built: `import.drafts.update` (`edits`, `scope`), its input `app.importing.edits`, the fold's `account`, `tags`, `links` and `as_read`, three error codes. Tests: `backend/tests/importing/test_drafts_update.py`, unless another file is named.

- **Seen failing on eccb2e7c** (its own source, `app.__file__` checked there): every test, since the operation is missing (`ROUTE_NOT_FOUND`), but the unit test of the fold, added later for a mutant.
- **Checks and their must-not-pass tests:**

  | Check | Test |
  |---|---|
  | The revision, before the lines are judged | `test_a_stale_revision_is_refused_before_anything_else_is_judged` |
  | A declared account | `test_an_account_the_ledger_does_not_declare_is_refused` |
  | Every named and excluded line is there; all or nothing | `test_one_line_the_import_does_not_hold_refuses_the_whole_call` |
  | One category (E11) | `test_a_line_with_several_categories_is_never_guessed`, `test_the_fold_leaves_a_line_with_several_categories_as_it_is` |
  | An excluded line is not reached | `test_a_scope_over_all_reaches_every_line_but_the_excluded` |
  | The text as read (E15) | `test_a_payee_edit_never_changes_a_lines_evidence`, `test_a_fold_after_the_edits_changes_nothing_that_is_read` |
  | Null, date, amount, a decision, two edits of a line, a lone surrogate | `test_a_category_is_taken_away_by_name_only`, `test_a_change_of_another_shape_is_refused`, `test_a_text_no_answer_could_be_written_with_is_refused` |
  | The caller's own import; held; proposed; a repeat | `test_only_the_owner_edits_an_import`, `test_a_held_import_is_not_edited`, `test_an_edit_of_a_proposed_import_drops_its_plan`, `test_a_repeat_answers_the_first_answer_after_later_edits`, `tests/architecture/test_stage_request_id.py` |
  | The size, before a scope's edits are made and in the store | `test_a_scope_larger_than_the_limit_is_refused_before_its_edits_are_written_out`, `test_an_edit_past_the_size_limit_changes_nothing_and_speaks_of_no_file` |
- **Mutants:** 25 on the operation, its input and the fold. 22 killed at first; the 3 survivors (a revision later than the import's, the owner check behind the store's, the fold on a split line) each got a test and are killed.
- **An AI app's refusal** gives the line ids plain (`TRUSTED_DETAILS`): they are the store's, or the caller's own held to the id pattern.
- **Population:** none claimed. **New regexes:** none. **Tests changed because the behaviour did:** the lists and counts of operations, tools and codes.

## Verifier
- Round 1, head 48225fa9: PASS WITH FINDINGS (0 High, 1 Medium, 2 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | Medium | a | A build before this one read an edited import as if the edits were not there, and its next fold deleted them. Fixed: session format 4, which that build finds not there (`test_an_older_build_finds_an_edited_import_not_there_and_changes_no_byte`). |
| V-2 | Low | b | A line took its own statement account as its category. Refused, by line and by scope, naming the lines (`test_a_lines_own_statement_account_is_no_category`). |
| V-3 | Low | e | At the size limit, emptying a long text is refused too. A stated limit (A-import B.2; BL-1553). |
| Question | – | a | A scope whose `excluded` leaves no line answered "changed 0", raised the revision and dropped a held plan. Refused (`test_a_scope_that_reaches_no_line_is_refused`). |

## Data-safety red team
- Run 1, head 48225fa9: PASS WITH FINDINGS (0 High, 1 Medium, 1 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT-1 | Medium | a | V-1. |
| RT-2 | Low | d | A-import B.2 said the older build "does not show" the edits, not that it deletes them. Corrected with V-1. |

Beside them, older than this slice: `parse_file` on a held import answers `INTERNAL` (BL-1554); `drafts.list` does for an import made before the matcher (BL-1555).

## Fix round 1
- **The format is raised for every session, not only one that holds a new edit** (agent). Raising it only then needs the store to know which operations are new and to keep that per session; always is one number. Cost: an import only parsed by this build is not there for an older one either. No released build reads imports or drafts.
- **For the Transactions drafts:** the same number. A draft made or changed here is not there for an older build, and is whole again here. Their line format is unchanged, and their tests passed unchanged.
- **A format 3 session is read as any earlier one** until its next call here: its lines one by one, so a log that lost some is still damage (S1515 RT-2). Reading it by its count was tried and removed: no test told the two apart. They differ on damaged logs only (round 2, V2-1, V2-2): 30 of 418, 13 of them stricter here.
- **The own account is `VALIDATION_FAILED`** (agent): `ANCHOR_WRONG_KIND` and `ACCOUNT_UNKNOWN` would both say something untrue. Each line is an issue, at most 100.

## Hand-off, fix round 1
- **Seen failing on 48225fa9's source:** the older build's test, the own account (two tests), the empty scope, and the format tests that expect 4. The new "format 3" cases of `test_a_log_that_lost_lines_is_damage_to_every_read_and_call` guard what holds already.
- **The older build itself:** eccb2e7c's source, run by the verifier's `old.py` on an import edited here, lists no import and leaves every byte (sums compared).
- **Checks and their must-not-pass tests:** the tables above; an earlier snapshot replaced before anything is written, now from formats 2 and 3 (`test_an_earlier_formats_snapshot_is_replaced_before_a_call_writes_anything`).
- **Mutants:** 9 on the changed lines. 8 killed; the survivor was code that changed no answer, now removed.
- **Tests changed because the behaviour did:** format 4 for 3, and 5 for the later build's. **New regexes:** none.

## Verifier, round 2 (fix round 1)
- Head 513682ff: PASS WITH FINDINGS (0 High, 0 Medium, 2 Low), 20 min. Attacks: 5 (sessions of formats 1 to 3 made by the older code, both families; eccb2e7c on format 4; a crash at every write; the two refusals; 418 damaged format 3 logs). 6 of 6 mutants killed.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V2-1 | Low | a | A format 3 line rewritten from outside, shorter but valid, reads with its edit gone, where eccb2e7c refused it. A stated limit (shared-layer §2.8): it needs damage from outside to a session no released build has made. |
| V2-2 | Low | d | "Changes no answer" was untrue; corrected above. |

## Retro
- 1 verifier round, 1 red-team run, 1 fix round, findings 0H/1M/3L. Cheaper gate: the hand-off named the format gap as a stated limit without saying that edits are deleted; running the base's code on the new build's files would have shown it.
