# S0257: Looks right, Mark all reviewed, ⌥N, the band and the bell (S-U2 U2-7; BL-0443)

## Brief
- Goal: the person can mark agent changes reviewed from the Activity page and is told, in the band and the bell, when
  an agent's saved change broke a reconciled balance and is not yet reviewed.
  - **⌥R "Looks right"** (and the same item in the row's ⋯ menu) marks the focused change reviewed through
    `changes.mark_reviewed` by ids (`{change_ids: [id]}`); the pill goes, focus stays. Refused while the list is stale
    ("Try again first: the list may be out of date.").
  - **"Mark all reviewed (N)"** in the filter bar while Reviewed is "Not reviewed" and the list has rows: one call with
    the list's own filters, `through` = the newest change on screen when pressed, `skip_flagged: true`. Its toast tells
    the answer `{marked, not_marked, left_flagged}` exactly: "Marked 35 changes as reviewed." / "2 that broke a
    reconciled balance were left: review each one." / "1 could not be marked." (the cause worded generically: S0254
    verifier F4, B.5).
  - **⌥N** moves focus to the next loaded change that is not reviewed (wrapping), or says there is none among the
    loaded rows.
  - **The band and the bell** (board 1): for agent changes that are saved, broke a reconciled balance and are not
    reviewed: one band line with Review and no Dismiss, one bell entry per change; nothing from a failed read; gone
    after a mark.
  - **BL-0443:** each held page keeps its own read time; the version tracker's cut keeps page 0's.
- Vertical design: `design/specs/verticals/S-U2-changes-activity.md` (picked 2026-12-06): B.7 row U2-7; Part A "The
  Activity page" (Actions: ⌥R, Mark all, ⌥N, the ⋯ menu; States: stale), "The band and the bell", "Keyboard map"; D1,
  D2; B.2 item 3 and its "As built (S0254, after its fix round 2)" note; B.4 `useActivityAlerts.ts`; B.5 rows "Mark
  reviewed" and "Band and bell"; the mock-up boards 1, 7, 8. No new mock-up (ADR-0072 decision 4).
- Implements: ADR-0073 decision 3 (the reconciled-balance flag reaches the person before agents may apply; U2-11
  depends on this slice, T3), ADR-0037 (a mark invalidates the activity reads itself; one version tracker), ADR-0035
  (DataTable keys and ⋯ menu, toasts, notice band), ADR-0067 (accounting advises: the band warns, never blocks).
- Capabilities: CAP-ACT-REVIEWED (partial → built: the buttons, keys and toasts), CAP-ACT-PAGE (stays partial: U2-6,
  U2-10), CAP-NOTIFY-SERVER and CAP-NOTIFY-PANEL (a new notice source; unchanged rows).
- Invariants touched: INV-22 (every mark outcome says exactly what the server answered; never "marked" for a change
  not marked), INV-13 ("findable": Mark all never marks a flagged change not yet reviewed, D2), INV-33 (⌥R, ⌥N, the
  menu item, Mark all and the band's Review by keyboard), INV-18 (axe on the band and the button, both themes), INV-12
  (outcome words and selection rules in pure modules), INV-09 (claimed names and account names drawn as text), INV-10
  (the band reads one bounded page), INV-28 (the band per workspace).
- Kind: product code (shipped). **Weight per part** (PROCESS.md §3 review budget; the orchestrator's assignment):
  - the mark outcomes (⌥R's and Mark all's toasts, the "could not be marked" texts, the request each press sends):
    **Full**, "a new outcome text for a write" (verifier + data-safety red team; mutants). Risk class **High**.
  - the band and the bell, ⌥N, the ⋯ menu's frame, BL-0443: **Light** (read-only screen parts; verifier, one round).
    Risk class Medium.
- Risk class / lane: High (the outcome texts) / full; the rest light, as above.
- The bytes it protects (write path, PROCESS.md §3 step 2): none of its own: the write is `changes.mark_reviewed`'s
  (S0254: the markers only). What this slice keeps truthful is the outcome told to the person (a false "Marked N" hides
  an agent change from "Not reviewed": class (a)), and which changes a press may mark (never one the person did not
  see, never a flagged one by Mark all).
- The two mechanism questions (IMP-0065): (1) the real setup is every agent connected to Finzytrack (U2-11 lets them
  apply); a policy cannot forbid reviewing them. The band serves the owner's rule that a broken reconciled balance by an
  agent is told before agents may apply (ADR-0073 decision 3, owner: "Yes, this is okay."). (2) History: the toasts
  family needed three rounds (S0198), the notice band two (S0207), forms two (S0200); `changes.mark_reviewed` itself
  needed two fix rounds (S0254). So this slice adds no new toast mechanism and no new band mechanism: it calls
  `showToast` and the notices store as built, with one new band option (no Dismiss), and the outcome words are one pure
  function with a table test per answer shape.
- Acceptance tests (each new or changed one fails on the base edc0be49):
  - unit `tests/unit/features/activity/review.test.ts`: the outcome words for every answer shape (one change: marked,
    not marked, neither (trimmed); Mark all: marked only, with left, with not marked, all three, none marked, singular
    and plural); must-not-pass: "Marked" said for a count the server did not answer; a left or not-marked count
    dropped; the old cause "its review mark cannot be read"; the Mark all body: the list's own filters, `through` the
    newest change row (never an outside row), `skip_flagged: true`; ⌥N's choice (next after the active, wrapping, a
    row marked here counts as reviewed, outside rows skipped, none).
  - unit `tests/unit/features/activity/alerts.test.ts`: the band and bell lines: shown only for kind agent, flagged,
    not reviewed and saved (must-not-pass: a window change, a reviewed one, a not-saved one, a "Cannot tell" one); one
    change with its broken balances in words (signed off-by, the commodity, "no longer matches the statement" when the
    server has no number); two or more counted; nothing from a failed read.
  - component `tests/unit/features/activity/activityPage.test.ts` (new describe "Looks right and Mark all"): ⌥R sends
    one ids body for the active change, the pill goes and focus stays; ⌥R refused while stale (no request, the text);
    the menu's Looks right; Mark all hidden unless Not reviewed, its count, its one body with `through` and
    `skip_flagged`, its toast, the list read again; must-not-pass: Mark all while the rows on screen are another
    filter's (placeholder) or stale; ⌥N.
  - component `tests/unit/features/activity/activityAlerts.test.ts`: the composable over the invented server: band
    and bell from the list, Review's target, gone after a mark, nothing after a failed read, one bell entry per change
    (never a repeat that marks it unread again).
  - unit `tests/unit/app/noticeBand.test.ts`: a notice with `dismissible: false` has no Dismiss; others keep it.
  - unit `tests/unit/app/ledgerVersions.test.ts` and `tests/unit/api/pages.test.ts`: BL-0443: a cut list whose re-read
    fails names its first page's read time, not its last page's (the S0255 verifier's repro).
  - unit DataTable `activateBlock`: focus moves to the named loaded block; an unknown id moves nothing.
  - e2e `e2e/gallery/activity.spec.ts` (Chromium and WebKit): keyboard only: ⌥N to a not-reviewed row, ⌥R marks it
    (pill gone, focus on the row), Mark all by Tab with its toast; the band with Review by Tab and no Dismiss; axe in
    both themes on the band and the button.
- Expected doc impact: the design's B.4 and Part A "As built" notes (the band's Review target until U2-6, the keyboard
  map's Tab order, the generic cause, ⌥N's wrap), `frontend/CLAUDE.md` (the band's `dismissible`), the capability row
  CAP-ACT-REVIEWED (built), backlog rows BL-0443 (done), BL-0444 (the owner's pick recorded, row stays open), new rows
  for what is found; generated docs none (no contract change).
- Neighbours (IMP-0100):
  - **Mark one (⌥R, the menu item).** Ways in: ⌥R with focus on a row (Chromium Ctrl/Alt and WebKit ⌥ by `code`);
    the menu by `.`, Shift+F10, right-click, the ⋯; a second ⌥R while the first is in flight (refused: one in flight);
    ⌥R on an outside row (nothing to mark: no request), on a reviewed row (no request), on a "Cannot tell" or
    "Review mark unreadable" row (allowed); a row removed while marking (the answer still told; focus by the table's own
    rule); a workspace switch while marking (the page is unmounted; its toast still tells the answer, which is the
    workspace it was sent to). Shares: the toasts (`showToast` as built), the error path (a refusal's registry words:
    `CHANGE_NOT_FOUND`, `TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED`), the list's query (invalidated after), the band's
    query (invalidated after). Silent: no toast on success (the pill goes; a polite live line says "Marked as
    reviewed."); no request from a stale list; no "Marked" for an answer that marked nothing. Tests: activityPage
    component tests; e2e keyboard flow both browsers.
  - **Mark all.** Ways in: the button by Tab or pointer; a second press while one is in flight (disabled, busy); a
    filter change while the new first page reads (placeholder: disabled); a stale list (disabled); a change that
    arrives after the press (never marked: `through`); a flagged change (left, counted); the list emptied by the mark
    (the button leaves: focus to the heading, never lost). Shares: the same toast and invalidation; the filters' input
    (`filters.input`, the very object the list read). Silent: never marks a flagged change not yet reviewed
    (`skip_flagged: true`, test); hidden with the "Breaks a reconciled balance" filter on (it would mark nothing).
  - **⌥N.** Ways in: ⌥N with focus in the table; rows not loaded (only loaded rows are searched: stated, with the
    text); a list re-read meanwhile. Shares: DataTable's active block (`activateBlock`). Silent: no request.
  - **The band and the bell.** Ways in: the app's open (the shell mounts it per workspace, keyed), a ledger version
    (the band's read waits for the 1 s pause like the list: `refresh: 'first-page'` meta), a mark (invalidated at
    once), a switch (unmounted: withdrawn; the bell is cleared by the shell as today). Shares: the notices store's
    ranks and cap (a data notice), the bell's history (one entry per change id, never re-notified), Review's route.
    Silent: nothing from a failed or stale read (the band withdrawn on an error); nothing for window, assistant,
    not-saved or "Cannot tell" changes; no Dismiss. Tests: alerts unit tests, activityAlerts component test, gallery
    e2e both browsers (focus on Review by Tab).
  - **BL-0443.** Ways in: a cut after a version change; a cut while a next page reads (S0255's wait). Shares: the
    paging adapter's held pages (a new field). Silent: nothing else reads it.
- Dependencies added: none.
- Open questions: none for the owner. Decisions below (the band's Review target before U2-6; the Tab order).
- Base: `edc0be499710c691e18a1864e38391c27ef2214e`.

## Decisions
- **The cause of "not marked" is never named** (agent; S0254 verifier F4, B.5, IMP-0078): "Could not mark this change
  as reviewed." with "Try again." for one change; "N could not be marked. Try again." in Mark all's toast. The design's
  "its review mark cannot be read" is replaced in Part A.
- **A successful ⌥R shows no toast** (agent): the pill going is what the person sees (the design: "the pill goes; focus
  stays"); a polite live line says "Marked as reviewed." for screen readers. A toast per ⌥R in a ⌥N ⌥R run would stack.
  Failures and the "no longer in Activity" case do toast.
- **After one change is marked, the list on screen is not read again** (agent; withdrawn in fix round 2, below): a re-read of a first-page list cuts it
  to its first page (S0252's rule), which would drop the person's scrolled rows and move focus. The page instead shows
  the change reviewed from the mark's answer until a list read *started after* that answer says otherwise
  (`reviewedOf`; a read that started before the answer and ended after it does not count, so the pill never comes back
  from a read that did not see the mark). Only the server's `marked` puts a change there. Rejected: patching the query
  cache (a second writer of server data); invalidating the whole list (one full-trail scan per held page).
- **After Mark all, the list on screen is cut to its first page and read again** (agent; withdrawn in fix round 2: after Mark all every list on screen is read again in place, all its held pages, once running reads are cancelled; `readFirstPageAgain` stays the version tracker's only): the version tracker's cut,
  moved to the API layer as `readFirstPageAgain` so the feature can call it (features may not import `app/`); the
  tracker uses it unchanged.
- **Mark all sits at the end of the filter bar, before the table in Tab order** (agent; deviation from the keyboard
  map's "the bar, the table, Mark all"): Part A and board 1 put it "in the bar"; a button drawn there but reached after
  the table would surprise, since the DOM order is the Tab order. The keyboard map's row is amended.
- **Mark all is hidden with the "Breaks a reconciled balance" filter on** (agent): with `skip_flagged` it would leave
  every listed change and mark none.
- **Mark all is disabled while the rows on screen are another filter's** (agent): `through` comes from the rows shown
  and the filters from the new input; the paging adapter now says `placeholder`.
- **N in "Mark all reviewed (N)" is the list's `total`** (agent): the changes the filter selects (no outside rows under
  a filter). It includes the flagged ones Mark all will leave; the toast says how many were left.
- **⌥N is also a ⋯ menu item, "Next not reviewed"** (agent; INV-33's "every key has a visible button or a menu item"):
  the list page has no button for it. An outside row's menu offers "Show the files" (Enter's action) so no menu is
  empty. Undo, Open, Show transactions and Copy link stay out (U2-6, U2-10).
- **⌥N searches the loaded rows only, wrapping; never the active row itself** (agent): "No other loaded change needs a
  review." when there is none (rows not loaded are not searched; the words say "loaded").
- **The band counts saved changes only** (agent): the server's `flagged` filter takes the plan's flag, which a change
  that was not saved also carries (S0252 decided such a row shows "Not saved" alone). "An agent's change broke a
  reconciled balance" would be false for it. "Cannot tell" is left out too (the band's claim would be unknown); the
  list still shows it. The server half is BL-0447 (reachable once agents may apply, U2-11).
- **The band's one-change line reads the change's record** (`changes.get`, agent): the list holds only the count of
  broken balances. When that read fails, the line says who and when only (the list's read succeeded, so that part is
  not stale); when the list's read fails, nothing is shown.
- **Review opens Activity filtered** (`?flagged=true&reviewed=false`) for one change as for several (agent): the
  change's own page is U2-6's (BL-0448). The Who filter cannot say "agents" (S0252), so assistant changes that broke a
  balance and are not reviewed are listed there too.
- **The bell: one entry per change per open, never notified again** (agent): `notify` of an id it holds marks it
  unread again, so a re-read must not repeat it. "Marked read on open" is the panel's existing rule (a press marks an
  entry read); nothing new.
- **The band's read waits for the version tracker's pause** (agent; B.4 T6): it declares `refresh: 'first-page'` (a
  plain query: the tracker reads it again after the pause, never at each version).
- **BL-0444's pick recorded** (owner, 2026-12-07, in session, answering the orchestrator's question on the Who rule:
  "Agent icon on every agent (Recommended)", offered as: "Drop the look-alike rule. Every agent's name gets the same
  small agent icon, which screen readers announce as "agent". "You" and "AI Assistant" can only come from Finzytrack
  itself, never from a name. The words stay as approved; only the icon is new. Complete, and simpler code."): written on
  BL-0444's row, which stays open; this slice does not extend the fold.

- **Privacy scan workaround** (PROCESS.md §8: one line per false positive): `alerts.test.ts` named invented accounts
  `Liabilities:Card` and `Assets:Bank:…` on a line with a date and time, which the scan's account-number rule reads as
  a 10-digit number beside an account word; the test's invented accounts are now `Liabilities:Shop` and
  `Assets:Cash:…`.
- **For the next integration (BL-0446, next's S0256)** (orchestrator, 2026-12-07): next's S0256 adds `newer` rows (records
  of a newer Finzytrack) to `changes.list`; this lane is built on edc0be49 without it. Open question for the merge:
  whether Mark all's `through` selection and `left_flagged` include newer-format changes, and whether ⌥R, ⌥N and the
  band must skip a `newer` row (it has no summary and no review mark this build can read). Not decided here.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Tests first: on the base edc0be49 (a scratch copy of the base tree with the new and changed test files) 3 new files
  fail to load (`review.test.ts`, `alerts.test.ts`, `activityAlerts.test.ts`: their modules do not exist) and 19 new
  tests fail in the others: `activityPage.test.ts` 12 (every ⌥R, ⌥N, menu and Mark all test), `noticeBand.test.ts` 2,
  `keys.test.ts` 1, `pages.test.ts` 1, `ledgerVersions.test.ts` 1 (BL-0443: the S0255 verifier's repro),
  `dataTable.test.ts` 1. No test is tagged `@regression-guard`.
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - one change's outcome (`markOneOutcome`: "Marked" only for the server's `marked`) → `review.test.ts` "neither count
    … never "Marked"", "not marked: an error toast with a generic cause"; `activityPage.test.ts` "a mark that could
    not be made says so, and the pill stays";
  - Mark all's outcome (`markAllOutcome`: each count told, none merged) → `review.test.ts` the table of nine answers
    and "must not pass: the old, inexact cause"; `activityPage.test.ts` "changes that could not be marked are counted
    apart";
  - Mark all's body (`markAllBody`: the filters only, `through` the newest change, `skip_flagged: true`) →
    `review.test.ts` "must not pass: a field the operation refuses …, or an outside row as through";
    `activityPage.test.ts` "one press: the list’s filters, through the newest change on screen, skip_flagged";
  - no mark from a stale list (⌥R, the menu, Mark all) → `activityPage.test.ts` "must not pass: ⌥R from a stale list
    sends a mark", "must not pass: a press while the list is stale sends a mark";
  - no Mark all from another filter's rows (`placeholder`) → "must not pass: a press while the rows on screen are
    another filter’s";
  - one mark in flight → "must not pass: a second ⌥R while the first mark runs sends a second mark";
  - Mark all hidden with the flagged filter → "shown only while Reviewed is "Not reviewed" (never with the
    broken-balance filter)";
  - the page's own "reviewed" (`shownReviewed`: only the server's `marked`, only until a read started after it) →
    `review.test.ts` "a change marked here since the list was read counts as reviewed; a newer read wins again";
  - the band's changes (`flaggedAgentChanges`) → `alerts.test.ts` "must not pass: window, assistant, reviewed, not
    saved, cannot tell, saving, unflagged, unchecked, outside rows";
  - nothing from a failed read → `activityAlerts.test.ts` "must not pass: a line from a failed read";
  - no Dismiss (`dismissible: false`, the store's `dismiss`) → `noticeBand.test.ts` "must not pass: dismiss() takes a
    notice that has no Dismiss away", `activityAlerts.test.ts` "Review and no Dismiss";
  - one bell entry per change → `activityAlerts.test.ts` "one entry per change, kept as read across reads";
  - the cut's read time (BL-0443) → `ledgerVersions.test.ts` "[BL-0443] a cut list whose read fails names its first
    page’s read time".
- Self-mutation (the Full part: the mark outcomes and what a press may mark; run on the Light parts too):
  `scripts/mutants.py` with the plan in the session scratchpad (each run a fresh copy of the tree, the frontend's
  `node_modules` linked in; vitest over the activity, alerts, notice band and version tracker tests), at load 10.7:
  21 tried, 20 killed, 1 survived: `bell-notify-again` (the bell's once-per-change guard removed) survived because the
  test's re-read answered the same data, so the view was not drawn again. The test now has another tab mark a change
  between the reads; the mutant, applied by hand and the file restored, is then killed (1 failed of 7).
- Population: every way a mark is sent from the window, found by behaviour (callers of `changes.mark_reviewed` in
  `frontend/src`: `useMarkReviewed.ts` only; its callers `markOne` from ⌥R and the menu, `markAll` from the button):
  3 ways in, 3 tested. Every outcome text of a mark: `review.ts` `markOneOutcome` (3 shapes) and `markAllOutcome` (9
  shapes in the table), all tested.

- E2E: the gallery's `activity` and `notices` specs, Chromium and WebKit: 64 passed. The full run first had 39
  failures, all in `boot`, `driveNotices`, `switch` and `switcher` specs: their own boot and switch answers open a
  fixture workspace the run's sidecar does not know, and the shell's new Activity alerts read `changes.list` there (a
  404 the harness counts). `e2e/loadErrors.ts` `noLoadErrors` now serves an empty list too; those four files then
  passed (108).
- Gates at the hand-off commit 848d6afc: meta-tests 1155 OK; invariants, capabilities and generated green; frontend
  typecheck, lint, format, knip green; unit 108 files, 2150 passed (6 expected fail); full e2e 604 passed, 21 skipped,
  1 failed: `e2e/shell.spec.ts:103` in `chromium-kolkata` only (an `accounts.list` read of the Activity page aborted:
  `net::ERR_ABORTED`), at load 5.3.
- **That flaky test: second sighting, fixed** (PROCESS.md §9, IMP-0095). First sighting: next's S0258 (CI chromium on
  edc0be49, the same `accounts.list … net::ERR_ABORTED`); this run is the second, so it is a fault. Root cause: the
  flow's `activityRead` (`e2e/keys.ts`, S0252) waited for each read's *response*, which Playwright gives when the
  status and headers arrive; the flow then pressed ⌘8 while the body could still be streaming, and leaving the page
  ends its account field's query, which aborts the fetch. A diagnostic run that logged every `/ops/` request by step
  (30 runs, not committed) showed the Activity page's two reads only on the first visit (`changes.list`,
  `accounts.list`), none on the back-and-forward visits, so the abort is that first visit's `accounts.list`. The product
  is right to end a read whose page left (the next visit reads it again); the test now waits for each request to
  **finish** (`requestfinished`), and its list match excludes the shell's Activity-alerts read (`kind=agent`), which
  could otherwise satisfy it since this slice. Proof: 90 runs (30 each in chromium, chromium-kolkata and webkit, load
  rising to 16 during the run): 90 passed; `shell` and `workspaceRoutes` specs: 36 passed. Stated limit: the race is
  rare (30 runs on the old helper also passed), so the runs show the fix holds, not that the old one failed; the
  cause rests on Playwright's documented `response` timing.
- Stated limits: ⌥N searches the loaded rows only; "Mark all reviewed (N)" counts the changes the filter selects,
  the flagged ones it will leave included (the toast says how many were left); when the held pages no longer start at
  the list's top (scrolled past the bound of held pages), `through` is the newest *held* change, so newer ones the
  person scrolled away from are not marked (the toast counts what was marked); the band's Review opens the filtered
  list, not the change (BL-0448); Mark all's "broke a reconciled balance" counts what the server's `left_flagged`
  counts (BL-0447, unreachable until agents may apply).

## Verifier and data-safety red team, round 1 (head 4f146b1d19a91466560ccc1a8a49b47212e0e0e3)
- Verifier: PASS WITH FINDINGS (2 Medium, 3 Low); every decision accepted, Mark all's place in the bar and the e2e
  helper's fix included. Data-safety red team: PASS WITH FINDINGS, no High (2 Medium, 3 Low): no false "Marked", the
  counts always the server's, no flagged, placeholder or newer change marked, two presses within one task send one
  mark. Fix round 1 (Full row: a fresh round follows).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V-F1 | Medium | a | A change marked by ⌥R read "Not reviewed" again after a filter round trip or a return to the page (the cached list). A list a mark changed is now cut and marked stale when it leaves the screen, so it reads its first page when next shown, and cached rows count as read when stored; tests V1, V2 in `activityPage.test.ts`. |
| V-F2 | Medium | e | Enter on Mark all dropped focus to the page (native `disabled`), and the emptied list never reached the heading. The button is `aria-disabled` while blocked; e2e "focus stays on Mark all …" and "the list emptied by Mark all: focus on the page’s heading", both browsers, and unit F2. |
| V-F3 | Low | b | N kept the old count after ⌥R on the "Not reviewed" list. N now subtracts the changes marked here since the read; test V3. |
| V-F4 | Low | c | Mark all's body test now carries `entry` and `flagged` (`review.test.ts`); the verifier's drop-`entry` mutant fails it (checked on the round's mutant run, below). |
| V-F5 | Low | d | CAP-ACT-REVIEWED stays partial and now names what remains: Looks right and Next not reviewed on a change's page (U2-6). |
| RT-F1 | Medium | e | After Mark all answered, the button was enabled again while the list was being read again, so a second press marked from stale rows. Mark all and ⌥R stay blocked until that read ends; test A3. |
| RT-F2 | Medium | a-adjacent | A mark answered after its page left (a workspace switch) still toasted. The answer then says nothing (the server's marks stand and the list shows them); test A4. Decision: dropped whenever the page left, not only at a switch, since a page in another workspace's place cannot say which workspace the counts were about. |
| RT-F3 | Low | e | ⌥R or Looks right while Mark all runs did nothing silently. The live line now says "Still marking. Try again in a moment."; test A7. |
| RT-F4 | Low | d | `through` is the first held change once the top pages are dropped: written as a stated limit in the design (B.4) and here. |
| RT-F5 | Low | d | A filter changed while Mark all runs: its toast counts the filter it was sent with. Stated limit (design B.4). |

- Fix round 1, self-mutation on the changed checks (IMP-0096; `scripts/mutants.py`, plan in the session scratchpad,
  load 7.5): 9 tried, 6 killed, 3 survived:
  - `cached-rows-newest-start` (cached rows timed by the last read's start): V1 passed since the list read again
    before the check. Test added: "V1, while the list shown again is being read …"; the mutant, applied by hand, now
    fails it.
  - `busy-press-sends` (the page's busy check removed): equivalent, since `markAll` refuses a press while busy itself.
  - `leave-reads-now` (the left list invalidated with a read): equivalent, since a list off screen has no observer and
    Vue Query reads only active queries.
  The verifier's drop-`entry` mutant (V-F4), applied by hand: fails the new `review.test.ts` test.
- Fix round 1 runs (load 2.7 to 7.5): frontend unit 108 files, 2160 passed (6 expected fail); full e2e 609 passed,
  21 skipped, 0 failed.
- Tests first for the round: on 4f146b1d the new and changed tests in `activityPage.test.ts` fail (9); the ⌥R
  "reads nothing again while shown" test and the `entry`/`flagged` body test pass there and are tagged
  `@regression-guard`. The two e2e focus tests reproduce the verifier's V5 (focus on the page's body).

## Verifier, round 2 (head f8fd1ac79b0c45cbcbfa392d92db0c8d1ce5da9e)
- Fresh round: no High; F1 Medium (a), F2 Medium (a), F3 Low (a), F4 Low (c). The verifier accepted RT-F2's decision
  (no toast after leaving) once F1 is fixed. A second fix round on one mechanism needed the owner's options note
  (ADR-0068 D6). The owner's answer, 2026-12-07, in session: "Small fix round (Recommended)", offered as: "Simplify
  rather than patch. After any mark, every Activity list of the workspace and the band are marked out of date: the
  one on screen reads again at once, cancelling an older read; the others read when next shown. The after-leaving
  guard only silences the toast. A third finding (marks made before you left can look unreviewed briefly while the
  list re-reads) becomes a stated limit. Then one fresh verifier round. About 1-1.5 h."

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R2-F1 | Medium | a | The after-leaving guard skipped the reads too, and the leave-time cut ran with no marks, so nothing was read again until a ledger change. Now every `changes.list` read of the workspace is out of date after any mark answer, whether or not the page is there; only the toast and the live line are guarded. The leave-time cut and its watchers are gone. Tests R1, R1b, R1c. |
| R2-F2 | Medium | a | Mark all's cut joined an older list read that then put back rows read before the mark. The reads on screen now restart (`cancelRefetch: true`). Test R2. |
| R2-F3 | Low | a | After leaving and coming back, a change marked before can read "Not reviewed" while the list reads again, or under the stale strip if that read fails. Stated limit, as the owner accepted (design B.4). |
| R2-F4 | Low | c | The stale press's toast text is now asserted ("must not pass: a press while the list is stale sends a mark"); the verifier's M1 is killed. |

- ⌥R now reads the list on screen again at once (the owner's rule), so the round-1 decision "the list on screen is
  not read again after ⌥R" is withdrawn: the person's scrolled rows are read again in place (every held page, no
  cut), and the pill goes at once from the page's own record of the mark meanwhile.
- Self-mutation on the changed lines (IMP-0096; load 7.8): 5 tried, 5 killed (`join-older-read`,
  `nothing-read-after-leaving`, `shown-not-read-now`, `no-block-after-mark-all`, `M1-stale-press-silent`).
- Fix round 2 runs (load 6.0 to 7.8): frontend unit 108 files, 2164 passed (6 expected fail); full e2e 609 passed,
  21 skipped, 0 failed.
- Tests first: on f8fd1ac7, 5 fail (R1, R1b, R1c, R2, "after ⌥R the list on screen reads again at once, once"); the
  rewritten V1 and V2 tests and the F4 assertion pass there (`@regression-guard` on V1 and V2).

## Verifier, round 3 (head e8abea69785e904a4ec2e38d4371dbe106808653)
- Fresh round: no High; F1 Medium (a), F2 Medium (e), F3 Low (d), and a question Q1. The owner's answer, 2026-12-07,
  in session: "One last small fix (Recommended)", offered as: "⌥R stops re-reading the list on screen: the pill just
  goes and focus stays, as the design says. Every list of the workspace is still marked out of date (read when next
  shown), and any read already running is first cancelled, which closes (2). Mark all keeps its re-read. Less
  behaviour than now. One fresh verifier round, about 1-1.5 h; anything further becomes a stated limit, no more
  rounds."

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R3-F1 | Medium | a | ⌥R during a new filter's first read joined that read (Vue Query cancels a running read only when the query has data), whose rows from before the mark then stayed cached as fresh. After a mark answer every `changes.list` read still running is now cancelled first, then all are out of date; a list cancelled while on screen reads again. Tests P, P2. |
| R3-F2 | Medium | e | On a "Not reviewed" list ⌥R read the list again, the marked row left, focus moved on and ⌥N skipped every other change. ⌥R no longer reads the paged list on screen: the pill goes, the row and focus stay. Tests F (unit) and "on "Not reviewed", a ⌥R ⌥N run visits every change in order" (e2e, both engines). |
| R3-F3 | Low | d | The design's B.4 note and the R2-F3 limit reworded to what is built now. |
| R3-Q1 | — | — | The band's first read at the app's open could be joined in the same way. The band's read is cancelled and read again after every mark answer; test Q1 in `activityAlerts.test.ts`. |

- Self-mutation on the changed lines (IMP-0096; load 5.7): 5 tried, 4 killed (`no-cancel`, `band-not-read-again`,
  `one-reads-shown-list`, `one-reads-like-mark-all`), 1 survived: `cancelled-not-read-again` (a list cancelled while on
  screen not read again): P passed because the round trip read the list anyway. P now also checks that the new
  filter's rows are shown after the mark; the mutant, applied by hand and the file restored, fails it.
- Fix round 3 runs (load 2.4 to 8.9): frontend unit 108 files, 2168 passed (6 expected fail); full e2e 609 passed,
  21 skipped, 2 failed: the new ⌥R ⌥N e2e in both engines, its own race (a marked assistant change shows "Review mark
  unreadable", never "Not reviewed", so the wait passed before the mark answered and the next ⌥R met "Still
  marking."). The test now waits for the server's mark; the gallery's `activity` spec then passed (46, both engines).
  The verifier's V3-N repro shows the skip on e8abea69.
- Tests first: on e8abea69, 5 fail (P, P2, F, Q1, "after ⌥R the list on screen is not read again (focus stays) …").

## Verifier, round 4 (head e83d297de698358042e599b9510710cb67009df9)
- The owner's last round: PASS WITH FINDINGS, no High; R3-F1, R3-F2 and Q1 closed in behaviour. Per the owner's terms
  ("anything further becomes a stated limit, no more rounds"), the findings below are stated limits, tests or docs.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R4-F1 | Low | e | ⌥R answered while a scroll's next-page read runs cancels it and the list reads again in place; on "Not reviewed" the marked row leaves and focus moves. Stated limit (design B.4). |
| R4-F2 | Low | c | The new ⌥R ⌥N e2e passed on e8abea69 too (the base's re-read had not answered when it checked). It now waits past the reads and asserts the marked row is still listed; with e8abea69's `useMarkReviewed.ts` it fails in both engines (file restored). |
| R4-F3 | Low | c | Q1b adopted in `activityAlerts.test.ts`; with the band never read again (mutant, applied by hand, file restored) it fails. |
| R4-F4 | Low | e | After ⌥R the list on screen is out of date, so a window refocus reads every held page again. Stated limit (design B.4) and BL-0460 (consumer U2-6). |
| R4-F5 | Low | d | `useMarkReviewed.ts`'s header and the Decision on `readFirstPageAgain` after Mark all corrected. |

- Full e2e at e83d297d (the verifier's run): one failure outside the slice, `gallery-webkit
  e2e/gallery/returnFocus.spec.ts:111` ("request failed: …inter-latin-wght-normal.woff2 cancelled", a font request
  on reload); rerun alone 7 of 7 passed. First sighting (PROCESS.md §9, IMP-0095), at the verifier's load (not
  given in its report; the orchestrator's runs kept the load rule, 1-minute load below 12).
- Landing runs: listed with the landing commit's gates in the report.

## Retro
- Build about 6 h (the session crossed a machine reboot and long waits for the load rule), fix about 4 h, 4 verifier
  rounds and 1 data-safety red team run; findings: round 1 verifier 0H/2M/3L and red team 0H/2M/3L; round 2 0H/2M/2L;
  round 3 0H/2M/1L and a question; round 4 0H/0M/5L. Three fix rounds, the second and third on the owner's options
  notes: "Small fix round (Recommended)" and "One last small fix (Recommended)" (both quoted above). Cheaper gate: a
  Neighbours entry for every read the mark's answer could meet (a running read with no data, one with data, one off
  screen, the band's first read) under "stale or racing" would have named the join (R3-F1) and the cache rules (V-F1,
  R2-F1) before the first round, and the design's "focus stays" read as a test on the "Not reviewed" list (R3-F2).
  Process checks: tests-fail-on-base 0 catch / 0 false positive; privacy scan 0 catch / 1 false positive (an invented
  `Liabilities:Card` beside a date-time, worked around); pre-push mid-slice 0 catch / 0 false positive; check_invariants,
  check_capabilities, check_generated 0 / 0; retired terms (in the landing push's meta-tests) 1 catch / 0 false positive (round
  labels written "R4-F…" in the backlog and the design, where `R4` is a retired name; reworded).
- For the owner: the Activity marks needed three fix rounds on one mechanism (cache and read rules around a mark); the
  limits left are in the design's B.4 note, with BL-0460 for the refocus cost.
