# S2517: a superseded dashboard run stops, and a run whose client left (B-core BC6b)

## Brief
- Policy question: which runs may be stopped, and what each says.
  1. **What S2514 built already** (read and run before designing): a run's SQL is in a process of its own; one keeper beside it asks one stop (`SqlChildren.stopped`) every 50 ms and ends it, whatever SQLite does; the stop is true at a workspace's close or switch and at the quit, for the check too; a place (`RunPlaces`) is given back only after the process ended; a partial run (`widgets`) works for a dashboard by `id` and for a `document` not saved. So of BC6b's row, the switch, the quit, "the slot held until the run stops" and the partial run are there. **Missing, and built here**: that a newer run supersedes, that a client left, the outcome a cancelled run has, and what a new run does while the one it replaced still stops.
  2. **One stop signal.** A run's stop is one function: superseded, or its client left, or its open ended; `SqlChildren.until` adds the quit. No second mechanism: no token beside it, no `interrupt()` (B.7 names it; since S2514 the statement's process is ended).
  3. **Per outcome.** `RUN_CANCELLED`: a newer run of the same view covers this one, so it was stopped or not started. It is said of the whole answer, never as `empty` or a card's error, also when the run failed or finished in the same moment. A run whose client left has nobody to answer. A close, a switch and a quit answer as before (the gate, `MIRROR_UNAVAILABLE`).
  4. **Family history**: S2514 had three fix rounds, all on what a statement costs. That mechanism is used unchanged. By PROCESS.md §3.1 the policy therefore goes to the owner; see Open questions, where the first option is the simplify one. The design the owner accepted (B-boards B.8 item 23, [T4-T6]) is what is built meanwhile.
- **Every place a rule could infer something, and what it acts on instead**:

| # | What could be guessed | What it acts on instead |
|---|---|---|
| 1 | That two runs come from one window: `Caller` says `window` and no more; the connection, the time and the likeness of the inputs say nothing | The caller's own word: a new optional input `view: {id, run}`. `id` names one place on one screen that shows one dashboard; the window makes it. Without `view` a run supersedes nothing and nothing supersedes it |
| 2 | That two runs are of one dashboard | The same `view.id` and the same `id` given; for a `document`, the same `view.id` and a document in both. Documents are never compared, nor a document with a stored dashboard |
| 3 | Which of two runs is the newer: arrival is not the order they were asked in, since worker threads race | `view.run`, a number the view counts up. A run that arrives after a newer one that covers it is itself the superseded one. Equal numbers supersede neither way |
| 4 | That naming every card is a whole run | Only a run without `widgets` is whole. The list of all cards depends on the document's version, and two runs can have two |
| 5 | That a `check_only` run replaces one with figures | It does not: its answer has no frames. One with figures replaces a `check_only` |
| 6 | That a client left because it is slow or silent | Only the server's word that the connection has closed (ASGI `http.disconnect`) |
| 7 | That a place will soon be free | Counted: places held by runs whose stop is already true, less the runs waiting for them. Otherwise `RUN_BUSY` at once |
| 8 | That a run was cancelled because it failed at that moment | The mark the newer run set on it, under the places' lock |

- Goal: ‹ › pressed quickly, a card's own picker and a page that is closed leave no run working for nobody, and never stop a run somebody still needs.
- Vertical design: `B-dashboards-core.md` B.7, B.11, B.15 (BC6b), B.15a (T16, F6); `B-dashboards-boards.md` B.4, B.8 item 23.
- Implements: ADR-0029, ADR-0037 (the window's reads pass their signal), ADR-0038, ADR-0073.
- Capabilities: CAP-DASH-RUN stays `partial`; CAP-DASH-PARTIAL-RUN `planned` to `partial` (the live preview is BB12a's).
- Invariants touched: INV-10, INV-11, INV-22.
- Kind and weight: product code (shipped); **Light, not batched** (IMP-0072), as the spec says. Read against §3.5: no write path, no money, no new reader of untrusted content. Two things for the orchestrator to weigh: the wrong run stopped is a false outcome, so mutants are run on every guard here though Light does not ask; and the shared request edge changes in its own commit.
- **The shared edge** (asked first; orchestrator A agreed, with a guard): an operation may learn that its client left only when it declares it (`Op.stops_when_left`), the registry refuses the declaration on anything but a read (`query`), and `OpContext.left()` raises for one that does not declare it. A write runs to its end whether or not its client left; the watch never cancels a call.
- Write path: none. Dependencies added: none. Boards: none (no screen).
- Caps: `view.id` 64 characters, `view.run` a whole number of 64 bits from 0; at most two runs work and at most two wait, each for a place that is being given back; the wait counts in the run's 60 s.
- Acceptance tests: `backend/tests/workspaces/test_run_places.py` (the rule and the races, no process), `backend/tests/recipes/test_run_cancel.py` (over HTTP, real processes), `backend/tests/api/test_client_left.py` (a real server; writes run on), `backend/tests/ops/test_registry.py` and `test_dispatcher.py` (the declaration).
- Expected doc impact: B.7, B.11, B.15, B.15a, B-boards B.4 and item 23; shared-layer §2.1 (`Op`, `OpContext`); ARCHITECTURE.md §2.5; the state registry; capabilities; contracts. User docs: none (BC22).
- Not here: AI apps' runs and their slot (BC6c; an MCP call is shielded from its client's leaving), the memo's single-flight half of T16 (BC9), the page that sends `view` (BB1a), `Reader.choices()` not asking the stop (BL-2524).
- Neighbours: stale or racing: the new run arrives before the old one started, while it waits, as it ends, after it; a close while a run waits. Shares: the worker threads (a waiting run holds one), the check's children, the recipe cache (a check cut short is never kept, `Checked.settled`), `query.sql` beside it. Silent: a cancelled run logs nothing and is no failed child.
- Open questions (for the owner, not blocking): **who decides that a run is superseded?** (A) *Simplify*: only the window. It drops the request it no longer wants, the server sees the client leave, and `view`, the covering rule and `RUN_CANCELLED` go away. (B) *As designed and built*: the server too, by `view` and the covering rule. (C) Neither: remove both, and let a stale run go on to its end, at most 60 s.

## Decisions
- **The shared edge changed in a commit of its own** (the orchestrators, 2026-12-30: orchestrator A agreed, "only read operations may consult `left`", "enforced", "the disconnect watch never cancels the dispatcher's task for any op"). The misuse has no form instead of a scan for it: `Op.stops_when_left` is refused by the registry on anything but a query, the dispatcher hands `left` to a declared query alone, and `OpContext.left()` raises for every other operation.
- **Only a declared operation is watched** (agent; the coordinator's question): no other route gains a task, so nothing changes for a write. The watch costs 12 microseconds a call (measured here). Checked: FastAPI has read the body before the endpoint runs, and nothing reads the connection after it, so the watch takes nothing from anybody; a connection that closed before the run began is said at once; a `receive` that fails means "not gone" and reaches neither the answer nor the log; a finished or pipelined request on one connection never marks the next (each has its own).
