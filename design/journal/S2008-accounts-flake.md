# S2008: the Accounts e2e tabs into the tree only once its Tab stop is drawn (BL-2009)

## Brief
- **Policy question:** none: test-only, no mechanism added or hardened, no write outcome. The family ("Tab until focus is somewhere") has no fix-round history. Nothing inferred from data.
- **Goal:** remove the load-dependent flake in `frontend/e2e/accounts.spec.ts` "⌥O on Checking opens its details panel …" (S2007's UI1c test; BL-2009), keeping the keyboard-only path (INV-33) the test covers.
- **Diagnosis (from the logs, not an owner-reported bug):** `openAccounts` returns once the treegrid is visible, but `DataTable` draws the treegrid while the `accounts.list` read is still loading (`aria-busy` region, skeleton `tbody aria-hidden`, no row and so no Tab stop in it). The second test then focuses the heading, tabs to "Collapse all" (the toolbar is drawn while loading) and presses Tab up to 6 times looking for focus in `tr.ft-line`; with no row drawn yet each press goes past the tree and on into the sidebar, the loop ends silently, and the arrows and ⌥O act on the sidebar: the failure shows 5 s later at "Checking" with `SettingsCtrl+,` focused. Seen 2/18 (chromium-kolkata, at 7d81be4f) and 1/18 (at 3e41673f) in repeat runs under load, and once in S1067 verifier round 2's whole-suite run. The first test of the file has the same loop but asserts the Bank row's figures before it, so its rows are always drawn.
- **Fix (test only):** (1) `openAccounts` waits for the state that makes the path deterministic: the tree's one Tab stop drawn in a row (`tr.ft-line [tabindex="0"]`, exactly one); (2) the silent loop becomes a helper `tabInto(page, target, most)` in `e2e/keys.ts` beside `tabTo`, which presses Tab until focus is inside `target` and fails there, at the cause, when it never is (the backlog row's second ask). No sleep, no raised timeout.
- **Vertical design:** none (a test fix). No screen changes: the board check does not apply. Keyboard-only flow unchanged: heading, Tab to the tree, arrows, ⌥O, Esc.
- **Implements:** S2007's acceptance test as intended (A-accounts UI1c; CAP-ACCT-DRAWER), INV-33.
- **Capabilities:** CAP-ACCT-DRAWER, CAP-ACCT-TREE (their e2e only).
- **Invariants touched:** none changed (INV-33's test made reliable).
- **Kind and weight:** test-only change of shipped product code's tests; Light (verifier one round).
- **Write path:** none.
- **Dependencies added:** none.
- **Acceptance tests:** the file's two tests. Must-fail on the base: a spike holding the `accounts.list` answer back (below, Hand-off) fails the old test and passes the new one.
- **Same pattern elsewhere (the "tab until" family, searched by `for (… keyboard.press('Tab')` and `for (… && …focus` in `frontend/e2e/`):** `accounts.spec.ts:49` and `:74` (fixed here; :49 was already guarded by its figures check, now by `openAccounts` too); `gallery/activity.spec.ts:91` waits for its rows first and asserts after the loop (safe); `workspaceRoutes.spec.ts:67` and `gallery/undo.spec.ts:137` test focus on a locator whose `evaluate` waits for the element itself to be drawn (safe); `shell.spec.ts:194/214/228/245` press a fixed count over the static shell and assert the target focused right after (fail at the cause; not this risk). `tabTo` callers fail at the cause by design.
- **Expected doc impact:** this journal; BL-2009 done.
- **Neighbours:** none (no mechanism).
- **Open questions:** none.

## Decisions
- **D1 (agent):** wait on the Tab stop itself, not on the busy flag or a row's text: it is the exact precondition of "Tab reaches the tree", and it holds only after the rows are drawn. Rejected: `not.toHaveAttribute('aria-busy')` (one step removed: the region could be idle with no row, e.g. an empty or failed read); a raised loop count (tabs still pass a tree not drawn).
- **D2 (agent):** the helper fails inside itself rather than the caller asserting after a loop: the old loop's silent end is what moved the failure 5 s and four keys away from its cause.

## Hand-off (PROCESS.md §3.4; ADR-0057)
- Checks that accept, tag or refuse: none in product code (test only). The tests' own checks: `openAccounts`' wait for the tree's one Tab stop (`tr.ft-line [tabindex="0"]`, exactly one), and `tabInto`, which throws "Tab did not reach …" when focus never enters the target.
- Base failure (must-fail, IMP-0128 n/a: frontend only, the checkout's own build): a spike spec (never committed; kept in the session scratchpad) holds the `accounts.list` answer back 2.5 s, as a loaded machine does. On chromium and webkit: the base path (no wait, the silent loop) FAILED both with the logged error (`Received string: "SettingsCtrl+,"`, webkit `"Settings⌘,"`) at the "Checking" assertion; the new path (wait, then `tabInto`) passed both; `tabInto` without the wait FAILED both at the Tab itself ("Tab did not reach locator('tr.ft-line') within 6 presses"), so the failure now names its cause.
- Repeats of `e2e/accounts.spec.ts` with the fix, chromium + chromium-kolkata + webkit, under the heavy gate: `--repeat-each=10` 60/60 passed, `--repeat-each=20` 120/120 passed (load 2.5 at start, free memory 80%; the flake's own sightings were 1-2 in 18 under higher load, so the spike, not the repeat count, is the proof of the mechanism).
- Self-mutation: not applicable (test only; no check guarding data).
- Population: the "tab until" family in `frontend/e2e/` (Brief, "Same pattern elsewhere"): 9 loops found, 2 shared the risk (both in `accounts.spec.ts`, both fixed), 7 do not, each with its reason.
