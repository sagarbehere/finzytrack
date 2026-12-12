# S0303: S0299's cap tests no longer race the server under load (BL-0516)

## Brief
- Goal: two S0299 tests flaked under load, a fault by IMP-0095 at its second sighting. First sighting, S0300's full backend run (5-min load about 17): `tests/test_serve.py::test_a_closed_connection_stops_counting` and `tests/test_main.py::test_BL_0449_strangers_waiting_connections_are_capped_while_the_window_and_an_agent_are_served` failed, both passed alone. Second sighting, S0301's pre-push full suite (2026-12-12): the second failed with `OSError: [Errno 22] Invalid argument` at `http/client.py:1055` (`setsockopt(TCP_NODELAY)` on the window's own `/health` connect, which macOS had reset). Make both tests assert S0299's real claims without racing the kernel or the event loop: no bigger sleep, no looser bound without a reason, still killing S0299's mutants.
- Vertical design: none.
- Implements: S0299 (BL-0449; ADR-0040), its tests only. IMP-0095.
- Capabilities: CAP-MCP-SERVER (tests only; the row is unchanged).
- Invariants touched: INV-10 (the tests that pin the bound; the bound itself is unchanged).
- Kind: tests of shipped product code; no product change. Review row: Light (tests only), verifier one round. If a product change turns out to be needed: stop and report (orchestrator).
- Risk class / lane: Low / light.
- Acceptance tests: the two tests above, rewritten; 20 runs in a row; once inside a full backend suite under the load rule; S0299's mutants on them.
- Expected doc impact: backlog row BL-0516 (opened and closed here); no user docs, no ADR.
- Neighbours: none (no mechanism added or changed).
- Mechanism questions: none (tests only).
- Open questions: none.

## Decisions
- **Cause 1, `test_a_closed_connection_stops_counting`** (reproduced): the test closed three connections and connected a probe with nothing proving the server had accepted the closed ones. When the loop lags (load), the closed connections and the probe sit in the listen queue together; asyncio accepts them in one batch and runs every `connection_made` two loop passes later, before any end of stream is read, so for a moment first + 3 closed + the probe = 5 waiting, and the cap closes `first`. Repro (scratch): the loop blocked by an `async` route while the client connects, closes and queues the probe: the old sequence fails with `first` closed. Fix: first + `CAP - 2` connections, then a probe as the barrier (the fourth: all made, nothing closed), then close them; a connection already made has its end read no later than a newer connect is accepted, and its close (`call_soon`) runs before the newer one's `connection_made`. The same repro with the loop blocked at each of the three client steps passes (4 of 4). The claim is unchanged: with the closed ones still counted, first + 2 closed + 2 rest = 5 closes `first` (agent).
- **Cause 2, the strangers test**: 192 blocking connects made faster than a loaded sidecar accepted them fill macOS's listen queue (somaxconn 128); the window's next connect is then reset by the kernel (S0299 red team RT-2, the flood's stated limit (1)), which `http.client` met at its `setsockopt`. Fix, as S0299 fix round 2 did for the RT-1 test: strangers in batches of `accept_batch // 2` (8), each followed by a window `/health` whose answer means the server accepted the batch, so the queue never holds more than 9 connects; the window is now asked 24 times while strangers wait, a stronger claim than once at the end. Chosen over "retry the window's reset once and count it": a retry would accept the very reset the test cannot tell from a cap that closes the window (agent).
- **Bound tightened** in the strangers test, from `<= cap` to `<= cap - 1` strangers left: mutant M4 (cap + 1) survived the rewritten test alone, since the window's last request is counted from its accept while strangers hold the other places, so it always pushes one out; `<= cap` could not tell 64 from 65. With the batches every stranger is counted before that request (accept order), so `cap - 1` is exact, not timing-dependent (agent).
- **Fail on the base**: a de-flake keeps the base's behaviour, so the rewritten tests pass on the base's product code by design (a regression guard, PROCESS.md §3 step 3's exemption). The evidence that they fix the fault is the lag repro (old sequence fails, new passes at every lag point) and the mutant runs below (agent).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed (tests only). The tests guard `Waiting.enter` and `CappedH11.connection_lost` (S0299).
- Self-mutation (`scripts/mutants.py`, plans `s0303/planA.toml`, `planB.toml` in the session scratchpad, each test alone; load under 2): M10 (a lost connection stays counted) against the closed-connection test: killed. Against the strangers test: M6 no cap, M3 closes the newest, M9 a silent connection not counted: killed; M4 cap + 1 survived with `<= cap`, killed after the bound was tightened (Decisions). 5 tried, 5 killed.
- Stability: the two tests 20 runs in a row, twice (before and after the bound), 20 of 20 each (load 2-10 falling); the full backend suite: see Retro.
- Population: none.

## Verifier
- Round 1, head 4b85389d: PASS WITH FINDINGS. Attacks: the two rewritten tests and their causes, S0299's mutants, the other S0299 real-sidecar tests for the same race shapes.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | c | The burst test's `_served_once_drained` retried a window connect turned away by a full listen queue only as a reset; macOS fails it about as often with EINVAL from `http.client`'s `setsockopt(TCP_NODELAY)`, BL-0516's second-sighting error, so this was the same fault's third shape. Fixed in fix round 1 (`_window_health`; tests `test_BL_0516_a_window_connect_turned_away_by_a_full_listen_queue_is_tried_again`, `test_BL_0516_only_a_turned_away_connect_is_tried_again`). |

## Fix round 1 (tests only)
- Range 4b85389d..(this commit), on the orchestrator's instruction. `_window_health` makes the window's `/health` request and returns None when a full queue turned the connect away: a reset or broken pipe anywhere in the exchange (as before), or EINVAL raised by the connect only; `_served_once_drained` retries on None until its hang guard.
- Must-not-pass: the verifier's repro as `test_BL_0516_a_window_connect_turned_away_by_a_full_listen_queue_is_tried_again` (a listener of the test's own that never accepts, its queue full, closed with resets; macOS only, since Linux drops the SYN and Windows refuses at once): before the fix 5 of 5 runs failed with `OSError: [Errno 22]` at `http/client.py:1055`; after it the helper ends at its hang guard. `test_BL_0516_only_a_turned_away_connect_is_tried_again`: a refused connect, and an EINVAL after the connect, still raise (the retry is not any OSError).
- Mutants (`scripts/mutants.py`, plan `s0303/planC.toml` in the session scratchpad, the BL_0516 tests; load 7.4): C1 any OSError at the connect retried, C2 EINVAL retried after the connect too, C3 EINVAL not retried: 3 tried, 3 killed.
- Stability: the two new tests and the burst test, 20 runs in a row: 20 of 20 (started at load 7.1; the 1-minute load rose to about 50 from another source by the end).

## Retro

## Retro
- Build ~45 min, fix ~25 min, rounds 1, findings H0/M1/L0. Cheaper gate: a test helper that blocks the server's loop, plus one sweep of every S0299 helper that retries a connect, would have caught all three shapes at once. verifier 1 catch / 0 false positive; pyright 1 catch / 0 false positive.
- **First sighting (IMP-0095), not this slice's:** CI on ab8eacec (S0302's landing), job repo-checks, `scripts/tests/test_git_isolation.py::TheHookClearsGitsEnvironment::test_a_push_from_a_linked_worktree_leaves_the_shared_repository_unchanged` found `objects/maintenance.lock` in the shared repository (git's background maintenance, not the hook); the re-run of the job passed. A second sighting makes it a fault.
