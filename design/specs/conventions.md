# Conventions every vertical design follows

## Orientation
- **What it is:** the rules that more than one page or operation must keep the same: words, colours, signs, operation names, keys, the draft and undo. Short and normative; each entry cites the decision it comes from.
- **Who uses it:** authors of a vertical design (`verticals/`) write against it; the design and technical reviewers check against it, in each vertical's own review and in the joint review (PROCESS.md §3 "Vertical design review", IMP-0118). A design that departs from an entry says so and cites the owner's words.
- **Where it grows:** each joint review adds its owner picks here (the first: Import and Transactions, 2026-12-10, the owner's "Also yes to creating conventions.md"). Its entries cite `J-Dn` (that review's decisions) and `A-Jn` and `B-Jn` (its bulk fixes), recorded in `verticals/A-transactions.md`, Reviews, "Joint review with Import (2026-12-10)". The second, the Accounts joint review (2026-12-11; owner: "Apply all (Recommended)" unless a pick is quoted), adds entries citing `JA-n` (its UX seams) and `JB-n` (its technical seams), recorded in `verticals/A-accounts.md`, Reviews, "Joint review (2026-12-11): changes for the neighbour designs".
- **Reads with:** `visual-language.md` (the look: tokens, parts, voice), `shared-layer.md` (the operations contract, §2), INV-15, INV-16, INV-18, INV-33.
- **Not here:** what one page alone decides (its own design), and how a rule is built (the specs it cites).

## 1. Words
- **One verb per action, the same on every page.** A write the user starts is **"Save"**: the bar's "Save 42 transactions ⌘S", the review's "Save 42 transactions ⌘↵" (with warnings, "Save 42 transactions, 1 warning ⌘↵"), the toast's "Saved 42 transactions.", and "Not saved." with the reason (J-D6, owner: "Save everywhere"; the counted form is A-transactions R2-D37). Import uses the same words; "Register" is not used.
- **"Delete"** removes from the ledger (Transactions); **"Leave out"** keeps a line out of an import (Import). Each has one key, ⌘⌫ (A-transactions R2-D27, R2-D32).
- **"New transaction"** (⌥N) adds a transaction on every grid (A-J27; A-import D17).
- **"Suggest categories"** (⌥C) is the label on every page (A-transactions Δ17).
- **Going to another page:** "Show in <Page>" for a link to a list or a filtered view, "Open in <Page>" for a link to one item (A-J13).
- **Spelling** of user-facing words: "categorise", "uncategorised" (A-J27).
- **No account matches** (JA-2): the text "No account matches. Open new accounts before categorising. Open "<name>" on the Accounts page…", a link to New account filled in; ⌘[ returns to the field with the new account offered first; an account that opens later reads "<name> opens on <date>, after this line. Change its open date on the Accounts page…".
- **A balance check is always named by the end of the day it confirms** ("the check at the end of 2026-11-30"); its written date appears in details only (JA-7).
- **"The other half of a transfer"** means already in the ledger; on Import it is left out, on Reconcile it is a match (JA-5).
- **Reconciled:** dated on or before the end of the day a passing balance check of the same commodity confirms; a pad-fed check says "the difference was filled automatically"; a `!` line is never reconciled (JA-14).
- **One matcher and one set of thresholds** (Import's I5); "possible duplicate" (Import) is about saving twice, "probably the same line" (Reconcile) about pairing (JA-16).
- **"Agrees"** for a balance against a balance; **"matches"** and **"matched"** for pairing lines (JA-26).
- A **line** is one posting on an account, as a statement shows it; "posting" appears only in the grid's editing actions (Add posting) (JA-31).
- **An agent's work** shows the agent icon with its name; "(agent)" where only text fits (JA-35, lifted from S-U2's "Who").
- **Every change's summary names its act** in the toast's past tense ("Opened …", "Renamed …", "Reconciled … through …") (JA-6).
- **A dialog that does one act names the act** ("Open account", "Close account", "Merge", "Delete", "Set aside"); "Save" stays for drafts and for Reconcile ("Save and mark reconciled through <date>") (the joint review's "keep" list).
- Sentence case and short plain sentences, as `visual-language.md` §12.

## 2. Colours (one scale)
(J-D8, owner: "One scale (Recommended)".)
- **Red** (`destructive`): something fails or blocks. A Beancount error (a failed balance check's "off by", "Unbalanced"), an integrity refusal, a destructive button.
- **Amber** (`notice-warning`): advice, which can be saved anyway (ADR-0067), such as an import's statement difference or a possible duplicate.
- **There is no green:** a passing state is plain text (JA-25, owner: "Drop Import's green (Recommended)").
- **No colour on an amount or a balance by itself**: amounts are drawn in the text colour with the sign in the text (A-transactions R2-D42). A negative balance is never red because it is negative: a holding account such as `Assets:Transfer` and an overdraft are normal.
- Account-type badges keep their tones (`visual-language.md` §9); colour is never the only signal (INV-18, WCAG 1.4.1).

## 3. Amounts and signs
- **An amount carries its own sign** as Beancount writes it: a negative with the real minus sign (U+2212), a positive with no "+" (A-J16; `domain/format.ts`).
- **"+" is written only on a change or a difference**, such as a net effect ("+40.00 EUR"), never on a posting, a balance or a total (A-J16); a "needs" figure is a change and carries it (UX-D8).
- **Where a sign would have to be read to understand a figure, words say it instead** (A-J17): "In 3,200.00 · Out 1,238.00" (Out without a minus), "Unbalanced: the postings miss zero by 0.10 INR" (MR14 removed "you owe" / "in credit" for a card's balance).
- **A gap is said as the change the ledger needs**, signed, with its currency: statement (or check) minus ledger, "to agree, your ledger needs +60.00 EUR" when it is short, "needs −60.00 EUR" when it has too much; the same figure and sign wherever a difference is shown, so one difference reads the same everywhere; in a short cell "needs +60.00", with the full sentence in the accessible name; never read from the account's kind (a card: "Statement −1,212.65 · Your ledger −1,152.65 · to agree, your ledger needs −60.00 EUR"). A sentence about "after this change", true before a save, says "would need" (S-U2's strip and band, S0306). Never "off by …, the ledger has less / more" or "off by −60.00" (A-J18 and JA-1, as amended by MR14 and UX-D8; owner, 2026-12-12: "Signed "needs" (Recommended)").
- **No meaning from a kind's sign** (MR14; owner, 2026-12-12: "never, ever assume that all numbers of a particular account have a particular sign. e.g. Income being always negative"; replaces JA-19's "(you owe X)" / "(in credit X)"): no word, toggle, colour or check reads a direction from an account's kind (no "you owe" / "in credit", no "Earned"); amounts are shown as the ledger stores them. (The amount-field rules of this amendment come with the Accounts records pass.)
- **Digit grouping is per currency**, whatever the computer's locale: INR (and NPR, PKR, BDT, LKR) lakh-crore, others in thousands (`domain/format.ts`) (JA-32, owner: "Per currency (Recommended)").
- **A computed balance or total** shows the commodity's display precision from the ledger (`dcontext`), or the largest written scale of its inputs when larger; never rounded below a written amount (JB-13).

## 4. Operation names
(J-D9, owner: "Distinct names (Recommended)"; `shared-layer.md` §2.1.)
- `area.list` and `area.get` for reads of many and of one.
- A **query** that suggests without changing anything: `area.suggest_*` (`transactions.suggest_categories`).
- A **propose** always says so: `area.propose_*` (`transactions.propose_changes`, `transactions.propose_edit`, `transactions.propose_delete`, `import.propose_commit`, `changes.propose_undo`).
- A **stage** uses a stage verb on its object: `area.<object>.stage`, `.update`, `.discard`, `.remove`, `.reread`; a stage that fills working state from a service is `area.drafts.fill_*` (`import.drafts.fill_suggestions`), so a fill is never mistaken for a read-only suggestion.
- The one apply is `changes.apply`.
- A reference to a ledger transaction in any input or output is `{id, content_hash}`, never one of them alone (B-J25-B-J28; A-transactions B.2.2). A directive that is not a transaction is referenced `{kind, account, date, key_digest}` (T30 of the Accounts persona review).
- **Reads of one aspect** of an area may be `area.<aspect>` (`transactions.totals`, `transactions.scope_marks`, `accounts.balances`, `accounts.usage`, `reconcile.status`); a task-level read keeps the name its ADR gives (`reconcile.find_gaps`, ADR-0073; `reconcile.find_agreement` follows it) (JB-25).
- **One statement shape for stage calls:** `statement: {opening?, closing?, as_of?}`, signed by the call's declared `sign` (JA-9).

## 5. Keys (the global map)
The keys every page shares. A page's design lists its own keys and may not give any key below another meaning (INV-33; one meaning per key, A-import D17). Letter shortcuts take ⌥ (Alt elsewhere), matched by the key's place, and never fire while typing (owner, 2026-12-04); a bare printable key on an editable cell types. **Every key is an action in the key registry** (ADR-0075; built S0295): `frontend/src/components/app/keyActions.ts` holds each with its id, words, scope (shell, table, editor, page, dialog), page and default chords, and the clash rules of this section run over it in a test. How a press matches: ⌘ is Ctrl off Apple systems; ⌥+letter by place; ⌘+letter by its letter (by place only on a non-Latin layout); with ⌘ or ⌥ the Shift is as the chord says, so a press with an extra modifier is not the chord.

| Keys | Meaning | Where | Source |
|---|---|---|---|
| ⌘1-⌘8, ⌘, · ⌘K · ⌘[ ⌘] · ⌘R · ⌘O | Go to a page, Settings · search for a page · back, forward · read the data again · the workspace menu | everywhere (the shell) | `KEYS.shell` in `components/app/keyActions.ts`, run by `app/shell/keymap.ts` |
| ? · ⌘/ | All keys (`?` only off an editable cell; ⌘/ everywhere) | everywhere | A-transactions R2-D1 |
| ⌥T · Esc | Go to the newest message · close a popup, clear the selection, give focus back | everywhere | visual-language §15 |
| ⌘F | The page's search field | grids | R2-D1 |
| ↑ ↓ ← → · Home End · ⌘↑ ⌘↓ · PageUp PageDown | Move in the grid | grids | A-transactions B.1.5 |
| Enter · F2 · a typed character | Edit the cell (in row mode, Enter opens the row) | grids | B.1.5 |
| ⌫ | Clear the cell and start editing it | grids | R2-D27 |
| Space · ⇧↑ ⇧↓ · ⌘A | Select · extend · select every loaded row | grids | B.1.5, R2-D5 |
| ⌘C · ⌘V · ⌘D | Copy rows · paste a column · fill down | grids | B.1.4, R2-D13 |
| Shift+F10 | The row's ⋯ menu (also right-click) | grids | R2-D1 |
| ⌥N | New <the page's thing>: New transaction (Transactions, Import, Reconcile's lines), New account (Accounts) | every page with a "New" | A-import D17; JA-3 (owner on the Accounts design's Q13: "⌥N (Recommended)") |
| ⌥A · ⌥O | Add a posting · the details panel | Transactions, Import | A-transactions keyboard map |
| ⌥J | Next needing you, on every page (Activity: next not reviewed) | every page | R2-D12, A-import D17; JA-3 (Activity's move: BL-0507, built by S0294) |
| ⌥K | Keep (undelete; keep an import line). On a line marked for delete it reverts the delete; on Reconcile it keeps a ledger line as it is ("Keep it (unexplained)") | Transactions, Import, Reconcile | R2-D15; the joint review's "keep" list |
| Enter on a paired line | Compare (the letters of its choices work inside the comparison) | Import, Reconcile | JA-33 |
| ⌥B · ⌥L | Reconcile… · Add balance check… | Accounts | JA-37 |
| ⌥Y · ⌥P | Take the proposed fix · pair or unpair | Reconcile | JA-37 |
| ⌥F | Choose a file | Import, Reconcile | JA-37 |
| `*` · a typed letter | Expand the siblings · type-ahead (the tree is read-only) | Accounts' tree | JA-37 |
| ⌘E | The posting editor | Transactions, Reconcile | JA-37 |
| ⌥C | Suggest categories | Transactions, Import | Δ17, J-D5 |
| ⌘⌫ | Delete (Transactions) · leave out (Import) | Transactions, Import | R2-D27 |
| ⌘S · ⌘↵ | Save (from anywhere on the page) · the primary action of the focused dialog or step (save from the review; Open account; Compare) | every page with a draft; ⌘↵ in every dialog | Δ1, S-U2; JA-36 |
| ⌘Z | Undo the draft's last step (no cell open) | Transactions, Import | J-D4 |
| ⌥Z · ⌥R | Undo a saved change · Looks right | Activity | S-U2 D1 |
| ⌥H | Show in Activity | Transactions, Accounts | A-transactions keyboard map; JA-37 |
| ⌥U | Next unbalanced | Transactions | A-transactions keyboard map |

## 6. Drafts and undo
- **A draft is kept on this computer, per workspace, until it is saved or discarded.** Leaving the page, switching the workspace, closing the window and a restart keep it, and leaving never asks; the sidebar shows a dot on the page that holds one (J-D2, owner: "Keep it on disk (Recommended)"; Import's session follows the same rule).
- **Discard asks first**, focus on Cancel (INV-16); nothing else about a draft asks.
- **One draft step is one user act** (a cell edit, a bulk action, a fill, Suggest categories). ⌘Z undoes the last step, with no cell open; a step's own Undo is refused while a later step changed the same cells; a draft step has no Redo (A-transactions Δ4; J-D4, owner: "Same steps, same ⌘Z (Recommended)").
- **A saved change is undone once**, from its toast (⌥T) or in Activity (⌥Z), never by ⌘Z; an undo has no Undo and there is no Redo (owner, 2026-12-07, ADR-0073 amendment).
- **One working state, one writer.** A staged state (an import session, a draft) is owned by the caller that made it; another caller sees it read-only at most (J-D1, owner: "One writer (Recommended)"; `shared-layer.md` §2.8).
- **Counts come from the plan.** A toast or a "Last save" line counts what the applied Proposal says, never the page (B-J2). Count words are the plan's: added, changed, deleted, and "balance check written"; a page's own words ("fixes") stay in its working area, never in a toast (JA-17).
- **Cannot tell** works the same for every staged state: the rows read "Saving…" and refuse edits, Discard waits for the outcome, the plan is held, the next Save checks first (JA-10).
- **An agent's change is the agent's**, whatever it read to make it: Who names the agent, and it is "Not reviewed" until you mark it (ADR-0076, owner 2026-12-12: agents finish, you review afterwards). Taking over an agent's staged state is only your choice, to finish what an agent left; its save is then yours, "Read by <agent>, saved by You", and reviewed (JA-22).
- **Review reasons are one registry**, `shared-layer.md` §2.4 item 3: (1) breaks a reconciled balance, (2) a new ledger error, (3) rows not on screen, then each page's additions with their payloads (J12's registry, JB-9). They open the review in the window; on an agent's change they are flags in Activity, never a refusal (ADR-0076).
