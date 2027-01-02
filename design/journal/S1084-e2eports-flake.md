# S1084: the e2ePorts flake: the test's dev server restarted on its own config (BL-1021)

## Brief
- Policy question (PROCESS.md §3.1): none. The slice removes a mechanism from a test (the file watcher of the dev servers the test starts) and adds none; no write outcome and no inference about data.
- Goal: end the recurring flake of `frontend/tests/unit/app/e2ePorts.test.ts` "[BL-0481] two runs at once: each server on its own port" (`UND_ERR_SOCKET: other side closed` / `fetch failed`) at its source, with no retry and no delay (EP-28, EP-33), and keep the test proving BL-0481's guarantee (four servers at once, each on a port of its own, each answering).
- Cause to confirm (S1080's landing gate, 2027-01-02, the S1031 diagnostics): Vite logged `vite.config.mjs changed, restarting server` for the test's wrapper config in its `ft-ports-*` folder and closed the connection being asked.
- Vertical design: none.
- Implements: BL-1021 (BL-0481's test, S0305, S1031).
- Capabilities: none (test harness).
- Invariants touched: none (INV-24: no fixed port 8001 is used; unchanged).
- Kind and weight: test-only, Light (one verifier round).
- Write path: none.
- Dependencies added: none.
- Boards: none (no screen).
- Acceptance tests: new `[BL-1021] the test's dev server watches no file (S1084)` must-not-pass case; the existing `[BL-0481] two runs at once` and `[BL-1021] a failed ask names what its server was doing` stay.
- Expected doc impact: the BL-1021 row (the 2027-01-02 sighting and its cause); no user or generated docs.
- Neighbours: (1) every way in: `serve()` is the only place the test starts a server; the preview and perf servers (`vite preview`) have no watcher, the two gallery dev servers had one. (2) shared: the app's `vite.config.ts` is imported unchanged; the real e2e runs (Playwright's web servers) use the checkout's config, not the wrapper, and keep their watcher. (3) silent: nothing else in the checkout changes.
- Open questions: none.

## Decisions
- Cause confirmed in Vite 8.3.4's code (agent, 2027-01-02): the dev server's chokidar watcher is given `config.configFileDependencies` (the wrapper and the app's `vite.config.ts`), and `handleHMRUpdate` restarts the server on any watcher event (change, add or unlink) whose file is the config or one of its dependencies (`node_modules/vite/dist/node/chunks/node.js`, the watcher at `createServer`, the restart at `handleHMRUpdate`). The test writes the wrapper a moment before it spawns the server, and Vite writes its bundled config beside it at start (no `node_modules` near the temp folder, so the `.timestamp-*.mjs` file goes next to the wrapper); on macOS the watcher is FSEvents, which delivers events with a lag that grows under load. Which of these writes the sighting's watcher reported is not proven (the log names only the wrapper); every sighting was under high load and none at rest (S1031's 48 runs), which fits a start-time event delivered late. `watch: null` closes every such path, so the fix does not depend on which write it was. It is not a port collision and not a readiness race.
- Fix at the source (agent): the wrapper sets `server: { ...base.server, watch: null }`, so Vite gives the dev server a no-op watcher (`serverConfig.watch !== null ? chokidar.watch(...) : createNoopWatcher(...)`) and no file event can restart it. The test needs no hot reload: it asks each server for one page. Rejected: writing the config earlier or waiting before the ask (a timing fix, EP-33/EP-28); ignoring only the wrapper path (the app's `vite.config.ts` and the env files stay watched, so a write to any of them during a run still restarts the server; `watch: null` removes the whole class); a checked-in wrapper read through environment variables (ends the start-time write, but leaves the watcher on the checkout, which a developer edits while the suite runs).
- The must-not-pass case reads the setting from the running server, not from the file: a test-only plugin in the wrapper prints `ft-ports watch: <server.config.server.watch>` from `configureServer`, and the case expects `null` for a gallery dev server. Watching an absence of restarts would need a wait, which EP-28 forbids; the link from `watch: null` to "no restart" is Vite's code cited above, and the one-off repro below shows the restart on the base and none after.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test: the test's dev servers run with no file watcher → `[BL-1021] the test's dev server watches no file (S1084)` "must not pass: a gallery server the test starts watches its files…". On the base helper (the case added to a copy of the base file) it fails (`expected '…VITE v8.3.4 ready…' to match /^ft-ports watch: null$/m`; 1 failed, 9 passed); with the fix it passes.
- One-off repro (scratch script, not committed; the test's wrapper built the same way, a gallery server through `scripts/e2e-serve.mjs`, the wrapper rewritten with the same bytes once the server is ready): on the base wrapper Vite logged `…/ft-ports-*/vite.config.mjs changed, restarting server...` (restart seen = true); with `watch: null` none within 5 s (restart seen = false). This is the sighting's message, reproduced on demand.
- Self-mutation: not run (a test-only slice guarding no ledger data, finance result, real-data privacy or product security). The one mutant that matters, dropping `watch: null`, is the base run above.
- Population: none claimed.
- New regexes: `/^ft-ports watch: null$/m` over a server's output (anchored, no nesting; linear).

## Verifier
- Round 1, head 2a071665f: PASS, no findings (probes in the session scratchpad).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| none | - | - | - |

## Retro
- Build 45 min (most of it waiting for the load rule; load peaked at 84), fix 0 min, 1 verifier round, findings 0H/0M/0L. Cheaper gate: none; the must-not-pass case and the one-off repro together cost under a minute of machine time. Process checks: none fired.
