# S2531: lane/dashboards merges `next` (d94eee76)

## Brief
- Policy question (PROCESS.md §3.1): none; a merge adds no mechanism and no write outcome.
- Goal: an integration merge of `origin/next` at d94eee76 (S1073, green on CI) into the lane (e1a218ea, S2527's landing), as a merge commit, per shared-layer §7.2, both sides' behaviour kept. It brings all since 2fa20054: lane/import to S1528, lane/investments to S3007 (the holdings and lots BC13 builds on), S1070's neighbours S1072 and S1073, S2006.
- Vertical design: none (a merge). Implements: shared-layer §7.2. Capabilities: none changed by the merge.
- Invariants touched: INV-02 (the price lookup's test), INV-19, INV-23.
- Kind and weight: an integration of landed work, Light, as S2519.
- Write path: none. Dependencies added: none by the merge's own choice. Boards: none.
- Acceptance tests: both sides' suites. Expected doc impact: the roadmap's lane/dashboards line. Open questions: none.

## Decisions
Eleven files conflicted, each by two additions in one place; both are kept.

| File | Kept |
|---|---|
| `mirror/listing.py`, `mirror/reader.py` | the dashboards' `ledger` reads (S2522), then the reads of S2006, S3001 and S3003; the exports in order |
| `backend/.importlinter`, `test_contracts.py`, `ARCHITECTURE.md` | `app.builders \| app.measures`, siblings between the slices and `ops`: neither imports the other |
| `.github/workflows/ci.yml` | both comments; `next`'s three `importing` shards and this lane's shards, Linux and Windows |
| `scripts/check_generated.py`, `design/backlog.md` | both sides' entries and rows |
| `design/specs/roadmap.md` | `next`'s §1, its history as `next` wrote it; this lane's own row |
| `design/capabilities.md`, the frontend's `openapi.ts` | generated again |

Two rules of one side met code of the other, which git cannot see:
- **S2527's "one price lookup" refused S3001's `last_prices`**, the last price lines `investments.get` shows as written. A list to show is no lookup: its one statement is held word for word, and only that operation may call it. (agent)
- **S3000's count of oracle ledgers** (10) saw four new ones, of S2526 and S2527; the lots of each equal Beancount's, so the count is 14. (agent)

## Inferences
None.

## Hand-off
- Run on the merged tree: the backend's recipes, transactions and accounts tests, and its architecture, mirror, domain, measures, investments, ops, mcp, contract and query tests; pyright on three platforms, `lint-imports` (16 contracts), `check_generated.py --all`, `run_meta_tests.py` whole (1,486 tests). The rest runs at the push.
- Must-not-pass, for the price rule's exception: `test_the_list_of_price_lines_is_for_showing_alone` (a figure from the list in another module, another statement beside it).
- New regexes: none. Population: the uses of `last_prices` in `app/`: the listing's function, the reader's method, `investments.get`.
- **A test that failed from 2027-01-01 on every branch** (beside the merge, a commit of its own): `accountsPage.test.ts` expected the balances' day to be in December (S0329). The page takes today, rightly; the test gives it a fixed day by the app's port (`provideToday`), as other tests do. The whole frontend suite has no other (4,292 passed).

## Verifier
- Round 1 (Light), head 43a40e2a: PASS WITH FINDINGS (0 High, 0 Medium, 1 Low). The merge done again (the same eleven conflicts, no other difference), each conflicted file's lines counted, 357 backend test files each in one Linux and one Windows shard, 48 operations, 152 error codes, the price rule's exception attacked.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | c | A renamed import, the statement's constant and `getattr` came round the exception for `last_prices`: each is refused, with its case in `test_the_list_of_price_lines_is_for_showing_alone`; what stays possible in the two modules that may list is a stated limit. |

## Retro
- Build 60 min, fix 10 min, 1 verifier round, findings 0H/0M/1L. Cheaper gate: none for the merge; the test bound to December would have been found by one run of the suites with the clock a month ahead (BL-2541).
