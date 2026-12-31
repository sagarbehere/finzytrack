# S1520: which currency an import takes when the account lists none, and unread rows in the Balance column's check

## Brief
Two rows left by S1518: BL-1564 (its red team's RT-2) and BL-1563 (beside its verifier's V1).

- **Policy question** (PROCESS.md §3.1).
  1. *Setups:* an account whose `open` lists no currencies is common (Beancount asks for none). A file with a row that cannot be read is common too. A currency code neither the ledger nor ISO 4217 knows is rare, and the owner's policy refuses it.
  2. *History:* the statement check had four fix rounds in S1500 (`S1500-import-parse-ofx-statement-check.md`), which is why nothing is added to how a day is read (fix round 1; the first build did, and failed its review). The anchor check had none of its own.
  3. *What a rule could infer, and the stated fact it acts on instead:*

  | # | The guess | The stated fact acted on instead |
  |---|---|---|
  | C1 | `eur`, `EUR` with a space or an invisible character is EUR | Nothing is trimmed, folded or normalised: a code is taken only when it is exactly one the ledger has or one of ISO 4217's |
  | C2 | A text that looks like a code is one | Its look is never read. Known, or refused |
  | C3 | A code in the staged import, or in the session of another file, is in the books | Only the ledger's mirror is asked |
  | C4 | A refused code meant the account's or the ledger's main currency | Nothing is put in its place; the call is refused and says what to do |
  | U1 | An unread row's amount is zero, so the balances judge the lines that were read | Its amount is not known. While a row is unread no balance is compared with the lines: no break, no `sign_reversed`, nothing counted as checked |
  | U2 | An unread row belongs to the day before it, or after it, or stands last or first in its day | Its date is not known, and a file does not say in which order it lists a day. So no part of the file is told as untouched by it |
  | U3 | The last balance read is the closing, the first one gives the opening | The unread row may be the last or the first. Neither is given |
  | U4 | A listed row is only a note (`Page 1 of 2`, a rate under a line) | Its look is not read. The reader's own buckets decide: every row it lists as not read may be a transaction. The rows it sets aside (no digit at all; no date and no digit in the amount; blank; the rule's header and footer) cost nothing. That does not show each of them to be no transaction: one with a filled balance can be (stated limit, BL-1566) |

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
- **Acceptance tests:** `backend/tests/importing/test_import_currency.py` (every path that reaches the anchor check) and `backend/tests/importing/test_parse_tabular.py` ("unread rows and the Balance column"). *Must not pass:* `eur` or `EUR` with anything around or in it; a code only the staged import has; a refusal quoting the code; a refused call leaving a file; the row's example told as `sign_reversed` with the right signs, or as agreeing with the reversed ones; an opening or a closing an unread row may have changed; a file with an unread row whose answer does not say that its balances were not checked.
- **Neighbours:** an `open` that lists currencies (unchanged); one that lists none with a historic code; a rule's own currency overridden by the call; a file listed newest first, or each day newest first; an unread row first, last, inside a day; notes and continuation lines between the lines; a Balance column with empty cells only; a file with no Balance column; `import.drafts.totals` of such a file; an answer kept by an earlier build.
- **Expected doc impact:** A-import B.2 and B.7; `capabilities.toml`; contracts and the generated client; the backlog.
- **Open questions:** none.

## Decisions
- **What the ISO lists hold** (read before use), and **both are taken** (corrected before the review). `app.domain.cash_codes.CASH`, 277 codes, is the mirror's list of what counts as a country's money, current (`EUR`, `XAF`) or withdrawn (`DEM`, `HRK`); it leaves out metals, funds and units of account, which ISO 4217 lists. `app.domain.minor_units.ISO_4217_CODES`, 183 codes, is ISO's whole current list (`XAU`, `XDR`, `BOV`, `XXX`) and four withdrawn. A first version took `CASH` alone, so `XAU` was refused: narrower than what the owner approved ("the official ISO currency list"), and `CASH` answers another question. No code is an exception. Neither list is changed. In neither: withdrawn codes that were no country's money (`XEU`, `XFO`); such a one must be in the books.
- **A code with no minor unit** (`XAU`; ISO gives it none) stages with its decimals unchecked, as any code without a stated number of them, and no answer says anything of them (`test_a_code_with_no_minor_unit_keeps_its_decimals_and_they_are_told_of_by_nobody`).
- **A new code, `CURRENCY_UNKNOWN {account, stated_in}`** (agent). None of the existing ones is true here: `ANCHOR_WRONG_CURRENCY` says the account does not take the currency, but it lists none, and it quotes the code; `VALIDATION_FAILED` places a fault in the request, but the code can be the rule's or the file's; `RULE_INVALID` blames a rule that another account could use. `stated_in` (`request`, `rule`, `file`) is the place; the code is quoted nowhere. An AI app's error names `commodities_list` as the tool to look in.
- **"In your books" is every place the ledger states a code as a code** (corrected before the review: a first version read the mirror's commodities and the operating currencies only, and refused `POINTS` though another account's `open` listed it, which is a statement of the books). Each place was run through the real builder:

  | The ledger states it in | Has a commodity row | Taken |
  |---|---|---|
  | `commodity`; a posting's units, cost, total cost or price; `price`, both sides; `balance`, a failing one too; a transaction that does not balance | always | yes |
  | an `open`, whichever account's, closed ones too | no | yes, `m_accounts.currencies_json` |
  | `operating_currency`; the keys of `inferred_tolerance_default` and `display_precision` | no | yes, `m_ledger_options`; the wildcard `*` is no code |
  | an amount of a `custom` directive (a budget) | no | yes, `values_json`, by its type tag |
  | metadata, an amount or a code | no | no: the mirror keeps it as plain text or a bare list, which nothing tells from other text |
  | a transaction Beancount refuses to book; a second `open` of one account; `conversion_currency` | no | no: the mirror does not hold the first two, and the third has a default nobody stated (`NOTHING`) |

  `listing.knows_currency` is the one reader. `tests/mirror/test_ledger_codes_real_mirror.py` holds the table on a mirror the real engine builds. A closed account's `open` counts: the ledger still states it.
- **A code the ledger has can be malformed, and is taken** (agent; run with the real Beancount 3.2.3). A directive of a ledger file cannot hold one: Beancount's lexer refuses `eur` and `EUR` with a zero-width space, and no row is made. But `option "operating_currency" "eur"` loads with no error (the two other options as well), and a plugin can add a commodity named `eur`. The books do state it then. Judging its form here would be the second grammar EP-23 forbids; the engine refuses it at the save. A stated limit.
- **A rule's `default_currency` is no longer trimmed** (agent): the rule reader took the spaces off `"EUR "`, so the check saw another text than the rule states. The other texts of a rule are read as before. The white space around an OFX file's CURDEF belongs to the file's markup and is taken off by its reader, which takes three capitals only.
- **How unread rows are taken in the Balance column's check:** the first build took out the days beside them and went on after; replaced in fix round 1.
- **I8** must hold the same checks: in its row of A-import B.7.
- **Inferences added:** none.

## Hand-off
Built: the currency rule in `operations._check_anchor` (the one function; `import.parse_file` for OFX and for CSV, XLS and XLSX, and `import.stage_rows`), `listing.knows_currency`, `CURRENCY_UNKNOWN`; the unread rows' days in `core.statement.check_balance_column` (removed in fix round 1).

- **Seen failing on 094e6607's code:** of `test_import_currency.py`, every case that must refuse; of the new cases of `test_statement.py`, all 20 (its constant `UNREAD_ROW` defined in a copy of the file, since the module lacks it).
- **Checks and their must-not-pass tests** (`tests/importing/test_import_currency.py` and `test_statement.py` unless named):

  | Check | Test |
  |---|---|
  | No text near a code is one, from the call, a rule or a staged batch (C1, C2, C4) | `test_a_text_that_is_no_known_code_is_refused_whoever_states_it`, `test_a_rules_text_that_utf_8_cannot_write_is_no_code` |
  | An OFX file's own code | `test_an_ofx_files_own_code_is_held_to_the_same_rule` |
  | The refusal quotes nothing | `test_the_refusal_says_what_to_do_and_never_the_code` |
  | Only the ledger is "the books", an import staged before this rule included (C3) | `test_a_code_only_the_staged_import_has_is_not_in_the_books`, `test_a_code_of_the_ledgers_own_is_taken` |
  | ISO's list whole, and nothing near its codes (`xau`, `XAU` with a zero-width space) | `test_every_code_of_the_current_iso_4217_list_is_taken_metals_and_funds_too` |
  | Every place the ledger states a code, and nothing near one (`points`, metadata, `*`) | `tests/mirror/test_ledger_codes_real_mirror.py`, `test_a_code_any_accounts_open_lists_is_in_the_books` |
  | The books of the call's own generation | `test_the_books_are_those_of_the_generation_the_call_reads` |
  | An `open` that lists currencies decides alone | `test_an_open_that_lists_currencies_decides_alone` |
- **Mutants:** 43, on the currency rule and each of its three callers, the mirror's lookup, the rule's text, the kept rows and the unread rows' days. 35 killed at first; the survivors were all in the unread rows' days, since removed. The currency tests were then parted among the three ways a code is stated, to cost half: their 18 mutants again, all killed. On the rule as corrected before the review, 32: 30 killed at first, and the two survivors (an option's or a custom value's text that is no code) got `test_a_text_the_mirror_holds_for_something_else_is_no_code`.
- **Tests changed because the behaviour did:** `test_a_row_that_could_not_be_read_breaks_at_the_next_read_row` is gone: that break was the unread row's own amount told as a fault of the next line. `test_a_currency_is_marked_as_the_callers_text` gives its ledger the odd text, which is refused otherwise. The lists of codes and of an AI app's `see`, and the count of wrapped details.
- **Contracts:** `CURRENCY_UNKNOWN` on the two operations. The rest is fix round 1's.
- **New regexes:** none. **Population:** the callers of `_check_anchor`, three, are every way a source is made (`_read_ofx`, `_read_tabular`, `_stage_rows`; each has a mutant).
- **Stated limits:** a malformed code the books themselves state (above) is taken until the save. An import staged before this slice keeps the currency it has until I8's check. Found beside it and older: a rule whose `default_account` holds a lone surrogate answers `INTERNAL`; nothing is staged (BL-1565).

## Verifier
- Round 1, head a2412b2d: FAIL (1 High, 1 Medium, 5 Low). The currency rule held; the unread rows' days did not.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | High | b | A closing the file contradicts: a salary of 500.00, an unread sweep of 300.00 and a rent of 200.00 on one day gave a closing of 500.00, where the file ends on 0.00. Fixed by the rule: no closing while a row is unread (`test_a_file_with_an_unread_row_has_no_verdict_and_says_so`, both files). |
| V2 | Medium | b | With one readable date a newest-first file's printed opening and closing were swapped. Fixed where a row is unread (the same test); on a file read whole it is older: BL-1566. |
| V3 | Low | d | A stored rule's quoted `"EUR "` now stops, with advice that does not cure it. The exact comparison stays; both refusals now speak of a space or a small letter (`test_a_near_miss_is_told_what_is_wrong_with_it_whichever_refusal_it_meets`). |
| V4 | Low | d | The words of `unread_row` were untrue for later lines. The word is gone. |
| V5 | Low | c | A surviving mutant in `_own_end`. The function is gone. |
| V6 | Low | e | `_chains` walked paths as long as the day (older): 40,000 lines took 39 s. Fixed, each walk halves its path (`test_a_day_of_many_lines_costs_what_its_lines_do`, a ratio of CPU times); the test of 9.9 s is gone. |
| V7 | Low | d | `commodities_list`, where the refusal sends an AI app, does not show codes only an `open`, an option or a `custom` amount names. The refusal says so in one sentence (the test of V3). |

## Red team
- Run 1, head a2412b2d: PASS WITH FINDINGS (0 High, 1 Medium, 5 Low).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT-M1 | Medium | b | Days oldest first, each newest first: right signs told as reversed, reversed ones as agreeing, beside an unread row. Fixed by the rule (`test_a_file_with_an_unread_row_has_no_verdict_and_says_so`, both signs). Two equal lines on the first day do the like in a file read whole, and did before: BL-1566. |
| RT-L1 | Low | b | A line of 0.00 counted as proof beside an unread row. Fixed by the rule (the same test). |
| RT-L2 | Low | a | A plugin's `custom` value that is a bare text failed the currency's lookup, answered `MIRROR_UNAVAILABLE`. Only a value the mirror keeps as a pair is read (`test_a_plugins_custom_values_of_any_shape_are_no_damage`, on the engine's own mirror). |
| RT-L3 | Low | e | V6. |
| RT-L4 | Low | d | V3. |
| RT-L5 | Low | d | `breaks: []` with nothing checked reads as agreement. `balances_not_checked` now says that nothing was compared, why, and how many rows (the test of RT-M1; to an AI app: `test_an_ai_app_is_told_that_a_files_balances_were_not_checked`). |

## Decisions, fix round 1
- **The machinery is removed, not mended** (the orchestrator's direction). It took the days beside an unread row out of the comparison and looked for a safe place to go on. Every such place rests on what a file does not say: in which order it lists a day, which day a row belongs to, which way a chain runs. The first hand-off, a second reading and two reviewers each found another hole. S1518 had met the same fact and answered it: no sum, no verdict.
- **The rule:** while a row of the file is unread, the Balance column's check gives no break, no `sign_reversed`, no opening, no closing, an empty `not_checked` and `checked_rows` 0. `lines_sum` stays: it is the read lines' sum. `balances_not_checked {unread_rows, message}`, S1518's field, is now in both operations' answers. It is null when the file has no Balance column or none of its read rows states a balance (every row unread, or the only balance on an unread one).
- **What counts as unread: every row the reader lists, and only those.** The reader already asks the question at hand, on facts of the file and the rule: a row with no digit, one as wide as the rule says with no date and no digit in its amount, a blank one, and the rule's own header and footer lines are set aside and cost nothing (`test_rows_the_reader_sets_aside_cost_the_check_nothing`). Being set aside is not proof: a row with no date, no amount and a filled balance (`,PAYMENT,,60.00`) can be money that moved, and the check does not know of it (R2-1; BL-1566). A row it lists has the shape of some real transaction: `Pending,SHOP,-3.00,` moves money; `,SHOP,-3.00,` is how a bank prints a day's second line; `Total,,20.00,110.00` cannot be told from either; `Page 1 of 2` is as narrow as a line that lost its separators (`test_a_listed_row_that_may_be_a_transaction_leaves_the_balances_unchecked`).
- **What it costs:** a file whose rule leaves one such note in the body (a page number on a line of its own, a rate under a line in the amount's column, a total the footer count misses) has no balance check at all, where 094e6607 had one. In the layouts the repo has (v0.3's rules for BofA and Axis, with their preambles and footers) no note is listed: the only listed row is a real one, a 31 February. The answer names the rows, and the cure is the rule's footer count or the row itself.
- **A misread line is no longer placed** in a file that also has an unread row: the check that would name its row is off until every row is read. Also S1518's cost.
- **`check_balance_column` is as at 094e6607**, but for `root()`: a file read whole answers as before. Compared on the verifier's generator (Hand-off, fix round 1).
- **`import.drafts.totals`** answers null for both balances of such a file, and its words say why.
- **Stored rules can stop** (V3): a rule whose `default_currency` is written `"EUR "` was trimmed until this slice and read its files; it now stops at the next one, with the place and the cure told. Kept: the owner chose exact comparison, and a trimmed text is another than the rule states. Unquoted YAML has no such space.
- **Stated limits** (the reviewers' observations): a statement read under a wrong but valid code (`GBP` for `EUR`) on an account that lists none is taken, its duplicates in `EUR` are not found, and nothing says so: the code is stated, and nothing contradicts it. Withdrawn codes of countries (`DEM`) are taken, as part of ISO 4217.
- **Inferences added:** none. U1 to U5 of the first build are replaced by U1 to U4 in the brief.

## Hand-off, fix round 1
Built: `core.statement.not_compared`, called by `operations._read_tabular` while a row is unread; `balances_not_checked` in both operations' answers; the days beside an unread row removed (`_beside`, `_own_end`, `_chain_end`, the kept unread rows, `unread_row`). Product code of the slice against 094e6607: 202 lines added and 33 removed at a2412b2d, 173 and 48 now; the check's own file, 84 and 13 then, 16 and 4 now.

- **Seen failing on a2412b2d** (its own source; `app.__file__` checked): 14 cases, 12 of them before any code was written. Most of the balance cases fail there first on the missing field `balances_not_checked`, so the mutants stand for them. The cost test passed there once, on a loaded machine, and failed when run again: measured apart, the costs of 4,000 and 1,000 lines are 14 to 18 to one there, 4 to one now, and the test's bound is 9.
- **A file read whole answers as at 094e6607:** the verifier's generator (300,000 random files with no unread row: any order inside a day, empty and unreadable balance cells, misread amounts, printed balances) gives one digest on both, bfe44b42f287b824.
- **Checks and their must-not-pass tests** (`tests/importing/test_parse_tabular.py`):

  | Check | Test |
  |---|---|
  | No verdict, no opening, no closing with an unread row, and the answer says so (U1 to U3; V1, V2, V4, RT-M1, RT-L1, RT-L5) | `test_a_file_with_an_unread_row_has_no_verdict_and_says_so` |
  | What costs nothing, and what counts (U4) | `test_rows_the_reader_sets_aside_cost_the_check_nothing`, `test_a_listed_row_that_may_be_a_transaction_leaves_the_balances_unchecked` |
  | Nothing said where there is nothing to check | `test_a_file_with_no_balance_to_check_says_nothing_of_one` |
  | An answer kept by an earlier build | `test_stage_rows.py`, `test_a_repeat_of_a_file_read_before_its_answer_named_unchecked_balances_is_answered` |
- **Mutants:** 15 on the changed lines. 13 killed at first; the two survivors (a read row with an empty balance cell; a balance only a printed row states) got two more files in the first test and are killed.
- **Tests changed because the behaviour did:** the tests of the removed days are gone with them; `test_statement.py` is 094e6607's again, less the test named in the first hand-off and with the cost test. The hand-made answer of `tests/mcp/test_encoder.py` has the new field.
- **Contracts:** `balances_not_checked` on `import.parse_file` too; `unread_row` is gone; the words of the totals' `opening` and `closing`, and of the two currency refusals.
- **New regexes:** none. **Population:** none claimed.

## Fresh round (round 2), on fix round 1
- Head 081006de: PASS WITH FINDINGS (0 High, 0 Medium, 6 Low). The finding classes of round 1's tables are accepted. Closed with words, a row and limits; no mechanism.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R2-1 | Low | b | A set-aside row with a filled balance and nothing else (`,PAYMENT,,60.00` between two dated lines) still lets right signs read as reversed, with `balances_not_checked` null. Older than the slice: its repro and must-not-pass test are in BL-1566, it is a stated limit, and U4 and "What counts as unread" are corrected. |
| R2-2 | Low | b | An answer or an import kept by an earlier build shows its old verdict beside a null. A stated limit: no released build has this import (below). |
| R2-3 | Low | d | The field's words were untrue when the only balance stands on an unread row, or every row is unread. Corrected, in the contract and in B.2. |
| R2-4 | Low | d | The totals' words for opening and closing were untrue for OFX and `import.stage_rows` sources with unread rows. Limited to a file's Balance column. |
| R2-5 | Low | d | A-import Part A still said that an unread line shows at the row after the gap, and the source row had no words for "not checked". Text corrected; board 2b is not redrawn, and I10's row names it for the screen's slice. |
| R2-6 | Low | d | The message now says that `rejected` lists at most 1,000 entries and where every row is counted. A statement's `kind` is described as which balances it is about, not what was compared. |

- **No release has this import** (looked for on 2026-12-30): none of the tags v0.1.1 to v0.2.3 and `legacy-final`, nor `main` or `release/0.2.x`, holds `import.parse_file` or `stage_rows`; GitHub's releases end at v0.2.3. So only a build of `next` or of this lane can have kept such an answer or import, and discarding the import is the cure.

## Retro
- 2 verifier rounds, 1 red-team run, 1 fix round; findings 1H/2M/16L. Cheaper gate: the brief should have asked "has this fact been met before, and what was the answer there?": S1518's "no sum, no verdict" was in the file being edited, and the first build wrote a second mechanism beside it.

## Landing
- Verified heads: 081006de (fresh round, 0 High, 0 Medium); f3e777a5 closes its six Low findings with words, contracts, rows and tests. After the unread lines are left out, the screen still says the balances were not checked (Part A). The owner was asked (2026-12-30): "when you leave out the lines Finzytrack couldn't read, should the import screen still say the balances weren't checked?" Answer: "yes, keep saying the balances weren't checked". I10 builds it so.
