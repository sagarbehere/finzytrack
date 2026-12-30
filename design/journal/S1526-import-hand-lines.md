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
