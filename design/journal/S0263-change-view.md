# S0263: ChangeView and a change's detail page (S-U2 U2-6; BL-0448, BL-0446's window half, BL-0460)

## Brief
- Goal: the person opens one change (from the Activity list, the band's Review, or an agent's link
  `/w/:ws/activity/:changeId`) and sees what it did: who, when, its status, why, the reconciled balances it broke in
  plain words, the net effect, its transactions grouped Added / Changed / Removed with old values struck through, and
  the file diff; marks it reviewed (⌥R) and goes to the next one not reviewed (⌥N) from that page.
  - **ChangeView** (`components/app/change/`): the broken-balance strip (one sentence per balance; the direction words
    from the server's per-balance `sense`, see Decisions), "Saved with N warnings accepted." with each recorded error
    (or the format-1 text), the net-effect pills (four, then "N more" / "Show fewer") with the sign key line or "No
    balance changes: only text, dates or tags changed.", and PageTabs "Transactions (N)" / "File diff (N files)". The
    table is the shared DataTable (row mode, ledger lines, groups), no sort (B.5: "ChangeView sorts within its groups
    or offers no sort"). Entries null: "This change does not list its transactions. See the file diff." and the diff
    tab opens; diff null: "This change was recorded before Finzytrack kept its diff."
  - **The detail page** (`features/activity/ChangeDetailPage.vue`): Back ("‹ Activity"; ⌘[ returns to the list with
    focus on the row it came from), the summary as title, the header card (Who with the "as claimed" note and "saved
    by", When, Status, Why in a quote with "The agent's own words.", the agent line "AI can make mistakes — review
    output carefully."), buttons Looks right (⌥R, only while not reviewed), Next not reviewed (⌥N), Show transactions,
    Copy link; then ChangeView; then "Files: …". **No Undo** here (U2-10): the page names no undo and promises none.
    States: loading, not found (generic text: BL-0446's `{max_changes, max_bytes}` details are not built), a record by
    a newer Finzytrack, a record that cannot be read, Cannot tell with D10's link "Check the ledger: show these
    transactions", Not saved with its code's reason.
  - **Show transactions** (`showTransactions.ts`, D5, D10): Transactions over the change's dates (earliest to latest
    transaction date) with the chip "From: change of <date>". The common-parent account filter needs a server answer
    (the window may not take account names apart, EP-23): stated, a backlog row.
  - **Show in Activity** (`useShowInActivity.ts`, D3): an Activity URL with the `entry` filter that answers exactly one
    change opens that change's page in place of the list; none says "No change in Activity wrote this transaction as it
    is now. It may be older than what Activity keeps, or written outside Finzytrack." (Lane A's ⌥H is lane A's.)
  - **The Activity list**: Enter (and the row menu's Open) opens the change's page; the row menu gains Copy link; a row
    with `newer` and no change is drawn "Recorded by a newer Finzytrack" with its time (BL-0446's window half).
  - **BL-0448**: the band's Review for one change opens that change's page.
  - **BL-0460**: a `first-page` list is not read again on a window refocus (the version tracker and the marks own its
    re-reads).
  - **Backend, read only**: `changes.get` answers its net effect in the server's order (`activity.ordered_effect`, as
    the list does: T7, D9) and each broken balance's `sense` (`held`, `owed`, `flow`, or null), so the window draws the
    plain words without naming account kinds (EP-23's lint, ADR-0024).
- Vertical design: `design/specs/verticals/S-U2-changes-activity.md` (picked 2026-12-06): B.7 row U2-6; Part A
  "ChangeView", "A change's detail page", "Show in Activity", "At 400 px", "Keyboard map", "Finance meaning"; mock-up
  boards 2, 3, 5 (and 6 for "Show transactions" and a change that moves no balance); B.2 item 2 as built in S0256;
  B.4 `components/app/change/`, `ChangeDetailPage.vue`, `useShowInActivity.ts`, `showTransactions.ts`; B.5 rows
  "ChangeView", "Change link"; Reviews D2, D3, D5, D9, D10. No new mock-up (ADR-0072 decision 4).
- Implements: ADR-0073 (the trail's record shown; findable), ADR-0024 (kinds from the backend), ADR-0035 (DataTable,
  PageTabs, groups), ADR-0018 (the change link; another workspace's link shows the workspace card), ADR-0023 (one date
  form, the numbers' grouping), ADR-0037 (reads by `readQuery`; marks invalidate the lists).
- Capabilities: CAP-AI-PROPOSALS (the UI half: a change shown; the proposal dialog is U2-8), CAP-ACT-REVIEWED
  (partial → built: Looks right and Next not reviewed on a change's page), CAP-ACT-SHOW-IN (planned → partial: the
  Activity half; ⌥H on a transaction row is lane A's), CAP-ACT-PAGE (Enter opens a change; stays partial for U2-10).
- Invariants touched: INV-09 (every ledger and caller text drawn as text: reason, summary, payee, diff lines),
  INV-12 (words, groups, ranges and the link in pure modules), INV-18 (axe both themes), INV-22 (status said as the
  server says it: "Cannot tell" never "Not saved"; no Undo promised), INV-33 (keyboard-only flow), INV-13 ("findable":
  the agent's link opens the change).
- Kind: product code (shipped). **Light** (read-only screens and a read's order; the one write is ⌥R's mark through
  S0257's `useMarkReviewed` with its outcome words unchanged, so no new outcome text). Risk class Medium / light lane.
- The two mechanism questions (IMP-0065): no new mechanism in the trail's family; the page reads `changes.get` and one
  `changes.list` page. BL-0460's fix narrows a refresh (S0252/S0255/S0257 family needed rounds): the cheapest option
  of its own row (turn focus refetch off for these lists), no new rule.
- Acceptance tests (new): unit `tests/unit/components/change/balanceWords.test.ts`, `changeEntries.test.ts`;
  `tests/unit/features/activity/changeDetail.test.ts` (ChangeView on the page; each state; ⌥R, ⌥N; not found, newer,
  unreadable, cannot tell with D10's link, not saved, format 1; Copy link; Enter from the list; Show in Activity's
  one, several and none; the newer row; files changed outside since); `tests/unit/app/queryClient.test.ts` (no refocus
  read of a `first-page` list); `tests/unit/app/activityAlerts.test.ts` and `tests/unit/features/activity/alerts.test.ts`
  (Review opens the one change); `tests/unit/domain/format.test.ts` (`magnitude`); backend
  `tests/changes/test_apply_operation.py` (the order and `sense`); e2e `e2e/gallery/changeDetail.spec.ts` (keyboard
  only in Chromium and WebKit: Enter from the list, Tab through the page, → to the diff, ⌥R, ⌘[ back to the row; ⌥N;
  axe light and dark; 400 px) and `e2e/gallery/activity.spec.ts`'s band test.
- Expected doc impact: the vertical design's B.4 "As built (S0263)" note; `capabilities.toml` rows above (regenerated
  `capabilities.md`); the contract and generated client (`sense`, the order); backlog rows for the stated limits;
  user docs at milestone end (light lane).
- Neighbours (IMP-0100):
  - after an internal error: `changes.get` fails → the page's error state with Try again, no toast
    (`errors: 'state'`; test "a failed read shows Try again"); the list read fails → Looks right and Next not reviewed
    are disabled with "Try again first: the list may be out of date." (test); a mark refused → S0257's error path.
  - stale or racing: a mark answered after the page left says nothing (S0257's rule, reused); ⌥R twice → one request
    (busy; test); a ledger version change re-reads `changes.get` and the list (both ledger queries; the list read is a
    plain read, not a paged one); a refocus no longer re-reads a `first-page` list (BL-0460 test); the band's Review
    with the list on another filter (opens the page by id).
  - keyboard only: ways in: Enter on a row, the menu's Open, the band's Review, a pasted link, Back/Forward, ⌥N from
    the page; Tab order Back, header buttons, tabs, table; ←/→ on the tabs; ⌥R/⌥N never while typing; ⌘[ back with
    focus on the row (e2e, both browsers). Shares: the DataTable's keys (⌥R/⌥N registered once, refused if a table or
    shell key, O4), the toasts, the live line, the router's return focus, the workspace card for another workspace's
    link (existing e2e `workspaceRoutes`).
  - what stays silent: no toast for a read error; no Undo or "undone" words; no sum, comparison or rounding of amounts
    (the strip's magnitude is the server's `off_by` written without its sign); no `UntrustedText` as HTML.
- Open questions: none (the design is approved; the gaps below are stated limits with backlog rows).

## Decisions
- **The direction words come from the server** (agent): Part A asks for the plain sentence from `account_kind`, and B.4
  places `balanceWords.ts` in the window "from `account_kind`". The window cannot name a kind: the `[EP-23]` lint bans
  root names in `src/` (ADR-0024; adding a frontend home would loosen a gate, the owner's). So `changes.get` answers
  each broken balance's `sense` (`held`: Assets and Equity, "has … more/less in this account"; `owed`: Liabilities,
  "says you owe … more/less"; `flow`: Income and Expenses, "the balance is … higher/lower"; null: no kind, the
  sentence ends at "off by"), computed in the backend's one kinds module (`app.domain.accounts`, by place in `KINDS`,
  no new root literal), and `balanceWords.ts` maps `sense` to words.
- **`changes.get`'s net effect in the server's order** (agent): the list orders its lines (S0251); the record kept the
  plan's order. The pills draw the server's order (T7), so `record_of` orders by `activity.ordered_effect` (broken
  accounts first, then kind, then name). An agent's answer gets the same order.

- **Weight** (agent; for the orchestrator to confirm): the plain balance words (D3) tell what a number means, the
  review budget's "a new finance meaning" row. They compute nothing (the server's `off_by`, drawn without its sign,
  and the server's `sense`); the words and their per-kind rule are the design reviewer's D3, accepted by the owner
  (2026-12-06: "All look good"). So the slice stays Light as assigned, with mutants seeded on the words and `sense`
  anyway (Hand-off); a finance red team is the orchestrator's call.
- **The merge** (step 0): next at 09787c11 (S0260 landed) merged with a merge commit; `design/backlog.md` the union of
  both sides' rows; the lane's activity fixtures and the gallery's activity server given the merged API's new fields
  (`newer` on each row and answer; the record's `diff`, `diff_truncated`, `acknowledged_errors`, `undoes`), since the
  merged types and decoder require them (typecheck and the band's test failed on the merged tree without them).
- **The merge was not pushed on its own** (agent): its push ran the full cargo date check (no upstream was set for the
  lane branch, so every crate was verified, about 14 minutes) and was refused at its end because this slice's edits
  had changed the working tree meanwhile (the gate's tree check, correct). The lane branch now tracks
  `origin/lane/shared-fe`, and the merge goes out with the hand-off push.
- **The diff wraps** (agent): Part A item 6 says long lines wrap and "only this panel scrolls sideways"; board 3 draws
  it unwrapped. Wrapping follows the text and makes the sideways scroll moot; the region stays a Tab stop for long
  diffs.
- **Undo is neither shown nor named** (orchestrator's note: one undo per change, S-W2): the page lists no Undo button
  and says nothing of redo; an undo's own page says "This change is an undo." with a link to the change it undid.
- **Looks right on the page needs the list** (agent): `changes.get` answers no review mark, so the page reads one
  unfiltered `changes.list` page of 1,000 (the trail keeps at most 1,000) for the mark, ⌥N's order and the outside
  rows. While that read fails, Looks right is shown waiting and a press says "Try again first: the list may be out of
  date." (as on the list).
- **"Not saved" names the code only** (agent; BL-0463): the window holds no registry texts and `changes.get` answers
  the code. Per IMP-0078 the cause is best effort: "Finzytrack’s reason code: LEDGER_EXTERNALLY_CHANGED.".
- **Not found** (agent; BL-0446): `CHANGE_NOT_FOUND`'s details are null, so the text names no number: "Activity keeps
  only the newest changes, up to a set size. Older changes are removed. The link may also be from another
  workspace." An id outside the change-id rule (`VALIDATION_FAILED`) shows the same card.
- **Show transactions gives the dates alone** (agent; BL-0462): the common parent needs a server answer (the window
  may not take an account name apart, EP-23).
- **Focus**: a change's page opened from outside it (the list, the band, a link) puts focus on its title, so ⌥R and
  ⌥N work at once; Back from it returns focus to the list's row (`useReturnFocus` gains a `focus` option, since a
  table row has no element id).
- **BL-0460** (agent): the row's cheapest option, "turn focus refetch off for `first-page` lists", as a default of the
  one QueryClient keyed on the query's `refresh` meta, so the band's and the page's list reads are covered too.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - `sense_of` (backend; a kind → its plain words' sense): `test_each_broken_balance_says_its_sense` (a liability told
    `held` fails), `test_every_kind_has_one_sense`.
  - `changes.get`'s order: `test_the_net_effect_is_answered_broken_first_then_by_kind_then_by_name` (the plan's order
    fails).
  - `plainWords`/`breakRest` (the direction and the rounded case): `balanceWords.test.ts` (each sense both ways; any
    of the three numbers null says "no longer matches").
  - `entryBlocks` (groups, no sort, old values): `changeEntries.test.ts` "groups Added, Changed, Removed and keeps the
    server order inside each (no sort)".
  - `detailStatus` (Cannot tell never "Not saved"; newer): `changeDetail.test.ts` "Cannot tell: never "Not saved"…",
    "a record by a newer Finzytrack…".
  - Looks right refused while the list cannot be read: "with the list unread, ⌥R sends nothing and says why"; one
    request for two presses: "⌥R marks the change (one request)…".
  - `onlyChange` (Show in Activity opens only one): "an entry filter that finds one change opens it; several stay
    listed; none says so".
  - the refocus rule: `queryClient.test.ts` "[BL-0460] …" (fails with focus refetch on, checked by hand).
  - the band's Review target: `activityAlerts.test.ts` "S0263 (BL-0448): one change: Review opens that change’s own
    page".

- Self-mutation (`scripts/mutants.py`, plans in the session scratchpad, each run a fresh copy of the tree; backend
  `tests/changes/test_apply_operation.py`, frontend vitest over the change, page, query-client and band tests with
  `node_modules` linked in): backend 4 tried, 4 killed (Equity told `owed`, no kind told `held`, broken accounts not
  first, `sense` dropped); frontend 11 tried, 11 killed (a liability's direction turned, the sign turned, the rounded
  case on `off_by` alone, "Cannot tell" said "Not saved", a group sorted by payee, old values dropped, refocus reading
  a first-page list, ⌥R sent while the list failed, Show in Activity opening the first of several, the band's Review
  always the list, the newer record not told). No survivor.
- Population: none claimed. The ways into a change's page were listed by behaviour (the brief's Neighbours: Enter and
  Open on the list, the band's Review, a link, ⌥N, Back/Forward), each with its test.

## Verifier

## Golden changes
- `backend/tests/changes/test_apply_operation.py` `test_get_answers_the_status_and_the_record_with_every_text_marked`:
  the net effect's first line is now the broken balance's account (`Liabilities:Card`), and the broken balance carries
  `sense: "owed"`: both are this slice's additions (T7's server order now on `changes.get`; D3's sense). The old
  expectation pinned the plan's order, which the pills must not show.
- `frontend/tests/unit/app/activityAlerts.test.ts` "gone after the change is marked reviewed on the page Review opens"
  and `e2e/gallery/activity.spec.ts`'s band test: Review for one change now opens its page (BL-0448), so ⌥R is pressed
  there; the S0257 expectation (Activity filtered) was the stated stand-in.

## Retro
