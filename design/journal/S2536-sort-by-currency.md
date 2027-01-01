# S2536: `sortBy` on amounts of several currencies sorts each currency by itself (BR-28)

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* Any ledger with accounts in two currencies and a "largest" card. The policy that forbids it (refuse the sort) was offered to the owner as B and not chosen.
  2. *Family history*: the functions (S2513) and the pivot (S2526); neither needed two fix rounds on its order.
  3. *What a rule could infer*, and what it acts on instead:

| # | What could be inferred | What it acts on |
|---|---|---|
| 1 | That a larger number is a larger amount, across currencies or holdings (today's) | Nothing: two currencies are never ranked against each other |
| 2 | Which columns are amounts, from a name or a neighbour called `currency` | The column's own type, stated by its step: it names its currency's column (`money:`, `units:`, the `ledger` step). A `number` is one list, whatever stands beside it |
| 3 | Which currency matters most | The ledger's `operating_currency` options, in their listed order, then A to Z. With none stated, A to Z |
| 4 | That `desc` also turns the currencies round | It does not |
| 5 | Of which currency a row without one is | None. Such a row has no amount (`frames.typed` refuses the other), and stands where an empty cell does |
| 6 | That an amount whose currency's column was dropped is of one currency | It is refused, as in a sum (no function that runs today drops it) |
| 7 | That a total row (`isTotal`) belongs at the end | Nothing: it is a row of its currency and sorts as before. Sort first, then `appendTotal` |
| 8 | That the first rows after a sort are "the largest" of all | **Kept, and said**: `limit`, `firstRow`, `firstValue` and `appendTotal` with `count` take from the first currency; the owner was told. The catalog says it at each |

- Goal: in "largest accounts" on a USD ledger, 100 USD stands before 9,000 JPY, and no card of one currency changes.
- Vertical design: `B-dashboards-core.md` B.4, B.7; B-boards **[UX4-D6]** (one order of currencies everywhere).
- Implements: the owner's answer C (below); BR-28. ADR: none needed.
- Capabilities: CAP-TX-SORTBY, CAP-TX-PIVOT. Invariants touched: INV-06 (amounts compared as decimals; unchanged).
- Kind and weight: product code, **Light**: an order of rows, no figure. `limit` after a sort shows other rows than before, which is the point of the change; each figure is the one it was.
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests, must not pass: 9,000 JPY before 100 USD on a USD ledger; currencies mixed; the order of currencies not the pivot's for the same rows; a card of one currency in another order; percentages in groups.
- Expected doc impact: B-core B.1, B.4, B.7, BC3a's row; ARCHITECTURE §2; the catalog's words and contract. User docs: none (BC22).
- Neighbours: (1) ways in: `dashboards.run` from the window and an AI app, one code path; (2) shared: the order of currencies, held in four places before; (3) silent: one currency, no currency, other types.
- Open questions: none.

## Decisions
- **C** (owner, 2027-01-01, "as recommended for all 3", three questions asked together, this the third). The question: a "largest accounts" card holds 100 USD, 9,000 JPY (about 60 USD) and 80 EUR, and today the 9,000 JPY account comes first. Recommended and chosen, C: "sort each currency separately, your default currency first. Totals and pivot tables already treat each currency separately. The catch is that a 'top 5' card may then show only one currency." Not chosen: A, leave it with a warning in the text dashboard authors read; B, refuse to sort until the card keeps one currency. Also told: filtering (`where`) by an exact amount stays as it is, with the warning.
- **The pivot's order of currencies changes too** (agent). The dispatch took it that a pivot already had the default currencies first. It did not: it had them in the order they first came, so over the `ledger` step's rows, which go by account, `Assets:A` in EUR put EUR before USD. A sort with the default first and a pivot without would differ on the same rows, and B-boards [UX4-D6] says one order everywhere, so the pivot's lines and totals now go by the same rule. No figure of a pivot changes.
- **One rule, one place** (agent): `app.domain.currency_order`, taken from the `ledger` step; the card's negated lines and the `currencies` source, which had copies, use it too. It mends a fault of two of the copies: a ledger that states USD twice and then EUR put AUD level with EUR, so before it.
- **With one currency in the rows nothing is grouped** (agent): a row with no currency and an empty amount keeps its place among the other empty ones, so no single-currency card changes.
- **What a cut left out is not said on the card** (agent): a stated limit, in the catalog and B.7; the owner was told of it with the choice. No row filed.
- **`where`'s warning** keeps its rule and loses its example "9,000 JPY counts as more than 100 USD", which was `sortBy`'s: `where` only asks whether amounts are equal.

## Golden changes
- `test_functions.py::test_a_text_column_sorts_as_text_and_money_as_numbers`: its empty amount is of EUR, so it now comes after the USD rows.
- `test_functions.py::test_amounts_of_two_currencies_compare_by_their_number_alone` pinned the order the owner changed; its `where` half stays as a test of its own. `test_catalog.py`'s test of the words likewise.
- `contracts/dashboard-catalog.json`: the words of `sortBy`, `where`, `limit`, `firstRow`, `firstValue`, `pivot`.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks, each with its must-not-pass test (`F` is `tests/recipes/test_functions.py`):
  - each currency by itself, the order of currencies, `desc`, holdings → `F::test_amounts_of_several_currencies_sort_each_currency_by_itself`; over a real run with three ledgers' defaults, the pivot beside it → `test_run_sums.py::test_a_sort_and_a_pivot_start_with_the_ledgers_default_currency`;
  - the pivot's order is the sort's → `test_pivot.py::test_the_currencies_stand_in_one_order_in_a_pivot_and_a_sort`;
  - one currency, and a percentage: all 120 orders of five rows against a plain sort → `F::test_rows_of_one_currency_and_columns_of_no_currency_sort_as_one_list`;
  - empty, zero, ties, no currency, totals → `F::test_empty_amounts_zeros_ties_and_totals_in_a_sort_of_currencies`; a `number` → `F::test_a_number_that_names_no_currency_sorts_by_its_number`; the column gone → `F::test_an_amount_whose_currencys_column_is_gone_is_refused`;
  - the rule itself, and a currency stated twice → `tests/domain/test_currency_order.py`.
- Tests first: on ba7f1922 with only the new parameter accepted and not used, 14 of them failed for the order, the words or the refusal. The tests of one currency, of a `number` and of `where` passed there: they pin what stays.
- Self-mutation: not run (optional for this weight).
- Population: the places that ordered currencies: the `ledger` step, the negated lines, the `currencies` source, the pivot (4), all on the one rule. Out, found and left: a pivot's columns when they are the currencies (A to Z, as any key), `runningSum` with an amount as `orderBy`; both stated in B.7.
- Shipped dashboards: the 0.2 and 0.3 releases' sort by `pctUsed` and `period` alone.
- New regexes, dependencies: none. Rows filed: BL-2548 (a flake of CI on S2535, at the orchestrator's request).
- Not run: CI, Windows and macOS (pyright covers their types).

## Verifier
- Round 1 (Light), head 42cf2df1: PASS WITH FINDINGS, 0 High, 0 Medium, 4 Low. Attacks: the old code against the new, a run whose ledger alone differs, rows with no currency, mutants (one lived, F1).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | d | A pivot's line with no currency moved to the end, unsaid and untested. Kept last, as any line with no total is; B.7 says it, `test_pivot.py::test_a_line_with_no_currency_stands_last_of_its_equals` holds it. |
| F2 | Low | d | B.7's Memo left the default currencies out of the key of a node that reads nothing of the ledger. The design now has them for `sortBy` and `pivot`; no memo is built. |
| F3 | Low | d | `appendTotal` with `count` takes the first rows too. Its catalog entry and B.7 say so, and `test_catalog.py`'s set has it. |
| F4 | Low | d | The pivot's row and catalog entry did not say which currency comes first. They do, and B.7 says that the totals' lines and the lines of equal labels moved too. |

## Retro
- Build 110 min, fix 20 min, 1 verifier round, findings 0H/0M/4L. Cheaper gate: the full suite (50 min) found a wrong key in this slice's own new test, which running that one file after its last edit finds in 15 s. Process checks: none fired.
