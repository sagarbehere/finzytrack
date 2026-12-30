# S1523: a filter and a count for each kind of match (A-import I6, BL-1567)

## Brief
- **Policy question** (PROCESS.md §3.1):
  1. **The setup:** every overlapping statement: the three chips "Same bank ID", "Possible other half of a transfer" and "Possible duplicate" above the table, and an AI app that asks which lines match in one of these ways. A filter shows lines and decides none. Outcomes reported: a count per kind, each the length of the list it stands for.
  2. **The family's history:** S1510 (the matcher) took seven fix rounds, S1517 (decisions) one, S1521 (the filter) one. **What this brief does differently:** the kinds are the matcher's own answer, as the mark is since S1521's fix round 1; nothing outside it says what kind a candidate is of.
  3. **What a rule could infer that nobody stated.** No inference is kept:

     | # | The guess | The stated fact acted on instead |
     |---|---|---|
     | K1 | The kinds of the five candidates listed are all the kinds a line has | The kinds of every candidate, those not listed too, worked out by the matcher and stored with the line |
     | K2 | A stored match without `kinds` has no other kind | Not known, and said so: the line's `kinds` is null, it is under the kinds of the candidates it lists, and the totals count such lines (`kinds_unknown`) |
     | K3 | A line in three kinds is three lines to look at | The counts by kind overlap, and their words say so; `review` counts a line once |
     | K4 | "Possible duplicate" is any candidate | The spec: neither identical nor a transfer's other half ("Otherwise a possible duplicate"): `same_details`, `same_id`, `nearby` |
     | K5 | A line that was decided needs no chip | The owner: "keep decided lines" |
- **Goal:** list and count the lines that match in each of the three ways, whatever was decided about them.
- **Vertical design:** `design/specs/verticals/A-import.md` Part A item 4 (the chips), Flow 1 step 3, "Finance meaning", B.2 (`import.drafts.list`, `import.drafts.totals`, "The Draft"), B.7 I10.
- **Owner's words** (2026-12-30). Asked: "If a line matches in more than one way, which chips should it show under? The chips are 'Same bank ID', 'Possible other half of a transfer' and 'Possible duplicate'. A. Every chip that applies (recommended): each chip shows everything of its kind, though the counts can add up to more than the number of lines. B. Only the strongest match." and "Once you've decided a line, should it stay under its chip? A. Yes (recommended): you can go back and check it, and 'Needs review' still shows only what's left to decide. B. No." The answer: "every matching chip, keep decided lines".
- **Implements:** BL-1567; ADR-0027, ADR-0077.
- **Capabilities:** CAP-IMP-REVIEW, CAP-IMP-DEDUPE (in part). **Invariants touched:** INV-14, INV-17.
- **Kind and weight:** product code (shipped); **Full** (the orchestrator, confirmed before the build): `status.match`, which a decision is compared with, gains a stored fact. Verifier, data-safety red team, mutants.
- **Write path:** no ledger byte. The bytes protected are the user's decisions in `local/<key>/import-sessions/`: a decision is neither opened nor kept by `kinds`.
- **Session format: 5, unchanged,** by shared-layer §2.8: "The next change to a session file's shape that an older build would refuse … bumps its `format`", and "A new kind of edit raises the format …: an edit whose operations the build before does not know raises `FORMAT`". Neither holds: `kinds` is one more key inside a line's `status.match`, which an older build reads, keeps and does not answer, and it arrives by the `set` edit every build knows. It does compare a decision with all of `status.match`, so it reads one made here on a line with a candidate as opened again: a stated limit, in the safe direction (review, V1). An older build that lists a line's candidates anew writes them without `kinds`: K2.
- **Caps:** `needs` is one of six words; the page limit. The matcher counts one more list per line by bisection; no crowd is read.
- **Dependencies added:** none. **Boards:** none (no screen).
- **Acceptance tests:** `test_drafts_needs.py`, `test_drafts_decide.py` (both `backend/tests/importing/`), `backend/tests/domain/test_match.py`. *Must not pass:* a kind only an unlisted candidate has, missing from the line, its filter or its count; a decided or left-out line gone from its kind; a kind no candidate has; a decision opened, or left standing, because of `kinds`; a line whose kinds were not kept told as having no other; a count that differs from its list.
- **Neighbours:** a crowd of one kind with one candidate of another past it; the same line in two and three kinds; a file that brings another kind to a decided line; a line whose candidates went away; an import of an earlier build; the cursor of each filter; Reconcile's `pair`, which shares the matcher's lists and answers no kinds.
- **Expected doc impact:** A-import Part A item 4, Flow 1 step 3, B.2, B.7 I10; contracts and the generated client; `capabilities.toml`; the backlog.
- **Open questions:** none.

## Decisions
- **`duplicate` is dropped** (the orchestrator, confirmed): it is the three kinds together, and beside `possible_duplicate` its name would mislead an AI app. No released client uses it.
- **The kinds come from the matcher's counts** (agent): the identical candidates share an id and are all read; the transfers' other halves are counted by bisection; what is left of `total` is a possible duplicate. So a crowd of one kind hides no other, and none of it is read. Rejected: the kinds of the candidates the call happens to read, at most five by amount: a crowd of transfers would hide the rest.
- **A decision is compared without `kinds`** (agent): they follow from the candidates, which the mark stands for. Compared with them, an import read by a build before this one would have its decisions opened though nothing about its lines had changed. The other way round it is so: a build before this one reads this one's decisions as opened (V1).
- **Not known is null** (agent): of the two ways offered, said rather than worked out again, which would need the ledger at each read. The line is under the kinds of the candidates it lists, and the totals count such lines. It ends when a file changes the line's candidates; no released build reads imports, so nothing rewrites it sooner.
- **The counts stay in one object, `needs`** (agent), named by the filter's words; its text says that they overlap.

## Hand-off
Built: `Listing.kinds`, `KINDS`, `kind_of` (`app.domain.match`); `status.match.kinds`; the filters `same_bank_id`, `transfer_half`, `possible_duplicate` and their counts; `kinds_unknown`. Tests: `backend/tests/importing/test_drafts_needs.py`, unless another file is named.

- **Seen failing on bd1fa72a's source:** 23 new and changed cases: 21 of `test_drafts_needs.py`, since the filters are unknown words there and no line has `kinds`, and both of `test_kinds_alone_open_no_decision`, for the reason it names. The cases of `test_match.py` ask for names that are not there.
- **Checks and their must-not-pass tests:**

  | Check | Test |
  |---|---|
  | Each kind against a brute-force list; a line in two kinds; the counts | `test_each_filter_lists_and_counts_what_a_brute_force_list_does` |
  | A kind only an unlisted candidate has; decided and left-out lines stay | `test_a_kind_only_an_unlisted_candidate_has_is_the_lines_too` |
  | Every candidate's kind, crowds of 400 included, none made up | `tests/domain/test_match.py`: `test_the_kinds_are_those_of_every_candidate`, `test_every_line_lists_its_candidates_by_the_spec` |
  | Kinds open no decision and keep none | `test_drafts_decide.py`: `test_kinds_alone_open_no_decision`, `test_a_candidate_past_the_five_listed_that_becomes_a_transfer_opens_the_decision_again` |
  | Not known is never "none" | `test_kinds_an_earlier_build_did_not_keep_are_not_known_never_none` |
  | Paging and cursors under each filter | S1521's tests, now over the six words |
- **The red team's comparison again** (`fuzz_mark.py`, seeds 1 to 3, 25,000 changes each): 34,426 changes of a fact, no decision left standing; no decision opened without one. In the same runs, `kinds` against the full list's, 150,000 lines: equal every time; 1,496 of them had a kind that no listed candidate shows.
- **Mutants:** 17 on the counts, the kinds, the comparison, the filters and what is not known: all killed.
- **Found by the gate after the first hand-off commit:** the table from evidence to kind was module state (INV-11, `test_no_unregistered_module_state_in_the_tree`); it is a function now, `kind_of`, and its three mutants were run again: two killed, the third (`same_id` told as the bank's) got `test_a_line_whose_kinds_were_not_kept_is_under_those_it_lists` and is killed.
- **Tests changed because the behaviour did:** `duplicate` in S1521's tests; its rig holds matches of the three kinds; the test of a sixth candidate that becomes a transfer's other half, which `kinds` now tells.
- **New regexes:** none. **Population:** none claimed.

## Verifier and data-safety red team (one round)
- Round 1, head e39366c3: PASS WITH FINDINGS (0 High, 0 Medium, 4 Low). Closed with words and a test; the product's behaviour is unchanged.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | d | A build before this one compares a decision with `kinds` too, so it reads one made here as opened again. A stated limit, in the safe direction (`match_digest`, A-import B.2, above); no released build reads imports. |
| V2 | Low | b | Where one id is read no further (`total_exact` false: some 260 files sharing one id, day and amount), `kinds` also says "possible duplicate". A stated limit (`app.domain.match`, A-import B.2); "are all read" is corrected. |
| V3 | Low | c | No test had more identical candidates than are listed. `test_the_kinds_are_those_of_every_candidate` has six and nine; the mutant that counts the listed ones only is killed. |
| V4 | Low | d | The words of `needs` say where a line whose kinds are not known is listed, and that `kinds_unknown` counts such lines. |

## Retro
- 1 round of review, no fix round of the product, findings 0H/0M/4L. Cheaper gate: `test_globals.py` with the focused tests: the evidence table as module state was met only by the first full run. Process checks: module state 1 catch / 0 false positive.

## Landing
- Verified head: e39366c3 (0 High, 0 Medium); 36bca460 closes its four Low findings with words, contracts and a test. Landed with S1521 and S1522 as one stack.
