# S1518: `import.stage_rows`, rows an AI app read from a statement (A-import I6, part P5)

## Brief
Part P5 of `S1515-import-draft-edits.md` ("Parts", E1 to E8, E10 and E17, "Shapes decided here", "Caps", "Acceptance tests", "Neighbours", and Q1's answer in its Decisions): that brief binds here, and this one adds only what is P5's own.

- **Policy question** (PROCESS.md §3.1): answered in S1515's Brief, items 1 to 3 (the row "`stage_rows`"). The guesses, and the stated fact used instead:

  | # | The guess | The stated fact acted on instead |
  |---|---|---|
  | E1 | The sign is right because the balances add up | What the statement calls each balance (`statement_says`: `you_owe` or `you_have`), required with an opening or closing that is not zero. Contradicted by the plus and minus: nothing is staged |
  | E2 | The account's type tells the sign | Never read for it: a card in credit and an overdrawn bank account pass |
  | E3 | The rows are the wrong way round, so turn them | Refused when opening − rows = closing holds and opening + rows = closing does not. Neither holds: a warning with the difference. While a row is listed as unread, the rows are compared with nothing (fix round 1, V1) |
  | E4 | Which batch is the last | `statement` comes with the last batch only; it is checked over all the source's rows, and the source then takes no more |
  | E5, E6 | What `1,234`, `500 Dr`, `04/03/26` or an empty cell means | Listed with its reason. `date_order` is stated; a plain number; a four-digit year |
  | E7 | The currency | Stated; refused when the account's `open` does not allow it. An `open` that lists none takes any text: open, RT-2 |
  | E8 | The row's `reference` is the bank's id | Shown, never keyed: a staged line has one key, `h:` |
  | E10 | A batch sent twice is one | Nobody guesses it: `expected_revision` is required with a session, so a resend under a new id is `SESSION_STALE` |
  | E17 | Who read the lines | The caller the kernel admitted |
  | S1 | A balance of zero is owed, or held | It has no side: the word may be left out, and is not compared |
  | S2 | A closing alone, or rows that add up to zero, prove the sign | They do not: turning the rows round changes nothing there. `sign_checked` is true only when both balances are given, every row was read, they agree, and the rows' sum is not zero (fix round 1, V1) |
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

## Decisions
- **Not split** (agent): one part, the shared step included.
- **The word is `statement_says: you_owe | you_have`** (agent), the owner's own words. Beside a balance of zero it may be left out; given, it is not compared, since a card prints "amount due 0.00".
- **An opening needs the word too** (the dispatch): without a closing it is the only fact that can contradict the sign.
- **What is told as checked** (agent; S2): `sign_checked`, one field of this operation's answer. A closing alone whose word fits is not "checked": the rows may still be the other way round.
- **A contradiction found by the sum refuses even when a row was rejected** (agent; wrong, replaced in fix round 1, V1): the sum lacks the unread amount, so it can fit the wrong sign and contradict the right one.
- **`expected_revision` and `session_id` come together** (agent): without an import there is no revision to name.
- **Later batches state the same four facts** (agent; S3), and the first batch's are kept beside the source, not answered.
- **A file read by Finzytrack is `SOURCE_COMPLETE` too** (agent): the same fact, it takes no more rows, so no third code.
- **`column` of a rejected row is null** for staged rows (agent). Rejected: numbering the fields, a column nobody sent.
- **`read_by` stands on the source, not on each line** (agent): every line of a source has one reader. P6 needs it on a hand line, which has no source.
- **The window may call the operation**, into its own import, with `read_by: null` (agent). Nothing in the window does; refusing it needs an "AI apps only" rule the kernel does not have.
- **The session format stays 5** (agent; shared-layer §2.8's rule asked): the rule is for a new kind of edit, which an older build would drop. A batch is a segment (format 3) with facts of its own, and no edit is new. Run: dbea25fa's code listed an import staged here, edited it until it folded, added a file, and this build then added the last batch with its balances right.
- **`parse_file` and `stage_rows` share one step** (agent), which drops a held plan and tells a held import as such: BL-1554 closed with it.
- **The currency's form is not checked here** (agent), as in `parse_file`: the one home of that grammar is the engine's (EP-23), and the account's `open` decides. On an account that lists none, `eur` is staged and refused at the save; what else that costs, and the choices, are RT-2's (fix round 1). A first version checked it; `test_concept_counters` refused the second grammar.
- **`SOURCE_UNKNOWN`'s next step** no longer speaks of listing lines: two operations answer it.

## Hand-off
Built: `import.stage_rows` (`app.importing.staging`, `operations._stage_rows`), `core.statement.check_stated` and `proves_sign`, `matching.stated_keys`, the source kind `rows` with `read_by`, two error codes. Tests: `backend/tests/importing/test_stage_rows.py`, unless another file is named.

- **Seen failing on dbea25fa** (its own source, `app.__file__` checked there): all 117 cases, since the operation is missing. That says little, so the mutants below stand for each rule.
- **Checks and their must-not-pass tests:**

  | Check | Test |
  |---|---|
  | A balance against its word, and the rows against both balances (owner; E1, E3) | `test_a_sign_the_statement_contradicts_stages_nothing`, `test_an_ai_app_is_told_why_its_sign_is_refused` |
  | The word is required; zero has no side | `test_a_balance_without_what_the_statement_calls_it_is_refused`, `test_the_accounts_type_decides_no_side` |
  | The account's type decides nothing (E2) | `test_the_accounts_type_decides_no_side`, `test_the_sign_is_the_one_stated_whatever_the_account` |
  | Nothing told as checked that is not (S2) | `test_what_nothing_proves_is_never_told_as_checked`, `test_rows_prove_and_contradict_nothing_while_one_is_unread`, `test_balances_that_do_not_add_up_are_a_warning_with_the_difference` |
  | Judged over every batch, never the first alone (E4) | `test_the_first_batch_alone_never_refuses_the_statement`, `test_the_statement_is_judged_over_every_batch`, `test_batches_give_what_one_call_gives` |
  | No row after the balances, nor for a file | `test_a_source_takes_no_row_after_its_statement` |
  | A row is read or listed (E5, E6) | `test_a_row_that_cannot_be_read_is_listed_with_its_reason_and_never_repaired`, `test_a_row_of_another_shape_refuses_the_whole_call`, `test_a_date_is_read_in_the_order_stated` |
  | Exact | `test_an_amount_is_kept_exactly_as_written`, `test_a_check_past_28_digits_is_exact` |
  | What is not stated is asked; the currency (E7, S3) | `test_what_is_not_stated_is_asked_never_worked_out`, `test_a_currency_the_account_does_not_take_is_refused`, `test_a_later_batch_states_what_the_first_did` |
  | A reference is no bank id (E8) | `test_a_reference_is_shown_and_never_the_banks_id`, `test_two_staged_rows_of_one_reference_are_not_the_same_bank_id` |
  | A batch sent again (E10) | `test_a_batch_sent_again_under_a_new_id_is_refused`, `tests/architecture/test_stage_request_id.py` |
  | Whose import, and who read it (E17) | `test_an_ai_apps_rows_go_into_its_own_import_and_say_who_read_them`, `test_a_file_and_the_window_have_no_ai_reader` |
  | A proposed and a held import, for rows and files (BL-1554) | `test_a_batch_in_a_proposed_import_drops_its_plan_and_a_held_one_takes_none`, `test_a_file_in_a_proposed_import_drops_its_plan_and_a_held_one_takes_none` |
- **Mutants:** 48 on the sign, the balances, the amounts, the sums over batches, the keys and the refusals. 44 killed at first; the 4 survivors (the rows counted as checked beside one balance, a negative zero under `as_ledger`, a stale batch judged after its source, rows for a file without a balance) each got a test and are killed. Five more, on the plain amount and the currency as last written, are killed.
- **Cost:** one request at the 1 MiB guard: 26,000 lines 1.6 s, 300,000 empty rows 1.8 s. A batch matches its account's lines again: 50 rows took 0.25 s as the first batch and 0.63 s as the 60th.
- **New regexes:** none (an amount goes through `domain.parse.parse_amount`, then must be the text `plain` writes: at most 0.13 s on 1 MiB).
- **Tests changed because the behaviour did:** the lists and counts of operations, tools and codes; a stand-in for `NewSource` in `test_parse_file.py` takes `append`; `test_caller_identity.py`'s list of places that show a caller's name has `_read_by`.
- **Contracts:** the new operation and its two codes; a source's `name` can be null, its `kind` can be `rows`, and it has `read_by`; a statement's `kind` can be `agent`; a rejected row's `column` can be null; `import.parse_file` may answer `SESSION_HELD`. Changed in fix round 1 (below).
- **Population:** none claimed.

## Verifier
- Round 1, head 34660a95: PASS WITH FINDINGS (0 High, 2 Medium, 3 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | a | An unread row counted as zero, so rows with every sign reversed were `sign_checked: true`, and right signs were refused. Fixed: while a row of the source is unread, its rows are not compared with the balances (`test_rows_prove_and_contradict_nothing_while_one_is_unread`, `test_a_row_unread_in_an_earlier_batch_counts_too`); a balance against its own word is refused as before (`test_a_balance_against_its_own_word_is_refused_though_a_row_is_unread`). `parse_file`'s Balance column has the like in other code: BL-1563. |
| V2 | Medium | a | A date near 0001-01-01 or 9999-12-31 answered 500, in `parse_file` too. Fixed: a window ends at the first and last date there is (`test_a_line_at_the_first_or_last_date_there_is_is_read_and_matched`, `test_the_ledger_is_read_only_around_each_lines_date`). |
| V3 | Low | a | A repeat of a `parse_file` request that an earlier build answered was `INTERNAL`. Fixed: a kept answer without `read_by` reads as null (`test_a_repeat_of_a_file_an_earlier_build_read_is_answered`). |
| V4 | Low | c | Three surviving mutants. Tests: `test_who_read_the_rows_is_the_kind_of_caller_admitted`, `test_the_reason_given_first_is_kept_when_a_later_batch_gives_none`, `test_a_date_that_cannot_be_read_is_told_in_the_words_of_what_was_stated`. |
| V5 | Low | b | The tool's words on "available" and on `Dr`. Fixed (`test_the_tools_words_name_what_is_no_balance_and_a_debits_minus`). |

## Red team
- Run 1, head 34660a95: PASS WITH FINDINGS (0 High, 2 Medium, 1 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT-1 | Medium | a | V2, above. |
| RT-2 | Medium | a | On an account whose `open` lists no currencies, any text is taken as the currency. **Open, for the owner (BL-1564):** the grammar's one home cannot be asked from here (below). Fixed: the text is marked wherever it is answered, and no message quotes it or the account (`test_a_currency_is_marked_as_the_callers_text`, `test_a_later_batch_states_what_the_first_did`). |
| RT-3 | Low | a | A date with white space or `\x1c` around it was trimmed and taken. Fixed: listed (the new cases of `test_a_row_that_cannot_be_read_is_listed_with_its_reason_and_never_repaired`). `parse_file` reads its cells as before. |

## Decisions, fix round 1
- **No sum, no verdict** (V1): with an unread row there is no refusal from the rows, no break and no "checked" (`checked_rows` 0). A break's difference would be the unread row's amount as likely as an error.
- **`balances_not_checked {unread_rows, message}`** (agent), an answer of this operation only: set when both balances were given and unread rows stopped the comparison, else null. The message points at `source.buckets.rejected`.
- **A row listed and then sent again still counts as unread** (agent): nothing states that the second is the first. The safe direction, a stated limit.
- **RT-2 is not fixed, only its echo.** `kernel.grammar.parse_currency` is the grammar's home, in the engine. The sidecar never imports the engine, no protocol op asks the grammar alone, and an operation holds no engine port: today the backend reaches it only through a whole write preview. The choices:
  1. **A list of known codes** (recommended): on such an account take a currency only when the ledger already has it (the mirror's commodities, which Beancount read, and the operating currencies) or ISO 4217 lists it (`app.domain.cash_codes`), compared exactly. No grammar, no engine call. Cost: a code neither knows must first be in the ledger.
  2. **Ask the engine:** a new protocol op and a new kind of job in the engine's queue. Exact. Cost: a batch waits for the engine, behind a rebuild too, and the queue's table and its specs change.
  3. **Leave it:** refused at the save; until then duplicates of `eur` lines are missed and their decimals not checked.
- **An answer's field stays required** (V3): the contract's export refuses a default in an answer, so the null is filled in where a kept answer is read. The slice's other changes to `parse_file`'s answer only widen a type, so older answers have every field; `import.stage_rows` has no older answers.
- **`Dr` is worded for both signs** (V5; agent): a minus under `as_ledger`, none under `flip`, where a plus is money out. "Always a minus" would turn a flipped card's purchases round.
- **The day before 0001-01-01** (agent; found beside V2): an OFX closing dated on it claimed the day before and overflowed. It is now the bank's figure at its own date.
- **Inferences added:** none.

## Hand-off, fix round 1
- **Seen failing on 34660a95** (its own source, `app.__file__` checked there): 25 cases, for the reasons they name. The tests of V4 pass there, except the date's message, which is reworded; the mutants stand for them.
- **The reviewers' own scripts, on this code:** the far dates are read; the only texts of the currency test that stay unmarked are the names of unknown fields in a refusal's path, which every operation answers so.
- **Mutants:** 17 on the changed rules, the three of V4 among them. All killed.
- **Tests changed because the behaviour did:** `test_a_statement_in_three_batches_is_one_source` has an unread row, so it is no longer checked, and `test_balances_over_three_batches_check_every_line` holds the check over batches; the case of a single unread row moved from `test_what_nothing_proves_is_never_told_as_checked` to V1's tests. The hand-made answer of `tests/mcp/test_encoder.py` has the new field.
- **Contracts:** `balances_not_checked` on `import.stage_rows`; the `currency` of a source, of an import line's postings and of a source's totals is marked `UntrustedText`; field descriptions.
- **New regexes:** none. **Population:** none claimed.

## Fresh round (verifier, finance and security in one), on fix round 1
- Head 0c3b379d: PASS WITH FINDINGS (0 High, 0 Medium, 2 Low), 23 min. Attacks: 7 (7,200 statements in random batches against its own sign oracle; the windows in 35,840 cases against a slow model, and 864 files dated at both ends of the calendar; repeats of answers kept by dbea25fa and by 34660a95; Dr and Cr examples by hand, bank and card, both signs; the marked currency in keys and totals; malformed currencies through the real engine; 12 mutants, 11 killed).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R2-1 | Low | b | The tool's words offered a bank account's available balance as money you have; with an overdraft limit that is not the balance. Fixed in the words: no available figure is a balance (`test_the_tools_words_name_what_is_no_balance_and_a_debits_minus`). |
| R2-2 | Low | c | No test held the count of alike unread rows beside each other, which share one entry. `test_a_row_unread_in_an_earlier_batch_counts_too`. |

- **BL-1564, run with the real engine:** `eur`, `EUR` with a zero-width space and 20 other malformed texts were staged, then refused by `transactions.add` and `transactions.propose_changes`; no ledger byte changed. So the save (I8) must go through the same checks. It stays open for the owner.

## Retro
- 1 verifier round, 1 red-team run, 1 fix round, 1 fresh round; findings 0H/3M/5L (V2 and RT-1 are one). Cheaper gate: every table of "what proves this" needs the row "and one input is unknown": S2 listed the sums that prove nothing and left out the one with an unread row.
