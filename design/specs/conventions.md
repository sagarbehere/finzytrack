# Conventions every vertical design follows

## Orientation
- **What it is:** the rules that more than one page or operation must keep the same: words, colours, signs, operation names, keys, the draft and undo. Short and normative; each entry cites the decision it comes from.
- **Who uses it:** authors of a vertical design (`verticals/`) write against it; the design and technical reviewers check against it, in each vertical's own review and in the joint review (PROCESS.md §3 "Vertical design review", IMP-0118). A design that departs from an entry says so and cites the owner's words.
- **Where it grows:** each joint review adds its owner picks here (the first: Import and Transactions, 2026-12-10, the owner's "Also yes to creating conventions.md"). Its entries cite `J-Dn` (that review's decisions) and `A-Jn` and `B-Jn` (its bulk fixes), recorded in `verticals/A-transactions.md`, Reviews, "Joint review with Import (2026-12-10)".
- **Reads with:** `visual-language.md` (the look: tokens, parts, voice), `shared-layer.md` (the operations contract, §2), INV-15, INV-16, INV-18, INV-33.
- **Not here:** what one page alone decides (its own design), and how a rule is built (the specs it cites).

## 1. Words
- **One verb per action, the same on every page.** A write the user starts is **"Save"**: the bar's "Save 42 transactions ⌘S", the review's "Save 42 transactions ⌘↵" (with warnings, "Save 42 transactions, 1 warning ⌘↵"), the toast's "Saved 42 transactions.", and "Not saved." with the reason (J-D6, owner: "Save everywhere"; the counted form is A-transactions R2-D37). Import uses the same words; "Register" is not used.
- **"Delete"** removes from the ledger (Transactions); **"Leave out"** keeps a line out of an import (Import). Each has one key, ⌘⌫ (A-transactions R2-D27, R2-D32).
- **"New transaction"** (⌥N) adds a transaction on every grid (A-J27; A-import D17).
- **"Suggest categories"** (⌥C) is the label on every page (A-transactions Δ17).
- **Going to another page:** "Show in <Page>" for a link to a list or a filtered view, "Open in <Page>" for a link to one item (A-J13).
- **Spelling** of user-facing words: "categorise", "uncategorised" (A-J27).
- Sentence case and short plain sentences, as `visual-language.md` §12.

## 2. Colours (one scale)
(J-D8, owner: "One scale (Recommended)".)
- **Red** (`destructive`): something fails or blocks. A Beancount error (a failed balance check's "off by", "Unbalanced"), an integrity refusal, a destructive button.
- **Amber** (`notice-warning`): advice, which can be saved anyway (ADR-0067), such as an import's statement difference or a possible duplicate.
- **No colour on an amount or a balance by itself**: amounts are drawn in the text colour with the sign in the text (A-transactions R2-D42). A negative balance is never red because it is negative: a holding account such as `Assets:Transfer` and an overdraft are normal.
- Account-type badges keep their tones (`visual-language.md` §9); colour is never the only signal (INV-18, WCAG 1.4.1).

## 3. Amounts and signs
- **An amount carries its own sign** as Beancount writes it: a negative with the real minus sign (U+2212), a positive with no "+" (A-J16; `domain/format.ts`).
- **"+" is written only on a change or a difference**, such as a net effect ("+40.00 EUR"), never on a posting, a balance or a total (A-J16).
- **Where a sign would have to be read to understand a figure, words say it instead** (A-J17): "In 3,200.00 · Out 1,238.00" (Out without a minus), "Unbalanced: the postings miss zero by 0.10 INR", "you owe" or "in credit" for a card's balance in a sentence.
- **"Off by" is said in words with its currency** (A-J18): "off by 60.00 EUR, the ledger has less", never "off by −60.00".

## 4. Operation names
(J-D9, owner: "Distinct names (Recommended)"; `shared-layer.md` §2.1.)
- `area.list` and `area.get` for reads of many and of one.
- A **query** that suggests without changing anything: `area.suggest_*` (`transactions.suggest_categories`).
- A **propose** always says so: `area.propose_*` (`transactions.propose_changes`, `transactions.propose_edit`, `transactions.propose_delete`, `import.propose_commit`, `changes.propose_undo`).
- A **stage** uses a stage verb on its object: `area.<object>.stage`, `.update`, `.discard`, `.remove`, `.reread`; a stage that fills working state from a service is `area.drafts.fill_*` (`import.drafts.fill_suggestions`), so a fill is never mistaken for a read-only suggestion.
- The one apply is `changes.apply`.
- A reference to a ledger transaction in any input or output is `{id, content_hash}`, never one of them alone (B-J25-B-J28; A-transactions B.2.2).

## 5. Keys (the global map)
The keys every page shares. A page's design lists its own keys and may not give any key below another meaning (INV-33; one meaning per key, A-import D17). Letter shortcuts take ⌥ (Alt elsewhere), matched by the key's place, and never fire while typing (owner, 2026-12-04); a bare printable key on an editable cell types.

| Keys | Meaning | Where | Source |
|---|---|---|---|
| ⌘1-⌘8, ⌘, · ⌘K · ⌘[ ⌘] · ⌘R · ⌘O | Go to a page, Settings · search for a page · back, forward · read the data again · the workspace menu | everywhere (the shell) | `app/shell/keymap.ts` |
| ? · ⌘/ | All keys (`?` only off an editable cell; ⌘/ everywhere) | everywhere | A-transactions R2-D1 |
| ⌥T · Esc | Go to the newest message · close a popup, clear the selection, give focus back | everywhere | visual-language §15 |
| ⌘F | The page's search field | grids | R2-D1 |
| ↑ ↓ ← → · Home End · ⌘↑ ⌘↓ · PageUp PageDown | Move in the grid | grids | A-transactions B.1.5 |
| Enter · F2 · a typed character | Edit the cell (in row mode, Enter opens the row) | grids | B.1.5 |
| ⌫ | Clear the cell and start editing it | grids | R2-D27 |
| Space · ⇧↑ ⇧↓ · ⌘A | Select · extend · select every loaded row | grids | B.1.5, R2-D5 |
| ⌘C · ⌘V · ⌘D | Copy rows · paste a column · fill down | grids | B.1.4, R2-D13 |
| Shift+F10 | The row's ⋯ menu (also right-click) | grids | R2-D1 |
| ⌥N | New transaction | Transactions, Import | A-import D17 |
| ⌥A · ⌥O | Add a posting · the details panel | Transactions, Import | A-transactions keyboard map |
| ⌥J | The next row needing you | Transactions, Import | R2-D12, A-import D17 |
| ⌥K | Keep (undelete; keep an import line) | Transactions, Import | R2-D15 |
| ⌥C | Suggest categories | Transactions, Import | Δ17, J-D5 |
| ⌘⌫ | Delete (Transactions) · leave out (Import) | Transactions, Import | R2-D27 |
| ⌘S · ⌘↵ | Save (from anywhere on the page) · save from the review | every page with a draft | Δ1, S-U2 |
| ⌘Z | Undo the draft's last step (no cell open) | Transactions, Import | J-D4 |
| ⌥Z · ⌥R | Undo a saved change · Looks right | Activity | S-U2 D1 |
| ⌥H · ⌥U | Show in Activity · next unbalanced | Transactions | A-transactions keyboard map |

**Not yet settled:** Activity's "Next not reviewed" is ⌥N (S-U2), while the grids' "next row needing you" is ⌥J and ⌥N is "New transaction"; the next design that touches Activity brings it to the owner.

## 6. Drafts and undo
- **A draft is kept on this computer, per workspace, until it is saved or discarded.** Leaving the page, switching the workspace, closing the window and a restart keep it, and leaving never asks; the sidebar shows a dot on the page that holds one (J-D2, owner: "Keep it on disk (Recommended)"; Import's session follows the same rule).
- **Discard asks first**, focus on Cancel (INV-16); nothing else about a draft asks.
- **One draft step is one user act** (a cell edit, a bulk action, a fill, Suggest categories). ⌘Z undoes the last step, with no cell open; a step's own Undo is refused while a later step changed the same cells; a draft step has no Redo (A-transactions Δ4; J-D4, owner: "Same steps, same ⌘Z (Recommended)").
- **A saved change is undone once**, from its toast (⌥T) or in Activity (⌥Z), never by ⌘Z; an undo has no Undo and there is no Redo (owner, 2026-12-07, ADR-0073 amendment).
- **One working state, one writer.** A staged state (an import session, a draft) is owned by the caller that made it; another caller sees it read-only at most (J-D1, owner: "One writer (Recommended)"; `shared-layer.md` §2.8).
- **Counts come from the plan.** A toast or a "Last save" line counts what the applied Proposal says, never the page (B-J2).
