# S0252: the Activity page (S-U2 U2-5)

## Brief
- Goal: the Activity page at `/w/:ws/activity`: the sidebar item with ⌘7 and page search, the list of changes
  (`changes.list`) with the shared PeriodControl (default All) and the filters (account with sub-accounts, Who, Reviewed,
  "+ Filter: Breaks a reconciled balance", the entry chip from a link), the outside-change rows (Enter shows their files),
  the set-aside line, every state (loading, empty, filtered empty, stale, `TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED`
  with "Set aside damaged records…"), the two-line cards under a width, and the ledger-version refresh rule (only the
  first page, after a 1 s trailing pause). Also BL-0427 (card-mode row numbers one per block from 1), the page being the
  card layout's first user. Left out: Looks right, Mark all, ⌥N, the band and the bell (U2-7); the detail page and
  ChangeView (U2-6, so Enter on a change row opens nothing yet); Undo (U2-10); the ⋯ menu (every item of it is U2-6,
  U2-7 or U2-10).
- Vertical design: `design/specs/verticals/S-U2-changes-activity.md`: B.7 row U2-5; Part A "The Activity page",
  "Keyboard map", "At 400 px"; mock-up boards 1, 7, 8 (approved, "Approve (Recommended)", 2026-12-06); B.2 item 1,
  B.4 `features/activity/` and the refresh rule (T6), B.5 rows "Activity list" and "Set aside"; Reviews (PeriodControl
  presets as the shared control, default All).
- Implements: ADR-0073 (the trail; "Activity" as the way to review an agent's change after the fact), ADR-0018
  (workspace routes), ADR-0035 (DataTable, QueryState, ConfirmDialog), ADR-0037 (Vue Query, events invalidate),
  ADR-0023 (one date-and-time form), ADR-0024 (no root names in the window), ADR-0072 (one design pass).
- Capabilities: CAP-ACT-PAGE (new row, this slice).
- Invariants touched: INV-33 (keyboard-only flow, both browsers), INV-16 (the set-aside confirm opens on Cancel),
  INV-12 (logic out of components), INV-10 (bounded pages), INV-22 (no outcome said that is not known), INV-28
  (workspace-scoped reads), INV-23 (invented data only in fixtures), INV-18 (axe on every page of the flows).
- Kind: product code (shipped): a read-only screen; the one write it reaches is the existing stage operation
  `changes.set_aside_damaged`, called as built, its refusals in the registry's words (`TRAIL_SET_ASIDE_FAILED`,
  `TRAIL_UNREADABLE`) through the app's error path, and its success in the design's words ("Set aside 2 damaged
  changes.", Part A "States"; the count is the operation's own `moved`). No new outcome text is written here. Review row:
  Light, other product code.
- Risk class / lane: Medium / light.
- The two mechanism questions (IMP-0065): (1) which real setup needs the refresh rule: an agent saving many changes in
  a row (B.8: each list read scans the whole trail, 1.3-3.3 s at the bound); no policy can forbid an agent's burst. The
  set-aside button serves a damaged trail record, which S0240 made the list refuse (fail closed); the policy is the
  owner's (2026-12-05). (2) Fix-round history: the list and set-aside backend family needed 3 and 5 rounds (S0238,
  S0240), but this slice changes none of it; DataTable focus and virtualization needed two (S0198, S0207) and S0249
  one: this slice changes only its card-mode row numbers (BL-0427), a pure function.
- Acceptance tests (new or changed, each failing on the base 1facfe4f):
  - unit `tests/unit/features/activity/activityFilters.test.ts`: URL ↔ values round trip; the period's days turned into
    instants in the computer's zone, across a DST change (must-not-pass: a UTC day); Who's choices (You, AI Assistant,
    names newest first, a name equal to a fixed choice told apart, "More names are not listed…"); left-out names.
  - unit `tests/unit/features/activity/rows.test.ts`: Who text ("You", "AI Assistant", "Claude Desktop, saved by You",
    "You (an agent)"); status markers; outside row text; "+N more".
  - unit `tests/unit/app/ledgerVersions.test.ts`: a burst of newer versions gives one read of a first-page query, after
    1 s with no further change, of its first page only; other ledger queries are read at once (must-not-pass: one
    read per change of a burst; later pages read again).
  - unit `tests/unit/components/table/groups.test.ts`: card-mode row numbers (BL-0427).
  - component `tests/unit/features/activity/activityPage.test.ts`: every state against an invented server; the
    set-aside confirm (Cancel focused) and each outcome; the set-aside line; the outside row's Enter.
  - shell tests: `parts.test.ts`, `keymap.test.ts`, `workspaceRoutes.test.ts` (⌘7 opens Activity; page search finds it).
  - e2e: `e2e/activity.spec.ts` (real sidecar; Chromium and WebKit; keyboard only, INV-33: ⌘7, the bar by Tab, the
    period, the empty and filtered-empty states, back to the list) and `e2e/gallery/activity.spec.ts` (invented
    server: a filled list, outside row, set-aside line, damaged card with its confirm, unreadable, cards at 400 px).
- Expected doc impact: capability row CAP-ACT-PAGE; `design/specs/verticals/S-U2-changes-activity.md` "As built"
  notes; `frontend/CLAUDE.md` (refresh meta, FilterBar's `search`); user docs at milestone end (light lane).
- Neighbours (IMP-0100), Activity list (B.5):
  - after an internal error: a first read that fails → ErrorState (TRAIL_UNREADABLE, Try again) or the damaged card
    (component tests); a re-read that fails with rows on screen → the stale strip "Could not update the activity list."
    (component test); a next page that fails → "Could not load more." and no toast (the adapter's, existing tests);
    a set-aside that fails → the registry's toast and the list read again (component test).
  - stale or racing: a filter change while a page loads (the read key changes, Vue Query aborts the older read:
    existing pages tests); a burst of ledger versions → one first-page read after 1 s (unit); a version change while
    the page is not shown → the query trimmed to its first page and read when shown (unit); a set-aside pressed twice
    (the button waits for the first; component test); a workspace switch (keys carry `ws`, INV-28; existing).
  - keyboard only: ⌘7, the sidebar, page search ("act" finds Activity), Tab through the bar (period, account, Who,
    Reviewed, + Filter) to the table (one stop), ↑/↓, Enter on an outside row, `/` back to the bar, the error card's
    buttons, the confirm (focus on Cancel): e2e both browsers.
  - shares: PeriodControl and FilterBar (Transactions' gallery page keeps its text field: existing filters e2e),
    DataTable (cards, groups: existing table tests), the ledger version tracker (every other ledger query still read at
    once: unit), the shell keymap (⌘7 no longer free: keymap tests).
  - stays silent: no toast for a list read's error (state only); no read per change of a burst; no "Set aside" offered
    while the list reads.
- Dependencies added: none (Lucide `History` is in `@lucide/vue` 1.55.0).
- Open questions: none (the design answers them; deviations are Decisions below).
- Base: `1facfe4fdde724d0343cad81e76438eb820f9828`. Tests first: the new and changed unit tests run against the base's
  `frontend/` (a `git archive` copy with this slice's test files): 29 fail in 12 files (the three new feature files
  cannot load their modules; ledgerVersions 3, dates 7, groups 1, dataTable 1, the shell and switch tests 17 on ⌘7 and
  the nine pages); `pages.test.ts`'s change is a fixture's new field only. The e2e changes need the built page.

## Decisions
- **Outside rows in the table's columns** (agent): board 7 draws an outside row across the table on `muted`. The DataTable
  has no spanning row, and adding one touches its focus and virtualization family (two fix rounds before); so the row's
  words are in Status ("Outside change, no Undo", with an icon) and What (the sentence; its details on Enter), on the
  card background. Every element of the board is kept (owner's rule: restyle, never drop information); only the band
  of colour is not drawn. A spanning row can come with U2-6's ChangeView work if the owner wants the band.
- **"Showing X of Y" counts rows** (agent): the design says the count is of changes with outside rows left out, but
  `changes.list`'s `total` counts every row it selects, outside rows included, and the DataTable's line has no noun.
  Both numbers are rows, so the line stays true ("Showing 14 of 14" with 12 changes and 2 outside rows). A changes-only
  count needs a server field; not built (rare: outside rows show only with no filter but the period).
- **No "each with Undo" yet** (agent): the helper line and the empty state drop ", each with Undo" until Undo exists
  (U2-10), so the page never promises an action it does not offer: "Every change Finzytrack saved, newest first" and
  "No changes yet. Changes you or an agent save appear here." U2-10 restores the design's words.
- **"More names are not listed."** (agent): the design adds "Filter by period first.", but T10 (adopted) makes `clients`
  the whole trail's names, never narrowed by a filter, so choosing a period would list no other name: the advice would
  be false. The sentence is dropped.
- **A change that was not saved shows "Not saved" alone** (agent; finance meaning): `breaks_reconciled` is the plan's
  flag (what saving it would do). A change that was not saved broke nothing, so its row never says "Breaks balance".
  The server's `flagged` filter still selects it (its rule: the plan's flag); stated.
- **Who: a claimed name equal to a fixed choice** (agent; the S0251 verifier's note): "You" and "AI Assistant" from
  `clients` are offered as "You (an agent)" and "AI Assistant (an agent)", the Who column's words for such an agent
  (`partyName`), so no two choices read alike and each still selects its own (`client=` vs `kind=`). Stated limit: if the
  built-in assistant later claims the name "AI Assistant", the filter would still call it an agent; the assistant's lane
  decides its name.
- **Who's `kind=agent`** is not a choice (the design lists All, You, AI Assistant and names); a link with it is left out
  and named. U2-7's band link (`kind=agent&flagged=true`) adds it there.
- **The entry chip's label** (agent): Show in Activity (U2-6) will write `entry` and `entryLabel`; without a label the
  chip names the hash's first 8 digits ("Transaction: 1a2b3c4d…").
- **Enter on a change row opens nothing yet** (the detail page is U2-6); there is no ⋯ menu, since each of its items
  (Open, Looks right, Undo, Show transactions, Copy link) belongs to U2-6, U2-7 or U2-10. The selection stays (Space,
  ⌘A) for ⌘C, as the keyboard map says.
- **The set-aside outcome** (agent; the orchestrator's condition): the button calls `changes.set_aside_damaged` as
  built, after the design's ConfirmDialog (focus on Cancel). Its success says the design's words with the operation's own
  count ("Set aside 2 damaged changes."; "Set aside 1 damaged change."; with 0, "Set aside 0 damaged changes.", true: none
  was moved); a refusal is the registry's (`TRAIL_SET_ASIDE_FAILED`, `TRAIL_UNREADABLE`) through Vue Query's mutation
  error path, never words of ours; the list reads again either way. No new outcome text.
- **The refresh rule's home** (agent; B.4, T6): a query meta, `refresh: 'first-page'`, that the one version tracker
  honours, so the rule is one place for every costly list (U2-7's band can declare it) and no page reads the version
  itself. Stated limit: a list scrolled past its bound of held pages keeps its first held page (read from its cursor,
  restarted when stale), not the list's first page. The pause timer belongs to the tracker, not to a page, so a page
  left during the pause leaves its list trimmed and marked to read when next shown.
- **Card mode's net effect** (agent; board 3): the card shows the first pill and "+N more" counting the rest (the table
  shows two), by CSS on the same cell; ⌘C copies every line the row holds.
- **BL-0427** (S0249 verifier F1): `firstRowIndexes(…, cards)`: in card mode a card is one row and there is no header
  row, so cards are rows 1, 2, 3…, a group header counted where it is drawn.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - the URL readers (`activityFilters.ts`: a value that does not read is left out and named) → `activityFilters.test.ts`
    "a period that does not read is left out", "`agent` is not one of this page's choices", "a malformed one is left
    out", flagged `false` left out;
  - the period's days to instants → "must not pass: a UTC day" (`activityFilters.test.ts`, `dates.test.ts`), DST days;
  - `partyName` (only `kind: window` is "You") → `rows.test.ts` "must not pass: an agent that calls itself You";
  - `markers` (the "Breaks balance" tag) → "must not pass: a change that was not saved shown as breaking a balance";
  - `moreText` → "must not pass: leaving out the lines the server did not answer";
  - `whoChoices` (no two choices alike) → "must not pass: a name equal to a fixed choice drawn as that choice";
  - the error action (only `TRAIL_RECORDS_DAMAGED` offers "Set aside…") → `activityPage.test.ts` "TRAIL_UNREADABLE …
    never a toast" (no Set aside button);
  - the set-aside confirm (INV-16) → "asks first, focus on Cancel; Cancel sends nothing" (unit) and "Esc in the confirm
    sends nothing" (gallery e2e, both browsers);
  - the first-page refresh (`ledgerVersions.ts`) → "a burst of 20 new versions gives one read, of the first page, 1 s
    after the last" (must not pass: a read per version, later pages read again);
  - card-mode row numbers (BL-0427) → `groups.test.ts` and `dataTable.test.ts` "[BL-0427] …".
- Self-mutation: not required on this Light row (no check here guards ledger data, finance results, real-data privacy
  or product security; the set-aside write is the existing operation, unchanged). Run anyway by hand, in place with
  each file restored (`scripts/mutants.py`'s copy has no `node_modules`; the S0249 precedent), command `vitest run
  tests/unit/features tests/unit/app/ledgerVersions.test.ts tests/unit/domain/dates.test.ts
  tests/unit/components/table/groups.test.ts`, at load 3.3: 10 tried, 10 killed (`no-confirm`, `breaks-on-not-saved`,
  `agent-named-you`, `set-aside-on-every-error`, `first-page-read-at-once`, `no-trim`, `no-pause`, `who-dup-labels`,
  `utc-day`, `card-rows-by-lines`), 0 survived.
- Population: the states of Part A "States" (7: loading, empty, filtered empty, stale, `TRAIL_UNREADABLE`,
  `TRAIL_RECORDS_DAMAGED`, newer record) and the filters of "Filter bar" (6: period, account, Who, Reviewed, + Filter,
  entry): 6 states built and tested; "a record by a newer Finzytrack" waits for the record's format 2 (U2-1, BL-0429:
  the list answers no `newer` yet). All 6 filters built.
- Found on the way: in the e2e harness's frozen clock Vue runs only the first of its listeners on an event's path, so
  Reka's menu keys (↓ between the Who choices) do nothing there; the real app is not affected (the clock runs). The
  Who flow lets the clock run from the run's instant, as the gallery's table tests already do (`table.spec.ts`).
- Shared parts changed (Neighbours' "shares"): FilterBar (`search`, `fields`; Transactions' gallery page keeps its text
  field: `e2e/gallery/filters.spec.ts` green in both browsers), DataTable (BL-0427; while no rows are drawn the table is
  as wide as its region, so an empty or loading region never scrolls sideways with nothing focusable in it: axe's
  `scrollable-region-focusable` on the Activity page's empty state), QueryState and ErrorState (`errorAction`), the
  paging adapter (`answers`, `refresh`), the version tracker (the cause of an invalidation).

## Verifier
- Round 1, head e4f0a1db6b4bf67d36e6d574775edc766e49e616: PASS WITH FINDINGS, no High, no false write outcome. Attacks:
  the refresh rule under scrolling and failed re-reads (unit repros), Who spoofing by claimed names, copy counts with
  outside rows, a trail damaged with rows on screen, day boundaries (Berlin DST both ways, Kolkata, Santiago: correct),
  axe in the dark theme on every state (pass), ↓ in the Who and Reviewed menus with a running clock in Chromium and
  WebKit (works; no keyboard defect), mutants on the refresh rule. Rulings: every Decision above accepted (outside rows
  in the columns, no "each with Undo", "Filter by period first." dropped, "Not saved" alone, "(an agent)" in principle
  with F3's bypass, `kind=agent`, Enter and ⋯ left to later slices, the entry chip, the set-aside outcome, the card's
  "+N more", BL-0427). Light row: no fix round.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | e | A next page read during the pause brings the newer generation, the adapter's mixed-generation re-read then reads every held page at once and the list is skipped as the bringer: 4 reads after one change and a scroll where B.4 allows 2. BL-0440. |
| F2 | Medium | b | `readFirstPages`' cut stamps the cut time as `dataUpdatedAt`, so a later stale strip names a read time later than the read. BL-0440 (fix: keep `updatedAt: query.state.dataUpdatedAt`). |
| F3 | Medium | e | Claimed names are compared exactly while the browser collapses whitespace ("AI  Assistant"), and a name with ", saved by You" reads as a window save. BL-0441, due before U2-11. |
| F4 | Low | b | ⌘C on an outside row toasts "Copied 1 change."; with outside rows selected the count includes them. BL-0442. |
| F5 | Low | e | A trail damaged while rows are on screen shows the stale strip with the registry's message but no "Set aside damaged records…", and Try again fails each time. BL-0442. |
| F6 | Low | c | No test pinned leaving out the query that brought the news (mutants "keep the latest bringer" and "never skip" survived). Fixed, tests only: `ledgerVersions.test.ts` "the list that brought the only news of the pause is not read again" and "the list is read when another query brought a later news of the same pause"; both mutants now killed. |
| F7 | Low | d | "Showing N of M changes" counting changes (an owner-accepted overflow item) needs a server count beside `total`. BL-0442 (the backend half goes to `next`). |
| F8 | Low | c/d | The e2e header claimed `/` was tested, and the flows reached controls with `locator.focus()`. Fixed, tests only: `tabTo` (`e2e/keys.ts`) reaches Month to date, Clear filters, Who, Reviewed, "Set aside damaged records…" and Try again by Tab; menu choices by ↓; the header now says `/` is the gallery flow's (it needs rows; `e2e/gallery/activity.spec.ts` presses it). |
| F9 | Low | e | The "Review mark unreadable" help is screen-reader only, so sighted users never see it. BL-0442. |

## Retro
- Build 300 min, fix 30 min, 1 verifier round, findings 0H/3M/6L. Cheaper gate: a Neighbours entry for "a next page read during the pause" under stale or racing would have found F1 before hand-off. Process checks: tests-fail-on-base 0 catch / 0 false positive; pre-push mid-slice 0 catch / 0 false positive.
