# S0294: Activity's "Next not reviewed" moves from ⌥N to ⌥J

## Brief
- Goal: on the Activity list page and on a change's detail page, "Next not reviewed" is ⌥J (Alt+J), matched by place (`KeyJ`); ⌥N is unbound there (Activity has no "New" item). Every label, title, `aria-keyshortcuts`, the `?` list (key registry rows), comments, unit and e2e tests follow. BL-0507.
- Vertical design: `design/specs/verticals/S-U2-changes-activity.md` Part A ("The Activity page" Actions, "A change's detail page" buttons, "Keyboard map", and the browser-keys paragraph), as amended by the Accounts joint review JA-3; this slice states ⌥J as built there.
- Implements: `design/specs/conventions.md` §5 (⌥N = "New <the page's thing>"; ⌥J = "Next needing you, on every page (Activity: next not reviewed)"); S-U2 D1, D6; JA-3 (owner, 2026-12-11: "Apply all (Recommended)", "incl. Activity's 'next not reviewed' moves ⌥N→⌥J (built UI: needs a slice)").
- Capabilities: CAP-ACT-REVIEWED (the key's as-built note).
- Invariants touched: INV-33 (keyboard first: the key keeps a visible button / ⋯ menu item and a `?` row).
- Kind: product code (shipped), a UI key move; no data path, no write, no money.
- Risk class / lane: Low (Light review row: one verifier round) / light.
- Acceptance tests (must fail on base e174bdbd):
  - unit `activityPage.test.ts`: ⌥J (`KeyJ`) moves focus to the next not-reviewed change, wraps, says none; ⌥N (`KeyN`) moves nothing (must-not-pass: ⌥N still moving); the row menu's "Next not reviewed" shows ⌥J; the table's `?` group lists "Next change not reviewed" with ⌥J.
  - unit `changeDetail.test.ts`: ⌥J opens the next not-reviewed change; ⌥N opens nothing; the button shows ⌥J with `aria-keyshortcuts="Alt+J"`; the page's "This page" key group lists ⌥J.
  - e2e `activity.spec.ts`, `changeDetail.spec.ts` (Chromium and WebKit): the keyboard-only flows press `Alt+KeyJ`; ⌥N does nothing on both pages; the `?` dialog shows ⌥J for the next-not-reviewed row.
- Expected doc impact: S-U2 Part A (⌥J built; "until BL-0507 lands" texts removed), conventions §5 (the "(Activity's move: BL-0507)" note says built), CAP-ACT-REVIEWED note, BL-0507 row closed with S0294. User docs: none yet (v0.4 user docs at milestone end, light lane). No ADR (the decision is JA-3's, recorded in A-accounts.md Reviews and conventions §5).
- Neighbours (changes a key binding; IMP-0100):
  - keyboard only: (1) ways in: ⌥J on the list's focused cell/row (the DataTable's page keys) and anywhere on the detail page outside a field (its own listener); the row's ⋯ menu item; the detail page's button; (2) shared: the key registry's `pageKeyProblems` (refuses a page key equal to a table key or a shell chord: checked, the shell reserves only ⌥T among ⌥ chords and no table key is ⌥J; the unit tests mount the DataTable, which throws in tests on a clash), the `?` dialog (lists the rows); the same words "Next not reviewed" on the list menu and the detail button; (3) silent: ⌥N on both pages (no action, no toast); ⌥J while typing in a filter field on the list (the DataTable's page keys act only from the table, unchanged).
  - after an internal error / stale or racing: unchanged (the key only moves; the stale refusals are the same code path, covered by the existing tests renamed to ⌥J).
- Which real setup needs this, and can a policy forbid the rest?: n/a (no mechanism added; a key moves).
- Has this mechanism or its family needed two or more fix rounds before?: the Activity marks family did (S0257 rounds 1-4), but this slice changes only the chord constant and texts, not the marking logic.
- Dependencies added: none.
- Open questions: none (owner decided in JA-3; ⌥J checked free on Activity and the shell).

## Decisions
- ⌥N on Activity is left unbound rather than kept as an alias: conventions §5 gives ⌥N one meaning ("New …") and Activity has no "New" item (agent, from conventions §5 and the task, 2026-12-11).
- The as-built notes of S0257/S0263 (capability row, S-U2 "As built" paragraphs) keep their history but say the key is ⌥J since S0294, rather than rewriting history (agent).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
(The verifier reads only the Brief, so this section does not steer its attacks; it is the implementer's own record.)
- Checks that accept, tag or refuse, each with its must-not-pass test: none added or changed (a key binding moves; `pageKeyProblems` is unchanged and still runs on the new key when the table mounts in the unit tests).
- Self-mutation: not required (no check guarding ledger data, finance, real-data privacy or product security).
- Population: "every place that names the key": built by `git grep` over the whole repo (journals and ADRs excluded as history) for `⌥N`, `KeyN`, `Alt+N`, `Alt+KeyN`, plus the two `NEXT` chord constants, then read by meaning (⌥N as "New transaction / New account" in Transactions, Import, Accounts, conventions is out of scope and untouched). In: 2 chord constants (`ActivityPage.vue`, `ChangeDetailPage.vue`; the menu item, button text, `aria-keyshortcuts` and both `?` rows derive from them); 8 code comments (ActivityPage 1, ChangeDetailPage 3, `review.ts` 1, `useMarkReviewed.ts` 1, `DataTable.vue` 2) plus the dead-key note in `keyGroups.ts`; unit tests 13 (activityPage 5 incl. 2 new, changeDetail 7 incl. 2 new, review.test 1 describe, dataTable.test 1 title); e2e 4 (activity.spec 2 changed + 1 new, changeDetail.spec 1 changed + 1 new); design 13 (S-U2 10, conventions 1, CAP-ACT-REVIEWED 1, BL-0507 1). Out, kept as history and marked "⌥J since S0294" where a reader could take it as current: BL-0461 (a done row), A-accounts.md JA-3 records, the S0257/S0263 entries of CAP-ACT-REVIEWED (followed by the S0294 entry), S-U2 D6 and U2-7 rows and the browser-keys paragraph (each annotated). User docs: none name the key yet (v0.4 docs at milestone end).
- Tests fail on base e174bdbd: unit 11 of 11 changed/new tests fail (run before the source change); e2e 10 of 10 (5 tests x Chromium, WebKit) fail with the two chord constants put back to `n`, and pass with `j`.

## Verifier
- Round 1, head 6f47be1c: PASS WITH FINDINGS (Light). Touched unit tests (8 files, 316) and the 10 e2e ⌥J/⌥N tests in Chromium and WebKit green at load 2.1-2.3; a ⌥N alias left on either page is caught.

| ID | Severity | Class | Disposition |
|---|---|---|---|
| F1 | Low | c | The brief listed unit tests that the `?` list shows ⌥J (the table's group on the list, "This page" on a change's page); none was added, so a `?` row left at ⌥N passes the activity unit tests. Reason, not fixed: the e2e tests check both rows in both browsers (`activity.spec.ts:365`, `changeDetail.spec.ts:101`), and the rows read their key from the same constant the handlers use. The brief's line is corrected below by this record. |

- No further round: the Light row's stop rule asks none for a Low (c) with its reason.

## Retro
- Build ~21 min (implementer), fix 0 min, rounds 1, findings H0/M0/L1. Cheaper gate: none; a key move is cheap end to end. verifier 0 catch / 0 false positive on product, 1 catch on the brief's test list.
