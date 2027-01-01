# S2532: what a holding is worth (BC13): `value`, `cost`, `unrealized_gain`

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* Every ledger with shares, funds or coins: net worth, "what are they worth", "what did I pay". v0.3 had nine hand-written folds of it and two totals for one day (L5-01), and holdings bought without `{…}` were missing (M-NC). The policies are the specs' and the owner's: I-investments Finance meaning 1-4 and B.2a, ADR-0025, and the decision below.
  2. *Family history*: the `ledger` step (S2522, two fix rounds; S2533, one); the price lookup (S2527, one, tests only); the lots of a day (S3000). No cap is raised.
  3. *What a rule could infer*, and what it acts on instead: the table below.

**The owner's decision, 2027-01-01, verbatim: "2. A".** The question: which currency a holding is valued in when its prices and its cost are not all in one (10 VTI bought at 100 USD; a price of 110 USD on 2 February, a newer one of 90 EUR on 3 February). **A: the currency paid in when the ledger has a price in it (1,100 USD); with prices only in another currency, the newest of those, and the gain is unknown; a holding with no recorded cost takes its newest price.** Not chosen: B, always the newest price; C, the currency paid in alone, as Beancount. Beancount's `value()` reads the cost's currency alone and gives nothing for a lot without cost: these are declared differences, counted by kind in the oracle test.

| # | What could be guessed | What it acts on instead | Settled by |
|---|---|---|---|
| 1 | Which commodities are holdings, from a code's look, an account's name or its type | `app.domain.securities.is_security`: the mirror's mark, the operating currencies, ISO 4217. Anything else is money: its value and its cost are its balance, in itself, whatever `price` lines or `{…}` it has, and its gain is 0. An account's `cash-position` mark changes nothing here (a sweep fund with a price is worth its price) | ADR-0025 (its rule 1-5: "the lot's USD counts as USD cash too (it is money)"; "Every position is valued"); Part A "net worth"; money's cost and gain: Beancount's `cost()`, and value - cost = gain |
| 2 | The currency paid in | The lot's own cost currency. Lots paid in two currencies are valued each in its own, as Beancount does, so the holding has a figure in each | The decision; Finance meaning 3 "per lot as Beancount keeps it" |
| 3 | The currency paid in of units without a cost beside lots (a pad, a sale written without `{}`) | The holding's, when its lots name one. Lots of two currencies name none, so those units take the newest price | The decision, whose unit is the holding |
| 4 | What those units cost | Nothing: the cost of that holding is unknown, and its gain | Finance meaning 3, T11 |
| 5 | That a price the other way round is no price | It counts: `price_on`, as everywhere | Finance meaning 2, B.2a "Price lookup"; Beancount's `get_price` |
| 6 | That a price written later, or dated after today, is meant | Never: on or before the day, and never after today, also for a day after today. So before its first price in the currency paid in, a holding is worth its newest other one, on that day | Finance meaning 2; ADR-0025 |
| 7 | For "the newest": which prices are this commodity's | A line that prices it, in whatever currency; and a line that prices money in it (`price USD 1 USDT`). A line that prices another holding in it (`price SOL 0.002 BTC`) is no price of BTC | The marks of row 1. B.2a's "an inverse used when only the other direction is written" is of a pair already named |
| 8 | Which of two prices of the newest day in two currencies counts, when the currency paid in does not decide | Asked (question 1 below); answered 2027-01-01: the first default currency among them, else the line that comes last | The owner, "as recommended for all 3" |
| 9 | That a cost of 0 is a missing cost | It is a cost: `{0 INR}` gives the whole value as gain | Beancount; Finance meaning 3 |
| 10 | That a price of 0 is a slip | Used as written: worth 0 (BL-2539, the bonus units, stays open for M1) | The owner, 2026-12-31, "A" |
| 11 | What a short position is worth | Units below zero times the price, as any other | Beancount |
| 12 | What an account holds whose lots and plain units come to zero (10 bought, 10 sold without `{}`; or two lots under booking NONE) | Nothing: units are the sum of its postings, and 0 units have no value, no cost and no gain. Beancount keeps the two positions, and a cost | Finance meaning 1 and 3 ("the units you still hold") |
| 13 | A partly known gain | Null, in a row, a group and a total: when any holding that puts a value or a cost in the row has an unknown gain | The brief; T11 |
| 14 | A partly known cost of a group | Asked (question 2 below); answered 2027-01-01: not known | The owner, "as recommended for all 3" |
| 15 | How old a price is, and where it comes from | Nothing: `stale` and `source` are M1's, and no column stands for them | B.2a |

- Goal: one answer for a holding and a day, in `app/domain/investments`, and the three measures of the `ledger` step that show it.
- Vertical design: `I-investments.md` Finance meaning 1-4, B.2a (the Valuation row, "One value shape"); `B-dashboards-core.md` Part A "Finance meaning", B.4, B.15 BC13, T11, D6, D23, M-NC, M-DP.
- Implements: ADR-0025, ADR-0077, ADR-0029; EP-32. Capabilities: CAP-FN-LEDGER-MEASURES, CAP-DASH-LEDGER-STEP. Backlog: BL-0652, BL-0208, L5-01, L5.M1, L5.M2.
- Invariants touched: INV-02, INV-06, INV-07, INV-10, INV-22.
- Kind and weight: product code (shipped); **Full** (a new finance meaning): verifier and finance red team; mutants.
- Write path: none. Dependencies added: none. Boards: none.
- **Supported setups** (IMP-0157, named in fix round 4): one GUI window per workspace (EP-34); a local sidecar that answers or stops; a ledger the engine has built whole, in one mirror generation. An AI app through MCP asks the same operations. A finding that needs anything else is a stated limit or a row.
- Acceptance tests: bean-query's `units`, `cost` and `value` of every account and holding on a hand-written and on random ledgers, every difference declared and counted by kind; the running example; M-NC, M-DP, T11, D6, D23. Must not pass: any of the three computed under `app/measures`; a future price used; an unpriced holding missing or worth 0; an unknown gain shown as 0; two figures for one holding and day; 100 USD in a bank worth 8,400 INR.
- Expected doc impact: I-investments B.2a (the decision), B-core B.4 as built, the catalog and its contract, `NOT_BUILT`, the issue codes `NO_PRICE` and `VALUED_AT_COST`, the capability row, the backlog, ARCHITECTURE. User docs: none (BC22).
- Neighbours: (1) ways in: `run`, `check_only`, `validate`, HTTP and MCP; the mirror's price reader, until now SQL's alone. (2) shared: `lots_of` (Investments' D1 and D2), `own_figures` and `held_over` (a balance and money's value are one figure), the run's stop and deadline, one price index for a run whatever its cards. (3) silent: a ledger without holdings reads no price; money held gives no note.
- Not here: `convert` (BC12b), `stale` and `source` (M1), goals and budgets, realized gain, a screen.
- Size: within two agent days; not split.
- Open questions: none (the two below are answered).

## Questions for the owner
**Answered 2027-01-01, verbatim: "as recommended for all 3"** (three were asked together; the third is another slice's): A to both. The owner was told the downside of the second: one holding without a cost blanks the cost and the gain of the whole USD total.
1. **Two prices on one day, in two currencies, and nothing says which.** You hold 10 VTI and the ledger has no cost for them. On 3 February it has both `price VTI 110 USD` and `price VTI 90 EUR`. What are they worth? (Also when you paid in a third currency that has no price.)
   - **A (recommended).** Your default currency (`operating_currency`) if one of the two is it: 1,100 USD; if neither is, the line that comes last in the ledger, as Beancount takes the last of two prices of one day. Moving a line in a file then never changes your net worth's currency in the usual case.
   - **B (cheapest).** Always the line that comes last in the ledger: 900 EUR if the EUR line is below the other.
   - Until you answer, a dashboard step that meets this says so and shows no figure.
2. **The cost of several holdings when one has none recorded.** One account holds 10 VTI bought for 1,000 USD and 0.5 BTC with no cost in the ledger. Worth: 31,100 USD. The gain is unknown, never 100. What does the account's *cost* say?
   - **A (recommended, and what is built).** Unknown ("—"), as the gain: 1,000 beside a value of 31,100 reads like a gain of 30,100. By account or holding, each known cost still shows.
   - **B.** 1,000 USD, with a mark that one holding has no recorded cost. More useful for one old holding whose cost is lost, and easier to misread.

## Decisions
- **The atoms are `app.domain.investments.valuation`** (agent): `Holdings` (the postings of a day, then each holding's parts), `totals` (the aggregate rule) and `money`. `app.measures.holdings` picks the postings and the days and works nothing out, held by `tests/architecture/test_measures_derive_nothing.py`. M1's `investments.values` and `.totals` can call the same three.
- **Money's value is its balance** (agent): read from `own_figures`, the figure `accounts.balances` gives, not folded a second time.
- **The lookup has a second question, `PriceIndex.newest_on`** (agent): "the newest price in whatever currency" chooses a price, so it is in `app.domain.prices`. It gives every currency of the newest day; the valuation refuses two (`Undecided`). `price_on` is unchanged. `test_one_price_lookup.py` lists the three new importers.
- **`lots_of` also a posting at a time** (`OpenLots`, agent): a series adds each period's postings. The sums by currency paid in are kept beside the lots, since walking 27,000 open lots at each of 240 month ends took 18 s and now takes 1.3 s. A lot is reduced at its own cost, so the sums are equal, exactly; the oracle holds it.
- **A lot's kind of money and a holding's net of 0** (rows 1 and 12) come before any price: an old sale without `{}` does not make every later gain of its account unknown.
- **Empty and unknown look alike in a cell** (agent): both are null, as the one value shape says; the cost and the gain not known keep their row, and a currency with nothing of the measure asked has none.
- **Two notes** (agent, from Part A 1 and D6): `NO_PRICE`, already in the registry's list, and `VALUED_AT_COST`, new. Only a step that shows `value` gives them.
- **The code was written before its tests, not after** (a deviation from PROCESS.md §3.3): the oracle's generator was written from the specs, apart from the code, and none of the tests passes on the base commit, where the three measures are `NOT_BUILT_YET` and the module does not exist.
- **A reviewed site in `scripts/concept_counters.py`** (agent): the check for a second balance check reads "sums units, compares something with zero" in `_Holding.add`; what it compares is a count of lots. It has an entry with that reason, as the check provides.
- **Not built, because nothing in the spec names it**: a row for each commodity, and holdings without the cash beside them (BL-2550).

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks, each with its must-not-pass test (`V` is `tests/domain/test_valuation.py`, `S` is `tests/recipes/test_ledger_values.py`, `O` is `tests/investments/test_valuation_oracle.py`):
  - 100 USD in a bank stay 100 USD beside a price of USD in INR → `S::test_net_worth_of_the_specs_example`, `test_what_is_money_is_the_mirrors_mark`;
  - the owner's "2. A" → `V::test_the_currency_paid_in_wins_over_a_newer_price_in_another`, `test_with_prices_only_in_others_the_newest_and_no_gain`, `test_without_a_cost_the_newest_price_and_neither_cost_nor_gain`; two currencies on one day → `V::test_two_currencies_priced_on_the_newest_day_are_not_chosen_between`, `S::test_two_currencies_of_one_day_are_refused_by_name`;
  - a future price used → `V::test_the_price_is_of_the_day_or_before_never_later_nor_after_today`, `S::test_a_price_after_today_is_never_used_and_later_entries_count_as_a_balances_do`;
  - an unpriced holding missing or worth 0 → `V::test_with_neither_price_nor_cost_it_is_listed_in_itself`, `S::test_no_price_is_said_and_shown_in_its_own_commodity`; D6 → `S::test_what_is_valued_at_cost_is_marked_and_counted`;
  - an unknown gain shown as 0, or a partly known one as whole (T11, D23) → `V::test_with_no_price_the_cost_marked_and_the_gain_unknown`, `test_one_cost_not_known_is_a_total_not_known`, `test_the_gain_of_the_currency_paid_in_is_not_whole_without_what_is_valued_elsewhere`, `S::test_a_gain_not_known_has_a_row_and_is_never_0`, `test_a_function_that_adds_gains_says_what_it_leaves_out`;
  - two figures for one holding and day (M-DP) → `V::test_of_two_prices_of_one_day_the_last_and_one_figure`, `S::test_the_measures_come_in_the_order_written_and_say_the_same_alone`;
  - M-NC → `V::test_without_a_cost_the_newest_price_and_neither_cost_nor_gain`; units of 0 → `V::test_units_that_come_to_0_are_nothing`;
  - computed under `app/measures` → `tests/architecture/test_measures_derive_nothing.py` (its limits in its docstring);
  - values of two days added → `S::test_values_of_different_days_are_never_added`; the stop → `S::test_a_stop_is_seen_while_holdings_and_prices_are_read`.
- Population: bean-query's `cost()` and `value()` of every holding and balance of the Assets and Liabilities accounts on a hand-written ledger (13 days) and three drawn ones (9 days each); every figure of ours is also the definitions', worked out in the generator, which imports nothing of the product. Counts by kind are in `holding_values.json` and in the report. 160 random steps.
- Self-mutation: 48 loosening mutants on the valuation, the lookup's second question, the totals, the rows, the notes and the looks at the stop; 42 killed at first, five more by the tests added for them (a currency whose lots are sold out, two holdings of one cost, `zeros: "keep"` beside another currency, the count that is never added). One is equivalent: a cost of 0 given to units without one never reaches a part, since such a holding's cost is made unknown as a whole.
- New regexes: none. Dependencies: none. Contracts: the catalog's three entries, two issue codes.
- Stated limits: a total cost (`{{24,980.00 USD}}`) over units that do not divide it is off after 24 decimal places, as its lot is (S3000), so a gain of nothing can be 0.000… with a digit at the end; 2,000 holdings over 988 days take 23 s of the run's 60; a mixed step (`balance` with `value`) has empty cells where a currency has only one of the two, and a function that adds them says that it left them out.
- For the landing: BL-0652, BL-0208, L5-01, L5.M1, L5.M2 (the seeds' half is B-boards'), the roadmap row.

## Verifier
- Round 1, head 82b4a22b: the verifier PASS WITH FINDINGS, the finance red team FAIL (2 High). The red team compared about 27,000 rows of 300 random ledgers with a model of its own. A finding both gave is one row.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT-F1 | High | b | With no price, a holding with lots and units without a cost was worth the cost of all its lots: 500 USD for the one unit left of ten, the sale's 540 USD beside it. It is its units in its own commodity: `test_valuation.py::test_lots_beside_units_without_a_cost_have_no_cost_to_be_valued_at`. |
| RT-F2, V-F2 | High | b | `newest_on` read `price ETH 0.05 BTC` as a price of BTC once an older line priced BTC in ETH: 2 BTC were 40 ETH. A pair of two holdings counts as it is written alone: `test_a_pair_of_two_holdings_counts_only_as_it_is_written`. |
| RT-F3 | Medium | c | The generator shared the first mistake and ruled the second's shape out. Its rules are worked out from the spec again, and its drawn ledgers must show both shapes and days with two currencies: `test_valuation_oracle.py::test_the_drawn_ledgers_have_the_shapes_that_were_got_wrong`. |
| V-F1, RT-F4 | Medium | e | `cost` was refused when two currencies tie. A known cost reads no price, and since the owner's answer nothing is refused: `test_ledger_values.py::test_a_known_cost_reads_no_price`. |
| V-F3 | Medium | c | `test_measures_derive_nothing.py` was walked round by ordinary code. It is default-deny on imports now, reads sub-folders, and refuses a sum put together in its call; each way round is planted. |
| V-F4, RT-F5 | Low | d | "Amounts not known" also counted cells with nothing in that currency. The words are true of both: "Empty amounts, left out of the totals". |
| V-F5, RT-F5 | Low | d | `VALUED_AT_COST` in a series did not say when. It names and counts the last day that has any, and both notes come with a gain too. |
| V-F6 | Low | e | `zeros: "keep"` valued every day twice. It values once; the figures wait, at most as many as the rows shown: `test_zeros_kept_value_each_day_once`. |
| V-F7 | Low | d | The capability rows list the new tests. |

## Decisions, fix round 1
- **A holding of which a part has no recorded cost has no cost to be valued at** (the orchestrator's reading; agreed): "valued at its cost if the ledger has one" (Part A) is of what is held, and row 4 of the Brief says that this cost is not known. One rule, whatever the sign of the units. No line of the specs says otherwise. The currency its lots were paid in still has a cost not known, so that total is not read as whole.
- **The newest price in another holding is its own line's** (agent): at its day and with its number. In the currency paid in, the lookup is unchanged, both ways.
- **Question 1, the owner, 2027-01-01, verbatim: "as recommended for all 3"**, as asked: two prices on one newest day in two currencies, when the currency paid in does not decide: the default currency (`operating_currency`) if one of the prices is in it; if several match, the first one listed in the ledger's options; if none does, the price line that comes last in the ledger. `PriceIndex.newest_on` makes the choice, given the default currencies; the refusal, its words and its tests are gone. Of a pair written both ways on that day the direct line counts, as in `price_on`, so its place does.
- **Question 2, the same answer**: a group's cost is unknown when one holding in it has no recorded cost. As built.
- **The index keeps the order of its lines only when asked** (`in_order`, agent): a third more memory for a million prices, which SQL's `price_asof` does not need.
- **A known cost reads no price** (`costs_alone`, agent). One not known does: it is missing from the total of the currency its holding is valued in, the same total as beside a value.
- **The generator reads lines, not Beancount's price map**, and every figure of it that may be wrong with the product's has a counted shape.
- **The architecture test lists what may be imported** (agent), the form `test_one_price_lookup.py` has; its stated limits are in its docstring.
- **No note says why a cost is empty** (agent): none of the two would be true there. A stated limit in B.4.

## Hand-off, fix round 1
- Each test of the table above fails on 82b4a22b. The tests of the owner's answers were written with their code; on 984c584b the step refuses each of those cases.
- **The red team's own generator and comparison**, run again on its 300 seeds (18,000 cards, 904,504 rows) with the fixes and the owner's answer stated in a copy of its model: no figure differs. The shape of RT-F1 was in 3,867 cards, that of RT-F2 in 619; its model chose between currencies of one day 4,007 times (1,681 by the one default currency, 194 by the first of several, 2,132 by the last line), and nothing is refused. 15 cards have a row more than the model, each a `balance` of 0 whose `closed_included` is not 0: S2522's rule, no figure of this slice. 375 cards of `balance` with its zeros kept are not compared, as in its first run.
- Self-mutation, the changed lines only: 29 loosening mutants on the code as it is now, 25 killed at first; the other four showed a condition that did nothing (taken out) and three properties with no test (added), and are killed. Before the owner's answer, 21 on the first form of the round: 18 killed, one line taken out, one test added, one equivalent (more figures held in memory than the rows shown need).
- Population: 1385 holdings and balances against bean-query, 648 the same; the others by kind (one may be of several): money held at cost 12, no recorded cost 538, no recorded cost, priced 365, nothing held 11, priced in another currency 102, valued at cost 104. Shapes in the drawn ledgers: a newer line prices the other holding of the pair 8, no price, and some units without a cost 132, two currencies on the newest day: the default one 16, two currencies on the newest day: the first default one 9, two currencies on the newest day: the last line 25. 120 random steps.
- New regexes, dependencies: none. Contracts: the catalog's text of `value`.

## Verifier, round 2
- Round 2, head 27e2e53b: the verifier FAIL (1 High), the finance red team FAIL (2 High, one the same).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V2-F1, R2-F2 | High | b | A holding with lots paid in two currencies beside units without a cost was judged by its first lot: 500,000 USD or 3 BTC by the order of the purchases. It is one part, all its units at one price, its cost not known: `test_valuation.py::test_a_lot_paid_in_a_coin_makes_no_order_of_purchases_count`. |
| R2-F1 | High | b | Money an account held once read 0.00 beside a cost in its currency. 0 is nothing held, for money too: `test_ledger_values.py::test_cash_spent_to_nothing_is_no_value_of_0`. |
| R2-F3 | Medium | b | The functions' sums brought back the partial cost the step leaves unknown. A cost's or a gain's total is not known either: `test_an_added_cost_or_gain_is_not_known_when_one_of_them_is_not`. |
| R2-F4 | Medium | b | `zeros: "keep"` said 0 USD of a holding worth 900 EUR then. Empty: `test_zeros_kept_are_no_figure_of_what_is_valued_in_another_currency_then`. The jump itself has no note: a stated limit and BL-2551. |
| V2-F3 | Low | c | The guard of `app/measures` passed `exact_sum` over an unknown call, `negated` by another name, `/`, `%` and `__import__`. Each is planted and refused. |
| V2-F4 | Low | c | Two properties had no test: a commodity priced in itself, and a lot without a number that is gone. Both added. |
| R2-F5 | Low | d | `NO_PRICE` counts commodities and said "holdings". It says commodities. |

Options note: the owner was asked two questions, 2027-01-01, before this round; of the first, option A simplifies the rule and option C removes it:
1. "A holding where some units have no recorded cost, beside purchases that have one (second fix round on this rule). Example: 2 BTC bought with ETH, 10 BTC at 50,000 USD, 9 BTC sold without saying which; no BTC price in money. Held: 3 BTC. Shown: 500,000 USD, or 3 BTC, by the order of the purchases." **A (recommended, simplest)**: "treat the whole holding as having no recorded cost. All units get one price, and the cost shows as "—". With no usable price, the card shows "3 BTC" and no amount." B: keep splitting it by the currency of each purchase and patch the check. C (removes it): never an amount for such a holding, its units only.
2. "Adding up costs with a dashboard function when one holding has no recorded cost. His two earlier answers meet: "Total what is known, say so" (sums, 2026-12-31) and "unknown" for a group's cost (2027-01-01)." **A (recommended)**: "for cost and gain, the added-up total is also "—", with the note. All other sums still total what is known." B: keep the partial total with its note.

The owner, 2027-01-01, verbatim: **"as recommended for both"**: A to both.

## Decisions, fix round 2
- **A holding some of whose units have no recorded cost is valued whole** (question 1, A): one part, its net units at one price, its cost not known in any currency its lots were paid in. This removes the split by lots for such a holding, and the check of the first part with it. A holding whose units all have a cost is unchanged.
- **Which price, for it** (the orchestrator's reading, not the owner's words; it follows from "all units get one price"): when its lots were all paid in one currency that has a price, that one, as "2. A" says; lots of several currencies name none, so the newest price decides, with its two tie-breaks. I found no line of the specs that says otherwise.
- **An added cost or gain is not known when one amount in it is not** (question 2, A), in `groupBy`, `appendTotal`, `runningSum` and a pivot's cells and totals. The step marks the two columns (`MeasuredColumn.whole`, `Column.whole`) and every function that hands a column on keeps its mark. `value`, `balance`, `flow` and SQL's columns are added as S2526 has it.
- **An empty cell does not say whether it is not known or there is none in that currency** (agent): telling them apart needs a second kind of empty cell through every function, or a visible column. So any empty cell makes the total empty: never a partial one that reads as whole. A step of `cost` alone has no such cells. A stated limit in B.4.
- **The note's words** (agent): "left out of the totals" is not true of a cost's total that is empty. They say both now.

## Hand-off, fix round 2
- Every test of the table fails on 27e2e53b, or is of a property no test held (V2-F4).
- **The red team's second model** (`model.py`, `gen.py`, `run2.py`), run again with both of the owner's rules stated in a copy, and with every way of adding the rows by account beside each step: 300 ledgers, 7,800 steps, 36,117 holdings, 359,338 cells and 152,632 sums, none different. 22,216 of the sums are empty where a part was known; some units without a cost stood beside lots paid in several currencies in 116 holdings and beside a lot paid in another holding in 389.
- Self-mutation, the changed lines only: 24 loosening mutants, 22 killed at first. One showed a part of a line that did nothing (taken out); for the other, `value` added as a cost is, a test was added. Both are settled by that.
- Population: 1491 cases against bean-query, 655 the same; by kind: money held at cost 12, no recorded cost 499, no recorded cost, priced 344, nothing held 14, priced in another currency 317, valued at cost 143. Shapes in the drawn ledgers: a newer line prices the other holding of the pair 6, cash spent to nothing on what is valued in another currency 12, lots paid in two, one of them another holding 158, no price, and some units without a cost 86, some units without a cost, beside a lot paid in another holding 47, some units without a cost, beside lots paid in several currencies 176, two currencies on the newest day: the default one 43, two currencies on the newest day: the first default one 6, two currencies on the newest day: the last line 32. 121 steps.
- New regexes, dependencies: none. Contracts: the catalog's text of `cost` and `unrealized_gain`.

## The merge of lane/dashboards 619045bf (S2534, S2535, S2536), before the fresh reviews
- **Conflicts**, three files:
  - `contracts/dashboard-catalog.json`: made again by its generator, as the catalog's version (`version_gen.py`, S2535's) was.
  - `design/backlog.md`: both sides added rows at one place. S2535's and S2536's are BL-2546 to BL-2549, this slice's BL-2550 and BL-2551; all kept.
  - `design/specs/verticals/B-dashboards-core.md`, the list of issue codes: the lane's text, with `VALUED_AT_COST` put in again.
- **Merged cleanly and was still wrong**:
  - `NO_PRICE` and `VALUED_AT_COST` were not in `RecipeCode`, the closed list in `platform/errors/registry.py` (S2535); the contracts that list it were made again.
  - `test_measures_derive_nothing.py` refused `app.measures.ledger`'s new import of `app.domain.currency_order`, its list being default-deny. Listed.
  - `PriceIndex.newest_on` ranked the default currencies by a walk of its own. It goes by `currency_order` now, the one order (S2536).
- **Where the two meet in meaning**, each held by a test in `test_ledger_values.py`:
  - a sort by `cost` or `unrealized_gain` with empty cells: each currency by itself, the empty ones first in theirs, or last with `desc`, and `limit` after it → `test_an_amount_not_known_sorts_in_its_own_currency`;
  - `appendTotal` with `count` after a sort: the total is of all the rows, so it is not known though the row that has no cost is cut → `test_a_total_under_the_first_rows_is_still_of_all_and_not_known`;
  - a pivot ordered by totals: a line whose total is not known is last in its currency, both ways → `test_a_pivots_line_with_no_known_total_is_last_in_its_currency`;
  - the days of the three measures are the catalog's own types' to check, since `figures.py` checks none → `test_a_day_no_calendar_has_is_refused_before_a_price_is_asked`.
- **No figure of this slice changed**: the vectors and the red team's second model give the same as before the merge. The order of rows and lines is S2536's.

## Verifier, round 3
- Round 3, head 426ee9de: the verifier PASS WITH FINDINGS (0 High), the finance red team PASS WITH FINDINGS (0 High). No wrong number in 889,450 rows of household ledgers and 40,000 ledgers in three orders each.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V3-F1, red team F1 | Medium | b | With `flow` or `balance` beside it, an emptied account had an empty cost, so an added total of known costs was "—". It costs and gains 0: `test_ledger_values.py::test_an_account_that_holds_nothing_costs_and_gains_0`; a property over random books holds a function's total to the step's own. |
| Red team F2 | Medium | b | Value and cost of one line could be of different holdings with nothing said. The note `VALUED_ELSEWHERE`: `test_a_holding_valued_in_another_currency_than_paid_is_named`. |
| Red team F3 | Low | d | BL-2551 and B.4 say that a value goes back and forth between currencies, and what is still unsaid of it. |
| V3-F2 | Low | d | "A step of `cost` alone has no such row" is not so for a series that keeps its zeros. B.4 says so. |
| V3-F3 | Low | c | The guard of `app/measures` refuses `divmod`, `pow`, `round`, `remainder` and every `__…__`; `abs`, a sign written in a text and `-(x + 0)` are stated limits. |
| V3-F4 | Low | d | Three older texts gave the sums' rule without cost and gain. They name the exception, and the contract's `additive` too. |

Options note: the owner was asked two questions of this slice, 2027-01-01, before this round; of each, one option removes the case:
1. "A total cost shows "—" although every cost is known. You move banks in March, so the old account is now empty. A card shows "moved this year" beside cost, by account, with a total. The costs are 1,000 and 4,000, but the total shows "—" instead of 5,000." **A (recommended)**: "an account that holds nothing counts as cost 0 and gain 0, so the total shows 5,000." B (removes the case): don't allow money in and out on the same card as cost or gain. C: leave it as a known limit.
2. "Value and cost on one line can belong to different holdings. VTI cost 1,000 USD and is worth 1,200 USD. VXUS cost 600 USD but only has a EUR price. The USD line says worth 1,200, cost 1,600, which looks like a loss of 400, although VTI gained 200." **A (recommended)**: "keep the amounts and add a note, such as "1 holding bought in USD is valued in EUR: no USD price"." B: show the cost as "—" on such lines, which hides a cost that is fully known. C: leave it as a known limit.

The owner, 2027-01-01, verbatim: **"All as recommended"**: A to both.

## Decisions, fix round 3
- **What an account holds nothing of** (question 1, A): where a row stands because of its `flow` or `balance` and the measures of holdings have nothing in its currency, value, cost and gain are 0, as `zeros: "keep"` has it. They stay empty when the account (or the row's accounts) then holds something whose cost is not known, or that is valued in another currency than the one paid, and in the row of a commodity it holds: none of these is "nothing", and 0 USD beside the 1,000 USD just spent on units without a cost would read as a loss. Something held, paid and valued in USD alone does not keep a 0 from the EUR row (agent): its place is stated, and with it the added total is the step's own.
- **`value` on that row is 0 too** (agent): B.4 gives 0 to a currency with nothing in it, and value - cost = gain.
- **`VALUED_ELSEWHERE`** (question 2, A) counts holdings as `VALUED_AT_COST` does, on the last day that has any, and names the commodities with the two currencies, the first three (an argument of a note is cut at 120 characters). It comes with `value` and with the gain. A step of `cost` alone has none: it reads no price (V-F1), and has no value to be taken beside the cost.
- **A holding with lots in several currencies beside units without a cost is not named**: its price is the newest of all by rule, not for want of one.

## Hand-off, fix round 3
- The tests of both questions and of V3-F3 fail on 426ee9de; the rest are words.
- **The red team's comparison** (`gen.py`, `model.py`, `cmp.py`), run again with both rules stated in a copy and a flow or a balance beside the measures of holdings in a third of its steps, in the runs of the functions too: 480 ledgers, 12,480 steps (2,413 mixed), 382,767 rows, 15,848 function runs (5,634 mixed), 1,540 steps with the new note, its count, day and first name compared. One difference, no figure of this slice: a `balance` of 0.00 EUR whose `closed_included` is 32,625.20 has a row (S2522's rule).
- Self-mutation, the changed lines only: 20 loosening mutants, 14 killed at first; the other six each showed a property with no test, and the tests added for them kill all six.
- New regexes, dependencies: none. Contracts: the code `VALUED_ELSEWHERE`, the words of `additive`. A first form looked through all holdings for each row of a balance; 2,000 holdings beside a balance over 144 months take 2.1 s now.

## Verifier, round 4
- Round 4, head 65234c74: the finance red team FAIL (2 High, 2 Medium, 2 Low), the verifier FAIL (1 High, 1 Medium, 5 Low). Round 3's 0 for a currency an account is out of was a false 0 elsewhere. No other cell of 1.1 million differed from the red team's model, and the note was right in every case.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R4-F1, R4-F4 | High, Medium | b | An emptied bank's 0 made an added value (and cost) of 0 beside what the step itself calls not known. The mix with `flow` is refused (the owner, "B"). |
| R4-F2, V4-F1 | High | b | 10 VTI held read 0 / 0 / 0 in every month without a posting. The same. |
| R4-F3, V4-F1 (second shape), V4-F2 | Medium | b | A series with its zeros, without `flow`. First one rule for a kept cell, of its own day; an added total still gave false zeros (below), so `zeros: "keep"` is refused beside the three too (the owner, "A"). |
| R4-F5 | Low | c | `tests/recipes/test_ledger_cell_kinds.py`, with its population asserted. |
| R4-F6, V4-F5 | Low | d, c | The note's names end between two pairs; exactly three have no dots. |
| V4-F3 | Low | d | B.4's limit in its true width. |
| V4-F4 | Low | c | The guard's seven forms are stated limits. |
| V4-F6 | Low | d | "1 holdings": no note has a way to say one ("1 commodities" too), so they stay alike. |
| V4-F7 | Low | d | The catalog says when a cell of `value` or `cost` is empty. |

Options note: the owner was asked again, 2027-01-01, before this round; option B removes the case:
- "On cards that show money moved (`flow`) beside value, cost and gain: 10 VTI bought in January read value 0, cost 0, gain 0 from February on, on a monthly card that keeps empty months; and a bank account of 1,000 USD emptied to buy shares with only a EUR price gives an added-up USD line of value 0, cost 1,000."
- A: "patch the zeros again." **B (recommended; the removing option)**: "don't allow that mix on one card, and say so clearly to whoever builds it. Two cards side by side: "moved this year" and "what I hold". It can come back later as a properly designed feature that joins two tables." C: go back to the previous version.

The owner, 2027-01-01, verbatim: **"B"**. It replaces his answer 1 of round 3.

Options note 2, of the same round: option A removes the case. Asked 2027-01-01 on head 900ef5ec: "Should cards showing value, cost or gain still allow "keep empty rows" (`zeros: "keep"`)? With it, an account you've emptied stays on the card at 0. That 0 is true, but when the card adds up its rows, a total can read "value 0, cost 1,000" where it should say "—", like a total loss."
- **A (recommended; the removing option)**: "don't allow the option on those cards. You lose rows for accounts that hold nothing and for months before your first purchase, so a value chart starts at the first purchase. All the dashboards we've designed use this option only for money moved, where it stays, as it does for plain balances." B: keep it and describe it as a known limit. C: show "—" whenever such a total comes to 0 with something left out, which does not fix every case.

The owner, 2027-01-01, verbatim: **"A"**.

## Decisions, fix round 4
- **Two refusals, each at its key**, in the run, `check_only` and `validate`, short because an issue repeats at most 120 characters of a rule:
  - `/ledger/measure`: "This value is not allowed here: "flow" is over time, "cost" on a day: make two steps and two cards, "Moved this year" and "What I hold"."
  - `/ledger/zeros`: "This value is not allowed here: leave it out beside "cost": it makes totals wrong; a step of only "balance" or "flow" can keep its zeros." A `{{…}}` there is judged by the run, which reads the filled spec; `measure` takes none.
- **No cell is worked out as 0 any more** for what the accounts do not hold: a row of a `balance` beside the three has them empty. So the rule for a kept cell, the figures that waited for the last period and `nothing()` are gone, with what rounds 1 to 3 added for kept zeros.
- **The limit of an added total is narrower than B.4 said**: only a cost, never a value or a gain, and only beside one of them.
- **Why not a rule for a cell** (found with the oracle on 900ef5ec): each kept row was right, and in 37 of 80 books an added total was still 0 where the step's own was empty. The row that would say "not known" is not there.

## Hand-off, fix round 4
- **What the slice loses**: in `backend/src`, 1,002 lines added to the lane at round 3's head, 928 now (53 added and 125 taken out by this round). Gone with the two refusals: the 0 of a row's `flow` and of a kept cell, `nothing()`, `Part.in_its_place`, the figures that waited, and `_speaks`, which chose rows only for kept zeros.
- **Tests**: `test_ledger_cell_kinds.py` (25 drawn books, 8 steps each): each cell by a model of its own from B.4; that a row is there, and none of known zeros alone; and `groupBy`, `appendTotal`, `runningSum` and a pivot against the step's own total, series included. The refusals: `test_what_moved_and_what_is_held_are_not_of_one_step`, `test_zeros_are_not_kept_beside_what_holdings_are_worth` (also from a parameter).
- **The red team's comparison** with today's rules in a copy of its model: 360 ledgers, 9,360 steps (1,614 of them refused, each at its key), 228,694 rows, 11,862 function runs. Two steps differ, both by S2522's rule that a `balance` of 0 with money in closed accounts has a row. An added total is never an amount or a 0 beside an empty one; the 12 empty beside a known one are B.4's limit. 15 more are the empty row of a commodity whose balance comes to 0 over the accounts (10 in one, 10 owed in another), where the step has no row at all.
- **Mutants** on the changed lines: 17, 15 killed first. One showed that a row of known zeros alone could pass (the test was made stricter); the other, that `_speaks` chose nothing any more, so it went.

## Verifier, round 5
- Round 5, head 562d18c1: the finance red team PASS WITH FINDINGS (0 High, 1 Medium, 2 Low, all class d; 1.4 million cells and 60,000 function cards against its own model, none different), the verifier PASS WITH FINDINGS (0 High, 5 Low; 35,727 cells of wider books, none different; 19 mutants, 16 killed). By IMP-0157 no confirming round: nothing here changes what the product works out, only words and tests.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| RT5-1 | Medium | d | A series has no row where nothing is held, at the end and in the middle too, so its newest row is not today's figure. B.4 and the catalog say it; the card's side is BL-2553; `test_a_series_has_no_row_when_nothing_is_held_at_the_end_and_in_the_middle_too`. The owner was told of it on 2027-01-02, and that it is handled so. |
| RT5-2, V5-F1 | Low | d | The limit of an added total had two more cases. One sentence for all: it may be empty where the step's own is known, never the other way round. `test_an_added_total_may_be_empty_where_the_steps_own_is_known`; the test over drawn books asserts the sentence. |
| RT5-3 | Low | d | `UNKNOWN_LEFT_OUT` counts a `balance` row's own empty cells: a stated limit in B.4. |
| V5-F2 | Low | c | Tests of both refusals in one step, of `[value, cost]` with a holding worth 0 in a currency it was not paid in, and of names of 116, 117 and 120 characters. The drawn books have prices and costs of 0, lots sold short, and steps of `value` and of the gain alone. |
| V5-F3, V5-F4, V5-F5 | Low | d | The capability rows, the key table's `measure` row, BL-2551's sentence. |

## Retro
- Build 110 min, fix 470 min, 5 verifier rounds, findings 7H/11M/25L. Cheaper gate: an oracle that lists, before it is written, the shapes its rule and the product's could both have wrong, and counts each. Process checks: privacy_scan 0 catch / 1 false positive (a long made-up number in a test, read as a card's), test_globals 1 catch / 0 false positive, test_error_model 1 catch / 0 false positive, test_one_price_lookup 1 catch / 0 false positive, test_lots_oracle's population 1 catch / 0 false positive, test_concept_counters 0 catch / 1 false positive
- **What would have ended it sooner**: every wrong number after round 2 came from one place, figures of two meanings on one line (money moved over a time, or a kept 0, beside what is held on a day). Round 3's question offered to remove the mix and recommended to patch it; the recommendation, the orchestrator's, that an emptied account counts as 0 made two new false zeros, and round 4 removed what round 3 had built. So: at the first finding in a mix of two meanings, recommend the option that removes it. And each round found what the last one's oracle did not draw; the oracle over drawn books with every way of adding, written in round 4, draws the shapes of rounds 2 to 4 and would have been worth writing first.
