# S0273: the acceptance harness's route guard outlives the test's end

## Brief
- Goal: fix the fault behind `[webkit] e2e/harness.spec.ts:71` "under the app CSP a foreign request is refused before the guard, and still recorded" failing with `route.fetch: Test ended.` (first sighting in the S0262 journal, next's merge 66a2601b; second on lane/shared-fe's 5f618e4a; IMP-0095: a second sighting is a fault). The guard's job stays exact: a foreign request is still refused and recorded, and a route failure during the test still fails it.
- Diagnosis (evidence below): the harness, not the test. The guard's route handler (`fixtures.ts`, S0030/S0175) forwards the preview origin's `/api/...` to the run's sidecar with `route.fetch`. The app keeps reading `/api` after a test's last step (the failing call log is `GET .../ops/changes.list?kind=agent&flagged=true...`, referer `/w/<key>/accounts`: the app's own read after `page.goto('/')`, not the test's fetch). After the guard's end-of-test checks, Playwright's `context` fixture closes the context with the reason "Test ended."; a `route.fetch` (or the `route.fulfill` after it: "Fetch response has been disposed") still in flight then rejects, and Playwright reports a route callback's rejection against the test. Any test that ends with the app live can hit it; the CSP test is short, so its end often falls inside the app's first burst of reads. Playwright's own advice (`unrouteAll({ behavior: 'ignoreErrors' })` before the end) is not taken: it removes the route, so for the moment between it and the close a request would go out unguarded.
- Fix: the handler moves to `e2e/harness/routeGuard.ts` (`guardRoute`, unit-testable with a fake route); the guard fixture sets `ending.ended` once its checks are done (in a `finally`), and a route step that fails after that is let go. The route stays installed until the context closes, so a foreign request is still aborted and recorded (recorded before the abort is tried). No sleep, no timeout changed.
- Vertical design: none.
- Implements: S0030 (the acceptance harness), S0175 (the /api forward), IMP-0095.
- Capabilities: none (test tooling).
- Invariants touched: INV-24 (the guard keeps pages under test off every origin but ours; unchanged in effect).
- Kind: tooling (the acceptance harness; runs in every `pnpm e2e` and on CI). Weight Light, row "Tooling, gates, measurement": the guard's refusal and record are unchanged (a foreign request is aborted and recorded whenever it arrives), so its correctness does not change; only failures of steps after the checks are let go.
- Risk class / lane: Low / light.
- Acceptance tests: `tests/unit/e2eHarness.test.ts` "S0273: a route still in flight when the test ends" (4 tests; fail on base: `routeGuard.ts` does not exist); `e2e/harness.spec.ts` "a request the guard is still forwarding when the test ends does not fail the test (S0273)" (fails on the base harness in about half the runs, below).
- Expected doc impact: `design/ARCHITECTURE.md` tree names `routeGuard.ts`; the fixtures.ts header lists the rule.
- Which real setup needs this, and can a policy forbid the rest? Every acceptance run on CI and locally; no policy can forbid the app reading /api after a test's last step. Has this mechanism or its family needed two or more fix rounds before? No (the guard landed in S0030; S0175, S0194 extended it without fix rounds on this path).
- Neighbours: (1) ways in: a request arriving during the test (handled as before; a failure fails the test: unit "fails the test on the same error before the end"), during the guard's checks (as before: `ended` is set only after them), after the checks (let go: unit "lets a forwarded ... fail quietly", e2e S0273 test), a request in flight across the switch (judged at failure: unit "judges the end at the moment the step is refused"); contexts the test opens through `browser.newContext` share the same `ending`. (2) shared: the one `problems` list (a foreign request still pushed: unit "still refuses and records"); the WebSocket route is unchanged. (3) silent: nothing new is logged.
- Open questions: none.

## Decisions
- Swallow by the guard's own end flag, not by error type: Playwright's `TargetClosedError` is not public API, and its own `ignoreErrors` lets every error go; the flag limits it to after the checks (agent, 2026-12-09).
- Not `unrouteAll({ behavior: 'ignoreErrors' })`: it opens an unguarded moment before the close (agent).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test: `guardRoute`'s catch (lets a failed step go only once `ending.ended`) → `tests/unit/e2eHarness.test.ts` "fails the test on the same error before the end (must not pass: a real routing failure)" and "still refuses and records a foreign request after the end (must not pass: a hidden foreign request)".
- Self-mutation (optional on tooling; done by hand on `routeGuard.ts`, since `scripts/mutants.py` copies leave out `node_modules`): always let go, never let go, record after the abort, no abort for a foreign request: 4 killed, 0 survived. Not seeded: setting `ended` before the checks in `fixtures.ts`; it would let a route failure during the a11y check go, while the refusal and record stay as they are; stated here as a limit of the tests.
- Stated limits: a foreign request recorded after the guard's last check is refused but read by no one (as before S0273); a route step that fails because the test itself closed a page mid-request still fails the test (not seen; unchanged).
- Population: none.
- Runs (each started at load below 12 and free memory 87%): base harness, the original CSP test in WebKit, `--repeat-each 60`, 4 workers: 60 passed (no reproduction at load about 6-10). Base harness, the new S0273 test, `--repeat-each 10`, Chromium and WebKit: 10 failed of 20 (6 WebKit, 4 Chromium; 9 "route.fetch: Test ended.", 1 "route.fulfill: Fetch response has been disposed"); with 16 request loops instead of 4: 10 failed of 20 again. With the fix, the S0273 test and the CSP test, `--repeat-each 30`, both projects: 120 passed (the run drove the load to 55).

## Verifier
Round 1 (head 83841487): PASS WITH FINDINGS, Low only. Evidence (kill specs and mutant fixtures) in the session scratchpad, `s0273-v1/e2e/`.

| # | Severity | Finding | Disposition |
|---|---|---|---|
| F1 | Low (c) | No test kills the mutant that sets `ending.ended = true` before the a11y and problems checks. | Fixed: the end sequence is `endTest(ending, checks)` in `routeGuard.ts` (the checks, then the end marked in a `finally`); the guard fixture calls it. Unit tests "marks the end only after the checks have run" (a check sees `ended` false) and "marks the end when a check throws, and passes the failure on". Mutants on `endTest`: end marked before the checks (both tests fail), end marked without `finally` (the second fails): 2 killed. Stated limit: the fixture's one call to `endTest` is not itself pinned (a fixture that also set `ended` beforehand would pass); it is the only place `ended` is set (`grep ended = true e2e/`). |
| F2 | Low (d) | The fixtures.ts header's "refused and recorded either way" overstates it. | Fixed: the header now says a foreign request is always refused, but one arriving after the last check is recorded where no one reads it, so it no longer fails the test, as before S0273 (the same limit `routeGuard.ts` states). |
| (new row) | - | The e2e harnesses' fixed ports (4173, 5299) let only one checkout run browser tests at a time. | BL-0481 (WS-QA, M2 (lane shared-fe); `check_invariants` needs a milestone on an open row, and the shared-fe lane's rows use this tag). |

## Retro
