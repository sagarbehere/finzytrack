# S1528: the import's posting edit has a name of its own in the contract

## Brief
- Policy question (PROCESS.md §3.1): none; a name changes.
- Goal: lane/import pushes again. S1526 named a model `PostingEdit`, as `app.transactions.steps` had; the API contract then published both under their modules' names, and three inventory tests of the Transactions page's decoder, which read the contract by name, failed at the push's gate.
- Implements: S1526's landing escape. Capabilities: none. Invariants touched: INV-19 (generated files).
- Kind and weight: product code, a rename, Light.
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: the frontend's `encode.test.ts`, `round1.test.ts`, `round2.test.ts` (transactions draft), failing at 583fbfba.
- Expected doc impact: none.
- Open questions: none.

## Decisions
- The import's model is `LinePostingEdit`; no field, rule or message changes. (agent)

## Hand-off
- Against the contract before S1526 (`ce38d39e`): no schema is gone, and each changed one is Import's or the shared error envelope; `PostingEdit` is the Transactions page's again.
- Run: the three files pass; `vue-tsc`, `knip`; the backend's mcp and architecture tests with S1526's two files (1,313 passed, 1 skipped). The whole frontend suite runs at the push. One run of it here, at a load of 21, failed in `accountsPage.test.ts` ("Show all lists every check read…"), which waits a fixed 150 ms: a first sighting, `next`'s test (S2007); it passed three times alone and is told to orchestrator A.
- New regexes: none. Population: none.
