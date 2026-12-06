# S-U2: ChangeView, ProposalReview, Undo and Activity, design

- **Status:** draft (written 2026-12-06 on `lane/shared-fe` at d4b27eb9; not yet reviewed). Docs only: PROCESS.md §3 "Vertical design review" (IMP-0102), ADR-0072 decision 4.
- **Name:** S-U2 is the shared layer's slice 9 (`design/specs/shared-layer.md` §8 row 9; roadmap §1 S9), not a lane's vertical, so the file takes the slice's name in place of `<milestone>` (README).
- **Basis:** v0.3 has none of these screens. Owner, 2026-12-06, in session: "Since v0.3 did not have these screens, go ahead and propose some in the same visual design language that we are using for the rest. Of course, if you really need the screenshots, we'll wait until I'm back at my desk". So there is no "faithful" option (roadmap §3.3): the screens are designed fresh in v0.4's look (`visual-language.md`, the approved Transactions boards). The words and flow stay close to what the owner knows from v0.3: "Save Changes (N)" became ⌘S with "Saved N transactions." (`TransactionsView.vue`), the warning line "AI can make mistakes — review output carefully." (`AssistantView.vue`, `AIImportPanel.vue`), the bell's list (CAP-NOTIFY-PANEL). No decision below needs a v0.3 screenshot.
- **Capabilities:** CAP-AI-PROPOSALS (the UI half), CAP-DATA-UNDO (the UI half), CAP-TXN-SAVE and CAP-TXN-OPLOG (the review dialog and the toast's Undo that lane A's draft calls), CAP-SET-ACTIVITY-CLEAR (only the flow; where it lives is question Q1). **Gap:** no capability row names the Activity page, "Looks right" or "Show in Activity"; the first slice adds them (CAP-ACT-PAGE, CAP-ACT-REVIEWED, CAP-ACT-SHOW-IN; IDs to be confirmed by the orchestrator).
- **ADRs and invariants relied on:** ADR-0073 (operations, the trail, Undo, the reconciled-balance flag; its note on direct save for agents), ADR-0038 and its amendment of 2026-12-03 (direct save), ADR-0067 (integrity blocks, accounting advises), ADR-0071 and ADR-0072 (one design pass, keyboard map on the mock-up), ADR-0035 (DataTable, DialogShell, ConfirmDialog), ADR-0018 (workspace routes, the change link), ADR-0023 (dates and number grouping), ADR-0017 (the trail is machine-local); INV-13, INV-15, INV-16, INV-22, INV-23, INV-33, INV-18.
- **Reads with:** `design/specs/shared-layer.md` §2.4, §3, §4.4, §6, §8 row 9, §10 B and D; `verticals/A-transactions.md` (keyboard map, the draft and saving, board 5); journals S0238, S0239, S0240, S0244 (on `next`), S0245.
- **Mock-up:** one self-contained page with eight boards (the orchestrator publishes it; its link goes here). Board list in Part A, "The mock-up".

## Part A: what the user can do, and how

### Jobs
- Open an agent's change from its link and see what it did: who, when, why, the effect on each account, the transactions, and the file diff (CAP-AI-PROPOSALS; D2, D9).
- See every change Finzytrack saved, newest first, and find one by period, account (or a whole branch of accounts), who made it, or whether it was reviewed (CAP-ACT-PAGE; D3, D10).
- Mark an agent's change as reviewed with one key, or a whole filtered list at once (CAP-ACT-REVIEWED; D1).
- See where a ledger file was changed outside Finzytrack, between two of its changes (CAP-ACT-PAGE; shared-layer §3.2).
- Undo one change, several as one, or "everything this agent did since …", with a preview whenever later changes are involved; redo by undoing the undo (CAP-DATA-UNDO; D5).
- Look at a save before it happens, only when it needs a look: a broken reconciled balance, a new ledger error, or rows not on screen (CAP-TXN-SAVE; D8; the direct-save rule).
- From a transaction, open the change that wrote it (CAP-ACT-SHOW-IN; D3).
- Be told, in the band and the bell, when an agent's change broke a balance that matched a statement (ADR-0073 decision 3; owner: "Yes, this is okay.").
- Get the activity list back when a record in it is damaged: set the damaged records aside (S0240; `changes.set_aside_damaged`).
- Clear old activity on request (CAP-SET-ACTIVITY-CLEAR; owner, 2026-12-03: "Yes, add it."; where it lives: Q1).

### Words used on these screens
- **Change:** one save, by the window or by an agent: one entry in Activity, one Undo.
- **Who:** the person in this window is "You"; an agent is the name it gave Finzytrack (for example "Claude Desktop"); the built-in assistant is "AI Assistant". An agent's name is "as claimed": the detail page says "The name the agent gave. Finzytrack cannot check it."
- **Why:** the reason the agent gave (its own words, shown as text, never as a link or formatting), and Finzytrack's own summary ("Add 1 transaction dated 2026-12-02 with 2 postings.").
- **Status:** Saved, Saving…, Not saved, Cannot tell (Finzytrack does not know whether it was saved), Undone (a later change undid it).

### Screens and flows

Four parts, one component shared by three of them (shared-layer §6): **ChangeView** shows a change; **ProposalReview** is ChangeView in a dialog before a save; the **Undo preview** is ChangeView of the undo's plan; the **Activity page** lists changes and opens each one in a detail page that holds ChangeView.

#### ChangeView (D2; boards 2, 3, 5)

What it shows, top to bottom:
1. **Breaks a reconciled balance** (only when the change does), a warning strip, one line per balance: "Checking on 2026-11-30: statement 4,210.00 (the ledger matched it); after this change 4,150.00, off by −60.00 EUR." When Beancount's numbers may be rounded (shared-layer §3.4): "Checking on 2026-11-30: no longer matches the statement." The account name links to the account's transactions (D6). The wording is §3.4's (S0239 round 1, finance F2); board 5 of the Transactions mock-up shows an older wording ("was 4,210.00 = statement"), which this replaces.
2. **New ledger errors** (a proposal only): "1 new ledger error. You can save anyway." with each error's text, account and date. A change in Activity says "Saved with 1 warning accepted." and lists the same lines.
3. **Net effect**, a row of pills, one per account and currency: "Assets:Bank:Checking −3,412.18 EUR · Expenses:Food:Groceries +1,020.40 EUR · 6 other accounts". Up to four pills, the largest amounts first; "6 other accounts" is a button that shows all of them in place ("Show fewer" closes). Shared-layer §6 writes "38 other postings"; the server answers per account, so the count is of accounts.
4. **Two tabs** (PageTabs): "Transactions (N)" and "File diff (N files)". The first opens.
5. **Transactions tab:** the shared DataTable in row mode, drawn as the transaction grid (grid variant B): one row per posting, the transaction's cells spanning its postings; columns #, Date, Payee, Narration, Account, Amount, Currency. Grouped **Added · N**, **Changed · N**, **Removed · N** (only groups that have rows); a group header is a row, not a Tab stop. A changed field shows the old value struck through before the new one, and screen readers hear "was 45.00, now 105.00". A removed transaction is struck through whole. Tags, links and flag show under the narration in `muted-foreground` when present.
6. **File diff tab:** per file, its path, then the lines removed (−) and added (+) with three lines of context, monospace, long lines wrapped. Only this panel scrolls sideways at 400 px.

When the change lists no transactions (an operation whose plan does not list them, shared-layer §2.4 item 1, "entries null"), the Transactions tab says "This change does not list its transactions. See the file diff." and the File diff tab opens.

A large change (an import of 1,000 transactions) is one virtualized table; "Showing 100 of 1,000" at its foot, as every DataTable.

**At 400 px** (board 3): the pills wrap, one per line; the warning strip wraps; the tabs stay; the table scrolls sideways inside its card, its # column sticky; the file diff scrolls inside its own panel. The dialog (ProposalReview, Undo preview) fills the window with its title and buttons fixed (visual-language §6). Nothing makes the page scroll sideways (§16).

#### ProposalReview (D8; board 4; also Transactions board 5)

**When it opens** (shared-layer §2.4 item 5, §6; ADR-0038 amendment; owner: "Yes to the direct save with one comment. The same rule should also apply for an AI agent. I don't foresee myself reviewing every single edit proposed by an AI agent."):
- In the window, ⌘S (and every other Save: Register in Import, a dialog's Save) saves at once, with the toast "Saved 3 transactions. Undo", when nothing needs a look.
- It opens instead when the save would (1) break a balance that matched a statement, (2) add a new ledger error, or (3) change transactions that are not on screen (lane A's definition: rows outside the pages loaded so far).
- "Review…" opens it on request, at any time, before saving.
- **Agents never see this dialog.** An agent proposes and then applies by naming the plan (INV-13). When the user asked for the change, the agent applies it and replies with the summary and the Activity link; it asks the user in the chat first only when there are warnings (§4.4). So an agent's change is reviewed after the fact, on the Activity page, if at all. A window review of an agent's plan before it is applied is question Q4.

**The dialog:**
- Title "Review before saving"; one line under it saying why it opened: "This save breaks a balance that matched your statement." / "This save adds a new ledger error." / "This save changes 412 transactions, and 400 of them are not on screen."
- ChangeView below. **Focus starts on the transaction table**, so a reflex Enter saves nothing.
- Buttons: Cancel (Esc) and the primary "Save ⌘↵", or "Save with N warnings ⌘↵" when there is anything to accept: one acknowledgement covers every warning (ADR-0067: accounting errors advise, they never block). Each broken balance and each new ledger error counts as one warning.
- A blocking error (an integrity refusal, ADR-0067) disables Save and says why under the buttons, with the registry's next step.
- **Stale:** when the ledger changed since the preview (`PREVIEW_STALE`, `PLAN_EXPIRED`): "The ledger changed since this preview. Preview again." with "Preview again" (primary), which runs the propose again and redraws the dialog; nothing was saved.
- **Saving:** the button reads "Saving…", disabled; Esc does nothing until the answer (the save runs to its end; ADR-0063).
- **Failed:** the dialog stays: "Not saved." with the registry's reason, "Your ledger files are safe." when the server says `data_safe`, and the next step. "Cannot tell" (`CHANGE_OUTCOME_UNKNOWN`): "Finzytrack cannot tell whether this change was saved." with "Open in Activity". Never "Not saved" for an outcome that is not known (INV-22).
- **Saved:** the dialog closes, focus returns to what opened it, and the toast says "Saved 412 transactions. Undo".

#### Undo (D5; boards 5, 6)

Undo is a change like any other: its own entry in Activity, with its own Undo, which is the redo. The operations are S-W2's and **not built yet**; this design follows shared-layer §3.3 as planned, and Part B lists what S-W2 must answer for it.

**Ways in:**
1. The toast after a window save: "Saved 3 transactions. Undo".
2. The Activity page: the focused change's Undo (⌘Z, or its ⋯ menu), or "Undo selected (3)" for selected changes.
3. A change's detail page: "Undo" in its header (⌘Z).
4. "Undo everything Claude Desktop did since…": in the Who filter's ⋯ menu when an agent is chosen (board 6).

**The rule for acting at once** (D5): Undo acts at once, with no preview, only when (a) nothing has touched those transactions since and (b) the undo adds no warning. Then the toast reads "Undone. 3 transactions removed. Redo". Otherwise the **Undo preview** opens (board 5):
- Later changes touched the same transactions: "2 later changes edited these transactions. Undo all three?" The preview shows the plan for all three, and the button is "Undo 3 changes ⌘↵".
- The undo would break a reconciled balance or add a ledger error: the same strip as ProposalReview, and "Undo with 1 warning ⌘↵".
- Several changes, or "everything … since": always the preview (one plan, one entry in Activity, one Undo).
Whether Undo from the Activity list also follows the "act at once" rule is question Q2 (recommended: yes, the same rule everywhere).

**The preview dialog:** title "Undo preview", the line "Undo Add 1 transaction dated 2026-12-02 … (You, 2 Dec 14:32)", ChangeView of the undo's plan (the transactions it removes are under "Removed", the ones it puts back under "Added"), focus on the table, Cancel (Esc), "Undo ⌘↵". Stale, saving and failed states as ProposalReview.

**"Everything this agent did since…"** (board 6): a small dialog: "Undo everything Claude Desktop did since" with a date and time field, filled with the period's start (or the start of today), and the help line "Only changes Activity still keeps can be undone." Continue (⌘↵) opens the preview. Changes older than what Activity keeps are not undone (S0244, V2).

**Outcomes, said as they are** (§3.3): "Undone. 40 transactions removed." / "Not undone: the file was edited outside Finzytrack and the transaction is no longer there." / "Not undone:" and the registry's reason. A "Cannot tell" outcome says so, with "Open in Activity".

**When Undo is not offered** (the button is shown disabled with its reason as help text, never hidden, so the user learns why):
- Not saved: "Nothing to undo: this change was not saved."
- Cannot tell, or Saving…: "Undo is not available: Finzytrack cannot tell whether this change was saved." (S-W2 refuses `CHANGE_NOT_SETTLED`.)
- Undone already: "Already undone. Undo the undo to redo it." with a link to that change.
- An outside change: "Outside change, no Undo." (no button).

#### The Activity page (D1, D3, D10; boards 1, 7, 8)

**In the shell:** a sidebar item "Activity", icon Lucide `history`, shortcut ⌘7 (the slot Query freed; AI Assistant keeps ⌘8; visual-language §5). Route `/w/:ws/activity`. Page title "Activity", helper line "Every change Finzytrack saved, newest first, each with Undo."

**Filter bar** (the shared FilterBar, live after 150 ms, in the URL):
- **Period** segments (Today, 7 days, 30 days, This year, All; More…), the range shown beside it. The days are the user's own days, turned into times on this computer (the trail stores instants).
- **Account:** the shared account field (`AccountCombobox`, `use: 'filter'`): one account, or a parent "Expenses:Food (and sub-accounts)" (BL-0414). It finds changes whose transactions or net effect touch that account.
- **Who:** All, You, AI Assistant, and each agent name Activity holds ("Claude Desktop").
- **Reviewed:** All, Not reviewed, Reviewed.
- "+ Filter": "Breaks a reconciled balance".
- **Show in Activity** arrives as a chip "Transaction: Market Hall, 2026-12-02 ×" (the entry filter).

**The table** (DataTable, row mode; ledger grid lines off, horizontal hairlines only, visual-language §7):

| Column | Shows |
|---|---|
| (checkbox) | selection, for "Undo selected" |
| Status | icons with names, problems first: broken balance (red), Cannot tell, Not saved, Undone; nothing for Saved |
| When | `2026-12-02 14:32`, the computer's time zone |
| Who | "Claude Desktop", "You", or "Claude Desktop, saved by You" when proposer and applier differ |
| What | Finzytrack's summary, then the agent's reason in `muted-foreground` on a second line, cut with an ellipsis (the detail shows it whole) |
| Net effect | the first two pills, then "+3 accounts" |
| Reviewed | "Not reviewed" pill (`chip` token) on agent changes not yet reviewed; empty when reviewed; changes saved in the window are reviewed (the person pressed Save) |

Under the table: "Showing 100 of 2,413", more on scroll; there is no totals footer (a list of changes has no meaningful sum).

**Outside-change rows** (board 7): a row across the table on `muted`, an icon and "Outside change, no Undo", then "main.beancount was changed outside Finzytrack after the change of 14:02." The row is a stop for ↑/↓; Enter shows the file names and the two changes on either side. Outside rows show only when no filter but the period is set; with another filter on, a line under the bar says "Outside changes show only with no filter but the period." The stated limit (shared-layer §3.2): an outside edit made after the last change shows once the next change exists.

**Set-aside line** (board 8): when `set_aside` > 0, a line above the table: "2 changes have damaged records set aside. They are not in this list and cannot be undone." (When the count cannot be told: "Finzytrack cannot tell whether damaged records were set aside.")

**Actions:**
- **Enter** opens the change's detail page.
- **⌥R "Looks right"** marks the focused change reviewed; the pill goes; focus stays. One-way (Q3).
- **"Mark all reviewed (37)"**, a button in the bar while the Reviewed filter is "Not reviewed" and the list has rows: marks every change the filter selects that was listed when the button was pressed (newer changes that arrive meanwhile are not marked). Toast "Marked 37 changes as reviewed." No confirm (nothing is lost: it only clears a mark).
- **⌥N** moves focus to the next change that is not reviewed.
- **⌘Z** undoes the focused change, or the selected changes (the Undo rules above). ⌘Z works only on this page and the detail page (shared-layer §6).
- **⋯ menu** of a row (`.`, Shift+F10, right-click, the ⋯ button): Open, Looks right, Undo, Show transactions (Transactions filtered to the change's first account and day: D6's link), Copy link.

**States** (visual-language §6; board 8):
- **Loading:** nothing for 300 ms, then skeleton rows, "Still working…" after 2 s (a large list can take seconds: Part B, Risks).
- **Empty (no change at all):** "No changes yet. Changes you or an agent save appear here, each with Undo." No button.
- **Empty (filters):** "No changes match these filters." with "Clear filters".
- **Stale** (a re-read failed with rows on screen): "Could not update the activity list. Showing what was read at 14:32." with Try again; the rows stay readable; Undo and Looks right are disabled meanwhile ("Try again first: the list may be out of date.").
- **`TRAIL_UNREADABLE`:** the error card "Finzytrack could not read its activity list." "Try again in a moment. If it keeps happening, copy the diagnostics and report a problem." Try again, Copy diagnostics.
- **`TRAIL_RECORDS_DAMAGED`:** the error card "Finzytrack cannot show its activity list: a change record in it is damaged." "Set aside the damaged change records, then show the list again." Primary **"Set aside damaged records…"**, then Copy diagnostics. The button asks first (ConfirmDialog, focus on Cancel, INV-16): "Set aside the damaged change records? Finzytrack moves them out of the activity list into a folder beside it. Nothing is deleted, and nothing in your ledger changes. The changes they belong to can no longer be undone." Buttons Cancel and "Set aside". After it: the list reads again, and the toast says "Set aside 2 damaged changes." On `TRAIL_SET_ASIDE_FAILED`: "Finzytrack could not set aside every damaged change record." "Try again. If it keeps happening, restart Finzytrack and try again." (those moved stay moved). On `TRAIL_UNREADABLE` during it: the card above.
- **Agents off or no agent changes yet** make no difference: the page lists the window's own changes too.

#### A change's detail page (D9; boards 2, 3)

Route `/w/:ws/activity/:changeId`, the stable link an agent gives ("Applied 40 transactions. Review or undo: <link>"). Detail-page template: Back, the title (the summary), and a header card:
- **Who:** "Claude Desktop" (with the "as claimed" note), "saved by You" when different; **When:** `2026-12-02 14:32`; **Status:** Saved / Not saved (the reason) / Cannot tell / Undone by (a link) / Undoes (a link);
- **Why:** the agent's reason in full, in a quoted box, with "The agent's own words." in helper text;
- **Request** (where the client sent a conversation id): not shown (an id means nothing to the user).
- Buttons: Undo (⌘Z), Looks right (⌥R, only while not reviewed), Copy link.
Then ChangeView. Then "Files: main.beancount" with "Changed outside Finzytrack since" when an outside row follows it.

States: loading (skeleton header and table); **not found** (`CHANGE_NOT_FOUND`): "This workspace has no record of that change." and "Activity keeps the newest 1,000 changes, up to 256 MB. Older changes and their Undo are removed. The link may also be from another workspace." with "Go to Activity"; a link naming another workspace shows the workspace card (A-transactions B.1.3); **Cannot tell**: the header says "Finzytrack cannot tell whether this change was saved. Check the ledger file." and Undo is disabled with that reason.

Back (and ⌘[) returns to the list with focus on the row it came from (`returnFocus`, S0224).

#### Show in Activity (D3)

Lane A puts it on each transaction row (⌥H, the row's ⋯ menu). It opens Activity filtered to that transaction (the chip above). One change found: its detail page opens directly. Several (two transactions written alike, or an add followed by an edit): the filtered list. None: the list, empty, saying "No change in Activity wrote this transaction as it is now. It may be older than what Activity keeps, or written outside Finzytrack." (A transaction edited later is found by the change that wrote its current form; stated.)

#### The band and the bell (board 1)

Only for agent changes that broke a reconciled balance and are not yet reviewed (owner, 2026-12-03: "Yes, this is okay."; "Not reviewed" alone is never counted there):
- **Band**, a data notice (ranked with the data notices, visual-language §5): "An agent's change broke a reconciled balance. Claude Desktop, 2 Dec 14:32: Checking off by −60.00 EUR." with "Review" (opens the change) and Dismiss. Two or more: "2 agent changes broke reconciled balances." with "Review" opening Activity filtered to them.
- **Bell:** one entry per such change, the same line, marked read on open.
- It goes away when the change is marked reviewed (⌥R), undone, or dismissed (Dismiss hides it until another such change arrives).
- **Never from stale data:** if the read that would show it fails, the band and bell show nothing from an older read.

#### Clearing old activity (CAP-SET-ACTIVITY-CLEAR; board 8, a small specimen)

"Clear activity older than…" with a choice (30 days, 90 days, 1 year, a date). The first answer counts: "This removes 812 changes and their Undo. Your ledger does not change." ConfirmDialog, focus on Cancel, the action "Remove 812 changes". Then the toast "Removed 812 changes from Activity." The capability row says the Settings lane decides its place; Q1 asks whether it lives there or in this page's menu.

### Keyboard map (INV-33; every board shows its keys)

Page letter keys take ⌥, matched by the key's place (owner, 2026-12-04: "Typing always edits; the shortcuts move to ⌥+letter everywhere on the grid"); none fires while typing in a field. Every key has a visible button or a menu item.

| Keys | Activity list | Detail page | ProposalReview and Undo preview |
|---|---|---|---|
| ⌘7 | go to Activity (shell) | same | — |
| ↑ ↓ PgUp PgDn Home End | move by change | move in the transaction table | move in the transaction table |
| Enter | open the change; on an outside row, show its files | — | nothing (focus starts here, so Enter never saves) |
| Space · ⇧↑ ⇧↓ · ⌘A | select · extend · select all loaded | — | — |
| ⌥R | Looks right (the focused change) | Looks right | — |
| ⌥N | next not reviewed | — | — |
| ⌘Z | Undo the focused or selected changes | Undo this change | — |
| ⌥D | — | switch Transactions / File diff | switch Transactions / File diff |
| ⌘C | copy the rows as text | copy the selected postings | copy the selected postings |
| / | go to the filter bar | — | — |
| . or Shift+F10 | the row's ⋯ menu | — | — |
| Tab | the bar, the table (one stop), "Mark all reviewed" | header buttons, tabs, table | strip links, tabs, table, Cancel, Save |
| ← → on the tabs | — | change tab | change tab |
| ⌘↵ | — | — | Save / Undo |
| Esc | clear the selection, close a menu | — | Cancel (gives focus back to the opener) |
| ⌘[ | back (shell) | back to the list, focus on the row | — |
| ? | all keys | all keys | all keys |

⌥T stays the toasts' (shell). ⌥H (Show in Activity) and ⌥U are lane A's on the Transactions page; ⌥N here means "next needing review", as in Import's review mode.

### The mock-up
One page of eight boards in the approved look (`visual-language.md`, the Transactions boards' CSS), invented data only (INV-23), each board's keys listed under it:
1. Activity, filled: filters, an agent change not reviewed with a broken balance, a window change, an undone change, an outside-change row; the band above.
2. A change's detail page (Claude Desktop's import of 3 transactions): header, net effect, the Added group, the File diff tab's label.
3. The same detail at 400 px, and the File diff tab at 400 px.
4. ProposalReview: a save that breaks a reconciled balance and changes rows not on screen.
5. Undo preview: "2 later changes edited these transactions. Undo all three?", plus the three toasts (Saved / Undone / Not undone).
6. "Undo everything Claude Desktop did since…".
7. Activity: the empty state, the filtered-empty state, the stale strip.
8. Activity: damaged records (the card, the confirm), the set-aside line, the clear-activity confirm.
There is no faithful/re-imagined pair: v0.3 has no such screens (the owner's words above).

### Finance meaning
- **Net effect** (engine, protocol v3, `Decimal`, shared-layer §2.4): for each account and currency, how much its balance goes up or down when the change is saved. Example: an import of three card purchases (groceries 70.00, 26.15 and coffee 4.20 EUR) shows "Liabilities:Card −100.35 EUR · Expenses:Food:Groceries +96.15 EUR · Expenses:Food:Coffee +4.20 EUR". The card's balance goes down by 100.35 (you owe more: a liability is negative in Beancount), and the two spending accounts go up. For a change with no cost or price, the pills of one currency add up to zero; a purchase of shares does not (Beancount balances it by cost: buying 10 VTI at 100 USD shows Assets:Broker:VTI +10 VTI and Assets:Broker:Cash −1,000 USD). It counts what Beancount changes as a result too: a `pad` before an assertion moves with the change (§3.4's pad limit). The window shows the server's numbers as they are; it adds or rounds nothing (EP-23). Oracle: Beancount's own load (S0235's corpus).
- **Undo's net effect** is the same with the signs turned: undoing that import shows "Liabilities:Card +100.35 EUR …".
- **Broken reconciled balance** (§3.4): a `balance` line in the ledger says what the bank statement showed on a date. "Statement 4,210.00 (the ledger matched it)" means the ledger agreed with the statement before this change (within Beancount's tolerance). "After this change 4,150.00, off by −60.00 EUR" means the ledger now has 60.00 less in that account on that date than the statement: off by = after − statement. A wrong or duplicate payment is the usual cause. On a card (a liability, negative in Beancount), the mock-up's example: "Liabilities:Card on 2026-12-01: statement −1,240.00 (the ledger matched it); after this change −1,340.35, off by −100.35 EUR" means the ledger now says you owe 100.35 more than the statement does; an agent that imports three purchases dated before a statement the ledger already matched has most likely added duplicates. Oracle: Beancount's `BalanceError` (S0239).
- **Posting amounts** in the table are the amounts as Beancount booked them; an amount the writer left out shows the amount Beancount filled in (stated: the record does not say which one was left out, so there is no "auto" mark here, unlike the grid).
- **No sums are made on these screens:** no totals footer, no counts of money. "+3 accounts" counts accounts, not amounts.

### Out of scope
- A window review of an agent's plan before it is applied (Q4); a "proposals waiting" bell entry (dropped, shared-layer §10 A question 3).
- "Open in Transactions" from a row of ChangeView: needs a transaction filter by entry digest on `transactions.list` (lane A's page; backlog row to be added by the first slice).
- Undo of config changes (rules, dashboards): waits for the first config-writing lane (§3.3).
- A sidebar count of "Not reviewed" (the owner kept it a filter only).
- Opening the packaged desktop window from an agent's link: BL-0095 (the link opens the browser until then).

## Part B: how it is built

### B.1 What exists, what is planned, what is missing

| Piece | State on the lane (d4b27eb9) and `next` | S-U2 needs |
|---|---|---|
| `changes.apply` (window), `changes.get`, `changes.list`, `changes.set_aside_damaged` | built (S0238, S0240); `changes.get` gives the window every entry; the list fails closed | as built, plus B.2's additions |
| Trail bound and trim | built on `next` (S0244: 1000 changes, 256 MB, trimmed at a session's first save) | the not-found text on the detail page |
| Settling a crashed change | BL-0423, right before S-W2 | "Cannot tell" stays until it lands |
| `changes.propose_undo`, `data.undo`, promotion | S-W2, not built | B.2 item 6 (what S-W2 must answer) |
| Changed and removed `entries` | BL-0401 (with its must-do: partial-line splices in the diff) | Undo preview's Removed group and diff |
| `changes.mark_reviewed` | planned in shared-layer §2.2, no row | built here (B.2 item 3) |
| `link`, `--ui-origin`, `MCP_WAIT` | BL-0411 ("built with S-U2") | built here |
| Account subtree filter | BL-0414 | built here |
| DataTable row mode, ⋯ menu, paging, focus restore, return focus, FilterBar, AccountCombobox `use: 'filter'`, DialogShell, ConfirmDialog, toasts, notice band, bell, QueryState | built (S0197-S0245) | reused unchanged |
| DataTable group header rows | not built (shared-layer §6 names them) | built here |
| `useProposal` | planned (A-transactions B.1.10) | built here |

### B.2 Data and routes (the operations it calls)

All are operations (shared-layer §2): HTTP `…/ops/<name>`, MCP tools from the same registry.

1. **`changes.list`** (query) as built, plus, additively (§2.1 versioning: new optional inputs and output fields stay version 1):
   - `account_match: exact | subtree` (BL-0414): a subtree resolves names through the mirror's existing subtree SQL and then matches exactly (EP-23; no name test in the sidecar);
   - `kind: window | agent | assistant` (either party's kind) and `flagged: true` (`breaks_reconciled` ≥ 1), for the Who filter, the band and the bell;
   - on each row `undo_of` and `undone_by` (derived from the records, §3.1, T8), for the Undone status and its links;
   - on the page `clients`: the distinct claimed names in the trail (at most 50, first seen first), for the Who filter's choices; the scan already reads every record.
   Errors unchanged (`TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED`, `CURSOR_STALE`, `CURSOR_MISMATCH`, `VALIDATION_FAILED`).
2. **`changes.get`** (query) as built, plus `diff` (per-file hunks, the proposal's own) and `acknowledged_errors` (`[{type, message, account, date}]`), read from the record. **This needs the trail's pending record to keep both** (B.3).
3. **`changes.mark_reviewed`** (stage; `agents=False`): `{change_ids: [≤1000]}` or `{filters…, through: change_id}` (the same filters as the list; marks the changes they select at or before `through`'s place, so a change applied after the user pressed is never marked unseen). Writes `<change_id>.reviewed` create-once (an existing marker is already reviewed: success); refuses an id with no record (`CHANGE_NOT_FOUND`), a trail it cannot read (`TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED`). Answers `{marked}`. **Not offered to agents:** an agent marking its own change reviewed would defeat D1 (INV-13's "findable"); the registry's `agents=False`.
4. **`changes.set_aside_damaged`** (stage) as built.
5. **`changes.apply`** as built, plus BL-0411's `link` and, for agents, `MCP_WAIT`. **The last line of S-U2 removes `AGENT_APPLY_NOT_YET`** (T2), after S-W2 has promoted `txn.add` and `data.undo`.
6. **`changes.propose_undo`** (S-W2, propose): `{change_ids}` or `{client, since}`. For this UI it must answer, beside the `Proposal`: `undoes: [change_id]` (the changes the plan undoes); `exact: bool` (every span mapped exactly or through the chain; false when the unique-text fallback was used); and, when later changes overlap, a refusal `CHANGE_TOUCHED_LATER {later: [change_id]}` that the UI turns into the "Undo all three?" offer by proposing all ids. The toast's "act at once" rule is: `exact` and not `ack_required` and `undoes` is exactly the change asked. Handed to S-W2's brief as requirements, not decided here.
7. **`changes.clear`** (CAP-SET-ACTIVITY-CLEAR; stage; `agents=False`; only if Q1 puts it in S-U2): `{before: Instant, dry_run: bool}` → `{removed}`; uses S0244's trim order (outcomes and markers, folder sync, then pending records) under the trail's lock; never a change of this session (S0244 F-A); refuses on a damaged trail. **Not offered to agents:** an agent could erase the record of what it did.

**Routes (frontend):** `features/activity/` exports `/w/:ws/activity` and `/w/:ws/activity/:changeId` (ADR-0018; `app/router.ts` one line). `pages.ts` adds Activity with key `7`; the `?` list and page search follow.

### B.3 Write paths and the bytes they protect

| Write | Bytes it protects | Review row |
|---|---|---|
| The pending record keeps `diff` and `acknowledged_errors` | the trail's records (machine-local user data); the strict codec must read every older record or refuse it | Full, hardening an existing write path (S0238/S0240 family: verifier, data-safety red team, mutants) |
| `changes.mark_reviewed` | the markers only; never a record | Full, new write path (user data; a false "reviewed" hides an agent change: class (a)) |
| `changes.clear` (Q1) | the trail's records; never `set-aside/`, never this session's | Full, new write path (deletes) |
| Window apply and undo through `useProposal` | none of its own: `changes.apply`'s, unchanged | Light (UI) |
| Removing `AGENT_APPLY_NOT_YET` | the ledger, through agents' applies | Security (the agent surface): verifier + security red team |

**The record format must change before S-W2 promotes anything.** Today no trail exists outside tests (nothing is promoted, §3.1). The codec reads a record missing a required key as `Unreadable`, so a key added after real records exist turns every older record damaged and refuses the whole list (fail closed). Either the record change lands before S-W2, or the codec accepts a record without the new keys (and the detail says "This change was recorded before Finzytrack kept its diff."). The first is cheaper; the slice plan orders it so.

### B.4 Frontend structure
- `components/app/change/`: `ChangeView.vue` (strip, warnings, tabs), `NetEffectPills.vue`, `ChangeEntries.ts` (proposal entries and recorded entries to DataTable blocks with groups and old values), `FileDiff.vue`. Markup only (INV-12); no arithmetic on amounts (EP-23's sum lint).
- `components/app/table/`: group header rows (a `group` item between blocks: drawn, measured, not focusable, skipped by ↑/↓, `role="row"` with one `columnheader`-like cell spanning; announced as "Added, 3 transactions").
- `features/changes/useProposal.ts`: the one window path for every write: `propose → decide(direct | review) → apply`, the decision a pure function of the `Proposal` and the caller's "all rows on screen" flag (lane A supplies it); `ProposalReview.vue` (DialogShell over ChangeView). Statecharts: `idle → proposing → (applying | reviewing → applying) → saved | failed | unknown`, with `stale` from `PREVIEW_STALE`/`PLAN_EXPIRED` back to `proposing`. Its tests are statechart tests (EP-19: truthful outcomes are tested by statecharts).
- `features/changes/useUndo.ts`: the toast's and the page's Undo over `propose_undo` and `useProposal`.
- `features/activity/`: `ActivityPage.vue`, `ChangeDetailPage.vue`, `activityFilters.ts` (the schema for `useFilters`: period → `since`/`until` in the computer's zone, account with match, kind/client, reviewed, flagged, entry), `useActivityAlerts.ts` (the band and bell), `useShowInActivity.ts`.
- Reads: `readQuery` per op with the generated ledger-scoped key, so a new ledger version reads the list again (`app/ledgerVersions.ts`); a mark or a set-aside (no ledger change) invalidates the activity keys itself; paging by `useCursorPages`.

### B.5 Neighbours, per mechanism (PROCESS.md §3 step 2, IMP-0100)

| Mechanism | (1) Ways in | (2) What it shares | (3) What stays silent | Tests |
|---|---|---|---|---|
| Activity list | ⌘7, the sidebar, page search, a `/w/:ws/activity?…` URL, Show in Activity, the band's Review, Back from a detail; filter change while a page loads; a ledger version change; another tab marking | `useCursorPages` (`maxListPages`), the key registry (⌥R, ⌥N, ⌘Z refused if equal to a shell chord, O4), the shell's ⌘R, the stale strip, the trail's lock (the list takes none) | no toast for a next-page failure or `CURSOR_STALE`; no Undo or mark from a stale list | unit: filters ↔ URL round trip, the day-to-instant rule at a DST change (must-not-pass: a UTC day); component: each state; e2e keyboard-only (INV-33), both browsers |
| ChangeView | ProposalReview, Undo preview, detail page; 1,000 entries; entries null; a 400 px window | DataTable (row mode, groups), PageTabs, MoneyText, the popup layer in a dialog | never a sum; never an `UntrustedText` as HTML | must-not-pass: the reason rendered as markup; a group header taking focus; a page that scrolls sideways at 400 px |
| `useProposal` and ProposalReview | lane A's ⌘S, Review…, Register; the gallery's add form; a second ⌘S while applying; a switch or quit while applying; the window closed | the toasts, return focus, the unsaved guard, the engine's queue (an apply waits for its job; a switch waits for it: ADR-0063) | Enter never saves; Esc while applying does nothing; no "Not saved" for an unknown outcome | statechart tests over every answer of `changes.apply` (each registry code); must-not-pass: direct save with `ack_required`; direct save with rows not on screen; "Saved" for `unknown` |
| Undo | the toast, ⌘Z on the list or detail, Undo selected, "everything since" | `useProposal`, the toasts (an Undo toast replaced by the Undone toast), Activity's keys | an Undo of a not-applied, unknown or undone change is never proposed | must-not-pass: acting at once when `exact` is false or `undoes` is larger; ⌘Z outside Activity (the Transactions grid's ⌘Z is its draft's) |
| Mark reviewed | ⌥R, the menu, the detail's button, Mark all; a change arriving while marking | the trail folder with the save job (marks take the lock as records do) | an agent cannot call it | backend: `through` excludes a newer change; an existing marker succeeds; must-not-pass: an MCP `tools/list` that lists it |
| Band and bell | the app's open, a ledger version change, a mark, an undo, a switch | the notice band's ranks and cap, the bell's list, the workspace key | nothing from a failed or stale read; nothing for window changes | unit: shown only for kind agent and flagged and not reviewed; gone after a mark |
| Set aside | the damaged card only | the trail's lock, the list's read after | never offered when the list reads | component: confirm with Cancel focused (INV-16); each outcome text |
| Change link | an agent's reply; a pasted URL; another workspace's link | the workspace card, the router guard | no read of another workspace (A-transactions B.1.3) | e2e: the link with B open shows the card |

**The two mechanism questions (IMP-0065):** the list, the marks and the record change are in the trail's family, which needed 3 and 5 fix rounds (S0238, S0240): each is its own slice, and the record change is Full. `useProposal` is new, but it tells save outcomes ("Saved", "Not saved", "Cannot tell"), the class that needs care (INV-22), so its outcomes are a statechart over the registry's codes, one slice alone. DataTable groups touch focus and virtualization (S0198, S0207: two rounds): their own slice.

### B.6 Dependencies added
None. Lucide's `history` icon is in `@lucide/vue` 1.55.0, already a dependency.

### B.7 The slice plan
Shared-layer §8 row 9 says "frontend / Light, 4-6 d". Written out, S-U2 also needs backend pieces of three weights, so it is re-projected (pace gates, not a schedule) at about **13.5 agent days in 11 slices** of at most two days, one lane and one kind each. Lane `be` is the backend track, `fe` the shared-fe lane.

| # | Slice | Lane / kind / review | Rows | Depends on | Est. |
|---|---|---|---|---|---|
| U2-1 | The record keeps `diff` and `acknowledged_errors`; `changes.get` answers them | be / product / Full (hardening) | CAP-AI-PROPOSALS, BL-new | before S-W2 | 1 d |
| U2-2 | `changes.list` additions: subtree (BL-0414), `kind`, `flagged`, `clients`, `undo_of`/`undone_by` | be / product / Light (read) | BL-0414, BL-new | — | 1.5 d |
| U2-3 | `changes.mark_reviewed` with `through`, `agents=False` | be / product / Full (new write) | CAP-ACT-REVIEWED | — | 1 d |
| U2-4 | DataTable group header rows | fe / UI / Light | shared-layer §6 | — | 1 d |
| U2-5 | Activity route, sidebar ⌘7, the list, its filters, outside rows, set-aside line, every state with "Set aside damaged records" | fe / UI / Light | CAP-ACT-PAGE | U2-2 | 2 d |
| U2-6 | ChangeView and the detail page (not found, cannot tell, 400 px), Show in Activity | fe / UI / Light | CAP-AI-PROPOSALS (UI), CAP-ACT-SHOW-IN | U2-1, U2-4, U2-5 | 2 d |
| U2-7 | Looks right, Mark all, ⌥N; the band and the bell | fe / UI / Light | CAP-ACT-REVIEWED | U2-3, U2-5 | 1 d |
| U2-8 | `useProposal` and ProposalReview (direct-save rule, stale, failed, unknown) | fe / UI / Light | CAP-TXN-SAVE (shared half) | U2-6 | 1.5 d |
| U2-9 | BL-0411: `link`, `--ui-origin`, `MCP_WAIT` | be / product / Light | BL-0411 | — | 0.5 d |
| U2-10 | Undo: toast, ⌘Z, selected, "everything since", preview, outcomes | fe / UI / Light | CAP-DATA-UNDO (UI) | S-W2, BL-0401, U2-8 | 1.5 d |
| U2-11 | Agents may apply: remove `AGENT_APPLY_NOT_YET`, the MCP instructions' last lines | be / product / Security | CAP-MCP-SERVER, T2 | S-W2, U2-6, U2-9, U2-10 | 0.5 d |

`changes.clear` (Q1 (b)) would add a Full backend slice and half a day of UI. U2-2, U2-3, U2-4 and U2-9 can start now; U2-1 must land before S-W2's promotion (B.3).

### B.8 Risks
- **The list's cost at the bound.** Every `changes.list` reads the whole trail: 1.3 s at 103 MB, about 3.3 s at 256 MB (S0240, S0244). A filter change, a page and the band's check each pay it. Handling: no free-text filter on Activity (no per-keystroke read); the band's check runs at the open and on a ledger version change only, with `limit: 1`; the loading look covers the wait. If the owner's use shows it slow, the in-memory index §3.2 allows (measured need first).
- **The record change** (B.3): if S-W2 promotes before U2-1 lands, adding the keys turns every real record damaged. U2-1 is ordered first; S-W2's brief names it.
- **S-W2's answer** (B.2 item 6) may differ; U2-10 then adapts the rule, not the screens.
- **Agent names are as claimed**: a hostile agent can call itself "You". The window's "You" comes from `kind: window`, never from a name; an agent named "You" shows as "You (an agent)" (test).
- **Times step back** (the trail orders by place, not by clock): a row may show an earlier time than the row below it; stated, never re-sorted.
- **The estimate:** 13.5 days against §8's 4-6.

### B.9 Open questions for the owner (cheapest first, each checked against the ADRs)
- **Q1. Where "Clear activity older than…" lives** (CAP-SET-ACTIVITY-CLEAR; shared-layer §3.2 says Settings; the row says the Settings lane's design pass decides). (a) **Leave it to the Settings lane** (nothing in S-U2; the 1000-change/256 MB trim already bounds the list, S0244). (b) In this page's ⋯ menu now (one Full backend slice and half a day of UI; Settings later links to it). Recommended: (a). No ADR is touched by either.
- **Q2. Undo from the Activity list** (D5 decides the toast only). (a) **The same rule as the toast**: at once when nothing touched those transactions since and no warning, else the preview (one rule everywhere; an undo is itself undoable). (b) Always the preview from the list (one more ⌘↵ per undo). Recommended: (a), easy and not cumbersome (owner, 2026-12-03).
- **Q3. "Looks right" can be taken back?** (a) **No, one-way** (the marker is created once, §3.2; a wrongly marked change is still listed and can still be undone). (b) A toast with Undo that removes the marker (a delete in the trail folder: a Full write path). Recommended: (a).
- **Q4. A window review of an agent's plan before it is applied** (ADR-0073: "No proposals inbox by default"; §4.4: the agent asks in the chat when there are warnings). (a) **Not in v0.4.0**: the agent asks in the chat, applies, and the change is reviewed after the fact on Activity. (b) The propose answers a review link that opens ProposalReview in the window, where the person presses Save (§3.1's "an agent may propose and the human apply"). Recommended: (a); (b) later if a real agent conversation needs it.

The technical reviewer's questions (not the owner's): whether `changes.mark_reviewed` is Full or Light (B.3 says Full); whether `clients` belongs on the page or in its own query.

## Reviews
- UX and finance review (`.claude/agents/design-reviewer.md`, Part A): not yet.
- Technical review (`.claude/agents/tech-reviewer.md`, Part B): not yet.
