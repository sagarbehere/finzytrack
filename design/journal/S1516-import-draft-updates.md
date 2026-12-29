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
