# S0269: The agent icon on every agent's name (BL-0444; BL-0441's rest)

## Brief
- Goal: build the owner's pick for the Who rule (owner, 2026-12-07, in session, answering the orchestrator's question
  on the Who rule: "Agent icon on every agent (Recommended)", offered as: "Drop the look-alike rule. Every agent's name
  gets the same small agent icon, which screen readers announce as "agent". "You" and "AI Assistant" can only come from
  Finzytrack itself, never from a name. The words stay as approved; only the icon is new. Complete, and simpler code.";
  recorded on BL-0444 and in the S0257 journal, Decisions). The fold of S0255 (`claimedName`'s look-alike list and its
  "(an agent)") goes; every agent party, named or not, is drawn with one agent icon in every place a party is drawn.
- Where the icon goes (agent, UI detail inside the design system; the offer does not place it): **after** the agent's
  name, as GitHub puts "[bot]" after a bot's name. Placed before the name, the icon would not show where a claimed
  name ends: an agent named "Claude Desktop, saved by You" saving alone would draw exactly as "Claude Desktop" saved
  by the window ("[icon] Claude Desktop, saved by You"), the spoof the spec's own Who example primes a reader to
  believe. After the name, the real row draws "Claude Desktop [icon], saved by You" and the spoof "Claude Desktop,
  saved by You [icon]". So no claimed name can make a change read as saved by the window or the assistant, and
  S0255's stated limit (a name holding another agent's name reads as two agents) closes too: only a real party ends
  in the icon.
- **Stated limit (no one-sided mark can close it):** a name that begins with a fixed party's words, "You, saved by
  Claude", draws as the window proposing a change an agent saved ("You, saved by Claude [icon]"). That pair cannot
  arise in v0.4.0 (a plan is applied by the caller that proposed it: the window and the assistant never give their
  plan ids to an agent), the row still carries the icon, and the change stays "Not reviewed" (only the window's own
  saves are reviewed by rule). Closing it would mark every party (a person icon on "You"), which the owner's pick did
  not ask for; told in the spec's Who line and in the hand-off report, not escalated (UI detail, rubric "agents decide
  alone").
- What screen readers hear and what plain text says: the icon is `aria-hidden` with screen-reader-only words
  "(agent)" right after it, so a screen reader reads "Claude Desktop (agent), saved by You" and the cell's text is the
  same. Places that hold only text use those same words in the same place: ⌘C's Who, the Who button's accessible
  name, the band's line and the bell's entries (the shell's notices take text; giving them icons is a shell change
  the pick does not need: the band's title already says "An agent's change"). A nameless agent is "An agent" with the
  icon on screen and "An agent" in plain text (the words already say it).
- Kept from S0255: a character outside printable ASCII in a claimed name is drawn as U+FFFD (no direction mark can
  turn the words or move the icon), and the Who button draws its words whole, never cut.
- Vertical design: `design/specs/verticals/S-U2-changes-activity.md`: Part A "Words used on these screens" (Who), "The
  Activity page" (Who column, card, Who filter), "A change's detail page" (Who), "The band and the bell"; the As built
  note of S0255 (Who). No mock-up: a small batch inside the approved design (ADR-0072 decision 4). The design pass does
  not settle the icon's look, so the visual language's icon rules apply (Lucide, `Bot`, 14 px like the other inline
  icons of the list, `muted-foreground`, stroke as the library draws it; AI Assistant keeps the sidebar's `Sparkles`,
  never this icon).
- Implements: ADR-0073 (claimed names "as claimed"); the owner's pick on BL-0444.
- Capabilities: CAP-ACT-PAGE (stays partial).
- Invariants touched: INV-13 (an agent cannot hide its change: no name makes it read as the window's or the
  assistant's), INV-09 (names drawn as text only), INV-12 (the rule in pure `rows.ts`), INV-33 (keyboard: the icon is
  not a Tab stop; no stop added or removed), INV-18 (axe on the changed views).
- Kind: product code (shipped): UI parts of read-only screens; the trail and its data unchanged (no write, no money).
  Weight: Light (other product code: read-only screens and UI parts), one verifier round.
- Risk class / lane: Medium / light.
- The two mechanism questions (IMP-0065): (1) the rule serves every agent connected to Finzytrack (its name is free
  ASCII up to 100 characters); a policy cannot forbid names without refusing agents. (2) Fix rounds: the Who rule
  needed S0252's finding (F3) and S0255's (F2, F3) before; this slice replaces the list with a mark a name cannot
  produce, which is the policy-like simplification (no list to complete).
- Acceptance tests (new or changed; each fails on the base bf8e711b):
  - unit `tests/unit/features/activity/rows.test.ts`: `whoParts` marks every agent party and no fixed party; a hostile
    name table (S0255's and BL-0444's: "AI Assis7ant", "4I Assistant", "Y()u", "You", "AI  Assistant", "Claude Desktop,
    saved by You") never yields an unmarked part that is a whole fixed party word unless the party is the window or the
    assistant; "Claude Desktop, saved by You" alone differs from Claude Desktop saved by the window in both parts and
    plain text; harmless names ("Toy Outlet", "Money Out", "Bayou Books") are drawn as given; non-ASCII becomes U+FFFD.
  - unit `activityFilters.test.ts`: the Who choices carry the agent mark for every name and none for All, You and AI
    Assistant; labels are the names as given.
  - unit `alerts.test.ts`: the band and the bell say "Claude Desktop (agent)".
  - unit `detail.test.ts` (or the page test): the detail header's Who parts.
  - component `activityPage.test.ts`: the Who cell and the card draw the icon after each agent name (an `svg` with
    `aria-hidden` and the words "(agent)"), none after You; ⌘C's Who; the Who menu's items and the button's name.
  - component `changeDetailPage.test.ts`: the header's Who with the icon.
  - component `choiceFilter` test: a choice marked agent draws the icon in the menu and on the button.
  - e2e `e2e/gallery/activity.spec.ts` (Chromium and WebKit): the rows and the Who menu with the icon, the button's
    accessible name, axe.
- Expected doc impact: the S-U2 spec (Who words, As built line for S0269, the must-not-pass list), visual-language.md
  (the agent mark), backlog BL-0444 (in-progress at hand-off, done at landing), the capability row's note if it names
  the fold. No ADR (the owner's pick is recorded on the row and in S0257; the placement is UI detail, here).
- Neighbours (IMP-0100):
  - (1) Ways in: the Who column (table and card), ⌘C on rows, the Who menu (its items and its button), the change's
    page header, the band's line, the bell's entries. After an internal error / stale or racing: the icon is drawn from
    the same row data as the words; a stale list shows the same parts (nothing new to race). Keyboard only: no new Tab
    stop; the Who menu by keyboard keeps its order and its button name (e2e Tab test).
  - (2) Shared: `partyName`/`whoText` feed the band, the bell and the detail page; every one is listed above with its
    test. The words "(an agent)" disappear from every screen (grep test in rows.test: no source string holds it).
  - (3) Silent: no live region speaks the icon; no toast or notice is added.
- Dependencies: none (Lucide is pinned already).
- Open questions: none (the stated limit above is UI detail, told in the hand-off report).

## Decisions
- Icon after the name, its plain-text words "(agent)", the nameless agent's plain text "An agent", band and bell in
  plain text (agent; reasons in the Brief).
- The mark is one part, `components/app/AgentMark.vue` (the icon `aria-hidden`, then a screen-reader-only " (agent)"),
  so a cell's text equals `whoText`'s plain text and the Who button's name; the Who cell, the card and the detail page
  draw it through one render function (`features/activity/WhoText.ts`), so no template white space comes between a
  name and its icon (agent).
- `MenuChoice` gains an optional `agent` flag (agent): the filter bar's generic choice field draws the mark for a
  choice that is a name an agent gave; no other field sets it.
- The "(an agent)" words are retired from every screen; a unit test reads the sources and refuses them (agent).
- The docs-mode inventory meta-test (`test_push_gate.DocsSelectionInventory`) lists `rows.test.ts` as reviewed: its
  `?raw` glob reads only `frontend/src` (agent).
- The brief's separate `detail.test.ts` and ChoiceFilter tests were folded into the existing page tests
  (`changeDetail.test.ts`, `activityPage.test.ts`), which mount the real parts (agent).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Tests first: the new and changed unit tests run on the base code (the new tests over bf8e711b's `src`, at load 9.7):
  39 failed in 6 files (`rows.test.ts`, `activityFilters.test.ts`, `alerts.test.ts`, `changeDetail.test.ts`,
  `activityPage.test.ts`, `app/activityAlerts.test.ts`). The e2e tests were not run on the base (they need the mark's
  attribute); they pass on the hand-off in Chromium and WebKit. No test is tagged `@regression-guard`.
- Checks that accept, tag or refuse, each with its must-not-pass test:
  - `partyView` (an agent party is marked, a fixed party never) → `rows.test.ts` "[BL-0444] must not pass: a claimed
    name read as the window or the assistant" (16 hostile names, each in three party pairs; W2; the two-agent case).
  - `claimedName` (U+FFFD for a character outside printable ASCII) → same block, "characters a name cannot hold…".
  - `whoChoices` (every name marked, no fixed choice) → `activityFilters.test.ts` "[BL-0444] must not pass: a name
    drawn as a fixed choice…".
  - the retired words "(an agent)" → `rows.test.ts` "no screen draws the retired words".
  - drawn: the Who cell, the card, the menu, the button and its name, ⌘C → `activityPage.test.ts` "[BL-0444] …";
    the detail header → `changeDetail.test.ts`; the band and bell → `alerts.test.ts`, `activityAlerts.test.ts`;
    e2e `activity.spec.ts` "[BL-0444] the agent icon after every agent's name…" and "…the Who button shows a long
    claimed name whole, its agent icon seen" (Chromium, WebKit, axe).
- Self-mutation (the rule guards against an agent passing as the window, product security): run in place with each
  file restored (`scripts/mutants.py`'s copy has no `node_modules`; the S0252 precedent), plan
  `scratchpad/s0269/mut.py`, command `vitest run tests/unit/features/activity tests/unit/app/activityAlerts.test.ts
  tests/unit/components/filters`, at load 6.2: 10 tried, 10 killed (`named-unmarked`, `no-fffd`, `choices-unmarked`,
  `mark-silent`, `plain-no-words`, `cell-no-mark`, `mark-before-name`, `button-name-unmarked`, `menu-item-unmarked`,
  `applier-same-as-proposer`), 0 survived.
- Population: the places that draw a party, found by behaviour (every caller of `partyName`, `whoText`, `whoLines`,
  `claimedName` and every `MenuChoice` that holds a name: `grep` over `src`): 7 (Who column, card, ⌘C, Who menu items,
  Who button and its name, detail header, band and bell's text); 7 covered, 0 left.
- Flake seen once: `activityAlerts.test.ts` "Q1b (verifier round 4)" failed in a run of 41 files at load 5.9 (its
  300 ms timing; the band showed before the first assertion); it passed in the next run of the activity tests. Not touched
  by this slice.

## Verifier
Round 1 at head 369ed36eef2622290c206670470d66b5cc6e71e6 (range bf8e711b..369ed36e): **PASS WITH FINDINGS**, all Low.
Light row: no further round; the findings are closed with tests or docs only (evidence: the verifier's mutants
`mutants.sh` M2, M3 and attacks A1, A3 in the session scratchpad `s0269-v1/`).

| # | Sev / class | Finding | Disposition |
|---|---|---|---|
| F1 | Low (c) | No test drew a nameless agent: "An agent" could lose its icon (M3) or gain a spoken "(agent)" (M2, a screen reader hears "An agent (agent)") and every test passed | Fixed: `activityPage.test.ts` "a nameless agent: "An agent" with the icon after it, and no spoken "(agent)" (verifier F1)" (cells' text exactly "An agent" / "An agent, saved by You", no `.sr-only`, one `aria-hidden` mark right after the words). Must-not-pass: the verifier's M2 and M3, applied in place with `WhoText.ts` restored after each, both kill it (load 11.4) |
| F2 | Low (d) | The spec's stated limit named plain text only; a Who cell's accessible name is its plain text, so "Claude Desktop (agent), saved by Cursor (agent)" reads as two agents to a screen reader too; the `rows.test.ts` test "no longer reads as two agents" overclaimed (it closes on screen only) | Docs + test: the S-U2 spec's must-not-pass line names plain text and screen readers; the test is retitled "…is drawn apart on screen only…" and now pins the limit (a name holding "(agent)" gives the same plain text as the real pair, different parts) |
| F3 | Low (d) | "You, saved by X" cannot arise today only because `changes.apply` refuses agents and the assistant (`AGENT_APPLY_NOT_YET`); after U2-11 the backend does not compare the applier with the plan's proposer, so the brief's reason ("a plan is applied by the caller that proposed it") was not a guarantee | Docs: the spec's stated limit reworded; U2-11's row in the S-U2 spec gains the refusal; no backlog row carried U2-11, so **BL-0476** is opened ("changes.apply refuses a plan whose applier is not its proposer (S0269 verifier F3; INV-13)", due before U2-11). BL-0475 was the expected ID but lane/engine holds it already; BL-0476 is the next free ID above all three checkouts and every ref |
| F4 | Low (e) | The plain-text places (band, bell, ⌘C) now write "(agent)" after an agent's name, the icon's text stand-in; the owner's pick said "The words stay as approved; only the icon is new." | Recorded: a departure from the pick's literal words, kept because those places cannot draw an icon and the words are the icon's stand-in. The orchestrator told the owner (2026-12-08, in session): "the plain-text places (the band, the bell, ⌘C) now write 'Claude Desktop (agent), …' where your pick said the words stay as approved and only the icon is new. Those places can't show an icon, so the words are the icon's stand-in." |

- Flake, first sighting (IMP-0095): `app/activityAlerts.test.ts` "Q1b (verifier round 4)" failed once in the
  implementer's run of 41 files at load 5.9 (its 300 ms timing; the band showed before the first assertion); it passed
  in the next run and in the verifier's runs. Not touched by this slice; a second sighting opens a row.
- The landing push's full gate failed on knip: `rows.ts`'s `plainParty` was exported but used only inside the module
  (the hand-off's mid-slice pushes do not run knip). Its `export` is dropped; no behaviour changes.

## Retro
- One verifier round (light), PASS WITH FINDINGS, H/M/L 0/0/4, closed with tests and docs only; hand-off 00:24,
  dispositions 01:02. Missed shape: the second state of a three-way flag (`nameless`) had no drawn test; a flag's every
  value gets a must-not-pass on screen, not only in the pure rule.
- For the owner: the band, the bell and ⌘C now write "(agent)" after an agent's name (the icon's stand-in), and U2-11
  must refuse a plan applied by a caller other than its proposer (BL-0476) before agents may apply.
