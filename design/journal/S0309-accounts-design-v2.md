# S0309: Commit the Accounts + Reconciliation design v2 and apply its neighbour changes

## Brief
- Goal: commit the owner-accepted Accounts + Reconciliation design, version 2, as `design/specs/verticals/A-accounts.md` (the owner, 2026-12-12: "Yes, the boards look rigt to me now. Go ahead with the commits."), with private paths and file names removed (INV-23; the mock-up stays private: "mock-up v2 (owner-reviewed 2026-12-12, kept in the private design archive)"); apply every item of its neighbour-change list (incl. sections 10.x from MR2-MR5) and of the version-1 joint-review list whose target lives on `next`; list the Import items for `lane/import`; update the roadmap's Accounts line; re-weight and merge the design's slice plan under IMP-0120. Added mid-slice by the orchestrator (owner, 2026-12-12: "Yes, fold the shared producer test into TS2"): A-transactions TS2 gains the shared producer property test.
- Vertical design: `design/specs/verticals/A-accounts.md` (all of it; B.10 re-weighted here).
- Implements: ADR-0072 decision 4 (one design pass), IMP-0102, IMP-0118 (joint review), IMP-0120 (re-weighting and merging); amends ADR-0049, ADR-0076; a note on ADR-0067.
- Capabilities: CAP-ACCT-TREE, -FILTERS, -DRAWER, -CREATE, -EDIT, -ASSERTIONS, -KEYBOARD, -MERGE, -NOTES, -WHERE-YOU-STAND (cut), CAP-RECON-STATEMENT, -AGREEMENT, -TICKOFF, -RESUME, -THROUGH, -MCP, CAP-INV-SETUP-META, CAP-INV-COMPARE-BROKER, CAP-DOC-ACCOUNT, CAP-UI-PICKERS, CAP-UI-DATE-PRESETS, CAP-UI-MONEY-FORMAT (texts only).
- Invariants touched: none changed. INV-23 (nothing private enters), INV-19 (generated files regenerated, never hand-edited).
- Kind: docs only (no product code). Review row: Light, "Docs only": verifier on facts and doc consistency, no fresh round.
- Risk class / lane: Low / light.
- Acceptance tests: none new (docs); the document checks (retired terms, capabilities, generated, invariants, privacy scan, meta-tests) green at the hand-off head.
- Expected doc impact: `A-accounts.md` replaced; `conventions.md`, `visual-language.md`, `verticals/README.md`, `A-transactions.md`, `S-U2-changes-activity.md`, `shared-layer.md`, `roadmap.md`, `ARCHITECTURE.md` (§8.1 one row), `write-path/intent-table.toml` (+ generated `.md`), `capabilities.toml` (+ generated `.md`), `backlog.md` (BL-0522-BL-0524, BL-0360, BL-0498), ADR-0049, ADR-0067, ADR-0076 and the ADR index, PROCESS.md §3 and IMP-0121.
- Neighbours: not applicable (no mechanism added or changed).
- The two mechanism questions: not applicable (no mechanism).
- Dependencies added: none.
- Open questions: none for the owner before coding. The points below under "Open points" are recorded, not escalated: none hits the rubric.

(The brief was written during the slice, after the orient run and the first edits; it is the file's first section as the template asks.)

## Sources and how they were applied
Private sources (read, not edited): the design v2, its neighbour-change list (v2, with sections 10.1-10.10 from MR2-MR5), the owner's answers. Where two items disagree the later pass wins (MR5 > MR4 > MR3 > MR2 > UX review of v2 > the joint review of 2026-12-11).

**A-accounts.md:** v2 copied with: the status line rewritten (accepted; committed by S0309; Import items wait for `lane/import`); private file names (`owner-answers.md`, the neighbour-change list, the UX-review notes, the mock-up file and its earlier copy, the Budgets/Investments note) replaced by "the session record" or by the record on `next` that now holds the change; the mock-up named as mock-up v2, kept in the private design archive, with the owner's acceptance quoted; five lines reworded so no retired term appears ("one rule" → "a single rule fits", "the same rule"; two owner quotes put in the attribution form the retired-terms check exempts). v1's sanitising (FR1-FR5, `failed_check`) was already in v2. B.10 re-weighted (below).

**Applied on `next`** (neighbour-change list v2 numbering):
- conventions §1-§6: items 1, 2, 3, 3a, 4, 4a, 4b, 7 (the amount-field rules that §3 deferred "to the Accounts records pass"), 8-18, 12a; 10.1 items 1-10; 10.8 items 2-5; 10.9 items 1-2; 10.10 item 5. Items 5 and 6 were already applied by S0306 (BL-0520). §1's new entries are placed: "An outside AI app's work", "An AI's work in progress…", "AI names", "Nothing by hover alone" (item 3 and 10.1 item 6 both say "after An agent's work"; the order is the agent's).
- visual-language §8 (item 2.1) and §16 (10.2 item 1); verticals README (10.2 item 2; and the A-accounts status cell).
- A-transactions: items 1-11, 9a, 9b; 10.9 item 3. Item 6's "as `conventions.md` words them" kept.
- S-U2: items 1, 2, 5; 10.10 item 4. Item 3 was applied by S0306. Item 4 ("Show in Investments") has no occurrence in S-U2: nothing to do.
- shared-layer: items 1-6 (item 6 in §5's lane-A read list, the place reads are listed by lane); 10.4 items 1-2. §7.2: nothing in v2's list; v1's JB-11 orders were applied on 2026-12-11 and AC8 keeps its ID for the protocol and trail step, so §7.2 is unchanged.
- capabilities.toml: section 7 items 1-15 (16 and 17: nothing to do, as the list says); 10.3 item 1; 10.5 items 1-5 (6: nothing); 10.8 item 6 (the `next` rows); 10.9 item 2; 10.10 items 1-3. CAP-ACCT-WHERE-YOU-STAND is cut with `adrs = ["ADR-0072"]` (the capability check requires an ADR on a cut row; ADR-0072 decision 1, as for CAP-ACCT-NEW-FROM-PICKER).
- intent table: `account.note-edit` added (10.10 item 1), status draft, AC7a writes it in full.
- backlog: section 8 item 1 (BL-0360 note), item 3 → **BL-0522**; 10.6 items 1-2 → **BL-0523**, **BL-0524**. Item 2 (L3-14): nothing to change, `next`'s row was never marked closed. Item 4 is BL-0520 (done by S0306). Item 5: BL-0499 is removed on `next`; v2 cites it only as removed. BL-0498's text loses the take-over (MR3-14).
- ADRs: ADR-0076 amendment (10.7 item 1: no take-over, discard instead); ADR-0049 amendment (10.7 item 2 with 10.9 item 5: the budget move, "Also close", "Add its budget to the target's", the folder moved on request); ADR-0067 note (10.9 item 6; see Open points). ADR-0026 and ADR-0028 were amended by the records commit of 2026-12-11 (77f69655); their index cells now say so.
- roadmap §1: the Transactions total (TS2), the Accounts sentence and the Later-lanes line ("mock-up accepted 2026-12-12"), the Investments line (10.3 item 2).
- The version-1 joint-review list (78 items): its `next` items were applied in 77f69655 and its Import items on `lane/import` (checked there: "Add as another id", the family parameter, "Reconcile <account> with this statement" are present). Where v2 reverses one (JA-30's "Show in …", JA-22's take-over credit, JA-1/JA-19's owe words, JA-14's "filled automatically", JA-37's ⌥P, the Reconcile "Save and mark reconciled" label), the v2 item was applied over it.

**Contradictions settled by the later pass:** "Show in <Page>" (JA-30) → "Show <Page>" (MR8); ⌥Y · ⌥P → ⌥Y only (MR25); "Save and mark reconciled through <date>" → "Reconcile" / "Save changes" (MR29); the take-over (J-D1, JA-22, ADR-0076's consequence line, 10.4's first wording with a time lapse) → discard from the app, no lapse (MR3-14); a pad-fed check "filled automatically" (JA-14) → "padded" (MR2-13), and MR4-3's "a padded check never counts" → counts, with its amount (MR5-1); "off by … has less/more" (A-J18, JA-1) → the signed "needs" (UX-D8); the history search (Q1) → cut (UX-D10); "Dropdown + Other" (BI-Q1) → "List only" (MR2-2).

**Extensions of the agent's own, for consistency (each a direct consequence of an applied item):** conventions §2 and A-transactions' colour line "a failed balance check's 'off by'" → "'needs' figure" (item 6 forbids "off by"); CAP-ACCT-KEYBOARD also names ⌥M, ⌥G, ⌥X (10.8 item 2's keys); A-transactions' (b) tolerance line and Finance meaning's pad line in the "needs"/"padded" words; S-U2's Who-column JA-22 line (10.4/10.7's no take-over).

**Left as written, on purpose:** history records describe what was decided or built then and are not rewritten: A-transactions' review tables (e.g. D13 "Show in Activity"), S-U2's "As built (S0269 / S0300)" paragraphs (the built "(agent)", "Show transactions" and per-kind words; BL-0522 and S0306 change the code), S-U2's §1 gap line.

## For lane/import (apply after S0307 lands)
Target `design/specs/verticals/A-import.md` and the CAP-IMP-* rows on `lane/import`:
1. Flow 1 step 7 / board 2a's "Last import" line and the Tab order line: "Show in Activity · Show in Transactions" → "Show Activity · Show Transactions" (MR8; list §5 item 1).
2. JA-4's hand-over: Reconcile opens its main screen directly with the file in (the one case that skips the dates-and-closing step, UX-D26) and shows the handed-over rule in its plain picker "Rule: [<name> ▾]", pre-selected when the hand-over names it or a single rule fits (UX-D9; list §5 item 2).
3. The With AI tab: words unchanged; follows conventions §1 "AI names": the "(connected AI app)" mark at the name's first mention on a screen and the accessible name; an invented app name in the mock-up when next redrawn (UX-D22; list §5 item 3).
4. No take-over (owner, 2026-12-12: "One rule, no take-over (Recommended)"): drop J-D1's take-over, its live read-only view, its ⋯ "Open" and the "Read by <agent>, saved by You" credit; add the window's discard of an agent's import session even while it works (`import.sessions.discard {request_id, session_id}` gains a window-only form naming the agent's session by `{held_by, holder_name, file}`); the Import page's one plain line "Tallyfox is importing checking-2026-11.csv. When it is done, its changes show in Activity. Discard it…" and the question "Discard Tallyfox's import? Its unfinished work is thrown away; changes it already saved stay, with Undo in Activity. Tallyfox will tell you to start again."; the agent's next call answers `SESSION_UNKNOWN` (list 10.8 item 1).
5. CAP-IMP-* rows that name the take-over: the wording of CAP-RECON-MCP's new clause (the window shows one plain line with "Discard it…", never takes over, may discard at any time; list 10.8 item 6).
6. "Move to the date it cleared" wherever Import's matcher settles a pending line by date: moving a pending transaction to the date the bank took it also marks it cleared (MR4-5; list 10.9 item 4).
7. ADR-0076's consequence line names A-import; its amendment of 2026-12-12 (S0309) is the record for items 4-5.
8. `conventions.md` on `lane/import` is behind `next`; the lane's next merge of `next` brings S0309's entries (⌥G and ⌥X were free on `lane/import` at 224442e5, checked).

## Decisions
- **Re-weighting (IMP-0120), agent:** every Full row was kept Full by its table row (write path, outcome text, identity, new finance meaning, new input); AC1b stays Full because the roll-up (its own postings, closed accounts) and the period flows are this design's own arithmetic and meaning, as A-transactions' one-account totals are Full, though their inputs are TS32's engine-computed running sums. Changed: AC1d's integrity checks on metadata values move to AC3 (a check that refuses a write's input is Full; 0.25 day moves with them); AC8 splits into AC8 (Full: `entries.kind`, protocol and trail bumps; 1.5-2) and AC8b (Light: ChangeView's words; 1-1.5), since IMP-0120 forbids a Full and a Light part in one slice. Merged: UI4e with UI6 (1.75-2.25; UI6 goes alone if A-import I10b is not landed). Rule used for a merge: same weight, shared code, combined estimate about two days (midpoint ≤ 2); no other neighbouring pair fits. Light batches suggested: LB1-LB5.
- **Totals:** before, 44 slices (22 Full, 1 Full + Light, 19 Light product code, 2 tooling), 85.25-103 agent days (Full 47-56.5 plus AC8's 2.5-3.5; Light 33.75-40.5; tooling 2-2.5), 44 verifier first rounds and landings. After, 44 slices (23 Full, 19 Light, 2 tooling), 85.25-103 agent days (Full 48.75-58.75; Light 34.5-41.75; tooling 2-2.5), 30 first rounds and landings (23 Full, 5 Light batches, 2 tooling). The days do not fall: no scope cut (owner) and the per-slice saving is not guessed; IMP-0120's pace gate measures it. Recomputed from the table rows by script.
- **Shared producer property test** (owner, 2026-12-12: "Yes, fold the shared producer test into TS2"): A-transactions TS2's row and B.2.4 gain one Hypothesis test over every producer registered in `ledger_engine.ledger.preview.PRODUCERS`, a missing generator failing it; the four properties as the owner listed; (3) uses `data.undo` (for `data.undo` itself: its change's bytes restored); (4) compares the plan's intended change now and TS5's change list once it lands. ARCHITECTURE.md §8.1's "D1 corpus + Hypothesis property tests" row points to it (the place the write-path docs already name for apply/inverse property tests). TS2: 1.5-2 → 2.25-3 days (+0.75-1: generators for `txn.add`, `data.undo` and TS2's Replace, the four properties, the registry-completeness check); A-transactions' sum 51.5-69.5 → 52.25-70.5. A-accounts B.10 notes its producers add generators; its estimates are not lowered for it.
- **IMP-0121** (owner, 2026-12-12: "All subsequent mock ups should follow this practice"): the mock-up rule goes into PROCESS.md §3's vertical design review and the verticals README; the owner's own decision, allowed under the freeze (IMP-0107).
- No ADR-0077: nothing needed a new decision record. The sign rule (MR14) and the "needs" wording (UX-D8) stay conventions entries quoting the owner, as the neighbour list offers.

## Open points (recorded, not guessed)
1. **TS2 over the two-day line.** A-transactions' re-split rule (R2-T18) keeps each slice at two days or less; with the shared test TS2 is 2.25-3. Kept in one slice on the owner's words; the orchestrator may split the test into its own Full slice before TS3 if it prefers the rule.
2. **ADR-0067 (list 10.9 item 6)** applies "if it lists Reconcile's cases"; it lists none. Recorded as a dated note (no decision changes) because the brief named ADR-0067; delete it if a note is not wanted.
3. **CAP-RECON-RESUME:** the list's item 11 (the marker replaces "the account row and the sidebar") is applied; v2's Capabilities section proposes a slightly fuller text ("choices on lines changed since are marked … keeps them pending"). Not applied: the list is the exact-text source; the difference is wording only.
4. **A-transactions and "Move to the date it cleared" (10.9 item 4):** A-transactions has no place that settles a pending line by date; nothing applied there (Import's half is in "For lane/import").
5. **AC1b's weight** is the agent's judgement (above); if the owner reads IMP-0120's line as making it Light, it joins LB2 and Full falls by 1.75-2.25 days.

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
- Checks that accept, tag or refuse: none added or changed (docs only).
- Self-mutation: not applicable (no check).
- Population: the neighbour-change list v2 (sections 1-10, 72 items plus 10.x: counted by the list itself) and the version-1 list (78 items). Applied, already applied, deferred and nothing-to-do are listed above item by item.

## Verifier
- Round 1: pending.

## Retro
- pending.
