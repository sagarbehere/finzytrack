# S1515: editing an import's drafts (A-import I6, with BL-1503): the brief and its split

## Brief
This job writes the brief only: no product code. I6 is too large for one slice, so it is split into eight parts (P1-P8, "Parts"). Each part takes its own slice ID from the orchestrator; its journal points here and adds only what it learns.

- **Policy question** (PROCESS.md §3.1):
  1. **Which real setup needs each mechanism, and can a policy forbid the rest?**

     | Mechanism | The setup that needs it | What policy forbids |
     |---|---|---|
     | `drafts.update`, one line | Every import: the statement gives one side, the user gives the category | A statement line's date, amount, currency and account are never edited (`DRAFT_FIELD_READ_ONLY`): the way out is to leave the line out and add one by hand |
     | `drafts.update`, `scope` | "Put the remaining 40 in…", fill down, replace account (B-J11, J-D4) | A scope sets a category, texts, tags, links or a flag. It has no place for a decision, an amount or a date |
     | A decision (`keep`, `leave_out`, back to undecided) | Every overlapping statement | One line per call, in the input's shape (owner: "Every flagged line is decided by you one by one") |
     | `add_blank`, a line by hand | A row the reader could not read; a cash entry | The operation fills in nothing the caller did not state |
     | `stage_rows` | A PDF or screenshot an AI app read (IC7) | Text the caller did not normalise is listed, never interpreted (E5, E6). One statement, sent once, with the last batch (E4) |
     | `drafts.totals`, the `needs` filter | The footer and the chips; the counts are the session's, not the page's (B-J17) | No running total across two files (E13) |
     | Read again and Remove for a source | Not in I6, and in no slice's row of B.7 (Gaps, G1) | – |

     **Outcomes reported.** "Changed N lines": counted from the lines the call wrote. "Unchanged" is not reported: a call that sets the value already there is applied like any other. "Left out", "kept": only what a caller decided, never a default (BL-1542 (3)). "Already applied": only a repeated `request_id`, answered by its stored answer (S0307). Nothing here says "saved".
  2. **The family's history.** The session store: S0307 took 3 fix rounds, 3 High in round 1, all in what a crash or a failed write leaves behind and in the fold. S1500 took 4 (the statement check, the port's edges). S1509 took 3 (memory per row). S1510 took 7: each round repaired a guess that two alike lines are the same line, until the owner removed the pairing and then the bulk buttons. **What this brief does differently:**
     - The store's change is one part, first and alone (P1), with no operation on it. Every later part only calls it.
     - A decision is stored with the exact candidates it was made against. "Decided" is then a comparison of two stored facts, not a flag that every other writer must remember to clear (E9).
     - What the owner forbade is absent from the input's shape, so no check has to refuse it: decisions have their own field for one line.
     - Every inference is in the table below, with its must-not-pass test, before the first line of code.
     - A second fix round on one mechanism stops for the owner's options note, remove or simplify first.
  3. **What a rule could infer that nobody stated** (IMP-0148; the owner: "Whenever we try to do something clever or make a guess about the data, edge cases come back to bite us"):

     | # | The guess | The stated fact acted on instead | Part |
     |---|---|---|---|
     | E1 | **The sign an AI app read is right because the balances add up.** They always do: `sign` covers the rows, the opening and the closing (JA-9), and turning all three round leaves opening + rows = closing true. A card's 100.00 + 42.50 = 142.50 holds under `as_ledger` and under `flip`, and under the wrong one a purchase is written as money in | The sum check proves only that rows and balances count the same way; it is described as that and no more. What the closing means ("you owe" or "held for you") must come from the statement: **question Q1**. With no balance: "nothing checks the sign", said in the answer | P5 |
     | E2 | The account's kind tells the sign (a card's closing is owed) | Never used: a card can be in credit, a bank account overdrawn | P5 |
     | E3 | The rows are the wrong way round, so turn them | Never turned. `SIGN_CONTRADICTS_BALANCE`, nothing staged, when opening − rows = closing holds and opening + rows = closing does not. When neither holds: a warning with the difference (D1) | P5 |
     | E4 | Which batch is the last (a half-sent statement can match the opposite sign by chance) | The caller sends `statement` with the last batch only. It is checked over all the source's rows, and the source then takes no more rows (`SOURCE_COMPLETE`) | P5 |
     | E5 | What `1,234` or `500 Dr` means in a row an AI app sends | `amount` is a plain number (`-?digits[.digits]`); anything else lists the row with its reason. More decimals than the stated currency has: listed (`amount_minor_unit`), never rounded | P5 |
     | E6 | A date's order, its century, a missing date | `date_order` is required; four-digit years only; a missing, unreadable or impossible date lists the row. Never today, never the row above's | P5 |
     | E7 | The currency | `stage_rows`: required, refused when the account's `open` does not allow it. `add_blank`: `currency?` added to the input; else the account's one `open` currency, as `parse_file` (S1509); else `CURRENCY_NEEDED`. Never the ledger's operating currency, never another file's. An added posting states its own | P5, P6 |
     | E8 | A row's `reference` is a bank ID. `line_keys` writes any `Line.reference` as `v1:ofx:` (`matching.py:85`), which would label two rows an AI app read "Same bank ID" | A staged row's reference is shown and never keyed: its one key is `h:`. An AI app's word for an ID is not the bank's ("Bank IDs only") | P5 |
     | E9 | A line decided once stays decided | The decision keeps a digest of the line's match as listed. Another match (a later file, a ledger change) and the line is undecided again (BL-1542 (4)). An unchanged match keeps it | P3 |
     | E10 | Which line is a copy | No rule says. Candidates are evidence; two rows of one source are never each other's candidate, so a page an AI app sends twice is two sets of lines. What limits it: `expected_revision` is required on every append, so a resend after a lost answer is refused or answered, and the answer states the rows held. Stated limit: a batch knowingly sent again is added | P5 |
     | E11 | Which posting "the category" is | The only posting besides the statement's own. A line with several: `SEVERAL_CATEGORIES {draft_ids}`, nothing changed, the caller names the index. In a scope the whole call is refused, never "39 of 40 done" | P2 |
     | E12 | Which posting an index means after an earlier edit | The positions at `expected_revision`, for the whole call. An index named twice, or one that is not there, is refused. `add` states its place (`at`) or goes last | P6 |
     | E13 | Balances: two files of one account follow each other; a posting's missing amount is "the rest"; a changed amount changes the other side | Opening and closing are per source, as its statement states them. No operation works out, mirrors or balances an amount. Whether a transaction balances is Beancount's to say, at propose (I8) | P3, P6 |
     | E14 | Undoing "Keep" means "Leave out". A-transactions' step table says so (line 684, "the opposite decision"): ⌘Z on a Keep would leave out a line nobody decided to leave out | The inverse of a decision is the value before it, so `undecided` is a value the call takes | P3 |
     | E15 | The payee the user typed is the payee the bank wrote. `earlier_line` reads the edited payee, so renaming a payee would change the evidence (`same_details`) at the next file | The first edit of a statement line's payee or narration keeps the text as read beside it (`as_read`); matching reads that | P2 |
     | E16 | What a rejected row "nearly" said. A row of the wrong width reads another column's number as its amount | Pre-filled: only a cell that parsed by the rule in a row of exactly `column_count` cells. None from a width, line-break or open-quote rejection. What did not parse stays empty | P8 |
     | E17 | Who read a line | The caller the kernel admitted (`is_ai_caller`, `is_ai_app`; BL-1138), never an input field. It marks staged rows and lines an AI caller adds by hand | P5, P6 |

     No inference is kept, so none needs an owner's exception. E1 is a hole in the agreed design and goes to the owner (Q1).
- **Goal:** the operations to finish an import before it is saved: give categories, decide flagged lines, add lines by hand, hand over lines an AI app read, and count what is left.
- **Vertical design:** `design/specs/verticals/A-import.md`: B.7 I6; B.2 (`import.drafts.update`, `add_blank`, `stage_rows`, `drafts.totals`, `drafts.list`, "The Draft", "The session", "The statement check", the As built texts of S0307, S1500, S1509, S1510); B.3; B.4; IC7, D15, T3, T6, T13, T15; J-D1, J-D3, J-D4; JA-9; B-J11, B-J14, B-J17; A-J23, A-J26, A-J29. A-transactions B.2.3's step table. A-email-import B.2 "The session" and B.3 items 1, 3, 8, 11.
- **Implements:** ADR-0027, ADR-0026 (keys), ADR-0033 (untrusted text), ADR-0076 (an AI caller's import is finished by it; `agent_read` is a flag), ADR-0077; BL-1503, BL-0498 part 3, BL-1543, the operation half of BL-1542 (2) and (4), the first half of I4c.
- **Owner's words this brief rests on:** "One writer (Recommended)" (J-D1); "Same steps, same ⌘Z (Recommended)" (J-D4); "1. A" (flag everything, decide nothing, 2026-12-27); "Show, don't pair (Rec.)"; "Bank IDs only (Rec.)"; "Remove the bulk buttons (Rec.)", with "Every flagged line is decided by you one by one" (2026-12-28); "Same 64 MiB cap (Rec.)"; "Cap now, page later (Rec.)" (BL-1528); "Keep the API guard (Recommended)"; "For AI changes, let's go with B." (ADR-0076).
- **Capabilities:** CAP-IMP-REVIEW, CAP-IMP-BLANK, CAP-IMP-AI-PARSE, CAP-IMP-SESSION-PERSIST, CAP-IMP-DEDUPE and CAP-IMP-BUCKETS (each in part); L4-09.
- **Invariants touched:** INV-06, INV-07, INV-09, INV-10, INV-14, INV-15, INV-21, INV-22, INV-23.

### Parts: weight and build order
B.7 calls the row Light with `stage_rows` Full. Against PROCESS.md §3.5 that is too low for five other parts: a decision settles which lines are written (BL-1542 is Full), a hand line's amount is a new money input, `drafts.totals` computes money, the store holds the user's review work (owner, T5: "Full review (Recommended)"), and a window-only field decides which file text leaves for an AI app. Full never merges with Light (§3.7).

| # | Part | Weight and reviews | Needs | Days |
|---|---|---|---|---|
| P1 | **The store.** Append segments for a source; a fold when the 64 MiB is reached instead of a refusal; the fold in streamed form (BL-1543); the fold's trigger counts whole lines; hand lines read back; session format 3 | Full: verifier, data-safety red team, mutants | – | 1.5-2 |
| P2 | **Texts and categories.** `drafts.update` with `edits` or `scope`: category account, payee, narration, tags, links, flag; `as_read`; `SESSION_STALE` | Light: verifier | P1 | 1.5-2 |
| P3 | **Decisions and totals.** `drafts.update` with `decide`; the match digest; `restatus` corrected; `drafts.totals` | Full: verifier, data-safety and finance red teams, mutants | P2; Q2 | 2 |
| P4 | **The `needs` filter** (BL-1503) | Light: verifier | P3 | 0.5 |
| P5 | **`stage_rows`**, with `read_by` and the statement check `agent` | Full: verifier, finance and security red teams, mutants | P1; Q1 | 2 |
| P6 | **Lines by hand and posting edits.** `add_blank` without `from_rejected`; a hand line's date, amount, account, currency and its removal; posting `set`, `add`, `remove` by index; hand lines matched like any line (A-J26) | Full: verifier, data-safety and finance red teams, mutants | P1-P3 | 2 |
| P7 | **Window-only fields** (BL-0498 part 3) in the kernel, built in S1531; `RULE_NONE_FITS.first_line` and `COLUMNS_NOT_CONFIRMED.titles` moved onto it | Full: verifier, security red team, mutants | – | 0.75-1 |
| P8 | **The row file.** Every row that is no line kept beside its source and listed by a paged query, `raw_line` to the window only; `from_rejected` | Full: verifier, data-safety and security red teams, mutants | P1, P6, P7 | 2 |

**What P8 must keep to** (S1531's security red team; the mark cannot catch these):
1. `raw_line` stands on `RejectedRow` and `NotTransactionRow` themselves (the row models of `rejected` and `not_transactions`), as `raw_line: Annotated[Untrusted | None, WindowOnly]`, in a `list`: always present, null when there is none. A-import B.2 writes `raw_line?`; a field with a default is refused.
2. Rows are built as instances of exactly those classes, never of a subclass or as dictionaries through `model_construct`: anything else is `INTERNAL` for an AI. No row model stands in a `JsonValue`.
3. Nothing sorts, pages, filters, searches, groups or counts by `raw_line` for an AI caller. A cursor is readable base64 with the sort keys in it, unsigned, and a caller can write its own, so each of these would tell the text.
4. **Open, for P8's brief to settle:** `from_rejected` fills a draft from the raw row, so an AI app that calls `import.add_blank` with it would get the file's text as payee or amount, in unmarked fields. Refuse it to AI callers, or state exactly which fields it may fill.
5. No cell's text in `message`, `why`, a refusal's details, `reason`, the trail, an exception's message or a log field.
6. No docstring, example or tool summary of a model an AI is offered names the field.
7. No operation an AI may call reaches the row file by a path or an id, and none answers its path.
8. The marked field may stand on an output with no other model in it: the schema of such an output is filtered since S1531's fix round 1.
9. The rows answered are finished, made for that answer, and nothing appends to them afterwards. The kernel writes only its own copy of what it judged (S1531's fix round 3), so a row added later is not sent; but the window gets the value itself, and an answer that still grows says nothing true to either.
10. No id, key, digest or length made from a raw cell's text stands in an unmarked field: an unsalted hash of a short line can be guessed, and the frozen `h:` import key is such a hash.
11. **A refusal's `issues`** (BL-1583, built in S1535): an AI gets them only if each is exactly `Issue`, so a class of P8's own there is `INTERNAL`. The kernel cannot judge the text inside: no cell's text, and no key or column title of the file, in an issue's `path` or `message`, nor anything read or made from one (a parsed amount or date, a currency, a length, a digest). Nearest to P8: `app.importing.judging`, whose messages are written beside the whole line, and `app.importing.operations`. A validator of a P8 input never quotes the value.

**Order:** P1, P2, P3, P4, P5, P6, P7, P8. P1 and P2 wait for no answer. P5 may come before P3 if the AI path is wanted first. After P5 an AI app can stage a PDF it read; after P6 the table can be edited by hand.

**Sum: 12.25-13.5 agent days**, against B.7's 3-4. About 3 of them are moved, not new: append segments and the row file are I4c's (3-4 d). B.7 has a circle: I4c waits for I6, while I6's `stage_rows` and the raw rows need I4c's segments and row file. P1 and P8 break it; I4c keeps the email folder, the `email_row` target, AI-read drafts and the email-key index. The rest is work B.7's row did not count. P7 and P8 can follow U3's other slices if I10 shows the raw rows later.

### What the kernel still lacks, confirmed in the code
Read at c3c65ee4. Items marked * were also run against that source with a throwaway script, `app.__file__` checked.
- **BL-0498:** parts 1, 2 and 4 are built. **Part 3 is not:** nothing in `backend/src` or `contracts/` carries `x-ft-window-only`; `first_line` and `titles` are blanked by hand in `importing/operations.py`. Both are in an error's details, not in an output, so P7's rule covers details too.
- **No append.*** `SessionStore._apply` refuses a source id the session holds (`BadCall`, `sessions.py:976`).
- **A full import is stuck.*** The fold runs only after an applied call and only when the counted edits outgrow the drafts (`_maybe_fold`, `sessions.py:1196`). At the byte bound a call is refused before that, so an import whose drafts exceed half the bound reaches it unfolded, and then every edit, however small, is `IMPORT_TOO_LARGE`: the review could not be finished. Until now only a parse sends edits, so nobody met it. P1: at the bound, fold, then judge the call.
- **The trigger undercounts.*** `unfolded` counts an edit's operations, not its line, which also holds the answer: a line of over 5,000 bytes counted 20. P1 counts lines; P2's answers are small.
- **Hand lines are written and never read.*** `page` and `drafts` walk the sources only, and `View` counts only their drafts. The fold keeps them (S0307 RT-7).
- **`restatus` and a decision.*** With unchanged candidates it flags a decided line again at every parse; with changed ones it keeps the old decision beside the new flag. Both are wrong once decisions exist; E9 replaces them.
- **`Step.plan_id` keeps the held plan by default.*** An edit of a `proposed` import must pass `plan_id=None` (T3), or I8 could apply a plan whose preview no longer matches.
- **`fold_draft` knows only `set`**, and `set` replaces a whole field: tag and posting edits need their own operations.
- **A draft must have an amount and a date** (`AnchorPosting.amount`, `Draft.date`): a blank line has neither, so both become nullable, before any screen reads them.

### Shapes decided here (agent; each part records its own changes in A-import B.2)
- **`import.drafts.update`** `{request_id, session_id, expected_revision}` and exactly one of `edits: [{draft_id, set?, tags?, links?, postings?, remove?}]`, `scope: {all | draft_ids, except?, set}`, `decide: {draft_id, decision: keep | leave_out | undecided}`. All or nothing.
- **Its answer** is `{session_revision, changed: [{draft_id, needs}]}`, for a scope the count: the store keeps each answer twice, so whole drafts would fill the import. A departure from B.2 ("the changed drafts"); the window has what it sent and reads the rest by `drafts.list`.
- **A category** must be a declared account (`ACCOUNT_UNKNOWN`; J-D3, INV-15). Whether it is open on the date is Beancount's at propose, and JB-10's (BL-1529).
- **`needs`** gains `details` (a hand line without a date, amount, account or currency). A line left out needs nothing. The filter: `review` = flagged and undecided; `category` = a posting without an account; `duplicate` = has candidates, decided or not; `left_out`. A cursor names a place in the import, not in the filtered list, so a line that stops matching between two pages makes no other line skipped.
- **Totals:** per source, In, Out and Net over every line of the source, left-out ones included, because that is the figure the statement check adds up (A-J29); beside it the same three for the lines to save. Hand lines are a group of their own. Counts: to decide, left out, to save, each line in exactly one (A-J23).
- **A line by hand** is kept as edits on a draft id no source holds (S0307's constraint) and listed after the sources, in the order added; a removed one keeps its place, unlisted, so no page moves, and its id is never used again. All hand lines count as one file for the matcher. One that gets or changes its account, currency, date or amount is matched in the same call; until all four are there it has no candidates.
- **`stage_rows`** has source kind `rows`, no file name, and takes `expected_revision` whenever it names a session. Row numbers and the `h:` ordinal continue over the batches.

### Caps: one per input, refused before anything happens
| Input | Cap |
|---|---|
| A `drafts.update` or `add_blank` call | The API's 1 MiB request guard; an account at most 1,024 characters, as `parse_file`. No count of edits: a larger change is one `scope` |
| A `stage_rows` batch | The same 1 MiB; any number of batches (owner, T6). A text over 1,024 characters lists its row (`field_long`), as in a file |
| The whole import | 64 MiB, `IMPORT_TOO_LARGE` (owner), after P1's fold. A scope over many lines counts as it is written |
| A source's segments | No cap (owner, T6: batches, no limit): the fold joins them, so one-row batches never leave a call thousands of files to check. P1 states when, linear over the source, with a cost test |
| `needs`, `drafts.totals`, the paged rows | Queries: the page limit; totals read the import once |
| A row's `raw_line` | The reader's 128 Ki characters; the row file counts in the 64 MiB, a page of it holds at most 1 MiB |

### Acceptance tests (each fails on c3c65ee4), with what must not pass
- **P1:** a source in segments pages, folds and restores as if written once (property). A crash at each write leaves the batch whole or absent. A full import takes a small edit after folding. A format 2 session opens; a format 3 one is "not there" to the older reader. *Must not pass:* a segment no snapshot names shown as lines; a batch applied twice for one `request_id`; a fold that drops a hand line; a half-written segment counted.
- **P2:** each field, tags and links add and remove, a scope with `except`. *Must not pass:* a statement line's date or amount changed; a scope reaching an excepted line; a stale revision applied; a split line's category guessed; an unknown account; one bad edit of ten leaving nine applied; a payee edit that changes a line's evidence; another caller's import.
- **P3:** keep, leave out, back to undecided, each one revision. *Must not pass:* two decisions in one call, in any shape; a decision in a `scope` or in `edits`; a decision that survives a new candidate; a decision lost to a file that brings none; ⌘Z of Keep giving "left out"; an evidence label deciding a line; totals that differ from the statement check's sum; one line in two counts.
- **P4:** each filter against a brute-force list. *Must not pass:* a line skipped or listed twice when another is decided between two pages.
- **P5:** a card statement in three batches, both signs, with and without balances. *Must not pass:* opposite rows accepted; a refusal because the first batch alone fits the opposite sign; a wrong declared sign reported as "checked"; a date filled in; `1,234` read as a number; a staged reference giving `identical`; a batch after `statement`; a batch sent again under a new id with the old revision; rows in the window's import; `read_by` taken from the input.
- **P6:** blank to complete line; split and un-split. *Must not pass:* a date, currency or amount nobody stated; the statement's own posting (index 0) edited or removed; an index read after an earlier removal in the same call; the other side changed with the amount; `remove` on a statement line; a hand line equal to a saved one not flagged.
- **P7:** an architecture test over every registered operation. *Must not pass:* a marked field in an AI caller's answer, in its error details, in a stored answer repeated to it, or in the MCP `outputSchema`.
- **P8:** rows = lines + listed rows on every reader, past 1,000 (BL-1528's cap goes). A canary text in every cell and every column title of a file, and every P8 operation called as an AI app, its answers and every refusal it can give: no canary in any. *Must not pass:* `raw_line` to an AI caller; a canary in an answer's other field, a message, or an issue's `path` or `message`; an amount pre-filled from a row of another width; a cell edit that rewrites the row file.
- Every stage: the repeated `request_id` case (`tests/architecture/test_stage_request_id.py`), a held import refused (`SESSION_HELD`), a proposed one back to `reviewing` with no plan.

### Neighbours (PROCESS.md §3.2)
1. **Ways in:** the window's queue of edits; an AI app's own import; `parse_file` adding a file to an import with decisions; BL-1529's revalidation and I9's fill, which will write through the same edits; I4c's fetch, which will write segments. A test for each that exists.
2. **Shared:** the session's one queue (a scope over a large import holds only that import's turn); the worker pool; the mirror's one generation per call; the fold, which now also runs inside a call at the bound: a stop during it applies nothing. The window's discard of an AI's import while a batch waits: the batch answers `SESSION_UNKNOWN`.
3. **Silent:** no toast or notice for an AI app's staging; a repeated request changes nothing and says nothing new; a file that changes no candidates flags nothing.
4. **After an internal error:** the call's line was not written, so nothing of it is there; a segment without its line is removed by the next fold.

- **Kind and weight:** product code (shipped); per part, above.
- **Write path:** no ledger byte. The bytes protected are the user's review work in `local/<key>/import-sessions/` (B.3): an applied call is never lost, halved or applied twice.
- **Dependencies added:** none.
- **Boards:** none: no screen. I10 draws from these operations.
- **Expected doc impact:** A-import B.2 (the rows named above, an As built text per part) and B.7 (I6 in parts, I4c reduced); A-email-import B.3 item 1; A-transactions' step table lines 684-685 (E14; a hand line's inverse is `remove`), on `next`; shared-layer §2.1 and §2.8 (P7, format 3); A-accounts' `statement` shape if Q1 is answered B; `capabilities.toml`; `mcp/jobs.py` and the guide (a job per new tool); the backlog rows named here. No user docs until I10.

### Hot files (orchestrator A is told before each changes)
- `backend/src/app/platform/errors/registry.py`: P2 (`SESSION_STALE`, `DRAFT_FIELD_READ_ONLY`, `SEVERAL_CATEGORIES`, `IMPORT_LINE_UNKNOWN`: today's `DRAFT_UNKNOWN` speaks of a draft of changes), P5 (`SIGN_CONTRADICTS_BALANCE`, `SOURCE_COMPLETE`), P6 (a posting index that is not there), P7 (the marks on two details).
- `contracts/openapi.json`, `contracts/operations.json` and the generated frontend client: every part but P1.
- `backend/src/app/ops/registry.py`: P7 only, with `ops/fields.py`, `ops/dispatcher.py`, `ops/encoding.py`, `mcp/encoding.py`.
- `backend/src/app/api/container.py`: none expected (the store comes from `WorkspaceContainer.session_store`; the operations are already in Import's tuple).
- Shared though not on the list: `platform/sessions.py`, `platform/staged.py` (P1, P8; the Transactions draft and Reconcile use the same store), `mcp/jobs.py` (each new tool).

### Gaps found, for the orchestrator (no row filed by this job)
- **G1:** `import.sources.remove` and `import.sources.reread` are in B.2's table and in no slice of B.7. Until they exist, one wrong batch or file means discarding the import.
- **G2:** "Leave these out" for a file's unreadable rows (board 2b, the owner's one button) has no operation, and I8's save waits on it. It decides rows that were never lines, so it is not one of the removed bulk buttons. Suggested with P8, whose row file holds those rows.
- **G3:** A-transactions' step table, E14, before TS37 builds it.

### Open questions (the owner's; the orchestrator takes them)
Both answered 2026-12-29: Q1 is B, Q2 is A (Decisions, below).

**Q1, blocks P5: how does Finzytrack notice that an AI app declared the wrong sign?** Example: a card statement prints a purchase of 42.50, previous balance 100.00, new balance 142.50, meaning you owe 142.50. If the AI app declares the wrong sign, 100.00 + 42.50 = 142.50 still adds up, and the purchase would be saved as money you received. The design's check (T13, then JA-9; A-import line 196 and the `stage_rows` row, line 256) promises to catch this and cannot, since JA-9 turns the balances round together with the rows. No quoted answer covers it: JA-9 was accepted in a bulk list ("Apply all (Recommended)") with nothing said of this effect.
- **A (Cheapest):** say it in words. The answer reads "closing balance +142.50 (in credit)", and the AI app is told to compare that with the statement. Nothing is refused.
- **B (Cleanest, Recommended):** a closing balance must come with what the statement says it is: "you owe this" or "this is yours". If the declared sign gives the other one, nothing is staged. It compares two stated facts and guesses nothing. Cost: one more field, in Reconcile's shape too, which is not built yet. A statement with no balance stays unchecked, and the answer says so.
- **C:** judge by the account ("a card's balance is owed"). Rejected here: a guess, and wrong for a card in credit.

**Q2, blocks P3 for AI callers: may an AI app decide a flagged line in its own import?** The design lets it (A-import line 191, "decides possible duplicates"), and ADR-0076 has AI apps finish their work ("For AI changes, let's go with B."). The later answer says "Every flagged line is decided by you one by one"; it was about the window's buttons and does not mention AI apps. An AI app that leaves out every "Same bank ID" line is the removed button again, one call at a time.
- **A (Cheapest, Recommended; keeps ADR-0076):** it may, one line per call. The tool tells it to ask you about each flagged line first, and the change records which lines the AI app left out or kept, so Activity shows them and Undo works. Finzytrack cannot verify that it asked.
- **B:** as A, but only Keep. A line is left out only in the window. The user cannot open an AI app's import (J-D1), so an overlapping statement would be saved twice or not at all.
- **C (Cleanest reading of "by you"):** it may not decide. Its import with a flagged line cannot be saved, and the user imports the file in the window. Amends ADR-0076 and cuts AI imports of any overlapping statement.

## Decisions
- I6 is eight parts, six of them Full; B.7's "Light" is corrected against PROCESS.md §3.5 (agent).
- Append segments and the row file come forward from I4c, which waited for I6 while I6 needed them (agent). Rejected: one store source per batch, grouped by a mark. It needs no store change, but the email fetch needs segments anyway, and two ways of appending would stay.
- Hand lines stay edits, as S0307 decided, not a source of their own (agent): one appended line is their commit, and Read again never touches them.
- `decide` is a field of its own (agent): the owner's rule is then held by the shape.
- `stage_rows` takes plain numbers only (agent): the shared amount parser needs a decimal mark, which nobody states in this call.
- **The owner's answers to Q1 and Q2** (2026-12-29, passed on by the orchestrator), verbatim: "ask what the statement says, and yes one line at a time". They change nothing in P1.
  - **Q1.** Asked: "When an AI app reads a statement for you, how should Finzytrack catch plus and minus swapped?" Chosen: "B. Ask what the statement says (recommended): when the AI app gives a closing balance, it must also say whether the statement calls it money you owe or money you have. If that contradicts the plus and minus, the import is refused." Not chosen: A, only show it in words; C, judge by the type of account. For P5.
  - **Q2.** Asked: "May an AI app decide flagged lines in an import it made itself?" Chosen: "A. Yes, one line at a time (recommended): the app is told to ask you first, and Activity shows what it decided. Finzytrack can't check that it really asked." Not chosen: B, it may only keep lines; C, no. For P3 (and I8's record).
- P1 (agent): **a segment has one number, not a generation and a number** (`drafts-<source>.<n>.jsonl`, the specs said `<gen>.<seg>`). A fold writes the next number. So a format 2 file is already a segment under its own name, and a batch written before a fold at the bound keeps its name through it.
- P1 (agent): **when segments are joined.** A fixed count ("every 64 batches") rewrites a growing source at a fixed pace, which is quadratic. Instead each segment past the first counts 64 KiB toward the one fold trigger: at most a constant of rewriting per batch, and about a thousand segments at most at 64 MiB.
- P1 (agent): **the lines a fold keeps are weighed too.** With whole lines counted, a small file with many hand lines would otherwise fold, and rewrite all hand lines, at almost every call.
- P1 (agent): **hand lines are told apart by reading the sources**, not by a mark in the edit: no new stored fact. Cost: one read of the import. P6 adds a mark if its pages need one.
- P1 (agent): **an earlier format's snapshot is replaced first**, and the call fails if it cannot be. Rejected: best effort, as before. An older build could then find a format 2 snapshot with a line it calls damaged, and offer to remove the import.

## Hand-off, P1 (the store)
Built: `NewSource.append`, the fold at the bound and its trigger, the streamed fold (BL-1543), `SessionStore.hand_lines`, session format 3. No operation calls the append or `hand_lines` yet. Tests: `backend/tests/platform/test_session_segments.py`, unless another file is named.

- **Seen failing on f657448e** (its own source, `app.__file__` checked there): at the real 64 MiB, 40 MB of drafts and 120 edits of 0.5 MB: 66 refused; here none. Four tests fail there for the reason they name (run with the new `append` argument left out of their helper): the bound (two tests), the undercounted trigger (a log of 3,843 bytes over 3,460 of drafts), a fold at every hand line (101 folds in 200 calls). The others fail there because the API they call is missing.
- **Checks and their must-not-pass tests:**

  | Check | Test |
  |---|---|
  | At the bound: fold, then judge | `test_an_import_whose_drafts_pass_half_the_bound_takes_every_later_edit`; to the byte: `…reaches_the_bound_to_the_byte…`; after a crashed fold: `…a_crash_left_behind_its_fold…` |
  | A refused call changes nothing that is read; no byte when there is nothing to fold | `test_a_call_too_large_after_the_fold…`, `test_a_refusal_with_no_edits_to_fold_writes_nothing` |
  | A session with no drafts is never folded (the Transactions draft) | `test_a_family_with_no_drafts_is_refused_at_its_bound_never_folded` |
  | An append names a held source, a new source does not | `test_an_append_names_a_source_the_session_holds…` |
  | Segments: size, count, shape, named once | `test_a_segment_of_another_size…`, `…another_count…`, `test_segments_of_another_shape…`, `…named_twice…` |
  | An earlier format is replaced before anything is written; a later one is not there | `test_an_earlier_formats_snapshot_is_replaced…`; `test_session_store.py`, the later build's tests |
- **Crash evidence.** The session's folder is copied before and after every rename, removal, cut and sync, and between the halves of an append: 253 copies over four shapes (append 41; append then fold 79; fold at the bound then append 75; edit then fold 58). Each copy opens as exactly the state before or after, never back again; the same request then answers or applies once, and eight more edits fold over what was left. Besides: one failed call at each place, a stop at each ask, the line cut at every byte. Not covered: a power loss that reorders writes the OS had not synced.
- **Old build, new session:** f657448e's code reads a format 3 session as not there, and its `remove_damaged` and a stage leave every byte.
- **Mutants:** 51 on the changed checks. 43 killed at first; the 8 survivors each got a test and are killed.
- **Cost:** 800 one-row batches write at most a constant per batch, the second half about what the first did. BL-1543: the fold's peak is under 1.6 times the log. `test_match_cost.py`'s `editlog` shape stays at about 2.1 times its twin, as on the base: its parse writes one line for every earlier line, and one line is still parsed whole (the row allows it).
- **Tests changed because the behaviour did:** the shared source of `test_session_store.py` is padded (whole lines count, so tiny drafts folded at their first edit); format 3 for 2; `test_parse_match.py`'s byte-exact bounds run with a fold that frees nothing, then once with the real one.
- **Population:** none claimed. **New regexes:** none.
- **For later parts:** `NewSource.append` replaces the source's facts whole, so P5 sends them all with each batch. `hand_lines` reads the import once per call (P6).

## Verifier
- Round 1, P1, head b94a9930: PASS WITH FINDINGS (0 High, 1 Medium, 2 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-1 | Medium | a | At the bound, a fold that failed on a full disk or met an unreadable line was told as "reached its size limit". Fixed: the failure itself is raised, damage is told as damage, and `TooLarge` follows only a fold that worked (`test_a_fold_that_fails_at_the_bound_says_so_and_never_too_large`, `test_damage_the_fold_meets_at_the_bound_is_told_as_damage`; the older test that accepted `TooLarge` corrected). |
| V-2 | Low | e | A fold over hand lines held the log three times. Fixed: the kept lines are written as they are read (`test_a_fold_over_hand_lines_holds_the_log_once_as_bytes`). |
| V-3 | Low | e | Batches with no draft never joined. Fixed: a session is folded when it has a source, with or without drafts (`test_batches_with_no_draft_are_joined_too`). |

- Round 2, P1, head 81854bc1: PASS WITH FINDINGS (0 High, 1 Medium, 3 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V2-1 | Medium | a | RT2-1, below. |
| V2-2 | Low | a | A create whose folder sync fails answers done, and a power loss removes it: RT2-2, a stated limit. |
| V2-3 | Low | c | The power model did not cover `earlier`, nor a create whose syncs fail. Added: `test_what_a_new_process_answers_after_a_crash_survives_a_power_loss` (`earlier`) and `test_a_create_whose_sync_failed_survives_a_power_loss_once_the_next_call_is_answered`. |
| V2-4 | Low | e | A create raises `IndexError` instead of the disk's error. BL-1552: this round changes no line there. |

## Data-safety red team
- Run 1, P1, head b94a9930: FAIL (1 High, 1 Medium, 3 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT-1 | High | a | A line in the log that was never synced was the ground for a repeat's "done", and a power loss then took it (the base too). Fixed: the log is synced before a repeat is answered from it and before an answer file, a snapshot or an ending record is written from it (`test_what_a_new_process_answers_after_a_crash_survives_a_power_loss`, `test_an_ending_found_after_a_crash_…`, `test_a_line_neither_synced_nor_cut_back_…`). |
| RT-2 | Medium | a | A log emptied, missing or short of whole lines read as an import with fewer edits. Fixed: the lines since the last fold must run without a gap to the revision, else the session is damaged and no byte changes (`test_a_log_that_lost_lines_is_damage_to_every_read_and_call`); the lines a fold kept are BL-1551. |
| RT-3 | Low | a | After a fold whose rewrite of the log was not synced by name, the next answered line could go with it. Fixed: an append syncs the folder too (`test_a_sync_that_fails_never_costs_an_answered_call_at_a_power_loss`). |
| RT-4 | Low | e | A batch was refused before the fold that would have made room, and the comment there was wrong. Fixed: it is judged after the fold; only a batch larger than the whole bound stops early (`test_a_batch_that_fits_once_the_fold_shortened_the_drafts_goes_in`). |
| RT-5 | Low | e | With hand lines in the log, every refused call at the bound rewrote the import. Fixed: a fold with nothing to free is not run (`test_a_call_refused_again_at_the_bound_does_not_fold_again`). |

- Run 2, P1, head 81854bc1: FAIL (4 High, 3 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT2-1 | High | a | `earlier` answered a create's repeat before the import's folder name was synced, so a power loss removed an import told as done. Fixed: it syncs the sessions folder first (`test_what_a_new_process_answers_after_a_crash_survives_a_power_loss`, `earlier`). |
| RT2-2 | High | a | A create whose folder sync the disk refuses still answers done. A stated limit by the owner's answer (shared-layer §2.8); the next answered change ends the risk (`test_a_create_whose_sync_failed_…`). |
| RT2-3 | High | a | A call's answer file with an unsynced name was followed by the next call's line, and after a power loss the repeat added the batch again. Fixed: a call syncs the answers folder before it adds its line (`test_a_line_is_followed_or_folded_only_when_its_answer_file_survives_a_power_loss`). |
| RT2-4 | High | a | A line's sync and its cut back's sync both refused, then a power loss: the import is unreadable. A stated limit by the owner's answer (shared-layer §2.8). |
| RT2-5 | Low | a | An answered discard's repeat can answer `Unknown` after a crash and a power loss: an ending record already in place is not synced again. BL-1552; the import is discarded either way. |
| RT2-6 | Low | e | V2-4: BL-1552. |
| RT2-7 | Low | a | A line over 4 KB, never synced, with a zeroed middle page makes the session unreadable. Made by hand; no file system was shown doing it. Dropped: such a line was never answered. |

Fix round 1 had only the numbers and classes of RT-3 to RT-5, so it read what they are from the red team's scripts (`a8_confirm.py`, `a2_misc.py`, `a3_cap.py`); the red team's second run confirms or corrects that. The same scripts show a decimal number in an edit read as text after a fold: a stated limit (shared-layer §2.8).

## Decisions, fix round 1
- **A line whose sync and cut back both failed is told as a failure** (agent). It counted as done before. Its repeat syncs it and answers; the segment it names stays. The same call may leave half a line, which was also told as done.
- **A lost line is found by its bytes, not by reading the log** (agent). The snapshot already states the bytes since the last fold (`unfolded`), so a call checks one line's place and stays O(1). Formats 1 and 2 counted other bytes there; their lines are read once each time, until the next call writes format 3.
- **A session with no sources keeps its stated behaviour** (agent): the Transactions draft's reads find a line lost from the middle, a call finds only a missing or shortened end.
- **A create's folder name** is synced before the create's repeat is answered and before the second call (agent). The power model showed the same fault there as RT-1.
- **Found by the red team's script in this round, class a:** a fold dropped a line whose answer file was in place and its name not synced; after a power loss the repeat added the batch a second time. Fixed: a fold syncs the answers folder first (`test_a_fold_drops_a_line_only_when_its_answer_file_survives_a_power_loss`).
- Rejected: reading the whole log at every call (against the cost table of A-import B.2).

## Hand-off, fix round 1
- **Seen failing on b94a9930** (`app.__file__` in this checkout, its source unchanged then): 49 of the 64 cases of the new `test_session_store_power.py`; of the 15 others, five are the plain power loss with no crash before it, one a fold that leaves the log empty, and the rest cases of tests whose other cases fail.
- **The power model** (`tests/platform/power_loss.py`, the red team's idea written anew): only synced bytes and synced names survive, with the unsynced ones lost or kept. Over create, append, edit, fold and the fold at the bound: a loss at every file call; a crash at every file call, then a new process that repeats, is refused or makes another call, then a loss; each sync failing in turn, then a next call, then a loss. Not modelled: a disk that says "synced" and did not, and the folders above the sessions (stated in §2.8).
- **Checks and their must-not-pass tests:** the two tables above.
- **Mutants:** 32 on the changed lines, all killed. A first run left 12 survivors: five showed code that did nothing, now removed; the other seven got tests.
- **Tests changed because the behaviour did:** a batch is stopped at the whole bound, not at what the drafts leave of it; a damaged earlier line in `test_session_store_faults.py` keeps its size (one of another size is now damage at once); `session_files.replace` takes pieces, so the tests that stand in for it do too.
- **Cost:** one more folder sync per call; one more line read per call; a batch refused at the bound may first write up to the bound's size.
- **For `next`:** its copy of the store has RT-1, RT-2 and RT-3, the create's folder name and the answers folder; V-1 to V-3, RT-4 and RT-5 come from S1515 P1 and are not there.
- **New regexes:** none. **Population:** none claimed.

## The owner's options note before the next round
Options note: asked on 2026-12-29, before this round, about the shortcut that answers a retried create without reading the file again (`SessionStore.earlier`): "A. Keep the shortcut and fix it (recommended): it makes sure the import is safely stored before saying "done". The normal path already does this, so it should be a very small change." or "B. Remove the shortcut: less code, and that gap goes with it. But a retry reads the statement again, and if you've since moved or deleted the file, you get an error even though the import exists." The owner's answer (verbatim): "keep the shortcut and fix it".

- **The scope of the round**, asked the same day, of the four gaps left: "A. Stop here / B. Fix the two that can happen on a healthy disk, and document the two that also need disk errors (recommended) / C. Fix all four". The owner's answer (verbatim): "B and A", so B here; the "A" answers another question, on currency.
- That question came first and offered no removal, so `check_fix_rounds.py` refused it as the options note and the round stopped until the one above was asked.

## Decisions, fix round 2
- **RT2-3: the sync runs at every call that finds an answered last line** (agent), not only after a crash. A disk that refused the answers folder's sync leaves no trace that says so, and the same batch would then be added twice. Cost: one more folder sync per change. Rejected: only when the snapshot is behind (a crash alone; the mutant `repair-answers-only-when-behind` shows the hole).
- **RT2-1: `earlier` syncs the sessions folder for any repeat it answers** (agent), a create's or a later call's: one line, and no second rule for when it is needed. A disk that refuses that sync fails the call, as `create` does.
- **No new mechanism.** Both fixes are one sync at a place that already mended or answered.
- **BL-1552 is a row, not a fix** (agent): it is in lines this round does not change. It also holds one fault read in the red team's own runs (a discard's repeat after a crash and a power loss), since the text of RT2-5 and RT2-7 did not reach this round.

## Hand-off, fix round 2
- **Seen failing on 81854bc1's source** (`app.__file__` in this checkout, `sessions.py` unchanged then): three cases. RT2-1: `test_what_a_new_process_answers_after_a_crash_survives_a_power_loss` (`earlier`, create). RT2-3: `test_a_line_is_followed_or_folded_only_when_its_answer_file_survives_a_power_loss` (the next call appends; the app killed, and the sync refused). The cases where the next call folds passed there: they are fix round 1's guard, now the same test.
- **Added after the fix:** `test_nothing_is_answered_while_the_disk_refuses_to_sync_what_it_rests_on`, both cases.
- **The red team's `repro.py`:** B and C (the two fixes) no longer lose or double anything; A and D still show the two stated limits.
- **The power model** now covers `earlier` (every shape, a crash at every file call, then a loss) and a create whose syncs fail one by one; it follows a removed folder (`shutil.rmtree`).
- **Checks and their must-not-pass tests:** the round 2 tables above. **Limits:** shared-layer §2.8 (RT2-2, RT2-4).
- **Mutants:** 6 on the changed lines, all killed.
- **For `next`** (read at 4cccbb72, format 2): from round 1, RT-1, RT-2, RT-3, the create's folder name and the fold's sync of the answers folder; from this round, RT2-3's sync in `_repair` and the two limits. RT2-1 is not there: `next` has no `earlier`.
- **New regexes:** none. **Population:** none claimed.

## Focused review, fix round 2
- Head 04d8e749: PASS WITH FINDINGS (0 High, 1 Medium, 1 Low), 20 min. Attacks: 5 (the red team's repros; its own power model, 6 seeds of 2,000 steps for each family with no failed sync: nothing lost, doubled or changed, where 5 of 6 seeds failed at the base; false refusals; failed syncs singly and in pairs; discards). 8 of 8 mutants of the two syncs killed. Cost: one more folder sync per change.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V3-1 | Medium | d | One disk error is enough for RT2-4 when the app dies before the line taken back is synced. The limit's text corrected (shared-layer §2.8, A-import B.2). |
| V3-2 | Low | d | After the two errors an edit told as failed can come back applied. Added to the same limit. |

## Retro, P1
- 3 rounds of review (verifier 2, red team 2, one focused), 2 fix rounds, findings of the first round 1H/2M. Cheaper gate: the power model belongs to the store's first slice (S0307); each High was in code older than P1.
