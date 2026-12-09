# S0279: the harness accepts a read the app ended because its page was left

## Brief
- Goal: end the third sighting of `e2e/shell.spec.ts` "⌘1-⌘8 and ⌘, open every page" failing on
  `request failed: …/ops/accounts.list?limit=1000 net::ERR_ABORTED` (CI on ea84db69, frontend job, chromium;
  earlier: S0258 CI chromium, S0257 chromium-kolkata at load 5.3). Third sighting, so a fault (PROCESS.md §9,
  IMP-0095); BL-0485. The product is right to cancel a read whose page was left (the Activity page passes Vue Query's
  signal to its fetch; S0257 said so); the harness's `requestfailed` rule (`e2e/harness/fixtures.ts` `arm`) counts
  every failed request to our origins as a problem, so it fails on correct behaviour. The fix teaches the harness that
  one case: a failure is accepted (not recorded) only when **all** hold: the request is a GET, to `/api/` on one of our
  origins, its failure text is the browser's cancel (Chromium `net::ERR_ABORTED`; WebKit's text found by test, below;
  Firefox is not run, so no text for it), and the page's URL when the request started differs from its URL at the
  failure. Every other failure is still a problem, and its message now names the page's URL at start and at failure, so
  a next sighting says where it happened.
- **This is a loosening of a check** (the harness's failed-request rule; IMP-0072: not batched).
- Not proven: which read is aborted in the full CI suite (a local run of the test alone, 20/20, had one
  `accounts.list` per test). Candidates: a second `accounts.list` started by a ledger-version invalidation or the focus
  check after `activityRead` resolved, or a read on the ⌘[ back visit to /activity ended at once by ⌘]. Both are "left
  the page" and are accepted by the new rule. One cause the rule does **not** accept: a query invalidated while the page
  stays (Vue Query's `invalidateQueries` cancels a running fetch before refetching, `cancelRefetch`); if that is the
  cause, the next sighting's message shows the same URL at start and failure, and that is then a new row, not a
  further loosening here.
- Vertical design: none.
- Implements: INV-24's harness rules stay (foreign origins are untouched; this changes only the failed-request rule for
  our own origins); S0030 (the harness), S0257 (the product cancels on leaving), S0273 (the route guard's end).
- Capabilities: none (test tooling).
- Invariants touched: none directly; the problem list is the harness's net for INV-18-style console/request faults.
- Kind: tooling (the e2e harness; agents and CI run it on every e2e run). Review row: Light, tooling; one verifier
  round; stop rule.
- Risk class / lane: Low / light.
- Two mechanism questions (PROCESS.md §3 step 2, IMP-0065): **Real setup and policy:** every page in the app that
  passes the query signal cancels its read when the person leaves; that is the product's policy by design (S0257), so
  the harness, not the product, is what changes. **Fix-round history:** two earlier test-side fixes of this same flake:
  S0252's `activityRead` waiting for the response, S0257's waiting for `requestfinished` (did not hold: third sighting).
  This slice moves the fix from one test to the harness rule, so a page left during a read never fails any test.
- Acceptance tests (tests first; fail on base ea84db69):
  - `frontend/tests/unit/e2eHarness.test.ts` (vitest, the pure rule `failureProblem`): (a) a GET `/api/` read cancelled
    after the page's URL changed is no problem, in Chromium's and WebKit's cancel text; must-not-pass: (b) the same
    with the URL unchanged, (c) a non-GET, (d) a failure that is not a cancel (`net::ERR_FAILED`), (e) a cancelled GET
    outside `/api/` (an asset), (f) an unknown start or failure URL (no page, a closed page): all still problems; a
    foreign origin stays the route guard's (not recorded here, as before); the message names both URLs.
  - `frontend/e2e/harness.spec.ts` (Chromium and WebKit, a real browser through the real fixture): (a) a GET `/api/`
    read the page aborts after `history.pushState` is not recorded; (b) the same without the URL change is; (c) a POST
    aborted after the URL change is; (d) a GET failed by the network (`route.abort('failed')`) after the URL change is.
- Expected doc impact: the journal; ARCHITECTURE.md's e2e harness line if it lists the harness's rules (check); the
  backlog row BL-0485. No user docs.
- Neighbours (IMP-0100):
  - (1) Ways in: every `requestfailed` on any armed context (the test's own, `browser.newContext`, popups); a request
    whose page is closed or that has no frame (a service worker): its URLs are unknown, so it stays a problem (current
    behaviour; nothing in our app uses a service worker). A full navigation (`page.goto`) that aborts the old
    document's reads is not accepted (corrected in fix round 1, F2: WebKit gives the new URL at start and at failure,
    Chromium fires no `requestfailed` for a held read); a stated limit, as before the slice, and the app navigates
    only within the document. A filter that changes the
    page's query string and cancels the old read: accepted (the product cancels it by design).
  - (2) Shares: the `problems` list with the route guard (`routeGuard.ts`, S0273: foreign origins recorded there,
    unchanged; its `ending` handling is for route steps after the checks and is not touched); the nested self-test
    (`harness/selftest/leak.selftest.ts`, a failed asset request with no URL change, still recorded: its marker
    `request failed: http://localhost:4173/fail.js` still holds since the message keeps that prefix);
    `activityRead` (`e2e/keys.ts`): kept, with its comment pointing here: waiting for the page's first reads keeps the
    flow testing a loaded Activity page, and it costs nothing.
  - (3) Silent: nothing new is printed; an accepted failure is simply not recorded.
  - Keyboard only: not a UI change.
- Open questions: none (the orchestrator picked the fix; tooling, no rubric item).

## Decisions
- The rule sits in a pure module (`e2e/harness/requestFailures.ts`), pinned by vitest like `policy.ts` and
  `routeGuard.ts`; `fixtures.ts` only records the start URL (a `WeakMap` keyed by the Request) and calls it (agent).
- Firefox's cancel text (`NS_BINDING_ABORTED`) is left out: Firefox is not run, so it would be an untested loosening
  (agent).
- WebKit's cancel text on macOS is `cancelled`, seen in the base run of the new e2e tests (below); fix round 1 (F1)
  matches WebKit's cancel by the substring `cancelled`, as Playwright's own WebKit code does, so Linux WebKit's
  `Load request cancelled` (CI) is matched too; Chromium's stays exact. The e2e test (a) checks the real browser's
  text with `isCancel` (agent).
- A request whose page is closed, or that has no frame (a service worker), keeps today's behaviour: recorded, with
  "unknown" for the URL it lacks. Nothing in the app uses a service worker, and a closed page's reads are the end of a
  test, which S0273 already covers on the route side (agent).
- `activityRead` (`e2e/keys.ts`) is kept, its comment pointing here: it keeps the ⌘1-⌘8 flow leaving a loaded
  Activity page, and it costs nothing (agent).
- The harness's own records are a test tool's: no INV-23/24 guard changes (foreign origins stay the route guard's,
  `failureProblem` returns null for them exactly as `requestAllowed` did before) (agent).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Base: ea84db69. On it, the 8 new e2e cases (4 tests x Chromium, WebKit) failed: (a) recorded
  `request failed: …/api/s0279/read net::ERR_ABORTED` (Chromium) and `… cancelled` (WebKit); (b)-(d) recorded a
  message without the page URLs, which the tests require (their substance, "still recorded", held on base too:
  they guard against the loosening going too far). The unit file failed to load (`requestFailures.ts` absent).
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - `failureProblem` (`frontend/e2e/harness/requestFailures.ts`), the one loosened check. Accepts only GET + `/api/`
    path + a cancel text + both URLs known and different. Must-not-pass, `tests/unit/e2eHarness.test.ts` "S0279 …
    must not pass: every other failure of ours is still a problem": URL unchanged; POST, PUT, DELETE, lower-case
    `get`; `net::ERR_FAILED`, `net::ERR_CONNECTION_REFUSED`, empty text, Firefox's `NS_BINDING_ABORTED`; an asset,
    `/apix/`, `/api` without slash, `/api/` only in the query; unknown start, unknown failure, both unknown. Foreign
    origins stay unrecorded here (the route guard records them), as before: "leaves a foreign origin's failure to the
    route guard". In a real browser, `e2e/harness.spec.ts` S0279 (b) same URL, (c) POST, (d) network failure after
    leaving: each recorded with both URLs; (a) the accepted case with the browser's real cancel text.
  - The fixture's start-URL record (`fixtures.ts` `arm`, a `WeakMap` per context): covered by the e2e cases (a)
    (start and failure differ) and (b) (they are equal, so the start URL is really the start's).
- Self-mutation: skipped (optional on tooling; `scripts/mutants.py` copies the tree without `node_modules`, so a
  vitest run cannot run in its copies). Each conjunct of the rule has its own must-not-pass case above, so dropping
  any one of them fails a named case.
- Population: none claimed.
- Gates at 23a792fb (load 2.5-5.6, free memory 82%): check_invariants, check_capabilities, check_generated green;
  meta-tests 1155 OK; frontend typecheck, lint, format, knip green; unit 115 files, 2841 passed (6 expected fail);
  e2e `harness`, `shell`, `activity` specs, Chromium and WebKit: 78 passed; the S0279 cases `--repeat-each 10` in both
  browsers: 80 passed; the "⌘1-⌘8" test `--repeat-each 10` in chromium, webkit and chromium-kolkata: 30 passed (it
  was rare before too, so this shows no harm, not the cure). Full e2e suite not run (the change is the harness's
  failed-request rule, exercised by the specs above).
- Neighbour runs: the nested self-test (`harness.spec.ts` "a problem left at the end of a test fails it") still finds
  `request failed: http://localhost:4173/fail.js`.

## Verifier
- Round 1, head 1b5b6283: PASS, 1 Medium and 3 Low.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | c | `CANCELLED` held macOS WebKit's `cancelled` only, and CI runs WebKit on Linux. Fixed: `isCancel` matches WebKit's cancel by the substring `cancelled` (Chromium exact); unit cases `Load request cancelled`, and must-not-pass `Load request failed` and `net::ERR_ABORTED_X`. |
| F2 | Low | d | The brief said a full navigation's aborted reads are accepted; they are not (WebKit gives the new URL at both, Chromium fires no `requestfailed`). Brief's Neighbours corrected; a stated limit in `requestFailures.ts`. |
| F3 | Low | d | The stated limit did not name a read started on A and cancelled after A -> B -> A (recorded, a false failure). Added to the limit in `requestFailures.ts`. |
| F4 | Low | d | ARCHITECTURE.md's harness rules did not name the exception (INV-19). Updated. |

## Retro
- Build 25 min, fix 15 min, 1 verifier round, findings 0H/1M/3L. Cheaper gate: at the second sighting (S0257)
  the fix could have gone to the harness rule, where the product's policy lives, rather than into one test's waits;
  and a cancel text taken from one OS (F1) should be checked against the CI OS's browser before it is pinned.
  Process checks: privacy scan 0 catch / 1 false positive (a CI run number read as an account number).

## CI after landing (orchestrator)
- CI on 488a44ee: green after one rerun. First sighting (PROCESS.md §9, IMP-0095): `backend-windows` hit its 60-minute job timeout at 85% of the tests (no test failed; cancelled 11:13 UTC); the rerun passed in 47 min. Its recent runs took 38-52 min, so the job is drifting toward its timeout. A second timeout is a fault, fixed by making the job faster (parallel tests, a slow test found), never by raising the timeout (owner's "no fixed time budgets").
