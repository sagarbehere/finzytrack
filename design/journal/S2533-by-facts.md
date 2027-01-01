# S2533: the `ledger` step by a transaction's facts and metadata (BC12e)

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* "Spending by payee", "what did the trip cost", "deposits maturing after a day": today only hand-written SQL answers them, each its own sum (L5-01). The policies are settled: a posting with two tags counts under each, and the column is marked as one that does not add up (the owner, 2026-12-31, on a 100.00 dinner tagged both #trip and #food: "For 2, I want A"); a key on several levels reads as Beancount's `any_meta` (posting, then transaction, then the account's `open`).
  2. *Family history*: the `ledger` step (S2522, two fix rounds, on cost and on dates); the sums' marks (S2526, one). No cap is raised.
  3. *What a rule could infer*, and what it acts on instead:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | That two payees are one shop, from a like spelling | The payee's text as written; `payee_contains` compares as Transactions' search does |
| 2 | What a posting without a payee, a tag or the key belongs to | Nothing: a row of its own with an empty cell, never left out, so nothing is silently missing |
| 3 | How much of an amount belongs to each of two tags | Nothing is split: the whole under each, marked (`adds`), so no function totals it and a pivot over it has no totals |
| 4 | Which level a metadata key is meant at | `any_meta`'s order; the level is not asked |
| 5 | The type of a metadata value, from its look | `metadata.vocabulary`'s type for a key it knows; for any other the ledger's own kind of value as the mirror holds it, and a comparison of two kinds is an error or no match, as the spec says, never a conversion |
| 6 | What `"as_of"` is for a flow | The step's own `as_of`, as everywhere in the step |

- Goal: the dimensions `payee`, `tag` and `meta.<key>`, the filters `where` (`payee_contains`, `narration_contains`, `tag`, `link`, `meta`) and `accounts.meta` with its date comparisons run in the `ledger` step, each figure the domain's exact sum of the postings that meet every filter.
- Vertical design: `B-dashboards-core.md` B.4 (the keys' table, Dimensions, As built), B.15 BC12e; BL-2527 with its must-not-pass tests.
- Implements: ADR-0029, ADR-0077, ADR-0026 (the metadata keys). Capabilities: CAP-DASH-LEDGER-STEP.
- Invariants touched: INV-06, INV-07, INV-08, INV-22, INV-23 (payees and metadata are ledger text: untrusted for an AI app).
- Kind and weight: product code (shipped); **Full** (which postings a figure counts): verifier and finance red team; mutants.
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: bean-query's sums over the same postings (`any_meta`, `payee`, `tags`, `links`, `narration`) for random ledgers and steps; must not pass: a posting that meets one filter of `where` and not the other counted; a posting with no payee without a row; rows by tag that sum past the total without saying so; a `!` transaction left out; a tag's rows totalled by `groupBy`, `appendTotal` or a pivot.
- Expected doc impact: B-core B.4 as built, the catalog, `NOT_BUILT`, contracts, BL-2527, the roadmap; ARCHITECTURE when the vocabulary moves. User docs: none (BC22).
- Neighbours: (1) ways in: `run`, `check_only`, `validate`, HTTP and MCP; Transactions' own filters by payee, tag and text (one meaning of "contains": search for it before writing a second). (2) shared: `metadata.vocabulary`'s tables move out of the `app.metadata` slice to where `app/measures` may read them, the operation's answer unchanged; the mirror's reads and their time on the 54k ledger; S2526's marks. (3) silent: a filter that matches nothing is an empty frame, not an error; a tag or key nobody uses is not an error either.
- `balance` by a transaction's facts: what B.4 allows and no more (a balance is an account's at a day; `payee`, `tag` and transaction metadata are of flows). If the spec does not settle a combination, it is refused with a reason, and listed.
- Not here: `convert` (BC12b), `value` and the like (BC13), `goal` and budgets (BC14), `tree` (BB0).
- Open questions: none.

## Decisions
- **Two statements of the Brief were not so** (agent, found by running bean-query 0.2.0): its `any_meta` reads the posting, then the transaction, and never the account's `open`; the Brief's own list of three places, and B.4's "account, transaction or posting metadata", are what is built, and the oracle asks for the third in `any_meta`'s own form (`getitem(meta, k, getitem(entry.meta, k, open_meta(account, k)))`). And the vocabulary's tables did not have to move: they are in `app.domain.account_keys` since S0325, which `app/measures` may read; the operation is unchanged.
- **A key with no value ends the search** (agent): `city:` on a posting hides the transaction's `city`, as `any_meta` has it.
- **Every spelling of a known key** (agent): `maturity-date` also reads `maturity_date` (and the other way round), the one asked for first, place by place, by ADR-0026 and the registry ("read under that spelling too"), as Investments reads them. Without it a deposit written the old way would be missing from "maturing after" with nothing said.
- **The type of a key** is the vocabulary's only where it matters to a column: `date` and `account`. The mirror writes a number, a date and a text alike as text, so nothing else can be told apart, and `interest-rate` stays text (`7.10` or `4.50%`, ADR-0026: read as written).
- **A date column with a value that is no day is a text column** (agent): the row is shown as written, never dropped, and no function takes "soon" for a day.
- **An empty payee is no payee** (agent): `"" "Milk"` and `"Milk"` are one row with an empty cell, for two rows with nothing in them could not be told apart. A metadata value `""` stays a text, as written.
- **`flow` by `tag` never adds up** (the owner's "A", the Brief): also over the months of one tag, where it would be right, since the mark is the column's and no function knows that one tag is left. `adds` has a word for it, `repeated`, so the refusal says why. Only `tag` repeats a posting; with it any other dimension is marked too.
- **`balance`** (the Brief's rule applied): `payee`, `tag` and `where` are refused with it. By `meta.<key>` it is allowed and reads the account's own `open` (the maturing deposits of B.4 and B.5; I-investments [JR2-T22]: "reads an account's own metadata"). `balance` and `flow` in one step by `meta.<key>` are refused: one column would mean two things. `accounts.meta` works with both.
- **`"as_of"`** is the step's `as_of` (today unless given) in both places, for a flow too, and not its `to`. Days compare only for a date key of the vocabulary; for another key `after` is an error, for the mirror does not say which texts were dates (Brief, item 5).
- **A number in a filter is refused** (agent): the ledger's `5.00` is a text here, and `5` could only match by a conversion.
- **A tag written `#trip` is refused** with the words that say how to write it (agent), not matched: the Transactions filter `tag` is exact too, and an empty card would read as "nothing spent".
- **A key's name** is one Beancount's lexer takes, so the column `meta.<key>` holds no markup, brace or quote; `filename` and `lineno` are refused, for they hold a path of this computer. No parameter in a `meta.<key>`: a column's name does not change with a choice.
- **Caps**: 20 keys in one place, 500 characters of a text (the Transactions page's).
- **The notes**: `FUTURE_EXCLUDED` counts what the filters take; `SCHEDULED_INCLUDED` is a balance's and changes only by `accounts.meta`; `CLOSED_LEFT_OUT` counts an account that would have had a row that is not zero, so by payee also one whose rows cancel out.
- **One read** (agent): `dated_amounts` and `dated_counts` take the Transactions filter itself (`TxnFilter`, by `_selection`) instead of a second `LIKE`, and give the facts asked for. A posting's metadata is read from its JSON only when the text of a key asked for is in it.
- **What it costs** (54,000 transactions, all 20 years, `dashboards.run`): by account 0.65 s and 50 MB (as before), by payee or tag 0.7 s and 56 MB, by or filtered by a key that every transaction has 1.0 s and 83 MB, by 20 keys nobody has 1.2 s; a year by account, payee, tag and key in months 0.25 s.

## Question for the owner (not chosen: that one combination is refused until answered)
- A step that goes **by tag and also filters by one tag**. The 100.00 dinner has #trip and #food; the card says "by tag, only #trip". **A**: one row, #trip 100.00. **B**: two rows, #trip 100.00 and #food 100.00: "what the trip's money went on, by tag". The Brief says a filter picks postings and a posting counts under each of its tags, which reads as B; a person who asks "only #trip" may well expect A. Either is a few lines. Until then the checker says that the two do not work together; `where.tag` alone gives A's figure, and a filter by `link`, payee or metadata goes with rows by tag.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that count, mark or refuse, each with its must-not-pass test (`T` is `tests/recipes/test_ledger_facts.py`):
  - a posting that meets one filter and not the other → `T::test_a_flow_counts_the_postings_that_meet_every_filter`, `test_every_key_asked_must_be_met`, `test_an_account_meets_every_key_asked`, `test_the_filters_of_accounts_hold_together`;
  - a posting with no payee, tag or key has a row → `T::test_each_payee_has_its_flow_as_written_and_no_payee_a_row_of_its_own`, `test_a_posting_counts_whole_under_each_of_its_tags`, `test_a_key_is_the_postings_then_the_transactions_then_the_accounts`; a `!` transaction counts → the second of these (30.00 of #trip);
  - rows by tag that sum past the total say so, and nothing adds them → `T::test_rows_by_tag_say_that_they_do_not_add_up`, `test_no_function_adds_rows_by_tag` (`groupBy`, `appendTotal`, `runningSum`, `pivot`), `test_a_pivot_by_tag_shows_each_cell_and_no_total`;
  - the days → `T::test_deposits_by_the_day_they_mature`, `test_as_of_is_the_steps_own_day`, `test_a_flow_by_its_transactions_days_uses_the_steps_own_as_of`; the kind of a value → `test_a_value_is_of_the_kind_the_ledger_has`;
  - the notes → `T::test_the_entries_left_out_are_those_the_filter_takes`, `test_a_filter_by_metadata_counts_the_entries_left_out_that_meet_it`, `test_a_closed_account_left_out_is_counted_by_the_postings_the_filter_takes`;
  - what is refused → `T::test_what_cannot_be_answered_is_one_located_mistake` (31 specs, by the run and by `dashboards.validate`), `test_a_column_is_never_named_by_markup_or_a_parameter`, `test_a_day_no_calendar_has_is_an_error_at_its_place`; nothing found is no mistake → `test_a_key_or_a_tag_nobody_uses_is_no_mistake`;
  - a wrong shape fails its card alone → `test_ledger_edges.py::test_a_shared_step_of_any_wrong_shape_fails_its_card_alone` (now 14 wrong values at 32 places); facts the build never writes → `T::test_facts_the_build_never_writes_are_no_mirror`.
- Tests first: at c5667d60 82 of the first 83 cases of `T` failed (run as old code, `app.__file__` in that tree); the other holds which keys of the registry are dates. The cases for the mutants' survivors were written after.
- Oracle: `scripts/oracle/gen_ledger_step_vectors.py` writes a ledger of 260 random entries and 200 random steps with bean-query's own sums (`corpora/vectors/ledger_step/`, one seed, no day but the ledger's); `test_ledger_oracle.py::test_every_random_step_by_the_facts_equals_bean_query` holds every row. By hand, five other seeds of 600 steps over 500 entries: 58,650 rows, none different. The filters by a yes or no, by spelling and by a key with no value on the way are held by hand-made tests alone (bean-query 0.2.0 compares no two booleans), the empty key in both.
- Self-mutation (`scripts/mutants.py`, 62 loosening mutants, the unmutated code first): 55 killed at first; each of the 7 survivors has a test and is killed (two keys of `accounts.meta` where one is met, a filter's key among the columns, a key whose first letters alone are right, `as_of` in a flow's `where`, an account key that holds a yes, zeros kept by an `open`'s key, a commodity's spelling).
- `tests/recipes/test_contained.py`: its flow card goes by payee, tag and a key as well; one shard 44 s, as before.
- New regex: `_KEY`, one class with a bound of 200, by `fullmatch`; linear.
- Contracts: `contracts/dashboard-catalog.json` (the `ledger` step's `where` and `accounts.meta`, three dimensions' words). Dependencies, rows filed: none. `dashboards.run`'s shape is as it was.
- Golden change: `test_lots_oracle.py` pins how many ledgers the corpora hold; the facts' ledger is one more (14 to 15), and its lots are held there too.
- Moved: `is_date` to `app.domain.dates` (the measures may not import the recipes).
- **Stated limits**: a text is compared exactly, so `cd` does not find `CD` or ` cd `; a date the vocabulary does not know takes no `after`; a number written as metadata is a text; a `flow` series with no `from` starts at the first posting of its accounts, not at the first one the filter takes (with `zeros: "keep"` it has empty periods before it).
- Not run: CI, any test on Windows or macOS (pyright covers their types), an acceptance flow (no screen), a real AI app.

## Verifier
- Round 1 (Full), head 6aa9da01: the verifier (V) and the finance red team (F), each PASS WITH FINDINGS, 0 High, no wrong sum.
- Attacks: V, 40 hostile specs and parameters, 20 mutants, books of 50,000 to 100,000 transactions; F, a model of its own over random ledgers with plugins, pads and closes (149,032 rows of one seed equal), bean-query on the same, and deposits, rates and pies by hand.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | a | `by: ["meta"]` was accepted and passed over. Refused at its place with the form to write, as is an empty `meta: {}` in a filter: `test_what_cannot_be_answered_is_one_located_mistake`. |
| V2 | Low | b | A NUL ends the pattern of SQLite's `LIKE`. Refused in the step's own texts (the same test); the filter shared with Transactions is BL-2542. |
| V3 | Low | e | Neither stop nor deadline was asked while a flow was read, grouped and sorted. Asked in each loop, and sorted in parts: `test_a_flow_looks_at_the_stop_while_it_reads_groups_and_sorts`. |
| V4 | Low | c | Two gaps: `test_of_two_spellings_the_one_asked_for_is_read_first`, `test_a_key_is_as_long_as_the_limit_says_and_told_so_past_it`. |
| V5 | Low | d | A key too long was told about its letters. It is told the length (the same test). |
| V6 | Low | d | The checker let a number parameter stand for a text that every run refused. The checker says it: `test_the_checker_says_that_a_number_parameter_is_no_text`. |
| F1 | Medium | b | A rate was text, so 10.0 came below 9.0. The column has the vocabulary's kind: `test_a_column_of_numbers_goes_by_their_value_and_never_adds_up`. |
| F2 | Low | b | A yes and the text "TRUE" were two rows that read alike. One row with both: `test_rows_that_read_the_same_are_one_row_of_both`. |
| F3 | Low | e | `where equals: true` failed until a posting had the key. An empty frame: `test_a_filter_of_a_key_nobody_has_is_an_empty_frame`. |
| Docs | Low | d | A docstring named a test that does not exist. Corrected. |

- The red team's questions, settled by the orchestrator: Q1 BL-2543, Q2 BL-2544, Q3 a stated limit (B.4), Q4 a sentence in the catalog's `payee`.

## Decisions, fix round 1
- **V6 is the checker's to say** (agent): B.1 has "a whole-value token keeps the parameter's type", so a number stays one, and a filter that took it as text would make `5` meet a ledger's `5` and never its `5.00`, the conversion the Brief rules out (item 5). Only a stated type is judged: a `select` whose options are numbers is known by the run alone.
- **A rate is a `percent` column** (agent): the registry's kind of `interest-rate`; `7.10` is 7.1 per cent, as B-boards' `ratio` gives 52.9 for 52.9%. `4.50%` is no number, so one such value makes the column text, as "soon" does a date's: a rate shown as written, never left out. A number is shown without the zeros at its end, so the cell does not hang on which of `9` and `9.0` came first.
- **What settles a column's type** (agent) is every posting or account the step counts in a row, not only the rows that are left after zeros and the cap: a type that hung on the cap would change with it. An account with no row (closed and left out, or first posted to later) has no say.
- **One row for what reads the same**: no line of the spec said otherwise; this slice's own test did, and is changed. `CLOSED_LEFT_OUT` counts by the same rows.
- **A key with no value anywhere has no type** (agent), only when the vocabulary does not know it either: then nothing equals what is asked, whatever its kind. It holds for an SQL column with nothing in it too, where a text was taken before and a yes or a number refused.
- **Sorting in parts of 20,000** (agent), merged as far as rows are wanted: one sort of a million groups looked at nothing for 4.6 s.
- **`is_amount` is `app.domain.money`'s** (agent), moved from the recipes' frames, so the measures and the functions have one meaning of "a number written plainly".

## Hand-off, fix round 1
- Tests first, on 6aa9da01's code (`app.__file__` in that tree): 21 of the 180 cases of `test_ledger_facts.py` and `test_ledger_edges.py` failed, at least one for each finding but V4, whose two tests hold what was right (the length's words are V5's). Written after: the mutants' tests.
- One old expectation changed: `test_a_value_is_of_the_kind_the_ledger_has` had two rows "TRUE"; by F2 it has one.
- Oracle: the facts' ledger has rates now (`9`, `9.0`, `10.0`, `5.25`, `-0.50`) and the 200 steps go by them too; bean-query, which takes 9 and 9.0 for one number, agrees on every row.
- The red team's scripts, the two new rules (F1, F2) stated in a copy of its model: `diff.py` seeds 21, 22 and 23, 1,000 steps each, 308,105 rows; `bq.py` seeds 21, 22 and 23, 300 steps each: 21,215 rows, none different. One step of `diff.py`'s seed 21 differs, with and without this round: a balance of three closed accounts that cancel out, whose row the model keeps for its count of accounts and B.4 leaves out ("a row whose amounts are all zero").
- V3 measured with the verifier's `perf.py` (50,000 transactions of 20 tags, by tag and payee): the longest time without a look 0.4 s (13.7 s before), the step 15 s as before. The 0.4 s is the one fetch of the postings, which grows with the ledger.
- Self-mutation, on the changed lines, the unmutated code first: 36 mutants, 29 killed at first. Six of the seven survivors got a test and are killed (a rate of `-0.00`, a rate of 100, a text column of an unknown key, the parts' order, the looks while reading and while counting). One is equivalent: a rate's column marked as adding up, which `percent` alone already never does; the mark stays for a `number` key, of which the registry has none on an `open` or a transaction today.
- New regexes: none (`_KEY` lost its bound; the length is asked first). Contracts: the catalog's words and `minProperties` of a filter's `meta`. Rows filed: BL-2542, BL-2543, BL-2544.
- By `tag` with the filter `tag` stays refused: the owner is asked.
- Not run: CI, any test on Windows or macOS, an acceptance flow, a real AI app, the backend suites outside those named in the report.

## Verifier, round 2
- Round 2 (fresh, after fix round 1, the finance side with it), head 0d026783: PASS WITH FINDINGS (0 High, 0 Medium, 4 Low). 18,000 steps and 1.93 million rows against its own model in fractions (0 differences), 20,705 rows of bean-query, 35 refusals each three ways, the deadline raised at every look of three steps, the cost on 54,000 transactions beside 6aa9da01 (the same), 1,200 cards without the new names byte for byte as before, 20 mutants (5 survived: one a gap, the others equivalent or held elsewhere).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R2-1 | Low | d | A balance series of accounts never posted to gives a known key's column no type. BL-2545; the frame is empty. |
| R2-2 | Low | d | `validate` passes a parameter of the wrong type inside a date comparison; the run refuses it. BL-2545. |
| R2-3 | Low | d | An account key's column is an `account` for any text: B.4 says so now; BL-2545. |
| R2-4 | Low | c | No test that a closed account is judged by the row its numbers make: `test_a_closed_account_is_judged_by_the_row_its_rates_make`; its mutant is killed. |

- The owner's question on rows by tag with a filter by tag is open; the combination is refused, and lands so.

## Retro
- Build 125 min, fix 60 min, 2 verifier rounds, 1 red team, findings 0H/2M/12L. Cheaper gate: each name of the catalog given bare and empty to every key that takes it would have found V1; sorting one column of each kind by value would have found F1.
