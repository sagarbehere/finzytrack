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
| 8 | Which of two prices of the newest day in two currencies counts, when the currency paid in does not decide | **Not settled: the owner's (question 1 below).** Until then the step is refused, with the commodity and the day | - |
| 9 | That a cost of 0 is a missing cost | It is a cost: `{0 INR}` gives the whole value as gain | Beancount; Finance meaning 3 |
| 10 | That a price of 0 is a slip | Used as written: worth 0 (BL-2539, the bonus units, stays open for M1) | The owner, 2026-12-31, "A" |
| 11 | What a short position is worth | Units below zero times the price, as any other | Beancount |
| 12 | What an account holds whose lots and plain units come to zero (10 bought, 10 sold without `{}`; or two lots under booking NONE) | Nothing: units are the sum of its postings, and 0 units have no value, no cost and no gain. Beancount keeps the two positions, and a cost | Finance meaning 1 and 3 ("the units you still hold") |
| 13 | A partly known gain | Null, in a row, a group and a total: when any holding that puts a value or a cost in the row has an unknown gain | The brief; T11 |
| 14 | A partly known cost of a group | **The owner's to confirm (question 2 below).** Built as null, the one answer that states no figure | - |
| 15 | How old a price is, and where it comes from | Nothing: `stale` and `source` are M1's, and no column stands for them | B.2a |

- Goal: one answer for a holding and a day, in `app/domain/investments`, and the three measures of the `ledger` step that show it.
- Vertical design: `I-investments.md` Finance meaning 1-4, B.2a (the Valuation row, "One value shape"); `B-dashboards-core.md` Part A "Finance meaning", B.4, B.15 BC13, T11, D6, D23, M-NC, M-DP.
- Implements: ADR-0025, ADR-0077, ADR-0029; EP-32. Capabilities: CAP-FN-LEDGER-MEASURES, CAP-DASH-LEDGER-STEP. Backlog: BL-0652, BL-0208, L5-01, L5.M1, L5.M2.
- Invariants touched: INV-02, INV-06, INV-07, INV-10, INV-22.
- Kind and weight: product code (shipped); **Full** (a new finance meaning): verifier and finance red team; mutants.
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: bean-query's `units`, `cost` and `value` of every account and holding on a hand-written and on random ledgers, every difference declared and counted by kind; the running example; M-NC, M-DP, T11, D6, D23. Must not pass: any of the three computed under `app/measures`; a future price used; an unpriced holding missing or worth 0; an unknown gain shown as 0; two figures for one holding and day; 100 USD in a bank worth 8,400 INR.
- Expected doc impact: I-investments B.2a (the decision), B-core B.4 as built, the catalog and its contract, `NOT_BUILT`, the issue codes `NO_PRICE` and `VALUED_AT_COST`, the capability row, the backlog, ARCHITECTURE. User docs: none (BC22).
- Neighbours: (1) ways in: `run`, `check_only`, `validate`, HTTP and MCP; the mirror's price reader, until now SQL's alone. (2) shared: `lots_of` (Investments' D1 and D2), `own_figures` and `held_over` (a balance and money's value are one figure), the run's stop and deadline, one price index for a run whatever its cards. (3) silent: a ledger without holdings reads no price; money held gives no note.
- Not here: `convert` (BC12b), `stale` and `source` (M1), goals and budgets, realized gain, a screen.
- Size: within two agent days; not split.
- Open questions: the two below.

## Questions for the owner
1. **Two prices on one day, in two currencies, and nothing says which.** You hold 10 VTI and the ledger has no cost for them. On 3 February it has both `price VTI 110 USD` and `price VTI 90 EUR`. What are they worth? (Also when you paid in a third currency that has no price.)
   - **A (recommended).** Your default currency (`operating_currency`) if one of the two is it: 1,100 USD; if neither is, the line that comes last in the ledger, as Beancount takes the last of two prices of one day. Moving a line in a file then never changes your net worth's currency in the usual case.
   - **B (cheapest).** Always the line that comes last in the ledger: 900 EUR if the EUR line is below the other.
   - Until you answer, a dashboard step that meets this says so and shows no figure.
2. **The cost of several holdings when one has none recorded.** One account holds 10 VTI bought for 1,000 USD and 0.5 BTC with no cost in the ledger. Worth: 31,100 USD. The gain is unknown, never 100. What does the account's *cost* say?
   - **A (recommended, and what is built).** Unknown ("—"), as the gain: 1,000 beside a value of 31,100 reads like a gain of 30,100. By account or holding, each known cost still shows.
   - **B.** 1,000 USD, with a mark that one holding has no recorded cost. More useful for one old holding whose cost is lost, and easier to misread.
