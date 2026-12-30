# S0255: Activity page follow-ups (BL-0440, BL-0441, BL-0442's window parts)

## Brief
- Goal: close the S0252 verifier's findings on the Activity page that the window can close alone.
  - **BL-0440 F1**: a first-page list (S-U2 B.4, T6) reads at most its first page once per pause, whatever the person
    does during the pause. Today a next page read during the pause brings the newer generation, the paging adapter's
    mixed-generation watcher reads every held page again at once (no pause, no cut), and the tracker then leaves the
    list out as the bringer of the news: 4 reads after one change and one scroll where B.4 allows 2. And when the
    pause ends while a next page is being read, the cut's read joins that read, so no first page is read and the next
    page's answer puts the cut pages back.
  - **BL-0440 F2**: the cut keeps the time the pages were read, so a stale strip after a failed re-read names the
    real read time, not the cut's.
  - **BL-0441 F3**: an agent's claimed name never reads as the window's or the built-in assistant's words, by eye or by
    screen reader, in any place a claimed name is drawn.
  - **BL-0442 F4**: ⌘C counts outside rows as outside changes, never as changes. **F5**: a trail damaged while rows are
    on screen offers "Set aside damaged records…" in the stale strip. **F9**: the "Review mark unreadable" help is
    visible text, not screen-reader only. F7 stays in the row (its backend half goes to `next`; the window follows).
- Vertical design: `design/specs/verticals/S-U2-changes-activity.md`: Part A "Words used on these screens" (Who: "You"
  comes only from the window), "The Activity page" table (Reviewed's help), "States"; B.4 (the refresh rule, T6);
  B.5 rows "Activity list" and "Set aside". No new screen and no mock-up (ADR-0072 decision 4: a small batch inside an
  approved design).
- Implements: ADR-0037 (events invalidate; one version tracker), ADR-0035 (DataTable, QueryState), ADR-0073 (the
  trail; claimed names "as claimed").
- Capabilities: CAP-ACT-PAGE (stays partial; U2-6, U2-7, U2-10 add the rest).
- Invariants touched: INV-10 (bounded reads: the pause's one read), INV-22 (the copy toast and the stale time say
  exactly what is true), INV-12 (logic in pure modules), INV-33 (keyboard-only: the strip's new button by Tab),
  INV-18 (axe on the changed states), INV-09 (claimed names drawn as text only).
- Kind: product code (shipped): a read-only screen and shared UI parts; the set-aside it reaches from the strip is the
  existing operation, called as S0252 built it (same confirm, same outcome text). Review row: Light, other product code.
- Risk class / lane: Medium / light. Batch (IMP-0072): four rows' worth of findings of one lane (WS-UI) and one kind
  (read-only screen fixes); no loosening.
- The two mechanism questions (IMP-0065): (1) the refresh rule serves an agent saving many changes in a row while the
  person scrolls Activity (B.8: each list read scans the whole trail, 1.3-3.3 s at the bound); a policy cannot forbid
  scrolling. The claimed-name rule serves any agent connected to Finzytrack (its name is free ASCII text up to 100
  characters, `claimed_client`); a policy cannot forbid a name without refusing agents. (2) Fix-round history: the
  version tracker (S0206: one fix round, then a fresh round), the paging adapter (S0226: one fix round), the first-page
  rule (S0252: none), DataTable copy (S0223, S0233: none past round 1). QueryState's stale strip needed three rounds in
  S0203, for its safe sentence (`DATA_SAFE`); this slice adds a button beside it and leaves the sentence's rule as it
  is, so that mechanism is not in the batch.
- Acceptance tests (new or changed; each fails on the base e5435a10):
  - unit `tests/unit/app/ledgerVersions.test.ts`: the pause ends while a next page is read → the first page is read
    after it, alone (R1); a cut list whose re-read fails keeps its read time (R2); a list whose held pages are all of
    the newest generation is not read; one with an older page is, whoever brought the news (the F6 pair, rewritten on
    the fact rather than the bringer).
  - unit `tests/unit/api/pages.test.ts`: a first-page list with pages of two generations is not read again by the
    adapter (the tracker's pause owns it); a list without the meta still is; no end is asked for while the shown
    pages' re-read has failed (added during the slice, Decisions).
  - component `tests/unit/features/activity/refreshScroll.test.ts` (the verifier's `scroll.test.ts`): one change and
    one scroll during the pause give 2 list reads, the second of the first page alone.
  - unit `tests/unit/features/activity/rows.test.ts` and `activityFilters.test.ts`: W1-W3, and a table of hostile names
    (white space, case, punctuation, look-alike letters, ", saved by You", non-ASCII) where no Who text and no Who
    choice reads as a fixed party's.
  - unit `tests/unit/components/table/copy.test.ts`: per-block nouns ("Copied 1 outside change.", "Copied 12 changes
    and 2 outside changes.", the partial form).
  - component `activityPage.test.ts`: C1, C2 (⌘C counts), S1 (the strip's "Set aside damaged records…", its confirm and
    outcome), F9 (the help is visible text), the Who text of a hostile name in the cell, the card and the Who menu
    trigger.
  - component `queryState.test.ts`: the strip offers the page's action for a stale error that has one, and not for one
    that has none.
  - e2e `e2e/gallery/activity.spec.ts` (Chromium and WebKit): the strip's action reached by Tab with axe; the help
    visible; a hostile name's "(an agent)" visible in the Who trigger (not cut).
- Expected doc impact: the design's "As built" notes (B.4 refresh rule as built; Who rule; Reviewed help);
  `frontend/CLAUDE.md` if it names the bringer rule; backlog rows BL-0440, BL-0441, BL-0442 (F7 note); capability row
  text unchanged unless it names the rule.
- Neighbours (IMP-0100):
  - The refresh rule. After an internal error: the cut's re-read fails → the stale strip with the read time (R2). Stale
    or racing: a next page read during the pause (scroll test); the pause ends while a next page reads (R1); the pause
    ends while a Try again reads all held pages (waits, then judges by the pages' generations; unit); a newer version
    while the tracker waits for the list to go idle (the newer pause wins, no extra read; unit); a list off screen
    (existing test); a new open (existing test); a burst (existing test). Shares: the paging adapter's mixed watcher
    (lists without the meta keep it: pages tests), the tracker's `Invalidate` callback (versions tests unchanged).
    Silent: no read per version, no read of a list whose pages are all current.
  - The claimed-name rule. Every place a claimed name is drawn, by behaviour (`ChangeParty.client`, `clients`): the Who
    cell (table rows), the card's meta line (the same cell), ⌘C's Who column (`whoText`), the Who menu's choices, the
    Who trigger's words and its accessible name. Toasts: none draws a claimed name today (the set-aside toast names a
    count); later screens (U2-6 detail, U2-7 band) use `partyName`. Keyboard only: the Who menu by ↓ (existing e2e).
  - The strip's action. Every way in: Tab to it, Enter or Space, a press while a set-aside runs (busy, no second
    request), the list read again after (S0252's `onSettled`). Silent: no action for an error without one (the
    unreadable trail).
  - The copy count. Every way in: ⌘C on one row, ⌘A then ⌘C, a selection over unloaded rows. Shares: every other
    DataTable page keeps its one noun (existing copy tests).
- Dependencies added: none.
- Open questions: none (the choices are UI detail inside the design; Decisions below).
- Base: `e5435a1022010a7b83346d35c1ed4fa15116010c`.

## Decisions
- **The refresh rule judges a list by its pages** (agent; BL-0440 F1): at the pause's end a first-page list whose every
  held page was read in the newest generation is current and left alone; any other is cut and read. This replaces
  S0252's "leave out the query that brought every news of the pause", which could not tell a first-page read (current)
  from a next-page read (the first page still old). The tracker now hands `Invalidate` the newer generation's number
  (`api/versions.ts`, a fourth argument; callers that ignore it are unchanged).
- **A list reading at the pause's end is waited for, not joined or cancelled** (agent; R1): joining let the next page's
  answer put the cut pages back; cancelling would throw away the person's scroll. The wait is one cache subscription
  that ends with the read (or the query's removal), and a newer pause or open makes it do nothing (its turn has passed).
- **The adapter leaves a first-page list's two generations to the tracker** (agent): reading every held page at once is
  what the rule avoids. Rows of two generations can stay on screen up to the 1 s pause; the list's cursors are keyset
  and a stale one restarts with its rows deduplicated (S0226), so no row shows twice; the footer's generation is null
  meanwhile, as before.
- **The cut keeps the query's read time** (BL-0440 F2): `setQueryData(…, { updatedAt: query.state.dataUpdatedAt })`,
  the S0252 verifier's direction. Only partly true (S0255 verifier F1): that is the time of the last page read, not
  the kept first page's; BL-0443.
- **Who: "(an agent)" after any claimed name that holds a fixed party's words** (agent; BL-0441): compared on a fold of
  what a reader may take (case, white space and punctuation gone, 0 as o, 1/l/|/! as i) and by "contains", not
  "equals", so "Claude Desktop, saved by You" and "AI  Assistant" are both followed by "(an agent)" and "saved by You"
  never ends a claimed name, for the eye and for a screen reader alike. A false match only adds "(an agent)" to an
  agent's name, which is true. Rejected: quoting every claimed name in “ ” (a name cannot hold them, so the eye is
  safe, but screen readers do not speak quotes by default, so "Claude Desktop, saved by You" would still be heard as the
  window's save); a fixed prefix such as "Agent: …" on every agent (safe, but it changes the design's approved Who
  words for every row, where the fold changes them only for hostile names). A character outside printable ASCII (which
  the server never sends) is drawn as U+FFFD and marks the name, so a direction mark cannot reorder the words.
- **The Who button no longer cuts its words with an ellipsis** (agent): a long claimed name's "(an agent)" comes last,
  so truncation would hide it; the button wraps instead (the owner's rule: never drop an information element). Only
  Who and Reviewed use ChoiceFilter.
- **⌘C's count by kind** (agent; F4): DataTable takes an optional `nounOf`; Activity names outside rows "outside
  change(s)": "Copied 12 changes and 2 outside changes."; a selection over rows not loaded says "… of 30 selected rows
  (only the loaded rows)." since the table's `total` counts rows, not changes (F7 stays open for that count).
- **The stale strip offers the page's step** (agent; F5): QueryState's `errorAction` is asked for the stale error too
  and drawn first in the strip, with the same busy rule as ErrorState's button; the damaged message's next step
  ("Set aside the damaged change records, then show the list again.") is now actionable where it is shown.
- **The review mark's help is a visible line under the pill** (agent; F9), in the table and in the card.
- **No end is asked for while the shown pages' re-read has failed** (agent; found by the new e2e): after the pause's cut,
  the table's view sits at the end and asks for the next page; with the trail damaged that page failed too, and its
  "Could not load more." replaced the stale strip and its "Set aside damaged records…" (the adapter shows an end's
  failure instead of the read's). The paging adapter now asks for no end while the read of what is shown has failed;
  Try again in the strip comes first, then the ends work again (`pages.test.ts` "[BL-0442] must not pass: a next page
  asked while the shown pages' re-read has failed"). This touches every paged list (Transactions too); before, an end
  read from a stale page's cursor could also mix generations.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Tests first: on the base e5435a10 the new and changed unit tests gave 38 failures in 8 files (R1, R2, the next-page
  bringer, the scroll test, W1-W3 and the hostile-name table, C1, C2, the copy kinds, S1, the strip's step, F9, the Who
  cell, card and button); the adapter's "no end while the re-read failed" test was written during the slice and failed
  before its fix (5 reads where 4 were expected). Tests that held on the base are tagged `@regression-guard` with their
  reason (the wait's two Neighbours, the F6 test rewritten on the pages' generation, the must-pass companions).
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - `currentAt` (a first-page list left alone only when every held page is of the newest generation) →
    `ledgerVersions.test.ts` "[BL-0440] must not pass: a list that brought the news by a next page is left out";
  - the wait for a list that is reading (`judge`) → "R1: the pause ends while a next page is read"; its turn →
    "a newer version while the list is waited for";
  - the cut's read time → "R2: a cut list whose read fails says when it was read";
  - the adapter's mixed re-read skipped for `first-page` → `pages.test.ts` "[BL-0440] a first-page list with pages of
    two generations is not read again here" and `refreshScroll.test.ts` (2 reads, the second the first page);
  - the adapter's ends refused while the read failed → `pages.test.ts` "[BL-0442] must not pass: a next page asked
    while the shown pages' re-read has failed";
  - `claimedName` (the fold, "contains", non-ASCII) → `rows.test.ts` "[BL-0441] must not pass: …" (W1, W2, 19 hostile
    names in three positions), `activityFilters.test.ts` W3, `activityPage.test.ts` "[BL-0441] F3 …" (Who column, menu,
    button, card);
  - the Who button never cut → `activityPage.test.ts` "the chosen name on the Who button, whole" and the gallery e2e
    at 400 and 360 px;
  - `copyPlan`'s `nounOf` → `copy.test.ts` "[BL-0442] blocks of two kinds", `activityPage.test.ts` C1, C2;
  - the strip's step (only for an error the page names one for) → `queryState.test.ts` "[BL-0442] S0255 …" and
    `activityPage.test.ts` S1 with its must-pass companion; the help's visibility → F9 tests (unit and e2e).
- Self-mutation: not required on this Light row; run anyway on the Who rule (security-flavoured) and the refresh rule,
  in place with each file restored (the S0249/S0252 precedent: `scripts/mutants.py`'s copy has no `node_modules`),
  command `vitest run` over the touched test files. At load 10.6 and 8.5: 17 tried, 17 killed
  (`who-equals-not-contains`, `who-no-confusables`, `who-printable-ok`, `who-no-replace`, `who-menu-raw`,
  `who-trigger-truncate`, `refresh-skip-any-current-page`, `refresh-join-running`, `refresh-no-turn`,
  `refresh-cut-stamps-now`, `adapter-rereads-first-page`, `adapter-ends-while-failed`, `copy-one-noun`,
  `copy-kind-ignored`, `strip-no-action`, `strip-busy-ignored`, `help-sr-only`), 0 survived.
- Population: every place a claimed name is drawn, found by behaviour (who reads `ChangeParty.client` or `clients` in
  `frontend/src`: `rows.ts` `partyName`/`whoText`, `activityFilters.ts` `whoChoices`, and their drawers `columns.ts`
  (the Who cell, which the card reuses, and ⌘C's copy text) and `ChoiceFilter.vue` (menu items and the button)): 5
  places in, 5 tested; toasts that draw a claimed name: 0 (grep of `showToast` in `features/`: one, the set-aside count).
  Every first-page list: 1 (`refresh: 'first-page'` in `src`: the Activity page).
- Gallery e2e (Chromium and WebKit, at load 4.4): `activity`, `paged`, `states`, `filters`, `table`, `cards`: 202
  passed. Stated limits: a claimed name that holds another agent's name ("Claude Desktop, saved by Budget Helper")
  reads as two agents (names are as claimed; neither is the window); rows of two generations may show for up to the 1 s
  pause on a first-page list (no row twice: keyset cursors and the restart's dedup).

## Verifier (round 1, head 1d56832c927c2ac09b7e53607ea6db24b718137a)
- Round 1, head 1d56832c927c2ac09b7e53607ea6db24b718137a: PASS WITH FINDINGS, no High. Attacks: the read time after a
  cut, hostile claimed names (ASCII look-alikes and harmless names), the adapter's end guard on paged Transactions, the
  strip's step busy and by keyboard, axe in the dark theme on the strip's step, mutants on the new guards. Its runs:
  unit 2092 passed; Playwright 56 passed (gallery activity and paged, real-sidecar activity, both browsers). Rulings:
  decisions 1-3, 5, 7-9 accepted (5: no regression on paged Transactions); 4 only partly true (F1); 6 see F2, F3.
  Stated limit from its open question (no repro): a stale error Try again cannot mend, on a page with no step of its
  own, keeps the ends shut until a newer version or another input (written in `api/pages.ts`). Light row: no fix
  round; tests and docs only in the landing.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | b | After a cut, the stale strip names the last page's read time, not the kept first page's. Product change in BL-0443; the false sentence corrected in the design's B.4 as-built note and the `ledgerVersions.ts` header. |
| F2 | Medium | e | The fold misses ASCII look-alikes ("AI Assis7ant", "Y()u", …). BL-0444, options for the owner (keep as a limit; mark every agent's name; another rule); BL-0441 done. |
| F3 | Low | e | The fold marks harmless names ("Toy Outlet", "Bayou Books", …). In BL-0444 with F2. |
| F4 | Low | c | Two surviving mutants (no guard on `loadPrevious`; the strip's press while busy). Tests added: `pages.test.ts` "[BL-0442] must not pass: a previous page asked while the shown pages' re-read has failed" and `queryState.test.ts` "…, and a press asks nothing more"; both mutants now killed. |
| F5 | Low | c | axe on the strip's step in the light theme only. The gallery e2e now runs it in both themes. |

## Retro
- Build 330 min, fix 25 min, 1 verifier round, findings 0H/2M/3L. Cheaper gate: a Neighbours entry for "the read time
  of a list held in several pages" under stale or racing would have found F1, and a hostile-name list drawn from
  look-alike tables rather than from the S0252 repros would have shown F2's limit before hand-off. Process checks:
  tests-fail-on-base 0 catch / 0 false positive; check-invariants 0 catch / 1 false positive (a test's `.fail` switch
  read as a fail marker); pre-push mid-slice 0 catch / 0 false positive.
- For the owner: BL-0444 needs a pick: keep the Who fold as a stated limit, or mark every agent's name the same way.
