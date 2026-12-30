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
- Implements: ADR-0029, ADR-0037 (every read passes its signal: true of the window's `GET` reads today; a `POST` read as `dashboards.run` is one gets it in BB1a), ADR-0073.
- Capabilities: CAP-DASH-RUN stays `partial`; CAP-DASH-PARTIAL-RUN `planned` to `partial` (the live preview is BB12b's).
- Invariants touched: INV-10, INV-11, INV-20, INV-22.
- Kind and weight: product code (shipped); Light by the spec, not batched (IMP-0072). The shared request edge changed, and a stopped write would be a false outcome, so the orchestrator gives it a verifier and a short red-team look at the edge.
- **The shared edge** (asked first; orchestrator A agreed, with a guard): an operation may learn that its client left only when it declares it (`Op.stops_when_left`), the registry refuses the declaration on anything but a read (`query`), and `OpContext.left()` raises for one that does not declare it. A write runs to its end whether or not its client left; the watch never cancels a call.
- Write path: none. Dependencies added: none. Boards: none (no screen).
- Caps: two runs at once, as S2514; a wait of at most 2 s, longer only for a run told to stop, and inside the run's own 60 s. A run that waits holds one of the API's 40 worker threads.
- Acceptance tests: `backend/tests/workspaces/test_run_places.py`, `backend/tests/recipes/test_run_left.py` (over HTTP, real processes), `backend/tests/api/test_client_left.py` (a real server; writes run on), `backend/tests/ops/test_registry.py` and `test_dispatcher.py` (the declaration).
- Expected doc impact: B.7, B.15, B.15a, B-boards B.4, item 23 and BB1a; shared-layer §2.1; ARCHITECTURE.md §2.5; the state registry; capabilities. Contracts: none. User docs: none (BC22).
- Not here: AI apps' runs and their slot (BC6c; an MCP call is shielded from its client's leaving), the memo's half of T16 (BC9), the page that drops its requests (BB1a), `Reader.choices()` not asking the stop (BL-2524).
- Neighbours: stale or racing: the new request before the old one's close is known, and after; many in a row; a stop while a run waits. Shares: the worker threads, the check's children, the recipe cache (a check cut short is never kept, `Checked.settled`). Silent: a run whose client left logs nothing. (A client that closes while it still sends its request is logged as an error of ours, before S2517 too: BL-2525.)
- Open questions: none.

## The owner's choice: who ends a superseded run
- Options note: the owner was asked, with the simplify option first (2026-12-30). Asked: "Who decides that an old dashboard run is no longer needed? A. Only the window (recommended): when you change something, the window drops its old request and Finzytrack stops that run. The extra rules can go. The catch is that the dashboard screen, which isn't built yet, must always drop old requests; if it forgot, an old run could go on for up to a minute. B. Finzytrack too, as designed and built: each request says which view it belongs to, and a newer run stops the older one if it covers all its cards. C. Neither: remove both. An old run then carries on for up to a minute and can make a new one wait." Answer: "only the window decides".

## Decisions
- **The shared edge changed in a commit of its own** (the orchestrators, 2026-12-30: orchestrator A agreed, "only read operations may consult `left`", "enforced", "the disconnect watch never cancels the dispatcher's task for any op"). The misuse has no form instead of a scan for it: `Op.stops_when_left` is refused by the registry on anything but a query, the dispatcher hands `left` to a declared query alone, and `OpContext.left()` raises for every other operation.
- **Only a declared operation is watched** (agent; the coordinator's question): no other route gains a task, so nothing changes for a write. The watch costs 12 microseconds a call (measured here). Checked: FastAPI has read the body before the endpoint runs, and nothing reads the connection after it, so the watch takes nothing from anybody; a connection that closed before the run began is said at once; a `receive` that fails means "not gone" and reaches neither the answer nor the log; a finished or pipelined request on one connection never marks the next (each has its own).
- **A short wait for every run, not a count of who may wait** (agent). The new request of a window can be there before the server has seen the old one's close, and no fact tells that run from any third one. So all wait, at most 2 s; only a run at work that was told to stop makes the wait longer. A third run beside two that work is now refused after 2 s, not at once.
- **The run's time counts from its arrival** (agent), the wait included; it counted from its place. A run that waited in vain is `RUN_BUSY`, whatever ended the wait.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- **Removed after the owner's choice**: the input `view: {id, run}`, `Shows.covers` (the covering rule), the marks and the counted queue of `RunPlaces`, `RUN_CANCELLED`, and their tests, contract and spec text. The contracts are those of 5cd6015c again, byte for byte. Product code against 5cd6015c: 304 lines added and 45 removed before, 151 and 42 now; 82 of the 151 are the shared edge.
- Checks that accept or refuse, each with its must-not-pass test:
  - A run left working after its client left → `test_run_left.py::test_a_run_whose_client_left_ends_its_statement_and_is_no_fault` (a real server, a closed connection; another client's run goes on, and neither the app's log nor the server's has a line about it).
  - `RUN_BUSY` for the run the person wants now → `test_a_window_that_drops_a_run_and_asks_again_at_once_is_answered` (the old request closes first; the new one arrives first, with nothing said of the old), `test_quick_changes_leave_the_last_one_answered_and_nothing_at_work` (12 in a row).
  - A place given back before its run stopped → `test_a_run_whose_client_left_is_waited_for_however_long_it_takes_to_end`; `test_run_places.py::test_a_run_told_to_stop_keeps_its_place_until_it_ended_and_the_next_one_waits_for_it`, `test_no_more_than_the_places_ever_work_at_once`.
  - A run of one card ends a whole one → `test_a_card_run_during_the_dashboards_leaves_the_other_cards_delivered`.
  - One stop for the check and the run → `test_the_check_and_the_run_ask_one_stop` (the client, the workspace, the quit; a document and a file); `test_a_check_cut_short_is_not_kept_for_the_next_run`.
  - The wait ends → `test_run_places.py::test_the_wait_is_short_and_a_run_that_finds_no_place_in_it_is_refused`, `test_a_run_that_waits_ends_with_its_own_stop_and_at_its_deadline`.
  - The declaration → `test_registry.py::test_s2517_only_a_read_stops_when_its_client_leaves`, `test_s2517_a_run_that_callers_share_does_not_stop_for_one_of_them`; `test_dispatcher.py::test_S2517_an_operation_that_does_not_declare_it_cannot_ask`; a write → `test_client_left.py::test_a_write_whose_client_left_is_completed_and_its_outcome_kept`.
- Tests first: on cb652082 (the shared edge, the run not using it) `test_run_left.py` 7 failed, 6 passed; the six are what S2514 had right. `test_a_run_whose_client_left_is_waited_for…` came later, from a mutant.
- Self-mutation (`scripts/mutants.py`): 29 loosening mutants on what stays (the places and the wait, the run's stop, the declaration, the watch): 28 killed at first; the survivor (a place that does not know its run's client left) got a test and is killed.
- Population: none claimed. New regexes: none. Contracts: none.
- **Untested here**: Windows and macOS (every test is written to run there; none has a tight time); a browser's own abort, since no page calls the run yet: BB1a's row asks for it, with a test for each way a request is dropped.
- **Stated limits**: a run the window forgets to drop goes on for at most its own 60 s and holds one of two places; when the server learns of a client's leaving only after 2 s, the new run is `RUN_BUSY`; a function step and the reading of the parameters' lists (BL-2524) run to their end before a stop is seen; a program in between that keeps the connection open looks like a client that stays.
- **Suites** (Linux, at 140fddb9, after which only this line changed): the backend's mirror, recipes, architecture, operations, API, MCP, workspaces, main and self-check tests, 7,004 passed, 8 skipped (2 Windows' own, 5 macOS's, 1 needs a volume that ignores case); the scripts' meta-tests, 1,440 run, 4 skipped; the frontend's API tests, 230 passed, and vue-tsc. pyright, ruff, the import contracts, deptry, the generated contracts and the check scripts are green. The privacy scan has no finding, over the slice's commits and over all files; this machine has no owner denylist, so names and amounts were not checked. The rest of the backend suite, the engine, the shell and the other frontend tests were not run.

## Verifier
- Round 1 (the verifier, with a short red-team look at the edge), head c668184f: PASS WITH FINDINGS (0 High, 1 Medium, 7 Low). Attacks: random and reset closes over 400 writes, protocol shapes (chunked, slow, pipelined, half closed), leaks, storms of runs, a run waiting at a close and a quit, starvation, fairness, 21 mutants. No write was stopped, doubled or lost its answer. Closed with tests, words and a row; no product mechanism changed.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Medium | d | The window cannot abort a `POST` read today, so "the read's signal aborts its request" was not so. BB1a's row builds that first, in the shared client, with its tests; B-boards B.4, shared-layer §2.3 and this Brief's words on ADR-0037 are corrected. |
| V2 | Low | c | Four surviving mutants, each killed now: `test_run_places.py::test_a_run_gives_back_its_own_place_whichever_ends_first`, `test_run_left.py::test_the_wait_and_the_run_share_one_time_from_the_runs_arrival` (two of them), `test_client_left.py::test_only_an_operation_that_declares_it_is_watched`. |
| V3 | Low | d | Stated: the wait is not a queue (`run_places`, B-core B.7). |
| V4 | Low | d | Stated with the figures (6 waiting runs delay another read by 0.04 s, 45 by 1.84 s) in B-core B.7; BB1a keeps at most one run in flight for a tab. |
| V5 | Low | e | A client that closes while it sends its body is logged as `api.internal_error`, before this slice too: BL-2525, and the Brief's "logs nothing" says what it covers. |
| V6 | Low | d | The live preview is BB12b's; its row says that the editor drops each older preview request. |
| V7 | Low | d | `Stopped`, "Bounds" and `SqlChildren.until` name the client that left. |
| V8 | Low | e | Read in asyncio's Windows code, not seen: BL-2525, and `test_client_left.py::test_a_client_that_resets_its_connection_is_no_fault_in_the_log`, which CI's Windows job runs and so settles. |

- A fifth survivor in the verifier's log, a place given back without waking the ones that wait, is equivalent: they look every 50 ms, so it costs that time and no answer.
- After it (Linux, at 526cef23, after which only this line changed): the API, operations and architecture tests, and the run's, its places' and its process's: 3,454 passed, none skipped; the scripts' meta-tests, 1,440 run, 4 skipped; pyright, ruff, the import contracts, deptry, the generated contracts, the check scripts and the privacy scan of the slice's commits are green. Product code changed in three docstrings only.

## Retro
- 1 verifier round, findings 0H/1M/7L; one simplification by the owner between the build and the review. Cheaper gate: the simplify option (the window alone decides) was named in the first brief as an open question and built round instead; asked before the code, it would have saved the covering rule, its 48 mutants and its removal. And a rule that rests on another layer ("the window aborts") is checked in that layer's code before it is written down: the shared client could not do it.

## Landing
- Reviewed head: c668184f (one round, verifier and edge red team together: PASS WITH FINDINGS, 0 High, 1 Medium, 7 Low); 7d213020 closes all eight with tests, words and rows, no product code but three docstrings.
