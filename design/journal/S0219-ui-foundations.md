# S0219: UI foundations (S-U1), step 1: Part B for the shared table and S4's other parts

## Brief
Written at base 042d6844 (lane `lane/shared-fe`, fast-forwarded to `origin/next`) before any edit, and revised after S0218 landed (d706414b, merged into the lane before the commit: `transactions.totals` defined as `{by_root, account}`, every filter selecting whole transactions, "not on screen" defined, "Save with N warnings ⌘↵") (PROCESS.md §3 step 2), after `orient` on S-U1, DataTable, useFilters, MoneyText, AccountCombobox and ADR-0035. Read: shared-layer.md (all), `verticals/A-transactions.md` (Part A and Reviews), its v0.3 inventory (sections 1, 2, 7-10), the approved mock-up's boards 1, 2, 5 and 9, visual-language.md, ADR-0018, ADR-0023, ADR-0035 (all amendments), ADR-0038 (and its amendment of 2026-12-03), ADR-0071, INV-06, INV-07, INV-12, INV-15, INV-18, INV-33, EP-04, EP-17, EP-23, EP-24, EP-28-EP-31, the frontend's `router.ts`, `shell/` (AppShell, pages, keymap, useShortcuts, useShellActions), `components/app/`, `platform/`, `domain/brands.ts`, `eslint.boundaries.js`, the EP-23 lint, the CSP rule, the mirror's `surface.toml` (transaction ids, `account_type`), and the journals of S0175-S0212 for fix-round history.

- **Goal (this step only):** write Part B for the shared table and the other parts of roadmap S4 (shared-layer §8 row 3, S-U1): how they are built, the exact dependencies, the keyboard and focus model, the URL state of the filters, the drill-down, the number family, AccountCombobox and the totals footer and what of them waits for S-Q, the workspace routes, Query leaving the sidebar, D5 as acceptance checks, Neighbours per mechanism, the slice plan, the risks, the two facts S0218 left open, and the owner's open questions. No product code: the technical reviewer reviews Part B first (PROCESS.md §3 "Vertical design review").
- **Vertical design:** `design/specs/verticals/A-transactions.md`, Part B, B.1 (written here); B.2 (the Transactions page itself) is lane A's.
- **Implements:** shared-layer.md §6 and §8 row 3; ADR-0035 (DataTable, AccountCombobox, the number family), ADR-0023, ADR-0018, ADR-0038's amendment (read for fact 2), ADR-0071 (no new mock-up asked: Q5).
- **Capabilities:** none changed in this step. The build slices touch CAP-UI-NAV, CAP-UI-ROUTER, CAP-UI-MONEY-FORMAT, CAP-UI-PICKERS, CAP-UI-DATE-PRESETS, CAP-TXN-GRID, CAP-TXN-KEYBOARD, CAP-TXN-QUERY, CAP-TXN-DEEPLINK (Part B, B.1.14).
- **Invariants touched:** none changed. The design applies INV-06 (amounts formatted from strings), INV-07 (presets from `today(tz, clock)`), INV-12 (logic in composables and pure modules), INV-15 (the combobox picks existing accounts only), INV-18 and INV-33 (one Tab stop, the key map, focus restore), INV-23 (the gallery's data invented).
- **Kind:** docs only (a vertical design step). **Review row:** the technical review of Part B (`.claude/agents/tech-reviewer.md`), started by the orchestrator; no separate verifier round (PROCESS.md §3 "Vertical design review"). **Risk class / lane:** Low / light.
- **The bytes it protects:** none (no code).
- **Mechanism questions (IMP-0065):** answered per mechanism in Part B, B.1.12 (the build slices' briefs point there). The focus-after-removal family has two or more fix rounds (S0198, S0207), so its policy option is put to the owner before coding (Q2).
- **Neighbours (IMP-0100):** per mechanism in Part B, B.1.11.
- **Dependencies added:** none in this step. The build slices add `@tanstack/vue-table` 9.3.1, `@tanstack/vue-virtual` 3.13.52 and `temporal-polyfill` 1.0.8, each exact-pinned, at least 14 days old and licence-checked (Part B, B.1.2).
- **Acceptance tests:** none (docs only). Gates: meta-tests, `check_invariants.py`, `check_capabilities.py`, `check_generated.py`.
- **Expected doc impact:** after the technical review also `design/backlog.md` (BL-0382) and a dated note on ADR-0023 (T10). `A-transactions.md`, inside Part B and its Reviews section only (B.1; the orchestrator: "Keep your edits to A-transactions.md inside Part B"); shared-layer.md §6 (one pointer to Part B). Not changed here: roadmap §1 and shared-layer §8's estimate (the integrator's, §7.2; the re-projection is in Part B, B.1.14 and the hand-off report).
- **Open questions:** none left. The three first put to the owner were decided by the orchestrator under accepted ADRs (Part B, B.1.16).

## Decisions
- **Where Part B lives** (agent): in `A-transactions.md` as B.1, since the shared table is built to that design and A-transactions.md names S4's brief as Part B's author; shared-layer §6 points to it. Lane A's own Part B is B.2 of the same file.
- **Direct save is two calls, decided on the client** (agent, fact 2): propose, then `changes.apply` at once when `decideSave` finds nothing to look at ("not on screen" as Part A now defines it: outside the loaded pages); no new server mode. The server cannot know what is on screen, and one apply path keeps the trail, Undo and the stale-plan check the same for every caller. Built in S-U2 and lane A, not S4.
- **Fact 1 (the footer's per-root totals) was settled by S0218's fix round 1** before this commit (shared-layer §5: `{by_root, account}`, every filter selecting whole transactions). This step's first draft had proposed a posting-level matching rule and two owner questions on it (what "not on screen" means; which postings the totals count); both are answered by S0218's landed text, so Part B follows it and the questions were dropped. Part B's TotalsFooter draws the headline (`account`) and then `by_root`.
- **Row mode's Home and End go to the first and last row** (agent): shared-layer §6's row-mode map has them, and ← → are unused in row mode, so this is one more difference than Part A's "Enter, ← → and R".
- **Keyboard column width in the column menu** (⌥←/⌥→, 16 px) (agent): INV-33 needs a keyboard path for board 2's drag; the grip stays out of the Tab order (one Tab stop). A small part inside the approved design (ADR-0071 point 2).
- **Roving tabindex, not `aria-activedescendant`** (agent): real focus on the cell; the always-drawn active block removes the reason to keep focus on the container.
- **Always virtualized, no "draw everything below 100 rows" path** (agent, EP-30).
- **No `decimal.js` and no `zod` in S4** (agent): nothing in S4 computes money (BL-0226 adds `decimal.js` when something does), and the stored settings and URL values are parsed by hand at the edge (EP-06).
- **`temporal-polyfill` 1.0.8, not ARCHITECTURE.md's candidate 1.0.5** (agent): the newest version at least 14 days old on 2026-12-03 (1.0.9 is four days old). ARCHITECTURE.md §10's row is updated by the slice that adds it (S0226 since the review's split).
- **Slice IDs are proposed, not taken** (S0220-S0225 at first, S0220-S0227 after the review's split) (agent): the backend track draws from the same shared range (§7.2), and no journal in either checkout uses an ID after S0218; the integrator confirms them.
- **The estimate is re-projected** from 3-4 to about 9.5 agent days, then 10.5 after the review's split (pace gates): stated in Part B, B.1.14, and in the hand-off; roadmap §1 and shared-layer §8 are the integrator's to change.

- **Orchestrator decisions, 2026-12-03** (relayed in session): Q1 (a), v0.3's link filters keep v0.3's meaning (parity, ADR-0072 decision 1); Q2 (b), focus goes to the neighbour row; Q3 (a), no separate mock-up for S4 (ADR-0072 decision 4). Slice IDs S0220-S0227 confirmed for the lane; the backend track takes S0228 onward. SQ5-SQ7 go to S-Q's brief, carried by the orchestrator; shared-layer §5 and §8 are not edited on the lane.
- **The BL-0381 row cites the freeze's decision** (agent): after the renumbering, the push gate's deferral check compared the lane's last pushed BL-0381 (this slice's open row) with S0217's parked BL-0381 and asked for the decision on the row; S0217's row parks the item under the gates' self-defence freeze, so the freeze's own owner quote (PROCESS.md §9, IMP-0045) was added to it. Nothing else in that row changed.
- **BL-0382, not BL-0381** (agent): S0217 took BL-0381 on `next` (eedb4266); the grouping gap's row was renumbered when `next` was merged into the lane, and every reference with it.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed (docs only).
- Loosening mutants: not applicable.
- Population: the key map in B.1.5 is built from Part A's keyboard map (14 rows) and shared-layer §6's row-mode keys; every Part A key is in it or named as the page's (o, a, n, u, h, ⌘⌫, ⌘S, ⌘Z, ⌘V, ⌘D, `?`: the page's or the shell's). The D5 checks in B.1.13 come from Part A's speed budget: eight promises; seven map to P-rows (two of them lane A's: P11, P12), and the eighth (the save's preview runs only on ⌘S or Review…) is lane A's and S-U2's, outside S4.

## Verifier
(A vertical design step: the technical review stands in for the verifier, PROCESS.md §3 "Vertical design review".)
- Technical review (`.claude/agents/tech-reviewer.md`), 2026-12-03, head bc44b73b: 1 High, 8 Medium, 1 Low, 8 overflow items. The orchestrator adopted every one; Part B amended (step 1, amended). The full table with each disposition is in `A-transactions.md`'s Reviews section; one line each here.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| T1 | High | a | The guard asks on a workspace change in the URL; RouterView keyed by the open workspace; switch-end order fixed; must-not-pass e2e (Back across a switch with a dirty guard asks, Cancel focused). |
| T2 | Medium | a | Selection bound to the op input it was taken under, cleared with a message on change; remapped or cleared after a save; must-not-pass test. |
| T3 | Medium | a | ⌘C under "select all" says "Copied 100 of 4,213 selected transactions (only the loaded rows)."; must-not-pass test. |
| T4 | Medium | e | Eight slices; focus restore with return focus, the workspace card and AccountCombobox each alone; about 10.5 days. |
| T5 | Medium | e | `CacheBounds.maxListPages` with previous-page reads (SQ7); an invalidation refetches only the kept pages; P13, P14. |
| T6 | Medium | c | Timing checks on a production-built perf specimen; shell and router contracts in a gallery shell harness; routes on the built app. |
| T7 | Medium | e | SQ5 amount key and SQ6 (every filter input, `text`'s fields, "unbalanced" from Beancount through the engine); S0226 depends on it; text handed to the orchestrator for shared-layer §5. |
| T8 | Medium | e | `decideSave` decides "not on screen" from the draft per step; cross-check only changed and removed entries by `key_digest` (SQ2). |
| T9 | Medium | e | `meta.errors: 'state'`; page-end failures only at the table's end; `CURSOR_STALE` inside the query function; must-not-pass tests. |
| T10 | Low | e | `format.ts` over `Intl.NumberFormat` and `BigInt`; ADR-0023 dated note and BL-0382. |
| O1-O8 | overflow | | Adopted: plain-notation Money; bytes-it-protects lines; the `v-memo` input contract; page keys vs the shell's chords; spacer ARIA; one generation and one count source; the card's focus hand-off; Reset with Undo. |

- **The reviewer's three questions** were relayed after the first amendment and are answered in Part B, B.1.17 (the RouterView keyed by the open workspace, and the order at a switch's end; P5-P7 also on a production build; the accounts catalog through the generated ledger-scoped key, no cache of its own).

## Retro
- Design step: base 042d6844 to the close; one technical review round, 1H/8M/1L and eight overflow items, all adopted; one docs fix for retired terms. Cheaper gate: run `check_retired_terms.py` before the first commit, and list "a same-page move across workspaces" among the router guard's ways in (T1's missing Neighbours entry).
