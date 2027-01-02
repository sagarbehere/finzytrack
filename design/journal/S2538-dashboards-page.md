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
| 3 | The current year and month, from the browser's clock | The run's `today` and the value the run says its generator gave |
| 4 | The default currency's code while another is chosen | Nothing: the list then says `Default currency` with no code, unless a run of this visit has said it (BL-2558) |
| 5 | Which parameters are the period, and which is the Currency, from their names | The recipe's `period`, and `optionsFrom: "currencies"` |
| 6 | Which card follows the header | The card's parameter says `inherits: true` and has the header parameter's name |
| 7 | Which tab an address with no `tab` means | The tab last shown, kept with the tabs; else the first. An address that names a dashboard means that one |
| 8 | What an address's other names mean | The recipe's declared parameters and cards; a name it does not declare is left out |
| 9 | That a dashboard in the tabs still exists | `dashboards.list`, once it has answered |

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
- **Tabs in step across windows** (**[UX4-D19]**): the spec asks that a tab opened, closed or moved in one window shows in the other, through the `storage` event. Built: each window reads the tabs when the page opens and writes them at each change, and the last write stands. Following another window live needs a rule for the tab this window shows when the other closes it, and for two sets of parameters of one tab: that is reconciling two windows, which EP-34 refuses. Question to the owner, below.
- Not here: the card, its grid, renderer, ⓘ and states (BB1b, BB2a and on): each card has its place, its title and one plain line. `All in <default currency> (converted)` (BC12b): not offered, BL-2557.
- Open questions: **[UX4-D19]** (reported to the orchestrator).
