# S2517: a dashboard run whose client left ends (B-core BC6b)

## Brief
(Rewritten on 2026-12-30 after the owner's choice below. The first build, 1f547247 to dfb82d57, also ended a run on the backend when a newer one covered it.)
- Policy question: which runs may be stopped, and who says so.
  1. **What S2514 built already** (read and run before designing): a run's SQL is in a process of its own; one keeper beside it asks one stop (`SqlChildren.stopped`) every 50 ms and ends it, whatever SQLite does; the stop is true at a workspace's close or switch and at the quit, for the check too; a place (`RunPlaces`) is given back only after the process ended; a partial run (`widgets`) works for a dashboard by `id` and for a `document` not saved. **Missing, and built here**: that a client left, and that a window which drops a run and asks for another at once is not refused.
  2. **One stop signal**: the client left, or the open ended; `SqlChildren.until` adds the quit. No second mechanism, and no `interrupt()` (B.7 named it; since S2514 the statement's process is ended).
  3. **Superseding is the window's** (the owner's choice, below): it drops the request it no longer wants. The backend ends no run for another.
  4. **Per outcome.** A run whose client left has nobody to answer: no code of its own, and no failure in the log. A close, a switch and a quit answer as before (the gate, `MIRROR_UNAVAILABLE`).
  5. **Family history**: S2514 had three fix rounds, all on what a statement costs. That mechanism is used unchanged; the policy went to the owner.
- **Every place a rule could infer something, and what it acts on instead**:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | That a newer run makes an older one unwanted | Nothing: only the window knows, and says so by closing the request |
| 2 | That a client left because it is slow or silent | Only the server's word that the connection has closed (ASGI `http.disconnect`) |
| 3 | That a place will soon be free | A run at work whose stop is already true is giving its place back: the wait goes on. When nothing says so (the new request can arrive before the old one's close is known), no guess is made about which run ends: every run that finds no place waits at most 2 s, then is `RUN_BUSY` |

- Goal: a page that moves on, a card's own picker and a page that is closed leave no run working for nobody.
- Vertical design: `B-dashboards-core.md` B.7, B.15 (BC6b), B.15a (T16, F6); `B-dashboards-boards.md` B.4, B.8 item 23, B.9 (BB1a).
- Implements: ADR-0029, ADR-0037 (the window's reads pass their signal), ADR-0073.
- Capabilities: CAP-DASH-RUN stays `partial`; CAP-DASH-PARTIAL-RUN `planned` to `partial` (the live preview is BB12a's).
- Invariants touched: INV-10, INV-11, INV-20, INV-22.
- Kind and weight: product code (shipped); Light by the spec, not batched (IMP-0072). The shared request edge changed, and a stopped write would be a false outcome, so the orchestrator gives it a verifier and a short red-team look at the edge.
- **The shared edge** (asked first; orchestrator A agreed, with a guard): an operation may learn that its client left only when it declares it (`Op.stops_when_left`), the registry refuses the declaration on anything but a read (`query`), and `OpContext.left()` raises for one that does not declare it. A write runs to its end whether or not its client left; the watch never cancels a call.
- Write path: none. Dependencies added: none. Boards: none (no screen).
- Caps: two runs at once, as S2514; a wait of at most 2 s, longer only for a run told to stop, and inside the run's own 60 s. A run that waits holds one of the API's 40 worker threads.
- Acceptance tests: `backend/tests/workspaces/test_run_places.py`, `backend/tests/recipes/test_run_left.py` (over HTTP, real processes), `backend/tests/api/test_client_left.py` (a real server; writes run on), `backend/tests/ops/test_registry.py` and `test_dispatcher.py` (the declaration).
- Expected doc impact: B.7, B.15, B.15a, B-boards B.4, item 23 and BB1a; shared-layer §2.1; ARCHITECTURE.md §2.5; the state registry; capabilities. Contracts: none. User docs: none (BC22).
- Not here: AI apps' runs and their slot (BC6c; an MCP call is shielded from its client's leaving), the memo's half of T16 (BC9), the page that drops its requests (BB1a), `Reader.choices()` not asking the stop (BL-2524).
- Neighbours: stale or racing: the new request before the old one's close is known, and after; many in a row; a stop while a run waits. Shares: the worker threads, the check's children, the recipe cache (a check cut short is never kept, `Checked.settled`). Silent: a run whose client left logs nothing.
- Open questions: none.

## The owner's choice: who ends a superseded run
- Options note: the owner was asked, with the simplify option first (2026-12-30). Asked: "Who decides that an old dashboard run is no longer needed? A. Only the window (recommended): when you change something, the window drops its old request and Finzytrack stops that run. The extra rules can go. The catch is that the dashboard screen, which isn't built yet, must always drop old requests; if it forgot, an old run could go on for up to a minute. B. Finzytrack too, as designed and built: each request says which view it belongs to, and a newer run stops the older one if it covers all its cards. C. Neither: remove both. An old run then carries on for up to a minute and can make a new one wait." Answer: "only the window decides".

## Decisions
- **The shared edge changed in a commit of its own** (the orchestrators, 2026-12-30: orchestrator A agreed, "only read operations may consult `left`", "enforced", "the disconnect watch never cancels the dispatcher's task for any op"). The misuse has no form instead of a scan for it: `Op.stops_when_left` is refused by the registry on anything but a query, the dispatcher hands `left` to a declared query alone, and `OpContext.left()` raises for every other operation.
- **Only a declared operation is watched** (agent; the coordinator's question): no other route gains a task, so nothing changes for a write. The watch costs 12 microseconds a call (measured here). Checked: FastAPI has read the body before the endpoint runs, and nothing reads the connection after it, so the watch takes nothing from anybody; a connection that closed before the run began is said at once; a `receive` that fails means "not gone" and reaches neither the answer nor the log; a finished or pipelined request on one connection never marks the next (each has its own).
- **A short wait for every run, not a count of who may wait** (agent). The new request of a window can be there before the server has seen the old one's close, and no fact tells that run from any third one. So all wait, at most 2 s; only a run at work that was told to stop makes the wait longer. A third run beside two that work is now refused after 2 s, not at once.
- **The run's time counts from its arrival** (agent), the wait included; it counted from its place. A run that waited in vain is `RUN_BUSY`, whatever ended the wait.

