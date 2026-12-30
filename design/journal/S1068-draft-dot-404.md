# S1068: the shell's draft-dot read in the specs that serve their own workspaces

## Brief
- Policy question (PROCESS.md §3.1): none. No mechanism and no outcome is added or changed: the product's read already answers the normal state ("no kept draft") as a 200 with `draft: null` (`_get` in `app.transactions.draft_operations`; `tests/transactions/test_draft_operations.py` line 90; the spec's As built: "`drafts.get` answers `{draft: … | null, damaged}`"). The family (the kept draft, S1012, S1013, S1066) had fix rounds, but this slice touches only test harnesses. Inferences: none.
- Goal: CI's `frontend-e2e` shards 1 and 2 green again on `next` (red since f5b4d8d4, S1066 lands). Six tests of `e2e/boot.spec.ts` and `e2e/switch.spec.ts` record `HTTP 404: …/api/w/<ws>/ops/transactions.drafts.get?limit=1`.
- Diagnosis (stated facts, checked in code and by a run on the base):
  - The sidebar dot (`app/shell/draftDot.ts`, S1066) reads `transactions.drafts.get` without `draft_id` once per opened workspace. Without `draft_id` the server never answers `DRAFT_UNKNOWN`: no draft, or one discarded since the listing, is `draft: null` (`_get`). So the 404 is not "no draft".
  - The failing tests serve their own `/api/boot` and `/api/switch` answers, which open the fixture workspaces `aaaaaaaaaaaaaaaa` and `bbbbbbbbbbbbbbbb`. The run's sidecar does not know them, so any workspace read for them answers `WORKSPACE_UNKNOWN` (404). This is why those specs already serve the shell's other per-open reads (`e2e/loadErrors.ts`: `ledger.errors` since S0207, `changes.list` since S0257). TS18 added a third per-open read and not its answer there.
  - The dot reads only for a READY workspace (`AppShell.vue`: `openKey = ready.key`), so the boot's problem and opening states make no such read in the product.
- Decision: the product is right; the specs' helper is incomplete. Fix the helper, not the contract. Changing the read (e.g. asking only when a draft is known) would remove the only way the dot can learn of a draft kept from an earlier run (J-D2), and would not change the 404, which is the fixture workspace's.
- Why TS18's gates missed it: S1066 ran the Transactions and gallery specs only; the local full push gate runs no Playwright (GATES.md T0: e2e is T1, CI only). The unit-level shell harness (`tests/unit/app/switch/shell.ts`) also lacks the route, but its fake `fetch` rejects an unknown route and the dot swallows a failed read by design ("A read that fails shows no dot"), so no unit test saw it. Guard added here: the unit fake server records each route it does not know and `unmountAll` fails the test on any, so a new shell read without its fake answer fails in the vitest suite, which the full push gate runs.
- Vertical design: none (test harness).
- Implements: A-transactions J-D2 (unchanged); GATES.md T1.
- Capabilities: CAP-TXN-SAVE (unchanged).
- Invariants touched: none.
- Kind and weight: tests and test harness only (tooling and gates); Light, one verifier round.
- Write path: none.
- Dependencies added: none.
- Boards: none (no screen changes).
- Acceptance tests: the six failing boot and switch tests (fail on the base, recorded below); the unit shell suites under the new no-unknown-route rule (fail on the base without the drafts route).
- Expected doc impact: this journal; backlog row only if the gap needs a later change.
- Neighbours: other specs that serve their own workspaces (`switcher.spec.ts`, `driveNotices.spec.ts` use the same helper); the gallery's fake server already serves `drafts.get` (`app/gallery/listServer.ts`). Whole Playwright suite run at the head to check every project.
- Open questions: none.

## Decisions
- (agent) Base reproduction, chromium-kolkata, `e2e/boot.spec.ts` and `e2e/switch.spec.ts` at f5b4d8d4: 6 failed, 21 passed; each failure's only problems are `HTTP 404: …/api/w/{aaaa…|bbbb…}/ops/transactions.drafts.get?limit=1` and the console's "Failed to load resource … 404".
- (agent) Unit tests first: with the new no-unknown-route rule in `tests/unit/app/switch/shell.ts` and no drafts answer, `tests/unit/app/shell` and `tests/unit/app/switch` at the base: 77 failed, 131 passed, each failure naming only `GET /api/w/{aaaa…|bbbb…}/ops/transactions.drafts.get` (the two routing tests that open Transactions and Import name those pages' reads as `unanswered`: they check where a page lands, never its data). With the answer: 208 passed.
- (agent) The rule runs from `onTestFinished`, after the test files' own `afterEach` (unmount, storage cleared, mocks restored), so a failure there leaves no state to the next test.
- (agent) No backlog row: the local push gate stays without Playwright (GATES.md T0, by design); the unit rule above is the cheap local catch for the class (a shell read without its fake answer).
- (agent) After the fix: `boot`, `switch`, `switcher`, `driveNotices` specs (every spec that uses `noLoadErrors`), every app project (chromium, webkit, chromium-kolkata): 108 passed.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - The unit shell harness's unknown-route rule → must not pass a shell that asks a route with no fake answer: shown by the base run above (77 failed with the drafts route removed). Its exemption (`unanswered`) is exact route strings, per test.
  - The e2e harness's problem check (unchanged) → the six boot and switch tests fail on the base (recorded above) and pass with the helper's answer.
- Self-mutation: not applicable (test harness only; no check guarding ledger data, finance, real-data privacy or security).
- Population: the specs that serve their own workspaces are exactly those that call `noLoadErrors` (grep: `boot`, `switch`, `switcher`, `driveNotices`); all run in every app project. The whole Playwright suite, every project, runs at the hand-off head (gate lines below).
- New regexes: none (the helper's path regex is the one its two other routes use).

## Verifier
- Round 1, head 49014edc: PASS WITH FINDINGS (0 High, 0 Medium, 2 Low), 20 wall minutes. The key claim held: the product answers "no draft" with 200; the 404 was `WORKSPACE_UNKNOWN` for the fixture workspaces.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | c | `shell.test.ts` mounted the App over its own fake that silently rejected unknown URLs. Fixed: it and `toasts.test.ts` (the same shape) now mount over `fakeServer` with its rule, the Accounts page's reads named as unanswered. |
| V2 | Low | c | The guard had no test of its own (mutant M2 survived). Fixed: `openReads.test.ts` "a read the fake server has no answer for fails the test, named" and "a route the test names as unanswered is not one". |
| Q | — | c | The verifier asked to tie the e2e helper to the unit fake (third break of this class: S0207, S0257, S1068). Done: one list, `tests/unit/fixtures/openReads.ts`, read by `e2e/loadErrors.ts` and the unit fake's `routes()`; `openReads.test.ts` checks the shell's reads at an open are exactly that list. |

## Decisions, fix round 1
- (agent) The list holds each per-open read's "nothing to show" answer by operation name; the unit fake adds the ledger version only to `changes.list`'s answer, as before (S0206's meta trick), so no other answer changed.
- (agent) The inventory test runs first in its file: the draft dot reads once per workspace per window (module state), so a later test of the file would not see that read. The guard tests remove `ledger.errors`, which the shell reads at every open.
- (agent) `toasts.test.ts` keeps its live boot, switch and quit answers (its tests change them mid-test) and hands every other route to `fakeServer`; with the rule on, it showed the switch test's Business Accounts reads, now named.
- (agent) Must-not-pass, by hand: with `transactions.drafts.get` taken out of the shared list, all three `openReads.test.ts` tests fail, naming the route.

## Retro
- Build 60 min, fix 30 min, 1 verifier round, findings 0H/0M/2L. Cheaper gate: one list of the shell's per-open reads, checked by a unit test, would have caught it at S1066's push. Process checks: e2e harness problem check 1 catch / 0 false positive (in CI); owner touches: 0.
