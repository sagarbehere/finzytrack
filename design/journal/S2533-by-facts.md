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
