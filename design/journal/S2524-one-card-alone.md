# S2524: one broken card or dashboard never takes down the rest

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs it, can a policy forbid the rest?* Every dashboard: an AI app or a person writes one card wrong and loses the others. The owner, 2026-12-31: "one broke dashboard or widget should never take down the rest. see that this is so". Nothing is written, so no outcome is reported.
  2. *Family history*: the run (S2514: two fix rounds on its bounds; S2520: two on the AI answer's caps), the checker (S2500: three on its bounds). So no cap is raised, and none is added beside the old ones without saying which card passes it.
  3. *What a rule could infer*, and what it acts on instead:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | Which part a mistake is in | Its place in the document: `/widgets/i`, `/steps/i` and `/params/i` are parts; every other place is the dashboard's own frame |
| 2 | Which cards read a broken part | The plan (`reads`, `param_deps`), as today |
| 3 | What a card of a wrong shape meant | Nothing. It is set aside whole, answered as an error under its `id` when that is a text, else under none |
| 4 | Which of two cards with one id is the wrong one | Nothing: the first in the file has the id, as today |
| 5 | Which card passes a limit all cards share | The card that asks the most is set aside, the later of two alike, until the others fit. A limit the dashboard's own parts pass alone stays the dashboard's |
| 6 | Which card is slow | Nothing. Cards that run no SQL go first (their steps are our own code); SQL cards follow in the file's order |
| 7 | Whose fault an unexpected exception is | The part whose boundary caught it. One raised outside every boundary is the whole call's, as today |
| 8 | Whether a card that was not finished has no rows | Never `empty`: `error`, saying the time was up |

- Goal: a fault inside one card, step, parameter or file is said there, and every other card, dashboard and theme answers as if it were not.
- Vertical design: `B-dashboards-core.md` Part A 1, B.3, B.7, B.10, B.11; `B-dashboards-boards.md` B.9 (BB1a, BB1b).
- Implements: ADR-0029, ADR-0038, ADR-0073; ENGINEERING.md's "No swallowing" (each new catch-all is a reviewed site of `test_error_model.py`, logged each time).
- Capabilities: CAP-DASH-RUN, CAP-DASH-VALIDATION (both stay `partial`).
- Invariants touched: INV-08, INV-09, INV-11, INV-22, INV-23, INV-31.
- Kind and weight: product code (shipped); **Full**: AI-written documents reach it and it changes what a run answers. Verifier, security red team, mutants on the boundaries.
- Write path: none. Dependencies added: none. Boards: none (no screen).
- Caps: none new for the whole; one card's own steps hold at most half of the run's memory, and one card at most half of the answer.
- Acceptance tests (new): `backend/tests/recipes/test_contained.py` (the general test: one card broken at random, and an exception at random places of its work; every other card equal), `test_contained_named.py` (the named cases, the deadline, the limits, the files of each list).
- Expected doc impact: B-core Part A 1, B.3, B.7, B.11; B-boards BB1a and BB1b; capability rows; backlog; roadmap; generated contracts. User docs: none (BC22).
- Neighbours: (1) ways in: `run` whole, partial, `check_only`, by id and by document, over HTTP and MCP; `get`, `list`, `validate`, `dashboard_themes.list`. (2) shared: the run's one SQL process (an exception must not leave it out of step for the next card), its memory and answer room, the option lists, the checker's list of issues (one card's thousand must not crowd out another's one), the check's time for SQL, the cache (an internal fault is never kept). (3) silent: `Stopped`, no mirror and a client that left end the whole run and are no fault.
- "The same answer": a parameter names its option list by a place in the answer's one table, and that place moves when another card's list is not made. The comparison reads the list, not the place.
- Not here: a screen; SQL retried; `propose_save`.
- Open questions: none.
