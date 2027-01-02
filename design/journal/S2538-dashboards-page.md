# S2538: the dashboards page's frame (BB1a)

## Brief
- Policy question (PROCESS.md §3.1):
  1. *Which setup needs each mechanism, can a policy forbid the rest?* One run at a time for a tab: any ledger, as soon as a card has a currency of its own; without it a tab with five such cards holds the two run places and six of the window's connections. An abortable `POST`: every change of a year while a run goes on. The error boundary: the owner's sentence below.
  2. *Family history*: the run and its end (S2514, S2517) took fix rounds on who decides that a run is superseded; the answer, "only the window decides", is what this slice builds on. No window mechanism here has one.
  3. *Supported setups* (IMP-0157): one window edits a workspace (EP-34); a local sidecar that answers or stops.
  4. *What the page could infer*, and what it acts on instead:

| # | What could be inferred | What it acts on |
|---|---|---|
| 1 | That a `POST` with `x-ft-writes: none` only reads (a stage and the quit's begin say `none` too) | A closed list of paths, held to `kind: "query"` in `contracts/operations.json` by a test |
| 2 | Which run an answer belongs to, from what is on screen when it lands | The question it was asked with: each answer is kept under its own question's key, and only the shown question's is drawn (EP-33) |
| 3 | The current year and month, from the browser's clock | The run's `today` and the value the run says its generator gave. This computer's day only decides when to ask again (fix round 1) |
| 4 | The default currency's code while another is chosen | A run asked without the choice says it (fix round 1); until then the list offers no default |
| 5 | Which parameters are the period, and which is the Currency, from their names | The recipe's `period`, and `optionsFrom: "currencies"` |
| 6 | Which card follows the header | The card's parameter says `inherits: true` and has the header parameter's name |
| 7 | Which tab an address with no `tab` means | The tab last shown, kept with the tabs; else the first. An address that names a dashboard means that one; where there is none of that name, a message says so and the first tab is shown |
| 8 | What an address's other names mean | The recipe's declared parameters and cards; a name it does not declare is left out |
| 9 | That a dashboard in the tabs still exists | `dashboards.list`, once it has answered. A file without a readable id is a tab's by the file's name, which the list gave when the dashboard was last read (fix round 1) |

- Goal: the person opens Dashboards, sees their dashboards as tabs, chooses a year, a month or a currency and steps them, by mouse or keyboard, and the address keeps every choice. One broken dashboard never takes the others down.
- Vertical design: `B-dashboards-boards.md` Part A1 ("The dashboards page", Keyboard map), B.2, B.4, B.8 items 20, 21 and 23, B.9 BB1a; `B-dashboards-part2.md` A.0, which amends the Currency.
- Implements: ADR-0018, ADR-0035, ADR-0037, ADR-0052, ADR-0075; EP-31, EP-33, EP-34.
- Capabilities: CAP-DASH-TABS, CAP-DASH-PICKER, CAP-DASH-URL, CAP-DASH-PARAMS, CAP-DASH-MULTICURRENCY (the choice only).
- Invariants touched: INV-07, INV-10, INV-12, INV-28, INV-33.
- Kind and weight: product code, **Light**, as the row says. A shared part changes: `PageTabs`, whose present tests stay green.
- Write path: none. The tabs are kept in the browser's storage.
- Dependencies added: none.
- Boards: 1 (tabs, header, picker, the Year and Currency lists, the tab's menu), 2 (‹ ›, the Month list) and 6 (the keyboard path) of `assets/B-dashboards-boards/mockup.html`; part 2's board 1 for the header's order and board 5 for the chip. Keyboard-only flow: in the e2e.
- Acceptance tests: the row's must-not-pass tests: a request no longer wanted whose signal is not aborted, one test for each way (a parameter, a Currency, a card's own choice, leaving the page, closing the tab); two runs of one tab in flight; a card's run that starts before the dashboard's has answered, or ends it; an old run's late answer shown for new parameters; a dashboard that throws while drawn and leaves a blank page.
- Expected doc impact: the two designs' rows, shared-layer §2.3, conventions (the keys as built), capabilities, backlog, roadmap. User docs: none (BC22).
- Neighbours (each way in, each thing shared, what stays silent):
  - *Ways in*: ⌘1, a link or bookmark, ⌘K, the picker, Back and Forward. *Shared*: `PageTabs`, the shared client, the key registry, `storage.ts`, the top bar's search.
  - *EP-33, each wait on an answer*: the list (a tab is judged only once it answered); the recipe (the run waits for it); the run (one at a time for a tab; a new question ends the old one; an answer is drawn only for its own question); a rejected value (the address is corrected from the answer to that very address). No clock decides anything.
  - *Silent*: opening a dashboard writes nothing to the workspace.
- **A workspace with no format 3 dashboard**: no dashboard ships yet (the seeds are BB4a and BB4b), so a new workspace lists none. The page then says `This workspace has no dashboards yet.` and offers Read again; no tab and no picker, since there is nothing to open. A 0.2 or 0.3 file in the folder is listed, opens as a tab and says why it cannot run, in the checker's words.
- **Tabs in step across windows** (**[UX4-D19]**): the spec asks that a tab opened, closed or moved in one window shows in the other, through the `storage` event. Built: each window reads the tabs when the page opens and writes them at each change, and the last write stands. Following another window live needs a rule for the tab this window shows when the other closes it, and for two sets of parameters of one tab: that is reconciling two windows, which EP-34 refuses. The owner agreed (2027-01-02, below).
- Not here: the card, its grid, renderer, ⓘ and states (BB1b, BB2a and on): each card has its place, its title and one plain line. `All in <default currency> (converted)` (BC12b): not offered, BL-2557.
- Open questions: none (**[UX4-D19]** answered, below).

## Decisions
- **One slice, three parts** (agent): the row held at its size, so part 1 did not land alone. Parts 2 and 3 are one commit after the shared parts': a page that runs dashboards without ending the old run was not worth a commit of its own.
- **A closed list of `POST` reads** (agent; part 1): the types, a check when it is called, and a test against the contract's `kind` all hold it. `query.sql` and the others stay plain calls: no page needs them abortable.
- **The dashboard's run never carries the cards' own choices** (agent): an address with a card's own currency runs the dashboard, then that card. It costs one more run of one card at the first open, and a card's choice then never makes the dashboard run again.
- **A lane for each tab, in the window** (agent): two queries of Vue Query do not wait for each other, and ⌘R asks for all at once. Runs of one tab take turns in the order they were asked; one dropped while it waits sends nothing.
- **The answer is kept with its question's key** (agent; EP-33), so what is drawn does not depend on the abort, nor on the order in which two watchers run.
- **The header keeps the last answer's lists while a new run goes on** (agent): a control that left for that moment would take the focus with it. No figure is taken from an older answer.
- **The route is `/dashboards`** (the design's text; it was `/dashboard`); v0.3's `/dashboard?tab=…` is sent there with its choices.
- **The tab last shown is kept beside the tabs** (agent): the design does not say which tab an address without one means. v0.3 went back to the tab one had left.
- **A dashboard chosen in ⌘K has focus on its heading** (agent): on the main region, as for a page, ⌥[ and ⌥] would not act, since a page's keys act with focus inside the page. Found by the browser spec.
- **A card's own choice is in its ⋯ already** (the row; part 2's A.0), as `Currency…` and a list in a dialog; BB1b adds the menu's other items. Choosing the header's own value there takes the card's choice away.
- **Part 2's order of the parameters** is taken from stated facts: a day, `years` and the period's first, `currencies` last.
- **A press's error keeps the dashboard** (agent): the boundary takes what was thrown while drawing; an event handler's error goes to the app's own error path.

## The owner's answer on the tabs
- **"A"** (owner, 2027-01-02): each window has its own tabs. It replaces his pick of 2026-12-17. The question as asked:
- **Tabs in step across windows** (**[UX4-D19]**, 2026-12-17: "Keep in sync (Recommended)"; EP-34, 2027-01-01, came after it). With two windows on one workspace, a tab opened in one does not show in the other until its Dashboards page opens again. Options, cheapest first: **A. Leave it out** (built; recommended): the app has one window, and nothing is lost but the order of some tabs. **B. The newest list replaces the other window's**, its shown tab and choices kept: about 20 lines, and a rule for a shown tab the other window closed. **C. Merge the two lists**: what EP-34 refuses.

## Golden changes
- `parts.test.ts`, `routes.test.ts`, `workspaceRoutes.test.ts` (unit and e2e), `shell.spec.ts`, and the gallery's `returnFocus.spec.ts` and `filters.spec.ts`: the address `/dashboards`.
- `keysRule.test.ts`: one more native key read, ↓ on a closed list's button (`ParamControl.vue`), the combobox pattern's own.
- `keyActions.test.ts`: the scope `tablist`.
- `e2e/harness/requestFailures.ts`: a dashboard's run ended because the address changed is no failure, as a `GET`'s is not; every other `POST` still is.

## Hand-off (PROCESS.md §3.4; ADR-0057)
`D` is `frontend/tests/unit/features/dashboards/`.
- Checks, each with its must-not-pass test:
  - only a listed path is a `POST` read, each listed path is a query of the contract, and `post` takes no signal and is sent once → `tests/unit/api/postReads.test.ts`;
  - each way a run is dropped aborts it: a parameter, the Currency, leaving the page, showing another tab or closing it, a card's own choice → `D/dashboardsPage.test.ts` "the runs"; in both browsers, the request itself ends → `e2e/dashboards.spec.ts`;
  - one run in flight for a tab; a card's run after the dashboard's answer, never sent when that failed, never ending it → the same block; the lane by itself → `D/parts.test.ts`;
  - an old answer is never drawn for new choices, with a fetch that cannot be aborted → the same block; nor for the moment before anything is drawn again → `D/useRun.test.ts`;
  - a dashboard that throws at first and on a later change → "a dashboard that throws while it is drawn": its own tab says so, the fault is in the log, another tab and the picker work, Try again draws it;
  - a value or a name the address cannot keep → "[T4-T21]"; a name read two ways → `D/parts.test.ts`.
- Board check (boards 1, 2 and 6, and part 2's 1 and 5; pictures of the built page at 1440 and 640 px): tabs with ×, "+", ↻ and ⋯; the title with its description, the parameters at the right, the lists with their default first, ‹ › with the end dimmed; the picker's groups, descriptions and "Open"; the tab's menu with Part 1's items; a card's chip. Different on purpose: a card is its title and one line (BB1b), and the top bar's search names pages and dashboards only (BL-0332).
- Self-mutation: 10 by hand in a copy, on the lane, the answer's key, the signal, a card's wait, the boundary, the cascade, the silent drop, the Year list's end, the rejected values and `postRead`'s guard. Two lived at first (the answer's key, a card's wait) and each got a test; none lives.
- Population: the calls of the window that read through `POST`: one, `dashboards.run`. The other queries the contract serves as `POST` (`query.sql`, `dashboards.validate`, `transactions.of_targets`, `ai.provider.models`) keep `post`.
- New regexes: `words.ts` (`{name}` in a template of the backend's own) and `FaultBoundary.vue` (Vue's own word): both without a nested repeat, on short texts that are not the user's.
- Stated limits: no converted value (BL-2557); a card's title shows its tokens as written, its own parameters that do not follow the header's have no control, and a card that throws takes its own dashboard's tab (all BB1b); while a dashboard's first run fails there are no choices to change, only Try again; a finger moves a tab from its menu, not by a drag.

## Verifier
- Round 1 (Light), head 716a7cae: PASS WITH FINDINGS, 0 High, 5 Medium, 10 Low. Attacks: a walk of 400 random acts on held runs (never two in flight), faults in each of Vue's phases, both browsers by keyboard and at four widths, a bookmark of a dashboard that is not there, a garbled file, a day that ended, 15 mutants.

`D` is `frontend/tests/unit/features/dashboards/`, `E` is `frontend/e2e/dashboards.spec.ts`.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Medium | e | An address of no dashboard was replaced with no word when the page opened with it, since the list had not answered. Said once the list judges it: `D/dashboardsPage.test.ts` "F1", `E`. |
| F2 | Medium | e | Focus fell to the body after a card's own choice and after its chip's ×. Both give it to the card's ⋯ (`DialogShell` takes a `returnFocus`): the page test, `E` in both browsers. |
| F3 | Medium | b | "Current year" came from any kept answer. A question now belongs to the day it is asked on (Decisions): "the calendar (F3)". |
| F4 | Medium | e | A mistake in a file's JSON leaves it no id, so its tab went for good. The tab keeps the file's name and stays: "a file with a mistake in it (F4)", `E`. |
| F5 | Medium | e | The names had 8 px at a 400 px window. They get a line of their own there, and the header's controls wrap: `E` measures the shown tab and every control at 400, 480, 600 and 700 px. |
| F6 | Low | e | After a drag that sent no click, the next Enter on the tab was taken for it. A key's click never ends a drag: `pageTabsRich.test.ts`. |
| F7 | Low | e | A fault stayed after Back to choices that draw well: "F7". |
| F8 | Low | c | `pageTabs.test.ts` "plain tabs stay plain"; `D/faultBoundary.test.ts`, which asks Vue's shipped build for its words. |
| F9 | Low | c | WebKit tells of a cancelled request before it tells of the new address. A cancelled `dashboards.run` is no failure, wherever; every other request and every other error text still is: `e2eHarness.test.ts`. |
| F10 | Low | e | A value longer than the run takes refused the whole run. It leaves the address: "F10"; the length is held to the contract. |
| F11 | Low | e | Shift+F10 inside a card opens its ⋯: the page test, `E`. |
| F12 | Low | d | The spec's "first tab" for a dashboard that is not there, in the code and the Brief. |
| F13 | Low | e | A default no run has said is asked for, or not offered: "F13". It closes BL-2558. |
| F14 | Low | d | BB6's row brings `Each currency`, BB1b's the currency in a one-currency card's title. |
| F15 | Low | d | `FaultBoundary`'s comment says where a press's error goes. The missing global handler has a row already, BL-1121, so none was filed. |

## Decisions, fix round 1
- **The day is part of the question** (agent; F3, EP-33). Each run's key holds the day it is asked on: this computer's, read when the page opens and again at each choice, each tab and each return to the window. On another day it is another question, so a kept answer cannot stand for today. What is *shown* comes from the answer's own `today`; where the run says another day than this computer, the question is asked once more as of the run's day. No timer: a page nobody touches over midnight goes on naming the year its figures are of.
- **A missing default is asked for by the check of one card** (agent; F13): `check_only` runs the steps, so the whole dashboard's check would cost a second run of it. One run of one card, once a visit, and only when the address names another currency.
- **A garbled file's words are the backend's** (agent; F4): the list says that it has no id it can read, not at which line the mistake is.

## Hand-off, fix round 1
- Checks and their tests: the table above.
- No other mechanism was added. `DialogShell`'s `returnFocus`, `postReadQuery`'s `more` and `PageTabs`' narrow line are additive; every present test of theirs passes unchanged.
- The browsers, before the hand-off: a shown tab cut off by 5 px at 400 px (its name would not wrap), and by 24 px after a press on the part of it in view. Both mended.
- Ten mutants of the first round and 17 of this one: none lives.

## Retro
- Build 110 min, fix 100 min, 1 verifier rounds, findings 0H/5M/10L. Cheaper gate: for each answer the page keeps, ask in the brief "what if it is from yesterday, or its file is garbled": F3 and F4, two of the five Mediums, were both a kept fact outliving what it was read from. Process checks: keysRule 1 catch / 0 false positive; knip 0 catch / 0 false positive
- For the owner's batch: `toBeInViewport` passes on a corner; a test of "in view" measures the whole box (F5).
