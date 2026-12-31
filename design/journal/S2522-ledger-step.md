# S2522: the dashboards' `ledger` step: `balance` and `flow` (B-core BC12a, its first part)

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* Every shipped dashboard needs `flow` or `balance` by account, kind, currency and period. The facts of a transaction and metadata (`payee`, `tag`, `meta.<key>`, `where`, `accounts.meta`) are used by no Year or Month Summary card: they are refused by name (`NOT_BUILT_YET`) and are the next slice's (see *The split*). Nothing is written, so no outcome is reported.
  2. *Family history*: the run (S2514: two fix rounds on its bounds; S2520: two on the AI answer's caps). So a step's rows go through the run's own room and caps (`_Steps._kept`), with no new accounting beside it. The balances (S0324, S2521): no fix round on the arithmetic.
  3. *What a rule could infer*, and what it acts on instead:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | An amount's direction from its account's kind | Nothing. The figure is as stored; only a written `sign: "negated"` turns it, for the whole step (conventions §3) |
| 2 | An account's kind from its name | The mirror's `account_kind` (ADR-0024). An account the mirror gives no kind belongs to no kind, and shows as null |
| 3 | The figure's basis from the kind | The measure named: `balance` is always the sum up to a day, `flow` always the sum over a period, for every kind |
| 4 | Whether a pending (`!`) transaction counts | It counts, as in Beancount's balances (B.4); no key changes that here |
| 5 | What "closed" means at a past day | A `close` at any date, as `accounts.balances` answers it (S0324, "closed now") |
| 6 | Whether a closed account's money may be left out | Never silently. Each account has its row unless the recipe writes `include_closed: false`; then the card says how many closed accounts with money have no row. The default follows from B-boards B.8 item 5: rows by account add up to the kind's total, and its seeds write no such key |
| 7 | Entries after today | ADR-0025 as amended: counted up to the step's end; `future: "exclude"` leaves them out. Both are named with their count, but for a flow's own period, which is meant whole |
| 8 | "Lines" and "entries" in the two notes | A line is a posting (conventions §3, "a ledger line are postings"); an entry is a transaction. Counted in the accounts the step counts |
| 9 | A step with no dates | `as_of` is the run's today, `to` is `as_of`, and with no `from` a flow counts from the start, as `accounts.balances` does without `period_from` |
| 10 | Which day a series' last balance is of | The earlier of the period's end and `as_of` (Part 2: "its last point is that day") |
| 11 | A cut period's dates (a range from 10 March) | `period_from` and `period_to` are the days counted, so a bar's link gives the bar's figure |
| 12 | Where a week starts | Monday, ISO 8601, as the date picker (S0314) |
| 13 | What `account_level` counts from | The step's own word `level`: 1 is a root's child (B.4 `tree`). An account above that depth stays itself. The depth is counted along the mirror's parents, never by a split at `:` |
| 14 | An account name the ledger does not have (`under`, `not_under`) | It is an error at its place, never a figure of nothing or money counted that the author wanted out |
| 15 | A zero | A row whose figures are all zero is left out unless `zeros: "keep"`; with `keep`, a row stands for a group that has a posting of its own in the range, never for an account nobody posted to |
| 16 | A dates key a measure does not read | Refused: `to`, or `from` without `every`, on a step with no flow |
| 17 | The card's lines for `help.lines_negated` | The money cells the card draws: the named field, else the one money column; the first row only for a `kpi` without `multiCurrency`; a column that is not typed money gives none |
| 18 | The order of currencies | The ledger's `operating_currency` options in their order, then A to Z (B-boards [UX4-D6]) |

- **The split** (the orchestrator's rule: over two agent days, build the part that stands alone). B.15 sized BC12a at 1.5-2 d before `lines_negated` joined it, and metadata typed by `metadata.vocabulary` needs that vocabulary moved out of a slice first (`app/measures` may import none). Built here: the spec, `balance`, `flow`, the dimensions `account` (with `account_level`), `account_kind`, `currency` and `period`, the filters `kind`, `under`, `not_under`, `self_only` and `include_closed`, dates, `future`, `every`, `zeros`, `sign`, the notes, `help.lines_negated`, `app/measures/`, the oracle. Next slice (BL-2527): `payee`, `tag`, `meta.<key>`, `where`, `accounts.meta`. It holds one question for the owner (a posting with two tags), so it does not block this part.
- Goal: a dashboard states a balance or a flow through the domain's one home, equal to `accounts.balances` and to Beancount.
- Vertical design: `B-dashboards-core.md` Part A "Finance meaning" (balance, flow), B.1, B.3, B.4, B.7, B.11, B.15 (BC12a), B.15a (T10, T13's entry half, F9, D21, D22); `B-dashboards-boards.md` B.3, B.8 items 4, 5, 7, 14, 16.
- Implements: ADR-0024, ADR-0025 (as amended 2026-12-17), ADR-0029, ADR-0077; BL-0630's agreement test.
- Capabilities: CAP-DASH-LEDGER-STEP, CAP-FN-LEDGER-MEASURES `planned` to `partial`.
- Invariants touched: INV-02, INV-06, INV-07, INV-08, INV-09, INV-10, INV-11, INV-12.
- Kind and weight: product code (shipped); **Full** (money: a new finance meaning in dashboards): verifier and finance red team, mutants.
- Write path: none. Dependencies added: none. Boards: none (no screen).
- Caps: a spec's lists 200 entries and objects 100 keys (`TOO_MANY`, before the shape); 1,000 periods in a step; its rows the run's 10,000 (`ROWS_CAPPED`); the run's 60 s, looked at before each period's balances; 50 negated lines for a card.
- Acceptance tests (new): `backend/tests/measures/` (`test_ledger.py`, `test_periods.py`), `backend/tests/domain/test_balances.py` (own figures under a told basis), `backend/tests/recipes/test_ledger_step.py` (the run, the check, notes, `lines_negated`, an AI app's answer), `backend/tests/recipes/test_ledger_oracle.py` (bean-query's figures and `accounts.balances`, on the real engine), the import contract in `tests/architecture/test_contracts.py`.
- Expected doc impact: B-core B.1 (count limits), B.3 (codes), B.4, B.7, B.15; B-boards B.8 item 8; ARCHITECTURE §2.2 and §2.4; capability rows; backlog BL-0630, BL-2527; roadmap; generated contracts. User docs: none (BC22).
- Neighbours: (1) ways in: `dashboards.run` over HTTP and MCP, whole, partial and `check_only`; `dashboards.validate`, `get` and `list` (stage 4 on the spec). (2) shared: the run's room, clock, stop and two places; `accounts.balances`' home and its private helpers in `mirror/listing.py`; the notes reach every card that reads the step, also through a function. (3) silent: a flow's own future entries; a balance at today; a step that leaves nothing out.
- Not here: labels (BC12c), `balance_check` (BC12d), prices and `convert` (BC11, BC12b), value and cost (BC13), summing functions (BC8), `tree` (BB0), the seeds.
- Open questions: none for this part. For BL-2527: a posting with two tags under `by: ["tag"]`.

## Decisions
- **`flow` is the exact sum of the period's postings (`per_commodity`), `balance` is read off the engine's running sums** (agent; deviates from B.4's note, which had both come off the running sums). Both are functions of the one home, `app.domain.balances`. A flow by account needs each account's own postings; the running sums hold subtrees, so they cannot say whether a parent has a posting of its own that nets to zero, a series would read them at every cut for every account, and the next slice's filters need the postings anyway. The two ways check each other: the agreement test holds `flow` equal to `accounts.balances`, which reads the running sums.
