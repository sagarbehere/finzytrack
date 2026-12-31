# S2521: the exact balance functions move to `app/domain`

## Brief
- Policy question (PROCESS.md §3.1): none; a move, no mechanism and no outcome changes.
- Goal: `app/accounts/balances.py` and `per_commodity` (of `app/transactions/totals.py`) live in `app/domain`, so the dashboards' measures (BC12a), which may import no slice, use the ones `accounts.balances` and `transactions.totals` use. No figure, name in the API or behaviour changes.
- Vertical design: `design/specs/verticals/B-dashboards-core.md` B.4 ("One fold of balances"), F9. Implements: BL-0638 (A-1; owner, 2026-12-15: "Move existing to domain (Recommended)"), ADR-0077.
- Capabilities: none changed. Invariants touched: INV-06 (exact money), by moving its code.
- Kind and weight: product code, a move: Light. It moves code that computes money, so what shows it unchanged is stated: every definition compared before and after, and the oracle tests of both operations.
- Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: the existing ones of `accounts.balances` and `transactions.totals`, the Beancount oracle's among them, unchanged; `lint-imports`.
- Expected doc impact: the backlog; the module's path in `capabilities.toml` and A-accounts.
- Neighbours: every importer of the moved names; orchestrator A's S1070 in `mirror/reader.py` (agreed: here only its import lines).
- Open questions: none.

## Decisions
- One module, `app.domain.balances`. The types the functions read (`Sums`, `HeldAt`, `PostingAmount`) move with them from `app.mirror.listing`, which now imports them: `domain` may import neither the mirror nor a slice. (agent)
- `by_root` stays in `app/transactions/totals.py`: no measure needs it, and the agreement with orchestrator A names `per_commodity`. (agent)
- No name is kept at the old places: every importer is changed. (agent)
- Not here: BC12a's agreement test of the two callers, which needs its second caller (F9, BL-0630).

## Hand-off
- The 137 functions and classes of the three modules touched are the same before and after, compared as syntax trees.
- `lint-imports` refuses `app.domain.balances` importing `app.mirror` (tried: two contracts broken).
- The backend's accounts, transactions, architecture, domain, mirror and ops tests: 3,025 passed, 1 skipped; pyright on three platforms, ruff, `lint-imports`.
- New regexes: none. Population: the importers of the moved names in `backend/src` and `backend/tests`: 4 modules, all changed; pyright on three platforms finds no other.
