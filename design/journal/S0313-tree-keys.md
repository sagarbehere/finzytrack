# S0313: The tree's keys (Accounts UI0b)

## Brief
- **Goal:** the DataTable's tree rows (S0312) get the WAI-ARIA tree keys the Accounts design's keyboard map gives (A-accounts.md "Keyboard maps (INV-33)", Accounts page rows 2-4; B.10 row UI0b; Light batch LB1): on a tree in row mode, **→** opens a closed row, or on an open row goes to its first child (nothing on a leaf); **←** closes an open row, or goes to the row's parent (nothing on a root that is closed or a leaf); **`*`** opens every sibling of the focused row (the rows with the same parent; the WAI-ARIA tree's `*`); **⇧←** closes every row (the "Collapse all" of board 1's link, with focus on the focused row's root); **a typed letter or digit** goes to the next shown row whose name starts with it, after the focused row and wrapping round (type-ahead; the tree is read-only, so letters do not type: conventions §5 row "`*` · a typed letter", JA-37). Example: focus on Assets:Bank (closed); → opens it; → goes to Checking; ← goes back to Bank; ← closes Bank; typing `c` goes to Cash, typing `c` again goes to Card. The `?` list's "This table" group names each key while a tree is mounted. The keys belong to the table's key registry (ADR-0075), never compared by hand.
- **Vertical design:** `design/specs/verticals/A-accounts.md` Part A "Keyboard maps (INV-33)" (Accounts page: ↑ ↓ Home End PageUp PageDown; → ←; `*` · ⇧←; a typed letter), B.10 rows UI0b and LB1; conventions §5 (the `*` and type-ahead row, JA-37). **Mock-up boards:** **board 11** "Empty and error states, and the keys" (the `?` list's Accounts rows) and **board 1** (the tree the keys move in). Where a board and the text differ, the text wins.
- **Implements:** ADR-0075 (one key registry: the new table actions `table.expand_siblings` and `table.collapse_all`; `table.left`/`table.right` gain their tree meaning), A-accounts "Keyboard maps", shared-layer §6 DataTable (row mode keys).
- **Capabilities:** CAP-ACCT-KEYBOARD (the tree's keys; the page's ⌥ keys are UI1a-UI1c's). No status change (the page does not exist yet).
- **Invariants touched:** INV-33 (the keyboard-only path of the tree, a Playwright flow tagged INV-33 in Chromium and WebKit), INV-18 (focus and `aria-expanded` follow the keys), INV-12 (the key rules pure in `gridKeys.ts`, the type-ahead match pure in `tree.ts`).
- **Kind:** product code (shipped), a shared UI part. **Review row:** Light. **Risk class / lane:** Medium / light.
- **Acceptance tests** (fail on the base `3fe8683c`, where → ← do nothing in row mode and `*`, ⇧← and letters are not the table's):
  - `tests/unit/components/table/gridKeys.test.ts` "[CAP-ACCT-KEYBOARD] tree keys": the effect of → ← `*` ⇧← and a typed character at each kind of row (closed parent, open parent, leaf, root), with no tree (unchanged: nothing), in the header row (unchanged), while typing in a field or composing (nothing), with ⌘ or ⌥ (nothing).
  - `tests/unit/components/table/tree.test.ts` "[CAP-ACCT-KEYBOARD] type-ahead": the next shown row whose name starts with the text, case-insensitive, after the active row, wrapping, none; the siblings of a row.
  - `tests/unit/components/table/treeRows.test.ts` "[CAP-ACCT-KEYBOARD] [INV-33] the tree keys, mounted": each key's effect on the rows and on focus; ⇧← with focus deep in a branch leaves focus on its root; the keys marked handled (so the shell's listener skips them) and a key the tree does not use left alone; the `?` group lists the tree keys only while a tree is mounted.
  - `e2e/gallery/tree.spec.ts` "[INV-33] keyboard only" (Chromium and WebKit): Tab into the tree, then → → ← ← `*` ⇧← and type-ahead, focus and `aria-expanded` checked after each.
- **Expected doc impact:** shared-layer §6 DataTable row (the tree keys); A-accounts.md "Keyboard maps" unchanged (it is the spec); CAP-ACCT-KEYBOARD's note and `code`/`tests`; the generated key reference if one lists the table's actions (check_generated); no user docs (no page yet), no ADR.
- **Neighbours** (IMP-0100):
  - *Ways in:* a key on a focused tree row (→ ← `*` ⇧← a letter); the same keys in the header row (sort headers keep ← → there), in a cell editor or a field (never the table's), during IME composition (never); a tree in a table with no tree (the keys keep today's meaning: nothing in row mode); a key while the ⋯ menu is open (the menu's).
  - *Shared:* the key registry's table scope (`KEYS.table`: `left`, `right` take the tree meaning in row mode, as they have the column meaning in cell mode; `*` and ⇧← are new chords there; a page key may not take them, the existing O4 rule); the shell's window listener (each key the tree uses is marked handled; a letter the tree does not match is still marked handled, since a read-only tree's letters are type-ahead, conventions §5); the `?` list's "This table" group; the focus restore (⇧← and ← use S0312's ancestor step).
  - *After an internal error / stale or racing:* a key on a row whose tree changed under it reads the facts at the press (the active row's facts by id, never a stale index); a type-ahead with no match moves nothing and says nothing.
  - *Keyboard only:* the whole flow above, both browsers (test).
  - *Silent:* no toast, no status line; Enter, `.`, Space, ⌘C and `/` keep their meaning on a tree row (tests).
- **The two mechanism questions:** *Which real setup needs this?* Every keyboard user of the Accounts tree (INV-33; v0.3 had no tree keys). No policy can forbid it. *Two or more fix rounds before?* The key map (`gridKeys`, S0223/S0233/S0237) needed one round per slice; the registry (S0295) one. Not a batch-excluded family.
- **The bytes it protects:** none.
- **Dependencies added:** none.
- **Open questions:** none hit the rubric. Type-ahead is one character (the design: "a typed letter"); WAI-ARIA's optional multi-character prefix is not built (a stated limit: typing `s` twice goes to the second row starting with S, as the design says).

## Decisions
- (agent) **→ and ← reuse the table's `table.right`/`table.left` actions**, which mean "next or previous column" in cell mode and had no meaning in row mode; a second action on the same chord in the table scope would be a registry clash. Their words now say both meanings. `*` and ⇧← are new table actions (`table.expand_siblings`, `table.collapse_all`), so the existing O4 rule keeps a page key off them.
- (agent) **Type-ahead is one character, over the shown rows, by the page's name** (`useTreeRows`' `name`; Accounts: the last segment, as the tree shows it); without a `name` the id is used, which the gallery page first did by mistake (the e2e flow caught it: "c" found nothing among `Assets:Cash`-style ids), so the gallery now passes its leaf name. A letter with no match is still marked handled: on a read-only tree letters are the tree's (conventions §5), and nothing else on the page answers a bare letter.
- (agent) **⇧← leaves focus on the focused row's root**, through S0312's nearest-shown-ancestor step; nothing new.
- (agent) **Two of my own test expectations were wrong when first run, not the code:** ⌘C on a tree row is still the copy (the test expected nothing; now it asserts the copy, and Ctrl on a Mac is the no-op case), and closing Assets by ← leaves the other roots open at depth 1 (the expected list named the roots only).

## Hand-off (PROCESS.md §3 step 4; ADR-0057)
(The verifier reads only the Brief, so this section does not steer its attacks; it is the implementer's own record.)
- **Checks that accept, tag or refuse, each with its must-not-pass test:** the key map's refusal of tree keys while typing, composing or with ⌘/Ctrl/⌥ → `gridKeys.test.ts` "must not pass: no tree key fires while typing, composing, or with ⌘, Ctrl or ⌥"; without a tree, → ← `*` ⇧← and letters are not the table's → "must not pass: without a tree, …".
- **Self-mutation:** not required (no ledger, finance, privacy or security guard). One by hand: `treeEffect`'s `cell === null` guard dropped would let a typed character in cell mode be type-ahead; cell mode with a tree is refused (S0312), so the guard is belt and braces and the mutant is equivalent at the product level (stated, not tested).
- **Population:** none claimed.

## Verifier
- Round 1 over the batch S0312-S0314, head `b7e143fd`: S0313 passes (S0314 failed, see its journal). Attacks on this slice: every tree key, modifiers and typing, `/` `.` Space `?` precedence, ⇧← focus. Report: private archive, `session-1211/reviews/S0312-S0314-verifier-r1.md`.
- No finding on this slice.

## Retro
- Build about 40 min, fix 0 min, 1 verifier round (batch LB1), findings 0H/0M/0L. Cheaper gate: none needed; the e2e keyboard flow caught the gallery's missing `name` before hand-off. Process checks: none fired on a committed tree.
