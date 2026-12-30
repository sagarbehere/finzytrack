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
