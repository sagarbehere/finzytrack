# S0221: the workspace card, and S0220's verifier findings V1-V6

## Brief
Written on the lane after S0220's landing commit 79460604, before any edit (PROCESS.md §3 step 2). `next` is merged in before the hand-off commit; that merge is the base the new tests are checked against (recorded under Decisions). The landing push of S0220 was stopped by the orchestrator (a pre-push test wrote the shared `.git/config`, not this slice's code); no commit, push or git-running test was made until the orchestrator's go. Orientation is S0219's and S0220's (the same area, the same day).

- **Goal:** an address naming another workspace than the open one shows the **workspace card** of Part B, B.1.3: "This page belongs to the workspace “A”, which is not open." with **Open A** (the switcher's own press: the unsaved-edits question first, then the switch, and the page at that address opens after it) and **Go to <page> in <open workspace>**; an unregistered key reads "This link names a workspace that is not on this computer." with Go to only. Plus S0220's six Low findings, on the orchestrator's word (2026-12-03): V1 case-sensitive routes; V2 a test that the card never flashes at a switch's end; V3 a trailing slash names the same page; V4 focus after Go to; V5 Query out of the gallery's sidebar specimen; V6 the e2e reaches the button by Tab.
- **Vertical design:** `design/specs/verticals/A-transactions.md` Part B, B.1.3 (the card, the order at a switch's end, O7), B.1.11-B.1.12 (its Neighbours and mechanism rows), B.1.14 (row S0221).
- **Implements:** ADR-0018; ADR-0063 (one open workspace; a switch is the user's press); the technical review's O7; S0220's verifier findings V1-V6.
- **Capabilities:** CAP-UI-ROUTER (the card), CAP-WS-SWITCH (Open A is the switcher's press); BL-0102 (routing part, follow-up).
- **Invariants touched:** INV-33 (the card by keyboard; focus after Go to and after Open A); INV-16 and ADR-0035's unsaved guard (Open A asks first, as a row of the switcher list does); INV-28 (nothing of the other workspace is read: the card reads only the app-scoped workspace list).
- **Kind:** product code (shipped), Light ("Other product code: UI parts"); one verifier round; a fix round only for a High or a false outcome. **Risk class / lane:** Medium / light.
- **The bytes it protects:** none written. What it keeps truthful: the card names the workspace the address names, never claims it exists when the list says it does not, and Open A starts exactly one switch, after the unsaved question.
- **Mechanism questions (IMP-0065):** *Real setup; policy:* a tab left behind by a switch, a bookmark, later an agent's change link (D9). Policy: a link never switches by itself; Open A is a press. *Two or more fix rounds before?* Yes, the family (the switch screens S0195 and the switcher S0196, two rounds each; the focus-return family S0198 and S0207). The card reuses the switcher's press, refusal path and focus hand-off unchanged; its one new focus rule is O7's (it focuses its heading on mount only when focus is on the body or the main region).
- **Decisions on scope:**
  - **The window title on the card stays "<page> - Finzytrack"** (Part B, B.1.3: "Unchanged: the window title"; the design says nothing else), so the title names the page the address asks for; the card's heading says why it is not shown.
  - **V4's outcome:** after Go to <page> in <workspace>, focus goes to that page's heading (as after a switch, S0195 V6), never the body.
- **Neighbours (IMP-0100):**
  - *Ways in:* a bookmark or typed address naming another registered workspace; one naming an unregistered key; Back across a switch; an upper-case key (V1); a trailing slash (V3); Open A pressed with and without unsaved edits; Open A refused (the switch's strip); Open A while the list is still loading or failed; Go to by Enter and by click; Esc on the card (nothing).
  - *Shared:* the switcher's press (`openFromList`: the unsaved question, `discardEdits`, `sw.open`, the refusal strip), the workspace list read (`useWorkspaces`, app-scoped `GET /api/workspaces`), the shell's focus hand-off after a switch (O7), the window title, the router guard.
  - *Silent:* no request under `/api/w/<the other key>/`; no switch without a press; no focus move when the card mounts while focus is elsewhere than the body or the main region; the card never shows at a switch's end (V2).
  - *Keyboard only:* the e2e reaches Go to by Tab and presses Enter; the unit harness drives Open A by keyboard with unsaved edits (Cancel focused).
- **Dependencies added:** none.
- **Acceptance tests (new; must fail on BASE):**
  - `routes.test.ts`: V1 (an upper-case key is not a workspace: the router's rehome route) and V3 (`/accounts/?search=x` keeps Accounts and its query).
  - `workspaceCard.test.ts` (pure view): registered → the name; absent from the list → unregistered; loading and a failed read → the generic heading, never "not on this computer" (must-not-pass: a failed read claiming the key is unknown).
  - `workspaceRoutes.test.ts`: the card names "Business" and offers Open Business and Go to; Open Business with unsaved edits asks first (Cancel sends nothing), then sends one press and, once opened, shows Accounts under `/w/<B>/accounts`; an unregistered key shows its words and no Open; Go to moves focus to the page heading (V4); the verifier's no-flash test (V2).
  - `e2e/workspaceRoutes.spec.ts`: Tab reaches Go to (V6), Enter opens the page with focus on its heading; the unregistered key's words.
  - `gallery.test.ts`: no Query in the specimen sidebar (V5).
- **Expected doc impact:** `capabilities.toml` (CAP-UI-ROUTER), the journal; `OtherWorkspace.vue` renamed `WorkspaceCard.vue`.
- **Open questions:** none.

## Decisions
- **The base is the merge `5e211820`** (`origin/next` at `15a37fa8`, S0229, merged into S0220's landing `79460604`; pushed with the full gate). The new tests were run again against that base's code (a scratch copy of its `frontend/` with only the four test files laid over it): 7 tests failed and `workspaceCard.test.ts` could not load its module, the same failures as against S0220's code below.
- **Tests first:** the new tests (V1, V3 in `routes.test.ts`; `workspaceCard.test.ts`; the card's three tests in `workspaceRoutes.test.ts`; the gallery list) were run against S0220's code before any product edit and failed (the module missing; "accounts" matched for an upper-case key; the trailing slash went to Dashboards; the old heading; the gallery still listing Query). The V2 test passes on S0220's code by design (it pins existing behaviour); it fails when `!rehoming` is removed from `AppShell.vue` (seeded by hand: 1 test fails), which is the gap the verifier found.
- **A latent defect found on the way, fixed:** before the router's first navigation (its start location) the shell could be ready with a route that names no workspace and no page, and `routeView` answered "another workspace" for it, so the card (and in S0220 the minimal state) could show for a moment at start; the extra workspace-list read it caused made `switcher.test.ts` count one read too many. `routeView` now answers "rehome" for any route that names no workspace; test in `routes.test.ts`.
- **The card's words come from a pure view** (`pages/workspaceCard.ts`; INV-12): registered → the name; absent from an answered list → not on this computer; loading, a failed read or the app's registry problem → the generic heading, never a claim either way.
- **Open A reuses the switcher's press** (`openFromList`, now taking where its refusal goes): the unsaved question, `discardEdits`, `sw.open(A, {retry: false})`; a refusal shows on the card in the switch's words, with the switcher list's look.
- **The card reads only the app-scoped list** (`useWorkspaces`, enabled only while the card shows); `useWorkspaces` now also returns its raw read for the card.
- **Routes are case-sensitive** (`sensitive: true`; V1); **a trailing slash names the same page** in the rehome (V3); the page routes already accept a trailing slash (vue-router's non-strict match).
- **Go to's focus** (V4): after the move, the page's heading, as after a switch.
- **The window title on the card stays "<page> - Finzytrack"** (Part B, B.1.3, "Unchanged: the window title"); the card's heading says why the page is not shown.
- **`OtherWorkspace.vue` is renamed `WorkspaceCard.vue`** (S0220's minimal state grows into the card).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- **Checks that accept, tag or refuse, each with its must-not-pass test:**
  - `workspaceCardView` (when the card may say a key is not on this computer) → `workspaceCard.test.ts` "must not claim the key is unknown before the list has answered or when its read failed" (and the registry-problem case). After verifier F1 a re-read keeps the last answer → `workspaceRoutes.test.ts` "a re-read of the list (the window shown again) keeps the card, Open and the focus on Open".
  - `routeView` (no card for a route naming no workspace) → `routes.test.ts` the start-location case; the card never at a switch's end → `workspaceRoutes.test.ts` V2 (kills the removed-`!rehoming` mutant).
  - The router's case-sensitive match → `routes.test.ts` V1 (an upper-case key is the rehome route).
  - Open A asks first → `workspaceRoutes.test.ts` "Open Business asks about unsaved edits first (Cancel sends nothing)".
- **Loosening mutants:** not required (no ledger data, finance, real-data privacy or product security). Seeded by hand: `!rehoming` removed from the card and the page → the V2 test fails. Fix round (lines it changed): the verifier's M1 (the heading always takes focus) → the F2 test fails; the card's refusal callback emptied → the F3 test fails; M3 ("ignore fetching") no longer applies: the fix removes `fetching` from the view.
- **Population:** the pages are `ALL_PAGES`; the card names any page the address names.

## Status (2026-12-03, second session)
- **S0220** landed on `origin/lane/shared-fe` with the merge `5e211820` (full pre-push gate green; the shared `.git/config` and the worktree's `config.worktree` unchanged across the push).
- **S0221** was set aside in a tagged stash for the merge, applied back without conflict, and the entry dropped. Run at the hand-off tree, load below 12: the built-app e2e (chromium, webkit, chromium-kolkata) 213 passed, 21 skipped (the integrity specs' `fixme`), `workspaceRoutes.spec.ts` green in all three; vitest 73 files, 1274 passed, 6 expected fail; `pnpm typecheck`, `pnpm lint`, prettier green. `gen_capabilities.py` changed nothing.

## Verifier
- Round 1, head `5e750482`: PASS WITH FINDINGS, no High, no false outcome. Fixed in the landing commit (Light row: no further round).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | e | A re-read of the workspace list while the card shows (window shown again, ⌘O) hid Open and dropped focus to the body, since the view read "being fetched" as "no answer". The view now keeps the last answer (`fetching` removed); tests "a re-read of the list … keeps the card, Open and the focus on Open" and "opening the switcher over the card … keeps the card naming Business". |
| F2 | Low | c | No test that the card leaves focus alone when it mounts with focus elsewhere (O7). Test "leaves focus where it is when the card shows while focus is elsewhere (a sidebar link)"; it kills M1. |
| F3 | Low | c | No test for a refused Open on the card. Test "a refused Open shows its strip on the card, and the card stays; a double press sends one request" (the verifier's P1). |
| doc | - | d | CAP-WS-SWITCH names the card's Open as the same press; BL-0102's note says S0221 built the card. |

- Limit kept, not a finding: a *failed* re-read still turns the card generic (the brief's rule: a failed read claims neither), so Open goes and focus can fall to the body; a failed read of the local sidecar's list is rare.

## Retro
- Build not timed (two sessions split by the lane hold), fix 30 min, 1 verifier round, findings 0H/1M/2L. Cheaper gate: a shell test that re-reads a shared query while a view shows would have caught F1 before hand-off. Process checks: none fired.
