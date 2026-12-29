# S1518: `import.stage_rows`, rows an AI app read from a statement (A-import I6, part P5)

## Brief
Part P5 of `S1515-import-draft-edits.md` ("Parts", E1 to E8, E10 and E17, "Shapes decided here", "Caps", "Acceptance tests", "Neighbours", and Q1's answer in its Decisions): that brief binds here, and this one adds only what is P5's own.

- **Policy question** (PROCESS.md §3.1): answered in S1515's Brief, items 1 to 3 (the row "`stage_rows`"). The guesses, and the stated fact used instead:

  | # | The guess | The stated fact acted on instead |
  |---|---|---|
  | E1 | The sign is right because the balances add up | What the statement calls each balance (`statement_says`: `you_owe` or `you_have`), required with an opening or closing that is not zero. Contradicted by the plus and minus: nothing is staged |
  | E2 | The account's type tells the sign | Never read for it: a card in credit and an overdrawn bank account pass |
  | E3 | The rows are the wrong way round, so turn them | Refused when opening − rows = closing holds and opening + rows = closing does not. Neither holds: a warning with the difference |
  | E4 | Which batch is the last | `statement` comes with the last batch only; it is checked over all the source's rows, and the source then takes no more |
  | E5, E6 | What `1,234`, `500 Dr`, `04/03/26` or an empty cell means | Listed with its reason. `date_order` is stated; a plain number; a four-digit year |
  | E7 | The currency | Stated; refused when the account's `open` does not allow it |
  | E8 | The row's `reference` is the bank's id | Shown, never keyed: a staged line has one key, `h:` |
  | E10 | A batch sent twice is one | Nobody guesses it: `expected_revision` is required with a session, so a resend under a new id is `SESSION_STALE` |
  | E17 | Who read the lines | The caller the kernel admitted |
  | S1 | A balance of zero is owed, or held | It has no side: the word may be left out, and is not compared |
  | S2 | A closing alone, or rows that add up to zero, prove the sign | They do not: turning the rows round changes nothing there. `sign_checked` is true only when both balances are given, they agree, and the rows' sum is not zero |
  | S3 | A later batch with another account, currency, sign or date order means a change of mind | Refused: one statement has one of each, and the first batch stated it |

  No inference is kept.
- **Goal:** an AI app hands over the lines of a statement no rule reads (a PDF, a screenshot, pasted text), in batches, into its own import.
- **Vertical design:** A-import IC7, "The AI path", B.2 (`import.stage_rows`, "The statement check", "The buckets", "The import key"), B.3, B.4; T6, T13, JA-9; L4-09.
- **Implements:** ADR-0026, ADR-0027, ADR-0033, ADR-0076.
- **Owner's words:** "ask what the statement says"; "B. Ask what the statement says (recommended): when the AI app gives a closing balance, it must also say whether the statement calls it money you owe or money you have. If that contradicts the plus and minus, the import is refused." (2026-12-29); "Whenever we try to do something clever or make a guess about the data, edge cases come back to bite us".
- **Capabilities:** CAP-IMP-AI-PARSE, CAP-IMP-BUCKETS, CAP-IMP-SESSION-PERSIST (in part); L4-09.
- **Invariants touched:** INV-06, INV-07, INV-09, INV-10, INV-14, INV-22, INV-23.
- **Kind and weight:** product code (shipped); Full: money from outside. Verifier, finance and security red teams, mutants.
- **Write path:** no ledger byte. The import's session store, called as it is (`NewSource.append`).
- **Session format:** not raised (Decisions).
- **Caps:** the API's 1 MiB request; a text over 1,024 characters lists its row; an account of 1,024 characters and a currency of 24; an amount of 64 digits (a row is listed, a balance refused); the import's 64 MiB. No count of rows or batches (owner, T6).
- **Dependencies added:** none. **Boards:** none (no screen).
- **Not here:** the `needs` filter (P4), hand lines (P6), the row file, `raw_line` and `from_rejected` (P8), Reconcile's use of the same statement shape (lane/accounts), `agent_read` at the save (I8).
- **Acceptance tests:** S1515's P5 line: `backend/tests/importing/test_stage_rows.py`. *Must not pass:* opposite rows accepted; a refusal because the first batch alone fits the opposite sign; a wrong declared sign told as checked; a balance without its word; the account's type deciding a side; a date filled in; `1,234` read as a number; a rounded amount; a staged reference giving `identical`; a batch after `statement`; a batch sent again under a new id with the old revision; one bad balance leaving its rows staged; rows in the window's import; `read_by` taken from the input.
- **Neighbours:** a file added beside the rows, before and after; a decision on an earlier batch's line; a proposed, a held and a discarded import; a repeat after a lost answer; a fold between two batches.
- **Expected doc impact:** A-import B.2 (the row, The statement check, As built) and B.7; shared-layer §2.8 (only if the format changes); `capabilities.toml`; `mcp/jobs.py`; contracts and the generated client; the backlog.
- **Open questions:** none.
