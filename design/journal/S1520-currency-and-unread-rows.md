# S1520: which currency an import takes when the account lists none, and unread rows in the Balance column's check

## Brief
Two rows left by S1518: BL-1564 (its red team's RT-2) and BL-1563 (beside its verifier's V1).

- **Policy question** (PROCESS.md §3.1).
  1. *Setups:* an account whose `open` lists no currencies is common (Beancount asks for none). A file with a row that cannot be read is common too. A currency code neither the ledger nor ISO 4217 knows is rare, and the owner's policy refuses it.
  2. *History:* the statement check had four fix rounds in S1500 (`S1500-import-parse-ofx-statement-check.md`), which is why this slice adds no reading of a day: it takes days out of the comparison. The anchor check had none of its own.
  3. *What a rule could infer, and the stated fact it acts on instead:*

  | # | The guess | The stated fact acted on instead |
  |---|---|---|
  | C1 | `eur`, `EUR` with a space or an invisible character is EUR | Nothing is trimmed, folded or normalised: a code is taken only when it is exactly one the ledger has or one of ISO 4217's |
  | C2 | A text that looks like a code is one | Its look is never read. Known, or refused |
  | C3 | A code in the staged import, or in the session of another file, is in the books | Only the ledger's mirror is asked |
  | C4 | A refused code meant the account's or the ledger's main currency | Nothing is put in its place; the call is refused and says what to do |
  | U1 | An unread row's amount is zero, so the next balance judges the lines beside it | Its amount is not known: a day it can touch is compared with nothing |
  | U2 | An unread row belongs to the day after it, or to the day before it | Its date is not known. The file states only its place, so it can be a line of either day beside it, and neither is compared |
  | U3 | The last balance read on a day beside an unread row is that day's end | The unread row may be the day's last. The balance before the next day is not known, so that day is not compared either; the check goes on from its end |
  | U4 | The opening is the first stated balance less the lines read before it | Not when an unread row can stand among them: no opening is given. One the file states on a row of its own is kept |
  | U5 | The order a day's own lines chain in, with no balance before it, is the true one | With every sign turned round the same balances can chain to another end (+20.00 and +20.00). Then the day shows no end, and the next day is not compared |

  No inference is kept.
- **Goal:** an import refuses at once a currency its save would refuse, and its Balance column's check never calls right signs reversed, or reversed ones right, because of a row nobody could read.
- **Owner's words:** asked on 2026-12-30: "Which currency codes should an import accept when the account doesn't list its currencies? ... A. Only codes already in your books or on the official ISO currency list (recommended): anything else is refused straight away. An unusual code, such as reward points, would have to be in your books first. B. Ask the accounting engine each time ... C. Leave it as it is: bad codes are only caught when you save." Answer: "A and A" (the first A is this question's). The standing rule: never infer what the data does not state.
- **Vertical design:** A-import B.2, "The statement check", the anchor check ("As built (S1500)", "As built (S1509)", "As built (S1518)").
- **Implements:** ADR-0025 (the money codes' list), ADR-0028, ADR-0033; EP-23 (the currency grammar stays the engine's).
- **Capabilities:** CAP-IMP-ANCHOR-CHECK, CAP-RECON-IMPORT-CHECK.
- **Invariants touched:** INV-06, INV-09, INV-14.
- **Kind and weight:** product code (shipped); Full: money and text from outside, and a finance verdict (which signs are told as right). Mutants.
- **Write path:** none: no ledger byte. A refused call stages nothing.
- **Dependencies added:** none. **Boards:** none (no screen).
- **Not here:** the save (I8), which must hold the same checks: noted in I8's row of A-import B.7.
- **Acceptance tests:** `backend/tests/importing/test_import_currency.py` (every path that reaches the anchor check) and `backend/tests/importing/test_statement.py` ("unread rows"). *Must not pass:* `eur` or `EUR` with anything around or in it; a code only the staged import has; a refusal quoting the code; a refused call leaving a file; the row's example told as `sign_reversed` with the right signs, or as agreeing with the reversed ones; the same with the unread row after the day, or one day further on.
- **Neighbours:** an `open` that lists currencies (unchanged); one that lists none with a historic code; a rule's own currency overridden by the call; a file listed newest first; two unread rows together; an unread row first, last, inside a day, beside a balance-only row, among days with empty balance cells; a million unread rows (memory).
- **Expected doc impact:** A-import B.2 and B.7; `capabilities.toml`; contracts and the generated client; the backlog.
- **Open questions:** none.

## Decisions
- **What the ISO list holds** (agent, read before use): `app.domain.cash_codes.CASH`, 277 codes, the mirror's own list copied code for code from the engine's. Every code that was ever a country's money, current (`EUR`, `XAF`, `XCG`) or withdrawn (`DEM`, `HRK`, `ZWL`). Not in it: metals (`XAU`, `XAG`), funds (`BOV`, `CLF`), units of account (`XDR`), test and no-currency codes (`XTS`, `XXX`). ISO 4217 itself lists those, as "currency and funds codes". On an account that lists no currency they must be in the ledger first, like reward points, and the refusal's words say "a country's money" so that they are true of `XAU` too.
- **A new code, `CURRENCY_UNKNOWN {account, stated_in}`** (agent). None of the existing ones is true here: `ANCHOR_WRONG_CURRENCY` says the account does not take the currency, but it lists none, and it quotes the code; `VALIDATION_FAILED` places a fault in the request, but the code can be the rule's or the file's; `RULE_INVALID` blames a rule that another account could use. `stated_in` (`request`, `rule`, `file`) is the place; the code is quoted nowhere. An AI app's error names `commodities_list` as the tool to look in.
- **"In your books" is the mirror's commodities and the operating currencies** (the dispatch, from BL-1564's choice 1). A code only another account's `open` lists has no row there, so it is refused, and the next step offers the two ways in: a `commodity` line, or this account's own `open`.
- **A code the ledger has can be malformed, and is taken** (agent; run with the real Beancount 3.2.3). A ledger file cannot hold one: Beancount's lexer refuses `eur` and `EUR` with a zero-width space, and no row is made. But `option "operating_currency" "eur"` loads with no error, and a plugin can add a commodity named `eur`. The books do state it then. Judging its form here would be the second grammar EP-23 forbids; the engine refuses it at the save. A stated limit.
- **A rule's `default_currency` is no longer trimmed** (agent): the rule reader took the spaces off `"EUR "`, so the check saw another text than the rule states. The other texts of a rule are read as before. The white space around an OFX file's CURDEF belongs to the file's markup and is taken off by its reader, which takes three capitals only.
- **Neither day beside an unread row is compared, nor the day after them** (agent; wider than the row, which named only the day after it). The row's own argument asks for it: a bank that lists a day's newest line first puts the unread line after the day it belongs to, and then the example's two false answers come back for the day before it (`test_an_unread_row_after_a_day_can_be_that_days_line`), or one day later, from a balance that is not the day's last (`test_a_day_beside_an_unread_row_gives_the_next_day_no_balance_to_start_from`). The file does not say in which order it lists a day. Cost: an unread row leaves two days unchecked, and the days after them until one shows its own end (most often one more); the rest of the file is checked as before.
- **Not S1518's whole-source rule** (agent): there one sum covers every row, so one unknown row spoils it. A Balance column has a sum per day, so the same rule holds per day.
- **The unread row reaches the check as its `Rejected`** (agent), as `check_ofx` takes it; no new type. A source keeps one per run of them, without its text, so a file of unread rows still costs nothing (S1509, RT-2).
- **An opening is not worked out across an unread row; a closing is given only when its day shows its end** (agent). Both were figures of ours there, not the file's.
- **The session format stays 5** (agent): `unread_row` is a word in a source's facts, no kind of edit.
- **I8** must hold the same checks: in its row of A-import B.7.
- **Inferences added:** none.

## Hand-off
Built: the currency rule in `operations._check_anchor` (the one function; `import.parse_file` for OFX and for CSV, XLS and XLSX, and `import.stage_rows`), `listing.knows_currency`, `CURRENCY_UNKNOWN`; unread rows in `core.statement.check_balance_column` (`_in_order`, `_beside`, `_own_end`, `_opening`) and `reading.SourceRows.kept`.

- **Seen failing on 094e6607's code:** of `test_import_currency.py`, every case that must refuse; of the new cases of `test_statement.py`, all 20 (its constant `UNREAD_ROW` defined in a copy of the file, since the module lacks it).
- **Checks and their must-not-pass tests** (`tests/importing/test_import_currency.py` and `test_statement.py` unless named):

  | Check | Test |
  |---|---|
  | No text near a code is one, from the call, a rule or a staged batch (C1, C2, C4) | `test_a_text_that_is_no_known_code_is_refused_whoever_states_it`, `test_a_rules_text_that_utf_8_cannot_write_is_no_code` |
  | An OFX file's own code | `test_an_ofx_files_own_code_is_held_to_the_same_rule` |
  | The refusal quotes nothing | `test_the_refusal_says_what_to_do_and_never_the_code` |
  | Only the ledger is "the books" (C3) | `test_a_code_only_the_staged_import_has_is_not_in_the_books`, `test_a_code_of_the_ledgers_own_is_taken` |
  | The list of money alone | `test_a_code_of_iso_4217_that_is_no_countrys_money_must_be_in_the_ledger` |
  | An `open` that lists currencies decides alone | `test_an_open_that_lists_currencies_decides_alone` |
  | An import staged before this rule | `test_a_later_batch_is_held_to_the_rule_as_well` |
  | Both halves of BL-1563's example, either listing order (U1) | `test_an_unread_row_before_a_day_proves_its_signs_neither_way`; through `import.parse_file`: `test_parse_tabular.py`, `test_a_file_with_an_unread_row_has_no_verdict_on_the_lines_beside_it` |
  | The day before it, a day around it, the day after (U2, U3) | `test_an_unread_row_after_a_day_can_be_that_days_line`, `test_an_unread_row_among_a_days_lines_leaves_the_day_unchecked`, `test_a_day_beside_an_unread_row_gives_the_next_day_no_balance_to_start_from`, `test_an_unread_row_among_days_with_empty_balance_cells_reaches_the_next_balance` |
  | No worked-out opening, no guessed closing (U4) | `test_no_opening_is_worked_out_across_an_unread_row`, `test_the_closing_of_a_day_whose_end_cannot_be_told_is_not_given`, `test_a_day_that_chains_both_ways_round_shows_no_end` (U5), `test_a_day_whose_lines_do_not_hang_together_shows_no_end`, `test_a_day_that_ends_where_it_began_gives_no_end_without_the_balance_before_it` |
  | Any true file with rows lost, both signs, both listing orders | `test_no_verdict_depends_on_what_an_unread_row_held` |
  | The check still finds what it can | `test_the_check_goes_on_past_an_unread_row`, `test_signs_reversed_past_an_unread_row_are_still_told` |
- **Mutants:** 43, on the currency rule and each of its three callers, the mirror's lookup, the rule's text, the kept rows and the unread rows' days. 35 killed at first. Seven survivors each got a test (a file listed newest first, a day's lines after its last balance, a balance-only row before an unread row, an opening's day of several lines, a day that does not hang together); one was equivalent, a second guard of what `_chains` refuses, and the guard is gone. A last run of 23 on the check as it stands, two of them on U5: all killed. The currency tests were then parted among the three ways a code is stated, to cost half: their 18 mutants again, all killed.
- **Found by reading it once more, after the first hand-off commit** (9b3a9bc4): U5. A day of equal amounts with no known balance before it gave its other end when its signs were reversed, and the next day could then agree. 150 random files did not meet it; 20,000 pass now.
- **Tests changed because the behaviour did:** `test_a_row_that_could_not_be_read_breaks_at_the_next_read_row` is gone: that break was the unread row's own amount told as a fault of the next line (`test_the_check_goes_on_past_an_unread_row` has its file). `test_a_currency_is_marked_as_the_callers_text` gives its ledger the odd text, which is refused otherwise. The lists of codes and of an AI app's `see`, and the count of wrapped details.
- **Contracts:** `CURRENCY_UNKNOWN` on the two operations; `unread_row` in a statement's `not_checked`, with a description. A statement's `opening` and `closing` could be null before.
- **New regexes:** none. **Population:** the callers of `_check_anchor`, three, are every way a source is made (`_read_ofx`, `_read_tabular`, `_stage_rows`; each has a mutant).
- **Stated limits:** a malformed code the books themselves state (above) is taken until the save. An import staged before this slice keeps the currency it has until I8's check. Found beside it and older: a rule whose `default_account` holds a lone surrogate answers `INTERNAL`; nothing is staged.
