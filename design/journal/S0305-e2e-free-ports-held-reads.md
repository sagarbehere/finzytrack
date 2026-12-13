# S0305: each e2e run on ports the kernel gives it; the Activity page's race tests hold their reads (BL-0481, BL-0484)

## Brief
- Goal: a batch of two test-infrastructure rows (one lane, WS-QA; one kind, test tooling; IMP-0072).
  - **BL-0481.** The browser runs start their servers on fixed ports (`playwright.config.ts`: the preview server on
    4173, the gallery's dev server on 5299; `playwright.perf.config.ts` and `scripts/perf-build.mjs`: the perf preview
    on 4199), so two checkouts cannot run browser tests at once. Every server is started with `--port 0`: the kernel
    gives it a free port at bind time, the server prints it ("Local: http://localhost:N/"), and Playwright's
    `webServer.wait.stdout` reads it into the run's environment (a named group, stored by Playwright in
    `process.env`), which the workers (forked after the servers are up, each re-reading the config) and any nested
    run inherit. baseURL, the gallery specs' dev-client socket, the harness spec's own URLs and the harness self-test's
    baseURL all come from that one value (`e2e/harness/ports.ts`). No fixed port is left in any Playwright config or
    spec. The owner's port 8001 is refused as a run's port (the kernel never gives it from its ephemeral range;
    `ports.ts` throws on it anyway), and `policy.ts` still refuses any request to it.
  - **BL-0484.** 14 race tests of `tests/unit/features/activity/activityPage.test.ts` time their races with a server
    delay or a slow fetch against fixed sleeps. Each is rewritten to hold the reads or the mark until the test lets
    each go (S0278's `holdBandReads`, generalised: a held list read answers the trail as it was when asked; a held
    mark is made when let go; a held request whose signal aborts fails as a real fetch does), with no sleep left in
    them. Each rewritten test must fail on the mutant it was written for (named per test in Decisions).
- Vertical design: none.
- Implements: BL-0481 (the row's "a hash of the checkout path" is replaced by a per-run kernel port: it also keeps two
  runs of one checkout apart and cannot collide); BL-0484 (S0278's hold pattern, as the row says).
- Capabilities: none changed (test tooling).
- Invariants touched: INV-24 (agents never reach the owner's running app: the run's ports never 8001; the harness's
  same-origin guard (`policy.ts`, `routeGuard.ts`) unchanged, its origin list now the run's own preview origin).
- Kind: tooling (the e2e harness's configs and specs, run by every agent and CI; the unit suite's tests). Product code
  unchanged. Weight: Light, "Tooling, gates, measurement" (verifier, one round; the stop rule).
- Risk class / lane: Low / light.
- Acceptance tests:
  - `tests/unit/app/e2ePorts.test.ts` (new): (1) every web server of both Playwright configs is started with
    `--port 0` and waits for the port it prints, with no `url` or `port` of its own; every project's baseURL is the
    printed port's origin; no fixed port in the configs, the perf plugin or any e2e file; (2) the wait's pattern reads
    the port from a real Vite dev server's own output, and two servers started at once by that rule get two ports
    and each answers on its own (the nearest honest proof that two runs do not collide: each run's servers bind ports
    the kernel chose, never one of a fixed list); (3) `ports.ts` refuses a port that is not a number, a privileged
    one and 8001. Must fail on the base (the configs name 4173, 5299 and 4199).
  - A one-off check recorded in Decisions: a gallery and an app spec run while a stranger holds 4173 and 5299 (the
    shape of another lane's run on the base), and two gallery runs at once.
  - `activityPage.test.ts`: the 14 tests, rewritten (tagged `@regression-guard`: the product is unchanged, so they
    pass on the base; each one's mutant is named and killed instead).
- Expected doc impact: `frontend/CLAUDE.md` (the gallery's port), `design/specs/verticals/A-transactions.md` B.1.13
  (the perf port), BL-0481 and BL-0484 closed. No user or generated docs.
- Neighbours (a mechanism changed: how a run's servers get their ports):
  - after an internal error: a server that prints no port (Vite's output changed, or it failed) never matches the
    wait, so the run stops at the web server's start ("Timed out waiting … from config.webServer" or "Process from
    config.webServer was not able to start"), never runs tests against another server (test (2) pins the pattern
    against Vite's real output); a worker with no port in its environment has no baseURL and its first `goto('/')`
    fails.
  - stale or racing: (1) ways in: `pnpm e2e` (both servers), a single project (`--project gallery-chromium`: both
    servers still start), `pnpm perf`, the nested self-test run started by `harness.spec.ts` (inherits the port), a
    stale `FT_E2E_*` value in the shell (overwritten by the printed port before any worker starts; the configs'
    first read in the main process uses it for nothing). (2) shares: the kernel's port space (bind is atomic, so two
    servers never share a port); the checkout's `dist/` (two runs of one checkout still both build into it: not this
    row's case, stated limit) and `node_modules/.vite` (the dev server's dependency cache); the harness's origin list
    (`fixtures.ts`: `baseURL` and the run's sidecar, unchanged). (3) silent: nothing connects to 8001, 4173, 5299 or
    4199 any more.
  - keyboard only: no UI.
- Bytes it protects: none (test tooling). INV-24's guard (the owner's port) is unchanged and still tested by
  `e2e/harness.spec.ts`.
- Mechanism questions: which real setup needs this? Two lanes on one machine running browser tests (seen 2026-12-09,
  S0271 and S0273). A policy cannot forbid it without serialising the lanes. Has this family needed two or more fix
  rounds? The harness's origin guard: S0273 and S0279 one round each; the race tests' family (S0257's marks) needed
  four, which is why BL-0484 changes only the tests.
- Dependencies: none.
- Open questions: none (nothing hits the escalation rubric). If either row proves bigger than it looks, it is cut and
  said so here.

## Decisions
- **The kernel chooses each port; nothing is probed or reserved** (agent). The row offered "an env var or a hash of
  the checkout path"; a hash can collide and still needs a probe, and a port picked free in the config and bound later
  by Vite leaves a window in which another socket can take it. With `--port 0` the bind itself picks the port, so two
  servers never share one. Playwright 1.64 supports it as built: `webServer.wait.stdout`'s named groups are stored,
  upper-cased, in the main process's `process.env` (`lib/runner/index.js`, the stdio collector) before workers are
  forked with `{...process.env}`, and each worker loads the config file again (`deserializeConfig` → `loadConfig`), so
  its baseURL is the printed port's. A web server with neither `url` nor `port` is accepted (`webServerPluginsForConfig`)
  and is then not probed at a fixed address. Vite 8 binds `--port 0` and prints the port it got (tried by hand: "Local:
  http://localhost:51125/"); test (2) of `e2ePorts.test.ts` pins that against Vite's real output.
- **The two-server test runs outside the checkout** (agent; found by the first full e2e run). Its first version started
  the gallery command in `frontend/`: two dev servers stopped at the test's end, mid-way through writing Vite's
  dependency cache, left `node_modules/.vite` with no `deps` folder (shown: present before the test, absent after).
  The full e2e run that followed the full unit run then failed all 457 gallery tests (each page blank; the app
  projects passed, 273). The test now starts Vite (its own `bin/vite.js` with the gallery command's arguments) in a
  folder of its own under the run's temp folder, stops it and removes the folder; the checkout's `.vite` folder is
  listed the same before and after (checked). The full e2e run was then made again from a cold cache (no `deps`): 730
  passed, 21 skipped, 0 failed (load 5.3 to 7.9). So a cold cache alone does not fail the gallery; the first run's
  exact mechanism (the cache changed by the test's servers around the run's start) is not proven, only that the test
  no longer writes it.
- **The perf plugin no longer sets a port** (agent): a Vite plugin's `config` result is merged over the command line,
  so `preview.port: 4199` would have won over `--port 0`; the port is the command line's alone.
- **`pnpm preview` keeps Vite's default port** (agent): it is a person's preview, not a harness server; no config or
  spec uses it any more.
- **The one-off proof, run by hand** (load 3.1): a stranger held 4173 and 5299 on 127.0.0.1 and ::1 (the shape of
  another lane's run on the base, whose web servers would have stopped at "http://localhost:4173 is already used");
  `playwright test e2e/harness.spec.ts e2e/gallery/numbers.spec.ts --project chromium --project gallery-chromium`
  then passed, 29 of 29 (the nested self-test, which inherits the run's port, included). Two whole runs from two
  checkouts were not run: a second checkout needs its own `node_modules`, venv and `dist/`; two runs of one checkout
  would both build into its `dist/` (stated limit below). `e2ePorts.test.ts` (2) starts two gallery servers at once by
  the config's own command and pattern instead.
- **BL-0484: one hold helper, `holdReads`** (agent): S0278's `holdBandReads` held only the band's reads; here the
  page's list reads and the marks are held too. A held list read answers the trail as it was when asked (as the old
  slow fetches did); a held mark is made when let go (as `markDelay` did: the server marked at the end of its wait);
  a held request whose signal aborts fails at once and leaves the queue, as a real fetch does, so `asked()` and
  `held()` tell a cancelled read from a joined one. The tests now check the race's precondition as a state (the read
  or mark held) and, where the old end state also held when the clock lost the race, a count that only the race gives
  (`asked()`).
- **The V1 cached-list test had lost its check** (agent; found by its mutant). `cached-rows-newest-start` (cached
  rows timed by the last read's start, S0257 fix round 1) survives the base's test too (run on the base's test file
  with the mutant: 1 passed): it was written when ⌥R read the list on screen again, which S0257 round 3 removed, so
  the last read no longer started after the mark. The test now reads the list on screen again after the mark (a newer
  ledger), and steps the system time (`vi.setSystemTime`, Date only, timers real) so "read before the mark" never
  rests on a millisecond passing between steps; the mutant is then killed.
- **Mutants per rewritten test** (hand mutants of `useMarkReviewed.ts` and `ActivityPage.vue`, each applied, the
  file run, the file restored; `scratchpad/s0305/mut.py` in the session scratchpad):
  | Test | Mutant it was written for | Killed by the rewritten test |
  |---|---|---|
  | a second ⌥R while the first mark runs | `start-skips-busy` (`start` without `refusedBusy`) | yes (A7 too) |
  | a press while the rows on screen are another filter's | `placeholder-press-sends` (the placeholder neither blocks nor refuses) | yes |
  | V1, another filter's cached list | `cached-rows-newest-start` | yes (after the fix above) |
  | P | `no-cancel`, `cancelled-not-read-again` (S0257 R3) | yes, both |
  | P2 | `no-cancel` | yes |
  | F | `one-reads-shown-list` (after one change the list on screen reads again) | yes |
  | R1, R1b, R1c | `nothing-read-after-leaving` (S0257 R2: no re-read when the page left) | yes, all three |
  | R2 | `join-older-read` (no cancel; the re-read joins the older read) | yes (P, P2 too) |
  | A3 | `no-block-after-mark-all` (no `rereading`) | yes |
  | A4 | `toast-after-leaving` (the after-leaving guard removed) | yes |
  | A7 | `start-skips-busy` | yes |
  | F2 | `native-disabled` (`:disabled` on Mark all) | yes |
  11 mutants, 11 killed (load 3.8 to 7.8).
- **Lateness cannot change them** (agent): a scratch copy of the file with a 350 ms stall at the start of every
  `settle` (a loaded run's lateness, played on purpose, as S0278's verifier did): the 14 tests and V2 pass, 15 of 15
  (load 2.8). (A first replay that also busy-waited on `Date.now()` hung in V1, whose Date is set: the replay's
  fault, stopped by its process group.)
- **Out of the 14** (S0278's inventory): "filters that match nothing … Clear filters" keeps its 200 ms wait, which
  is for the URL, not a read (S0278's reason); it races no read, and late it would fail, never pass vacuously.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
(The verifier reads only the Brief, so this section does not steer its attacks; it is the implementer's own record.)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - `serverOrigin` (`e2e/harness/ports.ts`) refuses a run port that is not a whole number, is privileged (≤ 1024),
    above 65535, or 8001 → `e2ePorts.test.ts` "is the printed port on localhost; … refused when not a usable port of
    our own" (`''`, `x`, `0`, `80`, `1024`, `65536`, `4173.5`, ` 5000`, `8001`).
  - `runOrigin` refuses a test run with no port known → "inside a test the port must be known".
  - `printedPort` takes only Vite's Local line → "the pattern takes the Local line only … never the Network line", and
    against Vite's real output in "two gallery servers by the config's command get two ports …".
  - `quietDevClient` answers only the run's own dev server socket (the old regex, with the run's port) → the gallery
    specs (a socket left unanswered would be refused by the harness and fail them).
  - No fixed port in the configs, the perf plugin or any e2e file → "must not pass: a fixed loopback port …".
- Self-mutation: tooling (optional); INV-24's guard (`policy.ts`) is unchanged. BL-0484's mutants are in Decisions
  (11 tried, 11 killed, after one survivor was turned into a kill).
- Population: BL-0484's 14 tests, S0278's inventory (every test of `activityPage.test.ts` whose body has a server
  `delay`/`markDelay` or a slow fetch and a fixed wait: 15 found, 14 in, 1 out); after this slice the file has no
  server delay, slow fetch or sleep outside `settle` and that one out. BL-0481: every fixed port, found by
  `git grep -n "4173\|5299\|4199"` over `frontend/` and `design/specs` (code: 2 configs, the perf plugin and its
  types, 17 gallery specs (20 sockets), `harness.spec.ts` (6), the self-test (3); docs: `frontend/CLAUDE.md`,
  A-transactions.md B.1.13, the perf spec's header); all rewritten; journals are history and keep theirs.
- Stated limits: two runs of one checkout still both build into its `dist/` and share `node_modules/.vite` (two
  lanes are two checkouts); a Vite whose Local line changes stops the run at its web server's start (60 s, Playwright's
  default), never runs against another server; `pnpm preview` keeps Vite's default port.

## Verifier
- Round 1, head e685deb365f663a94304e9e2743d561f5541aec4: **PASS WITH FINDINGS**, two Low (c); class not raised. Attacks:
  12 (Vite's coloured output as Playwright reads it, IPv6 against IPv4, two printed URLs, the workers reading the
  config again, stale shell values (4173/5299 set with nothing on them: 29 of 29 passed; `=8001` refused loudly),
  fixed ports anywhere, 14 own mutants of the mark code (all killed by the named tests), vacuity and lateness, the
  hold helper, and the two loose ends below).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | c | `holdReads`: a request let go kept its abort listener; a later abort ran `splice(indexOf(...) = -1, 1)` and took the newest request of a later hold out of the queue, which then never answered (latent: no test holds again after `releaseAll`). Fixed: letting a request go removes its listener, and the handler ignores a request no longer waiting; must-not-pass test "the test helper holdReads" (fails before the fix: `expected [] to have a length of 1`). |
| F2 | Low | c | `e2ePorts.test.ts` (2) ran Vite in an empty folder, without the app's `vite.config.ts` or Playwright's `FORCE_COLOR=1`, and never ran `vite preview`: a config that made a server print `127.0.0.1` would have passed it. Fixed: the test now starts the preview, two gallery and the perf servers at once by the configs' own command lines over the app's own Vite config (a wrapper config that only moves the dependency cache and the preview folder into a temp folder), coloured as under Playwright, and fails at once when a server's Local line is not one the pattern reads. The verifier's repro (`host: '127.0.0.1'` in `vite.config.ts`) now fails it ("the pattern … misses the server's line: Local: http://127.0.0.1:…"); the checkout's `node_modules/.vite` is listed the same before and after. |

- Loose end 1, the vanishing `node_modules/.vite/deps` (the verifier's mechanism, recorded): Vite 8 stores a hash of
  each dev server's config with the cache (`deps/_metadata.json`); a dev server started with another hash removes
  the cache before it rebuilds it, and one stopped mid-rebuild leaves no `deps` (and a `deps_temp_*` with only a
  `package.json`). A Vite started from inside vitest inherits `NODE_ENV=test`, which changes the hash (replayed by
  the verifier on a scratch cache). So the first version of the two-server test wiped the gallery's cache; the next
  e2e gallery server rebuilt it while pages loaded, and a late "optimized deps changed, reloading" over the blocked
  hot-reload socket would leave them blank (that last step inferred, not reproduced). At e685deb3 no unit test
  touches it (full unit run watched). The 331 leaked `deps_temp_*` folders are Vite's, removed by Vite after 24 h.
- Loose end 2, `frontend/.vitest/json/output.json`: vitest 5's json reporter given no `--outputFile` writes there,
  with absolute paths (INV-23); this slice's first mutant script wrote it and it was deleted. `.vitest/` is now
  ignored (`.gitignore`, with its reason). The push gate's ignored-code check still treats a `.json` there as code
  (`.vitest` is not one of its trusted folder names), so a stray report is refused at a push rather than pushed;
  left as is.

## Fix round 1
- F1 and F2 above; `.gitignore` ignores `.vitest/`. Tests first: the helper test fails on e685deb3; the rewritten
  test (2) passes on the unchanged config and fails on the verifier's host repro. Loosening mutant on the changed
  helper lines (IMP-0096; tooling, by hand): the guard-less handler is the base, killed above; the listener removal
  alone or the `indexOf` guard alone each keep the test green (either suffices; both kept).
- **Not landed: a second sighting of the blank gallery** (agent, 2026-12-12). The full e2e at 4c30c9ca, started at
  load 2.7 right after a full unit run, failed every gallery test again (457; app projects 273 passed; 22 min), each
  page the app's own `index.html` (`<html lang="en">`) with nothing mounted (axe: no main, no h1), and `deps` absent
  afterwards. The unit run before it left `.vite` untouched (listed before and after), so the fixed test is not the
  cause this time. Four later runs at the same head passed: full e2e warm (730), gallery-chromium alone after a full
  unit run (228), full e2e warm again (730), and three projects from a deleted `deps` (547). Not reproduced, so
  not explained. The one behaviour this slice changed near it: on the base Playwright probed `GET /dev/gallery`
  before any test (the web server's `url`), which made the dev server start its dependency crawl early; now the
  first requests are the tests' own, eight at once. A crawl that finds a dependency late reloads the page over the
  hot-reload socket the specs answer with nothing, which would leave exactly this blank page; inferred, not shown.
  Two sightings make it a fault (PROCESS.md §9), so the slice waits for the orchestrator's decision.

## Fix round 2 (the orchestrator's option B)
- The orchestrator's decision on the two blank-gallery runs (2026-12-12): "take option B (restore the base's warm-up:
  start Vite, read its "Local:" line, request /dev/gallery until it answers 200, then print the line Playwright waits
  for; keep the port-0 discovery)", then two full e2e runs, one from a deleted `deps` cache right after a full unit
  run (the failing shape), and a backlog row for option C.
- Built: `frontend/scripts/e2e-serve.mjs <page> <vite arguments…>`, the command of all three web servers (preview `/`,
  gallery `/dev/gallery`, perf `/perf.html`: the pages the base's `url` probes asked for). It starts Vite, reads the
  port from Vite's Local line (`vitePort`), asks for the page until it answers 200 (`warmUp`), then prints
  "e2e-serve ready: http://localhost:N/" (`readyLine`), which `printedPort` now reads; Vite's own Local line is no
  longer a ready line. A Local line naming another host stops the wrapper at once (exit non-zero), so a run fails
  at its web server's start instead of waiting. Tests first: `tests/unit/app/e2eServe.test.ts` (fails before the
  script exists: the port only from the Local line, coloured or not; the ready line read by the config's pattern and
  Vite's Local line not; no ready line before a 200, the warm-up asking again after a refused connection, a 503 and
  a 404); `e2ePorts.test.ts`'s commands and test (2) now go through the wrapper (the four servers' ready lines, each
  page answering 200; the verifier's host repro now ends the wrapper: "the server ended (143) before naming its
  port"). The checkout's `.vite` is listed the same before and after.
- Fix round 2 runs at 7ee66073: full unit 3007 passed (6 expected fail); full e2e run 1, from a deleted `deps` cache
  right after the full unit run (the failing shape): 730 passed, 21 skipped (load 2.7). Full e2e run 2: 729 passed,
  1 failed (load 4.2): `gallery-webkit` `e2e/gallery/accounts.spec.ts:271` "[INV-18] the highlighted option scrolled
  out of the drawn window …" (S0302's test): the search box still named `reka-combobox-item-v-121` after the
  wheel scrolled option 0 out of the drawn window (`not.toHaveAttribute('aria-activedescendant', /.+/)`, 5 s). Not
  the blank-gallery shape (every other gallery test passed); a first sighting of that test failing (IMP-0095),
  outside this slice's change (the spec's only S0305 edit is its dev-socket line). Per the orchestrator's terms the
  slice stops here and reports.
- The orchestrator's decision on run 2's failure (2026-12-12): "land. Record the WebKit failure of
  `e2e/gallery/accounts.spec.ts:271` (S0302's test) as a first sighting under IMP-0095 in the journal (not this
  slice's)". Recorded above: first sighting, load 4.2, S0302's mechanism (`drawnHighlight.ts`), not S0305's. The
  blank gallery's mechanism is BL-0517 (option C), open.

## Retro
- S0305 (Light, tooling and tests): build about 70 min (to the hand-off), fix about 2 h over two rounds (most of it
  the blank-gallery runs: two sightings, six later runs, the warm-up), 1 verifier round, findings 0H/0M/2L, both
  class (c). Cheaper gate: the brief's Neighbours named `node_modules/.vite` as shared but gave it no test, and the
  base's `url` probe was dropped without the brief listing what it did besides waiting (it started the dev server's
  dependency crawl before the tests). Process checks: the docs-mode inventory meta-test 1 catch / 0 false positive
  (the ports test's walk); the privacy scan 0 / 0.
- For the owner's batch: browser tests now pick their own free ports, so two lanes can run them at the same time;
  the Activity page's race tests now hold their server answers instead of guessing with timers.
