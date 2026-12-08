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
- Round 1, head 6c670106cbf1ab379cb28a16639488141ad9b7ab: PASS WITH FINDINGS (the merge clean; never-HTML holds;
  1,000 entries virtualized; keyboard and axe fine). Decisions accepted except "one list page of 1,000" (V2) and
  CAP-AI-PROPOSALS' row (D1). Finance red team, same head: correct for Assets, Liabilities (a card in credit, an INR
  loan), Expenses (refunds) and accounts with no kind; EP-23 and formatting clean; F1-F3 below.
- The owner decided the D3 wording (2026-12-07, in session):
  - Q "…The design (D3) treats Equity like Assets ('has 60 more'). But Beancount records equity with a minus sign, so
    the sentence comes out backwards… How should Equity read?" → "Neutral words (Cheapest, Recommended)", offered as:
    "Equity uses the neutral wording Income and Expenses already use: 'the balance is 60.00 higher/lower than the
    statement', which is literally true either way. One-line mapping change. Recommended: Equity assertions are rare,
    and the neutral sentence can't mislead."
  - Q "Two smaller wording fixes from the same review. (1) The key under the amount pills… On a salary pill (Income
    -3,000.00) that key implies income went down when you earned 3,000. (2) The plain sentence names no currency…
    Apply both fixes?" → "Both (Cheapest, Cleanest, Recommended)", offered as: "The key gains 'On income, - means you
    earned more.' and the sentence names the unit ('you owe 100.35 EUR more'). Small, clearer for a non-expert, no new
    mechanism."

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 (finance) | High | b | Equity was `held` ("has … less" for an opening balance that grew from −5,000 to −5,060). `sense_of` gives Equity `flow` (the owner's pick); tested by Beancount's sign rule per kind, not by the mapping: `test_each_kinds_words_point_the_right_way_for_its_normal_side`. |
| F2 (finance) | Medium | d | The key implied a salary went down. It gains "On income, − means you earned more." (the owner's pick); `changeDetail.test.ts` checks the line. |
| F3 (finance) | Low | d | The plain sentence named no unit; it now does ("you owe 100.35 EUR more"); `balanceWords.test.ts`. |
| V1 | Medium | a | A change not saved, or that cannot be told, stated a broken balance as a fact about the ledger now. Not saved: no strip; Cannot tell: "If this change was saved, it breaks a reconciled balance." with the facts and no "now" sentence (ChangeView's `outcome`); tests "V1", "V1b". |
| V2 | Medium | a | A change missing from the page's one list read (the trail can hold more than 1,000 rows) read as reviewed. `changes.get` answers the change's own `reviewed` by the list's rule (`activity.reviewed_from`; the trail's `read` tells one marker as the scan does), and ⌥N says "No other change among the newest ones needs a review. Open Activity for older changes." when the read holds only the newest; tests "V2" (both), the adapter's three `read` tests, `test_get_answers_the_changes_review_mark_by_the_lists_rule`. |
| V3 | Low | a | ⌥R sent a mark where no Looks right was offered (a newer record). The key acts only when the button is offered (a readable record not known reviewed); tests "V3" (both). |
| V4 | Low | a | An entry filter with a period said "No change in Activity wrote this transaction". The period now counts as a filter there, and that state offers Clear filters; tests "V4" (both). |
| V6 | Low | a | ⌥N before the list answered said "No other change needs a review.". It now says "Still reading the activity list. Try again in a moment."; test "V6". |
| V7 | Low | e | A failed first-page read is not read again on refocus either: BL-0466. |
| T1 | Low | c | Missing tests added: reason and payee as markup drawn as text and 1,000 entries virtualized, the ⋯ menu's Show transactions and Copy link, ‹ Activity by a click (`changeDetail.test.ts` "fix round 1: the missing tests"); "a sort inside a group" is `changeEntries.test.ts`' first test; the diff tab at 400 px is now in `e2e/gallery/changeDetail.spec.ts`' 400 px flow. |
| D1 | Low | d | CAP-AI-PROPOSALS was left `planned` with a run-on note: now `partial`, the note's separator fixed. |

- Fix round 1, the full run at e15edb57: the 400 px flow's new File diff step found axe's `heading-order` (the file's
  path was an `h3` under the page's `h1`); the path is an `h2` now. One unit test failed once in that run (load 7.7,
  its name not kept by the run's filtered output); the suite passed whole on the two reruns after it. Named here as a
  first sighting with no name (IMP-0095); a second sighting is a fault.
- Fix round 1, self-mutation on the changed checks (IMP-0096; plans in the session scratchpad): backend 6 tried, 5
  killed, 1 survived (`marker-not-passed-to-status`: no test held the status's marker); test added
  `test_the_status_carries_the_changes_review_marker_on_every_path`, and the mutant is then killed. Frontend 10 tried,
  9 killed, 1 survived (`not-saved-strip-shown`: the V1 test checked only the saved title); its assertions now refuse
  any broken-balance words on a change not saved, and the mutant is then killed.

- Round 2, head 0202cf24: FAIL (R2-F1, R2-F2 Medium; R2-F3 Low). Fix round 2 fixes all three; nothing else changed.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| R2-F1 | Medium | a | `changes.get` answered "not reviewed" where it could not tell: (i) the activity folder could not be opened (`TrailRead`'s `reviewed` defaulted to False); (ii) a window save whose pending record is damaged (who saved it not read, no marker). Both review facts now default to "cannot tell" (fails closed): `TrailRead.reviewed`, `ChangeStatus.marker` and the new `ChangeStatus.window` default to None; the adapter says False only where it proves no marker (no folder, a name outside the rules); `_status_of` tells `window` from the pending record only (a newer record False, the list's rule; unreadable or absent None); `reviewed_from` says False only when both facts are known False. The gallery's unreadable record answers null. Tests: `test_trail_marks.py` "a folder that cannot be opened…", "no activity folder…", "a read built without its marker…"; `test_applies.py` "whether the window saved it is told only by a record read" (every status path) and the set-aside path's facts; `test_apply_operation.py` "…whose record is not read answers reviewed only where it can tell" (replaces the test that did not tell an absent record from an unreadable one) and "a status built without its review facts cannot tell"; `changeDetail.test.ts` the unreadable record reads "Review mark unreadable". |
| R2-F2 | Medium | a | A `changes.get` read started before ⌥R and answered after it brought back "Not reviewed". The page now compares a mark with when the read on screen started (ActivityPage's `shownReadStart` rule), not when it arrived. Test: `changeDetail.test.ts` "fix round 2 (verifier R2-F2)…" (the verifier's R2-1). |
| R2-F3 | Low | d | Part A item 1's examples and the Finance meaning section name the unit ("60.00 EUR less", "100.35 EUR more"). The owner's quoted answers stay verbatim. |

- Fix round 2, a consequence stated: a change with no pending record (queued, or ended before its record was
  written) now answers `reviewed: null`, since who saved it cannot be read; its page shows "Review mark unreadable"
  beside its status. Before, it read "Not reviewed", which was a guess. No contract shape changed (the field was
  already nullable); only the field's description.
- Fix round 2, self-mutation on the changed checks (plans in the session scratchpad, `s0263-r2/`): backend 9 tried,
  8 killed, 1 survived (`trailread-default-false`: no production read leaves the marker to the default, so it reached
  no answer; pinned anyway by "a read built without its marker cannot tell it", then killed); frontend 4 tried,
  4 killed (the mark against the read's arrival, the read's start taken as its arrival, the start never stamped, the
  gallery's unreadable record not reviewed).

- Landing (Light row: no fresh round after fix round 2; PROCESS.md §3 review budget): verifier head of the last round
  0202cf24; fix round 2 fb6df4dc, its full local gates green (journal above); the slice's gallery specs
  (`changeDetail.spec.ts`, `activity.spec.ts`) 56 passed in gallery-chromium and gallery-webkit at fb6df4dc (load 2,
  free memory 67%).

## Golden changes
- `backend/tests/changes/test_apply_operation.py` `test_get_answers_the_status_and_the_record_with_every_text_marked`:
  the net effect's first line is now the broken balance's account (`Liabilities:Card`), and the broken balance carries
  `sense: "owed"`: both are this slice's additions (T7's server order now on `changes.get`; D3's sense). The old
  expectation pinned the plan's order, which the pills must not show.
- `frontend/tests/unit/app/activityAlerts.test.ts` "gone after the change is marked reviewed on the page Review opens"
  and `e2e/gallery/activity.spec.ts`'s band test: Review for one change now opens its page (BL-0448), so ⌥R is pressed
  there; the S0257 expectation (Activity filtered) was the stated stand-in.
- Fix round 2 (R2-F1): `backend/tests/changes/test_apply_operation.py`
  `test_get_of_a_change_with_no_record_answers_no_contents` expects `reviewed: null` (was False: no record tells who
  saved it); the trail adapter's read tests (`test_trail_files.py`, `test_trail_windows.py`,
  `test_trail_windows_fake.py`) name the marker their reads prove (False) now that the read's default is None.

## Retro

- Rounds: verifier 2 (round 1 PASS WITH FINDINGS, round 2 FAIL on two regressions of fix round 1), finance red team 1;
  fix rounds 2 (round 2 about 40 agent minutes; round 1's minutes not recorded, its report was not delivered). Findings
  H/M/L: 1/5/8 (H: F1, Equity's words; M: V1, V2, F2, R2-F1, R2-F2; L: V3, V4, V6, V7, T1, D1, F3, R2-F3). Cheaper
  gate: fix round 1 moved the page's review mark onto `changes.get` without re-listing that read's Neighbours; "after
  an internal error" (a folder that cannot be opened, a damaged record) and "stale or racing" (a read in flight across
  ⌥R) would have named R2-F1 and R2-F2 before round 2. Process checks: pre-push mid-slice 0 catch / 0 false positive;
  check_invariants, check_capabilities, check_generated 0 / 0 (fix round 2's runs on a committed tree).
