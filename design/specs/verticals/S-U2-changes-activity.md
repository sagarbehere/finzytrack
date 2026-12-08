# S-U2: ChangeView, ProposalReview, Undo and Activity, design

- **Status:** picked. Part A and the mock-up are approved, with the design reviewer's D1-D10 accepted and Q1-Q4 answered (owner, 2026-12-06, in session; Reviews below). The technical review's T1-T10 are adopted (Part B). This closes the one design pass (ADR-0072 decision 4): no further mock-up rounds. Written 2026-12-06 on `lane/shared-fe` at d4b27eb9, amended after the reviews at e703ddc2. Docs only: PROCESS.md §3 "Vertical design review" (IMP-0102).
- **Name:** S-U2 is the shared layer's slice 9 (`design/specs/shared-layer.md` §8 row 9; roadmap §1 S9), not a lane's vertical, so the file takes the slice's name in place of `<milestone>` (README).
- **Basis:** v0.3 has none of these screens. Owner, 2026-12-06, in session: "Since v0.3 did not have these screens, go ahead and propose some in the same visual design language that we are using for the rest. Of course, if you really need the screenshots, we'll wait until I'm back at my desk". So there is no "faithful" option (roadmap §3.3): the screens are designed fresh in v0.4's look (`visual-language.md`, the approved Transactions boards). The words and flow stay close to what the owner knows from v0.3: "Save Changes (N)" became ⌘S with "Saved N transactions." (`TransactionsView.vue`), the warning line "AI can make mistakes — review output carefully." (`AssistantView.vue`, `AIImportPanel.vue`), the bell's list (CAP-NOTIFY-PANEL). No decision below needed a v0.3 screenshot.
- **Capabilities:** CAP-AI-PROPOSALS (the UI half), CAP-DATA-UNDO (the UI half), CAP-TXN-SAVE and CAP-TXN-OPLOG (the review dialog and the toast's Undo that lane A's draft calls). CAP-SET-ACTIVITY-CLEAR stays the Settings lane's (Q1 (a)); its flow is sketched here for that lane. **Gap:** no capability row names the Activity page, "Looks right" or "Show in Activity"; the first slice adds them (CAP-ACT-PAGE, CAP-ACT-REVIEWED, CAP-ACT-SHOW-IN; IDs to be confirmed by the orchestrator).
- **ADRs and invariants relied on:** ADR-0073 (operations, the trail, Undo, the reconciled-balance flag; its note on direct save for agents), ADR-0038 and its amendment of 2026-12-03 (direct save), ADR-0067 (integrity blocks, accounting advises), ADR-0071 and ADR-0072 (one design pass, keyboard map on the mock-up), ADR-0035 (DataTable, DialogShell, ConfirmDialog), ADR-0018 (workspace routes, the change link), ADR-0023 (dates and number grouping), ADR-0024 (account types come from the backend), ADR-0017 (the trail is machine-local); INV-13, INV-15, INV-16, INV-22, INV-23, INV-33, INV-18; EP-17, EP-23, EP-31.
- **Reads with:** `design/specs/shared-layer.md` §2.4, §3, §4.4, §6, §8 row 9, §10 B and D; `verticals/A-transactions.md` (keyboard map, the draft and saving, board 5); journals S0238, S0239, S0240, S0244 (on `next`), S0245.
- **Mock-up:** one self-contained page with eight boards, approved by the owner ("Approve (Recommended)", 2026-12-06) and updated in place with the accepted changes (the orchestrator publishes it; its link goes here). Board list in Part A, "The mock-up".

## Part A: what the user can do, and how

### Jobs
- Open an agent's change from its link and see what it did: who, when, why, the effect on each account, the transactions, and the file diff (CAP-AI-PROPOSALS; D2, D9).
- See every change Finzytrack saved, newest first, and find one by period, account (or a whole branch of accounts), who made it, or whether it was reviewed (CAP-ACT-PAGE; D3, D10).
- Mark an agent's change as reviewed with one key, or a whole filtered list at once (CAP-ACT-REVIEWED; D1).
- See where a ledger file was changed outside Finzytrack, between two of its changes (CAP-ACT-PAGE; shared-layer §3.2).
- Undo one change at a time, or "this and every later change by an agent" one by one, newest first; an undo itself is not undone (CAP-DATA-UNDO; D5; the owner's scope of 2026-12-07, Reviews).
- Look at a save before it happens, only when it needs a look: a broken reconciled balance, a new ledger error, or rows not on screen (CAP-TXN-SAVE; D8; the direct-save rule).
- From a transaction, open the change that wrote it (CAP-ACT-SHOW-IN; D3).
- Be told, in the band and the bell, when an agent's change broke a balance that matched a statement (ADR-0073 decision 3; owner: "Yes, this is okay.").
- Get the activity list back when a record in it is damaged: set the damaged records aside (S0240; `changes.set_aside_damaged`).

### Words used on these screens
- **Change:** one save, by the window or by an agent: one entry in Activity, one Undo.
- **Who:** the person in this window is "You"; an agent is the name it gave Finzytrack (for example "Claude Desktop"); the built-in assistant is "AI Assistant". An agent's name is "as claimed": the detail page says "The name the agent gave. Finzytrack cannot check it." "You" comes only from the window (`kind: window`); an agent that calls itself "You" shows as "You (an agent)".
- **Why:** the reason the agent gave (its own words, shown as text, never as a link or formatting), and Finzytrack's own summary ("Add 1 transaction dated 2026-12-02 with 2 postings.").
- **Status:** Saved, Saving…, Not saved, Cannot tell (Finzytrack does not know whether it was saved), Undone (a saved undo undid it), Cannot tell whether undone (an undo of it was cut off), Recorded by a newer Finzytrack.
- **Dates and times:** one form everywhere, ISO with the computer's local time: `2026-12-02 14:32` (ADR-0023).

### Screens and flows

Four parts, one component shared by three of them (shared-layer §6): **ChangeView** shows a change; **ProposalReview** is ChangeView in a dialog before a save; the **Undo preview** is ChangeView of the undo's plan; the **Activity page** lists changes and opens each one in a detail page that holds ChangeView.

#### ChangeView (D2; boards 2, 3, 5)

What it shows, top to bottom:
1. **Breaks a reconciled balance** (only when the change does), a warning strip, one line per balance, with the direction in plain words (D3): "Assets:Bank:Checking on 2026-11-30: statement 4,210.00 (the ledger matched it); after this change 4,150.00, off by −60.00 EUR. The ledger now has 60.00 EUR less in this account than the statement." On a liability (a card, a loan): "… off by −100.35 EUR. The ledger now says you owe 100.35 EUR more than the statement." The plain sentence comes from the account's root type as the server gives it (ADR-0024: the mirror's `account_kind`, never a name): Assets "has … more/less in this account", Liabilities "says you owe … more/less", Income, Expenses and Equity "the balance is … higher/lower" (Equity amended in S0263's fix round 1: it is negative in Beancount, so "has … more" read backwards; owner, 2026-12-07: "Neutral words (Cheapest, Recommended)"). The sentence names the unit ("you owe 100.35 EUR more"; owner, 2026-12-07: "Both (Cheapest, Cleanest, Recommended)"). A change that was not saved shows no broken balance; one that cannot be told says "If this change was saved, it breaks a reconciled balance." with the facts and no sentence about the ledger now (S0263 verifier V1). When Beancount's numbers may be rounded (shared-layer §3.4): "Assets:Bank:Checking on 2026-11-30: no longer matches the statement." The account name links to the account's transactions (D6). The wording is §3.4's (S0239 round 1, finance F2); board 5 of the Transactions mock-up shows an older wording ("was 4,210.00 = statement"), which this replaces.
2. **New ledger errors** (a proposal only): "1 new ledger error. You can save anyway." with each error's text, account and date. A change in Activity says "Saved with 1 warning accepted." and lists the same lines (a change recorded before Finzytrack kept them says "Saved with 1 warning accepted. This change was recorded before Finzytrack kept the warning's text.").
3. **Net effect**, pills, one per account and currency, in the server's order (D9, T7): accounts whose reconciled balance broke first, then by account type (Assets, Liabilities, Equity, Income, Expenses), then by name. Up to four pills; the rest is a button "6 more" (the server's count of the lines not shown), which shows them all in place ("Show fewer" closes). Under the pills one line in `muted-foreground` (D3): "+ means the balance goes up, − means it goes down. On a card or a loan, − means you owe more. On income, − means you earned more." (the last sentence added in S0263's fix round 1, finance red team F2; owner, 2026-12-07: "Both (Cheapest, Cleanest, Recommended)") When nothing changes any balance (D9): "No balance changes: only text, dates or tags changed." Shared-layer §6 wrote "38 other postings"; the count is the server's lines, so it reads "N more".
4. **Two tabs** (PageTabs): "Transactions (N)" and "File diff (N files)". The first opens.
5. **Transactions tab:** the shared DataTable in row mode, drawn as the transaction grid (grid variant B): one row per posting, the transaction's cells spanning its postings; columns #, Date, Payee, Narration, Account, Amount, Currency. Grouped **Added · N**, **Changed · N**, **Removed · N** (only groups that have rows); a group header is a row, not a Tab stop. A changed field shows the old value struck through before the new one, and screen readers hear "was 45.00, now 105.00". A removed transaction is struck through whole. Tags, links and flag show under the narration in `muted-foreground` when present.
6. **File diff tab:** per file, its path, then the lines removed (−) and added (+) with three lines of context, monospace, long lines wrapped. Only this panel scrolls sideways at 400 px. A change recorded before Finzytrack kept its diff says "This change was recorded before Finzytrack kept its diff." (T1).

When the change lists no transactions (shared-layer §2.4 item 1, "entries null"), the Transactions tab says "This change does not list its transactions. See the file diff." and the File diff tab opens.

A large change (an import of 1,000 transactions) is one virtualized table; "Showing 100 of 1,000 transactions" at its foot.

**At 400 px** (board 3): the pills wrap, one per line; the warning strip wraps; the tabs stay; the table scrolls sideways inside its card, its # column sticky; the file diff scrolls inside its own panel. The dialog (ProposalReview, Undo preview) fills the window with its title and buttons fixed (visual-language §6). Nothing makes the page scroll sideways (§16).

#### ProposalReview (D8; board 4; also Transactions board 5)

**When it opens** (shared-layer §2.4 item 5, §6; ADR-0038 amendment; owner: "Yes to the direct save with one comment. The same rule should also apply for an AI agent. I don't foresee myself reviewing every single edit proposed by an AI agent."):
- In the window, ⌘S (and every other Save: Register in Import, a dialog's Save) saves at once, with the toast "Saved 3 transactions. Undo", when nothing needs a look.
- It opens instead when the save would (1) break a balance that matched a statement, (2) add a new ledger error, or (3) change transactions that are not on screen (lane A's definition: rows outside the pages loaded so far).
- "Review…" opens it on request, at any time, before saving.
- **Agents never see this dialog** (Q4 (a), owner: "All recommended"). An agent proposes and then applies by naming the plan (INV-13). When the user asked for the change, the agent applies it and replies with the summary and the Activity link; it asks the user in the chat first only when there are warnings (§4.4). An agent's change is reviewed after the fact, on the Activity page.

**The dialog:**
- Title "Review before saving"; one line under it saying why it opened: "This save breaks a balance that matched your statement." / "This save adds a new ledger error." / "This save changes 412 transactions, and 400 of them are not on screen."
- ChangeView below. **Focus starts on the transaction table**, so a reflex Enter saves nothing. **⌘S does nothing while it is open** (the reflex that opened it never confirms it); only ⌘↵ or a press of the button saves.
- Buttons: Cancel (Esc) and the primary "Save ⌘↵", or "Save with N warnings ⌘↵" when there is anything to accept: one acknowledgement covers every warning (ADR-0067: accounting errors advise, they never block). Each broken balance and each new ledger error counts as one warning.
- A blocking error (an integrity refusal, ADR-0067) disables Save and says why under the buttons, with the registry's next step.
- **Stale:** when the ledger changed since the preview (`PREVIEW_STALE`, `PLAN_EXPIRED`): "The ledger changed since this preview. Preview again." with "Preview again" (primary), which runs the propose again and redraws the dialog; nothing was saved.
- **Saving:** the button reads "Saving…", disabled; Esc does nothing until the answer (the save runs to its end; ADR-0063).
- **Failed:** the dialog stays: "Not saved." with the registry's reason, "Your ledger files are safe." when the server says `data_safe`, and the next step. "Cannot tell" (`CHANGE_OUTCOME_UNKNOWN`): "Finzytrack cannot tell whether this change was saved." with "Open in Activity". Never "Not saved" for an outcome that is not known (INV-22).
- **Saved:** the dialog closes, focus returns to what opened it, and the toast says "Saved 412 transactions. Undo".

#### Undo (D5; boards 1, 5)

Undo is a change like any other: its own entry in Activity ("Undo of 'Add 1 transaction…'"). **Scope** (owner, 2026-12-07; Reviews): each change is undone once, one at a time; an undo has no Undo of its own (to get the change back, apply it again or ask the agent again). The operations are S-W2's and **not built yet**; this design follows shared-layer §3.3 as planned, and Part B lists what S-W2 must answer for it.

**Ways in:**
1. The toast after a window save: "Saved 3 transactions. Undo". The toast's Undo belongs to the workspace it was made in; a switch disables it ("This change is in another workspace.").
2. The Activity page: the focused change's Undo (⌥Z, or its ⋯ menu). No "Undo selected" (the owner's scope).
3. A change's detail page: "Undo" in its header (⌥Z).
4. **"Undo this and every later change by Claude Desktop"** (D8): in the ⋯ menu of a row whose change an agent made. It undoes every later change by the same agent and then that one, **one by one, newest first**, each its own undo and its own entry in Activity, stopping at the first that needs a look (the rule below) or is refused. It replaces the first draft's date dialog: the row the user picked is the start, so no time has to be typed, and the list's order (the trail's place, not the clock) decides "later".

**Keys:** Undo is **⌥Z** on the Activity page and the detail page (D1). ⌘Z does nothing there (⌘Z elsewhere undoes the Transactions draft's last step; one meaning per key). ⌥Z acts only while focus is in the table or the header's buttons, never in a filter field (T8).

**The rule for acting at once** (D5; Q2 (a), owner: "All recommended"): the same everywhere, from the toast, the list or the detail page. Undo acts at once, with no preview, only when (a) nothing has touched those transactions since and (b) the undo adds no warning. Then the toast reads "Undone. 3 transactions removed." (no Redo). Otherwise the **Undo preview** opens (board 5):
- Later changes touched the same transactions: Undo is refused, "A later change edited these transactions. Undo it first." with each later change by name (D4), newest first; no "Undo all three" (the owner's scope).
- The undo would break a reconciled balance or add a ledger error: the same strip as ProposalReview, and "Undo with 1 warning ⌘↵".

**The preview dialog:** title "Undo preview", the line "Undo 'Add 1 transaction dated 2026-12-02 …' (You, 2026-12-02 14:32)", ChangeView of the undo's plan (the transactions it removes are under "Removed", the ones it puts back under "Added"), focus on the table, Cancel (Esc), "Undo ⌘↵". Stale, saving and failed states as ProposalReview.

**While an undo runs:** the row's and the detail's Undo are disabled ("Undo is running."), so a second press never proposes a second undo of the same change (T9).

**Outcomes, said as they are** (§3.3): "Undone. 40 transactions removed." / "Not undone: the file was edited outside Finzytrack and the transaction is no longer there." / "Not undone:" and the registry's reason. A "Cannot tell" outcome says so, with "Open in Activity".

**When Undo is not offered** (the button is shown disabled with its reason as help text, never hidden):
- Not saved: "Nothing to undo: this change was not saved."
- Cannot tell, or Saving…: "Undo is not available: Finzytrack cannot tell whether this change was saved."
- Undone: "Already undone." with a link to that undo.
- An undo: "An undo cannot be undone. To get the change back, apply it again."
- Cannot tell whether undone (an undo of it was cut off, T2): "Undo is not available: Finzytrack cannot tell whether the earlier undo of this change was saved."
- Recorded by a newer Finzytrack: "Open it in the newer Finzytrack to undo it."
- An outside change: "Outside change, no Undo." (no button).

#### The Activity page (D1, D3, D10; boards 1, 7, 8)

**In the shell:** a sidebar item "Activity", icon Lucide `History`, shortcut ⌘7 (the slot Query freed; AI Assistant keeps ⌘8; visual-language §5). Route `/w/:ws/activity`. Page title "Activity", helper line "Every change Finzytrack saved, newest first, each with Undo."

**Filter bar** (the shared FilterBar, live after 150 ms, in the URL):
- **Period:** the shared PeriodControl unchanged (`components/app/filters/PeriodControl.vue`, S0227), with exactly its presets, so periods read the same on every page (owner, 2026-12-06: "Any such filters should be consistent across the application, unless an exception makes sense"; the orchestrator's resolution): segments **All, Year to date, Month to date, Last 90 days**; **More ▾** Last month, Last quarter, Last year, Last 30 days. The "to date" periods end today (owner, 2026-12-05: "Up to today, as v0.3 (Recommended)"). No Activity-only presets. **The default is All:** the trail keeps at most 1,000 changes (S0244), so the whole list is the natural first view. The window turns the chosen days, in the computer's time zone, into the trail's instants (`since` inclusive at the first day's start, `until` exclusive at the day after the last).
- **Account:** the shared account field (`AccountCombobox`, `use: 'filter'`): one account, or a parent "Expenses:Food (and sub-accounts)" (BL-0414). It finds changes whose transactions or net effect touch that account.
- **Who:** All, You, AI Assistant, and the agent names Activity holds, newest first ("Claude Desktop"); when there are more than the server lists, a last item "More names are not listed. Filter by period first." (T10).
- **Reviewed:** All, Not reviewed, Reviewed.
- "+ Filter": "Breaks a reconciled balance".
- **Show in Activity** arrives as a chip "Transaction: Market Hall, 2026-12-02 ×" (the entry filter).

**The table** (DataTable, row mode; horizontal hairlines only, visual-language §7):

| Column | Shows |
|---|---|
| (checkbox) | selection (Looks right, copy); no "Undo selected" (the owner's scope, 2026-12-07) |
| Status | icons with names, problems first: broken balance (red), Cannot tell, Not saved, Undone, Cannot tell whether undone, Newer; nothing for Saved |
| When | `2026-12-02 14:32` |
| Who | "Claude Desktop", "You", or "Claude Desktop, saved by You" when proposer and applier differ |
| What | Finzytrack's summary, then the agent's reason in `muted-foreground` on a second line, cut with an ellipsis (the detail shows it whole) |
| Net effect | the first two pills, then "+3 more" (the server's count) |
| Reviewed | "Not reviewed" pill (`chip` token) on agent changes not yet reviewed; "Review mark unreadable" (the same pill, with help "Finzytrack cannot read this change's review mark.") when the server cannot tell (`reviewed: null`; listed under "Not reviewed"); empty when reviewed; changes saved in the window are reviewed (the person pressed Save) |

Under the table: "Showing 100 of 2,413 changes", more on scroll (the count is of changes; outside-change rows are not counted). There is no totals footer (a list of changes has no meaningful sum).

**At 400 px** (D7; board 3): the list becomes two-line cards, one per change: line one the status icon, When and Who; line two the summary and the first pill. The checkbox and the ⋯ button are always visible on each card on a touch screen (EP-31: nothing hover-only); the filter bar wraps.

**Outside-change rows** (board 7): a row across the table on `muted`, an icon and "Outside change, no Undo", then "main.beancount was changed outside Finzytrack after the change of 2026-12-01 18:20." The row is a stop for ↑/↓; Enter shows the file names and the two changes on either side. Outside rows show only when no filter but the period is set; with another filter on, a line under the bar says "Outside changes show only with no filter but the period." The stated limit (shared-layer §3.2): an outside edit made after the last change shows once the next change exists.

**Set-aside line** (board 8): when `set_aside` > 0, a line above the table: "2 changes have damaged records set aside. They are not in this list and cannot be undone." (When the count cannot be told: "Finzytrack cannot tell whether damaged records were set aside.")

**Actions:**
- **Enter** opens the change's detail page.
- **⌥R "Looks right"** marks the focused change reviewed; the pill goes; focus stays. One-way (Q3 (a), owner: "All recommended"): a wrongly marked change is still listed and can still be undone. Allowed on every change, "Cannot tell" ones included (reviewing means the person looked). A mark that cannot be written says so: "Could not mark this change as reviewed." with "Try again." (a toast; the pill stays; the cause is not named, since the server's "not marked" covers a folder that cannot be written, a refusal and a name of another kind: S0254 verifier F4, IMP-0078).
- **"Mark all reviewed (N)"**, a button in the bar while the Reviewed filter is "Not reviewed" and the list has rows. It marks the changes the filter selects that were listed when the button was pressed (a change that arrives meanwhile is not marked), **except changes that broke a reconciled balance** (D2): those need a look each. Toast: "Marked 35 changes as reviewed. 2 that broke a reconciled balance were left: review each one." When some cannot be marked (T4): "Marked 35 changes as reviewed. 1 could not be marked. Try again." (no cause named, as for one change). No confirm (nothing is lost: it only clears a mark).
- **⌥N** moves focus to the next change that is not reviewed (on the detail page, D6: opens it).
- **⌥Z** undoes the focused change (the Undo rules above).
- **⋯ menu** of a row (`.`, Shift+F10, right-click, the ⋯ button): Open, Looks right, Undo, Undo this and every later change by <agent> (agent changes), Show transactions, Copy link.
- **"Show transactions"** (D5) opens Transactions filtered to the change's whole date range (its earliest to its latest transaction date) and its accounts: when every account the change touched is under one parent, that parent with its sub-accounts; otherwise the date range alone, with the chip "From: change of 2026-12-02". (Transactions filters one account; a list of accounts is lane A's to add if wanted.)
- **Agent changes** carry the v0.3 line on their detail page, under the header: "AI can make mistakes — review output carefully."

**States** (visual-language §6; board 7, 8):
- **Loading:** nothing for 300 ms, then skeleton rows, "Still working…" after 2 s (a large list can take seconds: Part B, Risks).
- **Empty (no change at all):** "No changes yet. Changes you or an agent save appear here, each with Undo." No button.
- **Empty (filters):** "No changes match these filters. Clear a filter or choose a longer period." with "Clear filters".
- **Stale** (a re-read failed with rows on screen): "Could not update the activity list. Showing what was read at 14:32." with Try again; the rows stay readable; Undo and Looks right are disabled meanwhile ("Try again first: the list may be out of date.").
- **`TRAIL_UNREADABLE`:** the error card "Finzytrack could not read its activity list." "Try again in a moment. If it keeps happening, copy the diagnostics and report a problem." Try again, Copy diagnostics.
- **`TRAIL_RECORDS_DAMAGED`:** the error card "Finzytrack cannot show its activity list: a change record in it is damaged." "Set aside the damaged change records, then show the list again." Primary **"Set aside damaged records…"**, then Copy diagnostics. The button asks first (ConfirmDialog, focus on Cancel, INV-16): "Set aside the damaged change records? Finzytrack moves them out of the activity list into a folder beside it. Nothing is deleted, and nothing in your ledger changes. The changes they belong to can no longer be undone." Buttons Cancel and "Set aside". After it: the list reads again, and the toast says "Set aside 2 damaged changes." On `TRAIL_SET_ASIDE_FAILED`: "Finzytrack could not set aside every damaged change record." "Try again. If it keeps happening, restart Finzytrack and try again." (those moved stay moved). On `TRAIL_UNREADABLE` during it: the card above.
- **A record by a newer Finzytrack** (T1): listed with its time and "Recorded by a newer Finzytrack" (no summary); never set aside, never damaged.

#### A change's detail page (D9; boards 2, 3)

Route `/w/:ws/activity/:changeId`, the stable link an agent gives ("Applied 40 transactions. Review or undo: <link>"). Detail-page template: Back, the title (the summary), and a header card:
- **Who:** "Claude Desktop" (with the "as claimed" note), "saved by You" when different; **When:** `2026-12-02 14:32`; **Status:** Saved / Not saved (the reason) / Cannot tell / Undone by (a link) / Undoes (a link) / Cannot tell whether undone;
- **Why:** the agent's reason in full, in a quoted box, with "The agent's own words." in helper text; for an agent change, the line "AI can make mistakes — review output carefully.";
- Buttons: Undo (⌥Z), Looks right (⌥R, only while not reviewed), Next not reviewed (⌥N), Copy link.
Then ChangeView. Then "Files: main.beancount" with "Changed outside Finzytrack since" when an outside row follows it.

States: loading (skeleton header and table); **not found** (`CHANGE_NOT_FOUND`): "This workspace has no record of that change." and "Activity keeps the newest 1,000 changes, up to 256 MB. Older changes and their Undo are removed. The link may also be from another workspace." with "Go to Activity" (the two numbers are the trail's settings as the server answers them, never written into the page); a link naming another workspace shows the workspace card (A-transactions B.1.3); **Cannot tell**: the header says "Finzytrack cannot tell whether this change was saved." with D10's link "Check the ledger: show these transactions" (the "Show transactions" view above), and Undo is disabled with that reason.

Back (and ⌘[) returns to the list with focus on the row it came from (`returnFocus`, S0224).

#### Show in Activity (D3)

Lane A puts it on each transaction row (⌥H, the row's ⋯ menu). It opens Activity filtered to that transaction (the chip above). One change found: its detail page opens directly. Several (two transactions written alike, or an add followed by an edit): the filtered list. None: the list, empty, saying "No change in Activity wrote this transaction as it is now. It may be older than what Activity keeps, or written outside Finzytrack." (A transaction edited later is found by the change that wrote its current form; stated.)

#### The band and the bell (board 1)

Only for agent changes that broke a reconciled balance and are not yet reviewed (owner, 2026-12-03: "Yes, this is okay."; "Not reviewed" alone is never counted there):
- **Band**, a data notice (ranked with the data notices, visual-language §5): "An agent's change broke a reconciled balance. Claude Desktop, <when>: Liabilities:Card off by −100.35 EUR." (`<when>` in the one date-and-time form above) with "Review" (opens the change). Two or more: "2 agent changes broke reconciled balances." with "Review" opening Activity filtered to them.
- **No Dismiss on this band line** (the orchestrator asked to decide): the band leaves when the change is marked reviewed (⌥R on the page "Review" opens) or undone, which is one key away; the bell keeps the entry as the history. A Dismiss would need a remembered "dismissed" state per change and would hide a broken balance that is still broken.
- **Bell:** one entry per such change, the same line, marked read on open.
- **Never from stale data:** if the read that would show it fails, the band and bell show nothing from an older read.

#### Clearing old activity (the Settings lane's; Q1 (a))

Owner, 2026-12-06: "All recommended" (Q1 (a): the Settings lane). The flow, for that lane's design: "Clear activity older than…" with a choice (30 days, 90 days, 1 year, a date). The first answer counts: "This removes 812 changes and their Undo. Your ledger does not change." ConfirmDialog, focus on Cancel, the action "Remove 812 changes". Then the toast "Removed 812 changes from Activity." Board 8 keeps a specimen of the confirm. Nothing of it is built in S-U2.

### Keyboard map (INV-33; every board shows its keys)

Page letter keys take ⌥ (Alt), matched by the key's place (owner, 2026-12-04: "Typing always edits; the shortcuts move to ⌥+letter everywhere on the grid"); none fires while typing in a field. Every key has a visible button or a menu item.

| Keys | Activity list | Detail page | ProposalReview and Undo preview |
|---|---|---|---|
| ⌘7 | go to Activity (shell) | same | — |
| ↑ ↓ PgUp PgDn Home End | move by change | move in the transaction table | move in the transaction table |
| Enter | open the change; on an outside row, show its files | — | nothing (focus starts here, so Enter never saves) |
| Space · ⇧↑ ⇧↓ · ⌘A | select · extend · select all loaded | — | — |
| ⌥R | Looks right (the focused change) | Looks right | — |
| ⌥N | next not reviewed | open the next not reviewed | — |
| ⌥Z | Undo the focused change (focus in the table or header buttons only) | Undo this change | — |
| ⌘Z | nothing | nothing | nothing |
| ⌘C | copy the rows as text | copy the selected postings | copy the selected postings |
| / | go to the filter bar | — | — |
| . or Shift+F10 | the row's ⋯ menu | — | — |
| Tab | the bar (with "Mark all reviewed" at its end, S0257), the table (one stop) | header buttons, tabs, table | strip links, tabs, table, Cancel, Save |
| ← → on the tabs | — | change tab | change tab |
| ⌘↵ | — | — | Save / Undo |
| ⌘S | — | — | nothing |
| Esc | clear the selection, close a menu | — | Cancel (gives focus back to the opener) |
| ⌘[ | back (shell) | back to the list, focus on the row | — |
| ? | all keys | all keys | all keys |

The tabs have no letter key: the first draft's ⌥D is dropped, because Alt+D moves focus to the address bar in Chrome, Edge and Firefox on Windows and Linux, and a page cannot take it back. The dev launcher opens the computer's default browser (`scripts/dev_launch.py`, Python's `webbrowser`), so the keys must work in all three: Alt+R, Alt+N and Alt+Z are not menu or address-bar keys in Chrome, Edge or Firefox (Firefox's menu letters are F, E, V, S, B, T, H; Chrome's and Edge's E and F). ⌥T stays the toasts' (shell). ⌥H (Show in Activity) and ⌥U are lane A's on the Transactions page; ⌥N here means "next needing review", as in Import's review mode.

### The mock-up
One page of eight boards in the approved look (`visual-language.md`, the Transactions boards' CSS), invented data only (INV-23), each board's keys listed under it. Approved by the owner (2026-12-06: "Approve (Recommended)") and updated in place with D1-D10:
1. Activity, filled: the shared period presets (All chosen), an agent change not reviewed with a broken balance, a window change, an undo with its own row and the change it undid, an outside-change row; the band above (no Dismiss).
2. A change's detail page (Claude Desktop's import of 3 transactions): header with the "AI can make mistakes" line, the broken balance in plain words, net effect with the sign key, the Added group, the File diff tab's label.
3. At 400 px: the Activity list as two-line cards, the detail, and the File diff tab.
4. ProposalReview: a save that breaks a reconciled balance and changes rows not on screen (Narration column; ⌘S does nothing).
5. Undo preview, plus the toasts (Saved / Undone / Not undone) and the disabled-Undo reasons (the board's "also undoes" list is dropped by the owner's scope of 2026-12-07: a later change refuses the undo, "Undo it first").
6. A row's ⋯ menu with "Undo this and every later change by Claude Desktop", "Show transactions", and a change with no balance changes.
7. Activity: the empty state, the filtered-empty state, the stale strip, an outside change opened.
8. Activity: damaged records (the card, the confirm), the set-aside line, `TRAIL_UNREADABLE`, and the Settings lane's clear-activity confirm as a specimen.
There is no faithful/re-imagined pair: v0.3 has no such screens (the owner's words above).

### Finance meaning
- **Net effect** (engine, protocol v3, `Decimal`, shared-layer §2.4): for each account and currency, how much its balance goes up or down when the change is saved. Example: an import of three card purchases (groceries 70.00 and 26.15, coffee 4.20 EUR) shows "Liabilities:Card −100.35 EUR · Expenses:Food:Groceries +96.15 EUR · Expenses:Food:Coffee +4.20 EUR". The card's balance goes down by 100.35 (you owe more: a liability is negative in Beancount), and the two spending accounts go up. For a change with no cost or price, the pills of one currency add up to zero; a purchase of shares does not (Beancount balances it by cost: buying 10 VTI at 100 USD shows Assets:Broker:VTI +10 VTI and Assets:Broker:Cash −1,000 USD). It counts what Beancount changes as a result too: a `pad` before an assertion moves with the change (§3.4's pad limit). The window shows the server's numbers, order and counts as they are; it adds, compares or rounds nothing (EP-23, T7). Oracle: Beancount's own load (S0235's corpus).
- **No balance changes** (D9): a change that only edits text, dates or tags moves no balance, so the net effect is empty and says so.
- **Undo's net effect** is the same with the signs turned: undoing that import shows "Liabilities:Card +100.35 EUR …".
- **Broken reconciled balance** (§3.4): a `balance` line in the ledger says what the bank statement showed on a date. "Statement 4,210.00 (the ledger matched it)" means the ledger agreed with the statement before this change (within Beancount's tolerance). "After this change 4,150.00, off by −60.00 EUR" means the ledger now has 60.00 EUR less in that account on that date than the statement: off by = after − statement. A wrong or duplicate payment is the usual cause. On a card (a liability, negative in Beancount), the mock-up's example: "Liabilities:Card on 2026-12-01: statement −1,240.00 (the ledger matched it); after this change −1,340.35, off by −100.35 EUR" means the ledger now says you owe 100.35 EUR more than the statement does; an agent that imports three purchases dated before a statement the ledger already matched has most likely added duplicates. The plain sentence's direction comes from the account's root type as the server gives it (ADR-0024). Oracle: Beancount's `BalanceError` (S0239).
- **Posting amounts** in the table are the amounts as Beancount booked them; an amount the writer left out shows the amount Beancount filled in (stated: the record does not say which one was left out, so there is no "auto" mark here, unlike the grid).
- **No sums are made on these screens:** no totals footer, no counts of money. "+3 more" is the server's count of net-effect lines.

### Out of scope
- A window review of an agent's plan before it is applied (Q4 (a)); a "proposals waiting" bell entry (dropped, shared-layer §10 A question 3).
- Clearing old activity (Q1 (a): the Settings lane).
- "Open in Transactions" from a row of ChangeView, and "Show transactions" by a list of accounts: need `transactions.list` filters by entry digest or by several accounts (lane A's page; backlog rows added by the first slice).
- Undo of config changes (rules, dashboards): waits for the first config-writing lane (§3.3).
- A sidebar count of "Not reviewed" (the owner kept it a filter only).
- Opening the packaged desktop window from an agent's link: BL-0095 (the link opens the browser until then).

## Part B: how it is built

### B.1 What exists, what is planned, what is missing

| Piece | State on the lane (d4b27eb9) and `next` | S-U2 needs |
|---|---|---|
| `changes.apply` (window), `changes.get`, `changes.list`, `changes.set_aside_damaged` | built (S0238, S0240); `changes.get` gives the window every entry; the list fails closed | as built, plus B.2's additions |
| Trail bound and trim | built on `next` (S0244: 1000 changes, 256 MB, `TrailPolicy`, trimmed at a session's first save) | the not-found text reads the settings |
| Settling a crashed change | BL-0423, right before S-W2 (built in S0259: from the save's journal entry at the next open) | "Cannot tell" stays for what the journal entry does not prove |
| `changes.propose_undo`, `data.undo`, the "undone" rule, promotion | S-W2, not built | B.2 item 7 (what S-W2 must answer) |
| Trail record format 2 (versioned read) | built in S0256 (shared-layer §3.1 "As built (S0256)"; `ActivityRow.newer`, `changes.get`'s new fields; the frontend's newer row is BL-0446) | U2-1, on the backend track right before S-W2 (T1) |
| Changed and removed `entries` | BL-0401 (with its must-do: partial-line splices in the diff); the record's half (`change`, `old`) built in S0256 | inside format 2; Undo preview's Removed group and diff |
| `changes.mark_reviewed` | planned in shared-layer §2.2, no row | built here (B.2 item 3); built in S0254 (CAP-ACT-REVIEWED; `TRAIL_UNAVAILABLE` not declared, every change "not marked" instead; `left_flagged` added: S0254 journal, Decisions) |
| `link`, `--ui-origin`, `MCP_WAIT` | BL-0411 ("built with S-U2") | built here |
| Account subtree filter | BL-0414 | built here |
| DataTable row mode, ⋯ menu, paging, focus restore, return focus, FilterBar with PeriodControl, AccountCombobox `use: 'filter'`, DialogShell, ConfirmDialog, toasts, notice band, bell, QueryState | built (S0197-S0245) | reused unchanged |
| DataTable group header rows; the 400 px card layout of a row-mode table | built (S0249: `groupOf`, `cards`; gallery `/dev/gallery/table?groups=1`, `/dev/gallery/cards`) | reused by U2-5, U2-6 |
| `useProposal` | planned (A-transactions B.1.10) | built here |

### B.2 Data and routes (the operations it calls)

All are operations (shared-layer §2): HTTP `…/ops/<name>`, MCP tools from the same registry. New inputs are optional and new output fields additive, so every operation stays version 1 (§2.1).

1. **`changes.list`** (query) as built, plus:
   - `account_match: exact | subtree` (BL-0414): a subtree resolves names through the mirror's existing subtree SQL and then matches exactly (EP-23; no name test in the sidecar).
   - `kind: window | agent | assistant` (either party's kind) and `flagged: true` (`breaks_reconciled` ≥ 1), for the Who filter, the band and the bell.
   - On the page, only on the first page and never narrowed by the filters (T10): `clients`, the distinct claimed names in the trail, newest first, at most 50, and `clients_more` (how many more). The scan already reads every record.
   - On each row: `net_effect` in the server's order (accounts of a broken balance first, then by `account_kind`, then by name) with each line's `account_kind`, and `net_effect_more` as the count of lines not answered (T7, D9).
   - On each row: `undone` (S-W2's rule, item 7) and `newer: bool` (T1).
   Errors unchanged (`TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED`, `CURSOR_STALE`, `CURSOR_MISMATCH`, `VALIDATION_FAILED`).
2. **`changes.get`** (query) as built, plus `diff` (per-file hunks, the proposal's own), `acknowledged_errors` (`[{type, message, account, date}]`), each entry's `change` and `old` (BL-0401), `undoes`, `undone`, and `account_kind` on each net-effect line and broken balance, read from the record (format 2; null from a format-1 record, and the page says so). `CHANGE_NOT_FOUND` gains details `{max_changes, max_bytes}` (the `TrailPolicy` settings, our own numbers), which the not-found text reads.
3. **`changes.mark_reviewed`** (stage; `agents=False`): `{change_ids: [≤1000]}` or `{filters…, through: change_id, skip_flagged: bool}` (the same filters as the list; marks the changes they select at or before `through`'s place, so a change applied after the user pressed is never marked unseen; `skip_flagged` leaves out changes that broke a reconciled balance, D2). As T4 says: the selection is scanned **without** the trail's lock; only the batch of creates holds it; each marker is created `O_CREAT | O_EXCL | O_NOFOLLOW`, empty, with no file sync, and the folder is synced once after the batch; an existing regular file is already reviewed (success); an existing name of another kind is "not marked". Answers `{marked, not_marked}`. Declared errors: `CHANGE_NOT_FOUND`, `TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED`, `TRAIL_UNAVAILABLE` (the folder cannot be written). **Not offered to agents:** an agent marking its own change reviewed would defeat D1 (INV-13's "findable"). **As built (S0254, after its fix round 2):** it answers `{marked, not_marked, left_flagged}`: `marked` is the changes chosen that are reviewed now, on disk when the answer is given, counted under the lock (a change the trim removed meanwhile is in neither count); the window's own saves are counted by rule, and a change already marked goes to the create, which counts the marker on disk (a marker a failed trim took is made again); `left_flagged` is the flagged changes not yet reviewed that Mark all left. Every field but the shape's own is null by default (`account_match` null: exact; `skip_flagged`, JSON `true` or `false`, null: true), so the window's ids body is `{change_ids}` alone. `TRAIL_UNAVAILABLE` is not declared (its text tells a save's outcome): a folder that cannot be written answers every change to make "not marked" and the window's own saves in neither count. An existing regular file counts only under the marker's exact name (shared-layer §3.2 "As built"; the S0254 journal).
4. **`changes.set_aside_damaged`** (stage) as built. A newer-format record is not damaged and is never moved (T1).
5. **`changes.apply`** as built, plus BL-0411's `link` and, for agents, `MCP_WAIT`. **The last slice of S-U2 removes `AGENT_APPLY_NOT_YET`** (T2 of the shared-layer review), after S-W2 has promoted `txn.add` and `data.undo` and after the band and bell exist (ADR-0073 decision 3: the flag exists before the first agent write).
6. **The trail record, format 2** (T1; U2-1, backend track, right before S-W2, named in S-W2's brief beside BL-0423): the pending record gains `undoes: [change_id]`, each entry's `change` and `old` (BL-0401), `diff` (the proposal's hunks) and `acknowledged_errors`. The codec reads **by version**: format 1 is read as today with the new fields null (the pages say "recorded before Finzytrack kept …"); a format above the newest this build knows is read as **newer** (a row with its time, "Recorded by a newer Finzytrack"; never `Unreadable`, never set aside, never counted toward damage); anything else malformed stays `Unreadable` (damaged). A corpora fixture of each format (`corpora/trail/format-1/`, `format-2/`, `format-3-newer/`) is read in the tests.
7. **S-W2's operations, as this UI needs them** (requirements for S-W2's brief; narrowed by the owner's scope of 2026-12-07, Reviews):
   - `changes.propose_undo {change_id}`: one change at a time. No sets, no `{client, since}` or `{client, from_change}` (D8's "this and every later change by" is the window's loop, one by one, newest first).
   - Beside the `Proposal`, it answers who, when and summary of the change it undoes (D4) and `exact: bool` (false when the unique-text fallback was used). When later changes overlap: a refusal `CHANGE_TOUCHED_LATER {later: [change_id]}`, told "Undo it first". The toast's "act at once" rule is: `exact` and not `ack_required`.
   - **One pure "undone" rule** (T2), owned by S-W2 and used by both `changes.list` and `propose_undo`: a change is **undone** when an **applied** undo names it; **cannot tell whether undone** when an `unknown` or `pending` undo names it (Undo disabled with that reason, and `propose_undo` refuses it `CHANGE_NOT_SETTLED`); a not-applied undo is ignored. An undo is never undone. A property test checks the rule against a model.
   - An undo of a change whose undo is in flight answers `CHANGE_NOT_SETTLED` (T9).
   - **As built (S0261, S-W2 W2a, after the scope change):** the rule is `app.changes.undone` (shared-layer §3.3 "Undone, as built"); rows and `changes.get` answer `undone` (true, false, null: cannot tell), `undone_by` (the undo to link to, or the one whose outcome is not known) and `undo_refused` (why Undo is disabled: `not_applied`, `not_settled`, `newer`, `an_undo`, `undone`, `cannot_tell`; null: offered). "Cannot tell" has two causes: a cut-off undo, and a later record by a newer Finzytrack, whose `undoes` is not read (`undone_by` names it; its row says `newer`); U2-10 must not show the cut-off text for the second, which lasts as long as the change is kept. Round 1's "Limit redo by policy" (`undo_spent`) is superseded (Reviews).

**Routes (frontend):** `features/activity/` exports `/w/:ws/activity` and `/w/:ws/activity/:changeId` (ADR-0018; `app/router.ts` one line). `pages.ts` adds Activity with key `7`; the `?` list and page search follow.

### B.3 Write paths and the bytes they protect

| Write | Bytes it protects | Review row |
|---|---|---|
| Trail record format 2 and its versioned read | the trail's records (machine-local user data); every format-1 record still read, a newer one never told damaged | Full, hardening an existing write path (S0238/S0240 family: verifier, data-safety red team, mutants) |
| `changes.mark_reviewed` | the markers only; never a record | Full, new write path (user data; a false "reviewed" hides an agent change: class (a)) |
| Window apply through `useProposal` (U2-8) | none of its own: `changes.apply`'s, unchanged; but it tells save outcomes ("Saved", "Not saved", "Cannot tell") | Full, a new outcome text for a write (T5): verifier + data-safety red team; statecharts (EP-17) |
| Undo in the window (U2-10) | none of its own: `changes.apply`'s; tells "Undone", "Not undone" | Full, a new outcome text for a write (T5) |
| Removing `AGENT_APPLY_NOT_YET` | the ledger, through agents' applies | Security (the agent surface): verifier + security red team |

### B.4 Frontend structure
- `components/app/change/`: `ChangeView.vue` (strip, warnings, tabs), `NetEffectPills.vue` (draws the server's lines in the server's order; the sign key line), `balanceWords.ts` (the plain sentence from `account_kind` and the sign of `off_by`; pure, tested per kind), `ChangeEntries.ts` (proposal entries and recorded entries to DataTable blocks with groups and old values), `FileDiff.vue`. Markup only (INV-12); no arithmetic or comparison on amounts (EP-23's lint).
- `components/app/table/`: group header rows (a `group` item between blocks: drawn, measured, not focusable, skipped by ↑/↓, announced as "Added, 3 transactions"); a card layout for a row-mode table under a width (two lines per row, the checkbox and ⋯ always drawn on touch: `pointer: coarse`). **As built (S0249):** the header is the first row of its run's first block (`tr.ft-group` in that block's `<tbody>`), not an item of its own, so it is measured with its block and no block index changes (S0249 journal, decision 1); the page gives `groupOf(block) → {id, label, count}` with its own count. The cards are drawn while the table's own region is narrower than `cards.below`, with the checkbox and ⋯ on every card whatever the pointer (board 3), and no header row.
- `features/changes/useProposal.ts`: the one window path for every write: `propose → decide(direct | review) → apply`, the decision a pure function of the `Proposal` and the caller's "all rows on screen" flag (lane A supplies it); `ProposalReview.vue` (DialogShell over ChangeView; ⌘S swallowed while open). A statechart (EP-17): `idle → proposing → (applying | reviewing → applying) → saved | failed | unknown`, with `stale` from `PREVIEW_STALE`/`PLAN_EXPIRED` back to `proposing`.
- `features/changes/useUndo.ts`: the toast's and the page's Undo over `propose_undo` and `useProposal`; each Undo bound to the workspace key it was made in (disabled at a switch); one in flight per change (T9).
- `features/activity/`: `ActivityPage.vue`, `ChangeDetailPage.vue`, `activityFilters.ts` (the schema for `useFilters`: PeriodControl's period turned into `since`/`until` in the computer's zone, account with match, kind/client, reviewed, flagged, entry), `useActivityAlerts.ts` (the band and bell), `useShowInActivity.ts`, `showTransactions.ts` (D5's link: date range, and the common parent of the change's accounts when there is one).
- Reads: `readQuery` per op with the generated ledger-scoped key; paging by `useCursorPages`. **On a ledger version change** (T6) only the first page of the list on screen and the band's query read again, after a trailing pause of 1 s with no further change (an agent saving 20 changes in a row causes one read after the last); later pages are dropped and read again on scroll. Identical reads in flight are shared by Vue Query. A mark or a set-aside (no ledger change) invalidates the activity keys itself.
- **As built (S0252, U2-5):** `features/activity/` holds `ActivityPage.vue`, `activityFilters.ts` (the URL contract: `period` (default All, left out of the URL), `account`/`accountMatch`, `kind`/`client` for Who, `reviewed`, `flagged`, `entry`/`entryLabel`), `rows.ts` (who, markers, review mark, "+N more", the outside row's words), `view.ts` (blocks) and `columns.ts`. The refresh rule is a query meta, `refresh: 'first-page'` (`useCursorPages`' option), run by the version tracker (`app/ledgerVersions.ts`): at each newer version every other ledger query is read at once, while a first-page list waits 1 s with no newer version, is cut to its first held page and read again (off screen: when next shown); a new open of the workspace does it at once. The page's other choices are in the journal (S0252, Decisions): outside rows drawn in the table's columns, "Showing X of Y" counting rows, the helper and empty texts without "each with Undo" until U2-10, "More names are not listed." without "Filter by period first." (T10: the names are never narrowed by a filter), and "Not saved" alone on a change that was not saved.
- **As built (S0255, BL-0440..0442):** at the pause's end a first-page list is judged by its own pages, not by which query brought the news: one whose every held page was read in the newest generation is left alone; any other is cut and read; the cut keeps the query's read time, never the cut's own, but that is the time of its last page read, so a later stale strip can name a later time than the kept first page's (BL-0443). A list reading when the pause ends is judged when that read ends, never joined (a next page's answer would put the cut pages back); the paging adapter leaves such a list's pages of two generations to this rule. One change and one scroll in the pause: two reads. **Who:** a claimed name that holds "You" or "AI Assistant" as a reader may take them (white space, case, punctuation, 0 for o and 1, l, |, ! for i) or a character outside printable ASCII is followed by "(an agent)" in every place it is drawn (Who column, card, ⌘C, Who menu and its button, which no longer cuts its words); characters outside printable ASCII are drawn as U+FFFD. Stated limit: a name that holds another agent's name ("Claude Desktop, saved by Budget Helper") reads as two agents; names are as claimed. The fold is a list and cannot be complete: ASCII look-alikes such as "AI Assis7ant" pass it, and harmless names such as "Toy Outlet" are marked (BL-0444, for the owner). **⌘C** counts changes and outside changes apart. A trail damaged while rows are on screen offers "Set aside damaged records…" in the stale strip. The "Review mark unreadable" help is a visible line under the pill.
- **As built (S0257, U2-7):** `review.ts` (the outcome words, Mark all's body, ⌥N's choice; pure), `useMarkReviewed.ts` (the marks: one in flight; after one change, the page shows it reviewed from the answer until a list read started after it; after any mark, every `changes.list` read of the workspace is out of date (fix rounds 2 and 3 below)), `alerts.ts` and `useActivityAlerts.ts` (the band's and the bell's view; the shell's `app/shell/ActivityAlerts.vue` draws it, one per open, since `features` may not reach the shell). ⌥R with a stale list sends nothing and toasts "Try again first: the list may be out of date."; the menu's Looks right is disabled then. "Mark all reviewed (N)" sits at the end of the filter bar (so the Tab order is the bar, the button, the table: the keyboard map's row amended, since a button drawn in the bar but reached after the table would surprise); N is the list's `total`; it is hidden with "Breaks a reconciled balance" on (it would leave every change) and disabled while a mark runs, while the list is stale and while the rows on screen are another filter's. ⌥N searches the loaded rows only, wrapping ("No other loaded change needs a review." when none), and is also in the row's ⋯ menu beside Looks right, so the key has a visible item (INV-33); an outside row's menu offers "Show the files" (Enter's action). A successful ⌥R shows no toast: the pill goes and a polite live line says "Marked as reviewed.". The band counts an agent's **saved** change only (a change not saved or that cannot be told broke nothing the ledger shows; the server's `flagged` takes the plan's flag: BL-0447); one change's line reads its record's broken balances (`changes.get`), and says who and when only when that read fails; its Review opens Activity filtered to `flagged=true&reviewed=false` until the detail page exists (U2-6, BL-0448). The bell's entry is notified once per change per open, so a later read never marks it unread again. Each held page keeps its own read time and the cut keeps page 0's (BL-0443). **Fix round 1:** Mark all keeps focus while it runs (`aria-disabled`, never `disabled`) and stays blocked until the list it changed has been read again; a press meanwhile (⌥R, the menu, the button) sends nothing and the live line says "Still marking. Try again in a moment."; N counts one fewer for each change marked here since the list was read; an answer after the page left says nothing. **Fix rounds 2 and 3** (owner, 2026-12-07: "Small fix round (Recommended)", then "One last small fix (Recommended)"): after any mark answer, whether or not the page is still there, every `changes.list` read of the workspace still running is cancelled first (it may have seen the trail before the mark), then every one is out of date. After ⌥R (or the menu's Looks right) the paged list on screen is not read again: its pill goes from the page's own record and focus stays, so on a "Not reviewed" list the marked change stays listed until the list is next read and ⌥N goes to the next one; a list whose read was cancelled while on screen, and the band's read, are read again at once; the rest read when next shown. After Mark all every read on screen is read again, and Mark all stays blocked until they have answered. Stated limits: when the held pages no longer start at the list's top, `through` is the first held change, so Mark all marks from there down; a filter changed while Mark all runs leaves its toast counting the filter it was sent with. Once the page has been left and opened again, its own record of its marks is gone: a list cached from before a mark then reads again when shown, and while that read runs (or under the stale strip, if it fails) a change marked before can read "Not reviewed". A ⌥R answered while a scroll's next-page read runs cancels that read, and the list is read again in place: on "Not reviewed" the marked row then leaves and focus moves (verifier round 4, F1). After ⌥R the list on screen is out of date, so a window refocus reads every held page again (on "Not reviewed" the marked rows leave), at a cost of up to `maxListPages` whole-trail scans (BL-0460).
- **As built (S0263, U2-6; BL-0461):** `components/app/change/` holds `types.ts` (ChangeView's input in `changes.get`'s field names: components/app reaches no API type), `balanceWords.ts` (the facts, then the plain words by the server's **`sense`**: `changes.get` answers each broken balance's `sense` (`held` for Assets, `owed` for Liabilities, `flow` for Income, Expenses and, since fix round 1, Equity; null with no kind) from the backend's kinds module (`app.domain.accounts.sense_of`), because the window may not name a kind (the `[EP-23]` lint, ADR-0024), so B.4's "from `account_kind`" is the server's), `changeEntries.ts` (groups Added, Changed, Removed, each in the server's order; postings paired by place; amounts compared as written text), `changeColumns.ts`, `NetEffectPills.vue`, `FileDiff.vue` (long lines wrap, as item 6 says, so the diff never scrolls sideways; the mock-up's board 3 drew it unwrapped) and `ChangeView.vue`. `changes.get` answers its net effect in the server's order (`activity.ordered_effect`, as the list). `features/activity/` adds `ChangeDetailPage.vue` (route `activity-change`, `changeRoute.ts`; `changes.get` for the change and, since fix round 1 (verifier V2), its own `reviewed` by the list's rule (`activity.reviewed_from`; the trail's `read` tells one change's marker as the scan does), and one unfiltered `changes.list` page of 1,000 rows for ⌥N's order and the files changed outside after the change (a trail can hold more than one page: ⌥N then says it looked at the newest only); ⌥R and ⌥N on the page's own key listener, listed under "This page"; the title takes focus when the page opens from outside it), `detail.ts` (status words; "Not saved" names the registry code only, BL-0463; the not-found words name no number until BL-0446's details exist), `showTransactions.ts` (the dates alone; the common parent is BL-0462) and `useShowInActivity.ts`. The list's Enter and the ⋯ menu's Open record the row in the history entry (`useReturnFocus`'s new `focus` option activates the row), and the menu adds Show transactions (the record read when pressed) and Copy link. No Undo is shown or named on these screens until U2-10. A `first-page` query is never read again on a window refocus (`app/queryClient.ts`, BL-0460).
- **As built (S0264, U2-8; BL-0469):** `features/changes/` holds `decideSave.ts` (the direct-save rule over the `Proposal` and the caller's `ScreenFacts`: a broken balance, a new error or `ack_required`, a changed or removed `key_digest` the draft does not hold, a step beyond the loaded pages, or `entries: null` each open the review, with one reason each), `applyOutcome.ts` (Saved only for `applied`; Not saved only for a status `not_applied` or a refusal on an exact list built from the backend's own rule, `applies.settled_of` and the scheduler's ends, `WRITES_PAUSED` only with `earlier_unfinished`; the stale codes `PREVIEW_STALE`, `PLAN_EXPIRED`, `PLAN_UNKNOWN`, `LEDGER_EXTERNALLY_CHANGED`; everything else Cannot tell, `INTERNAL` and every client code included), `proposalMachine.ts` (the statechart as a pure table with attempt numbers, so a late answer is dropped; EP-17's table form, not XState: S0264 Decisions, ARCHITECTURE §7), `reviewWords.ts`, `useProposal.ts` (propose and apply as mutations; a direct save sends no acknowledgement, a press sends every new error's key; a caller that leaves still gets its outcome as a toast) and `ProposalReview.vue` (DialogShell's new `initialFocus` puts focus on the table; ⌘S is stopped by a capturing listener while open; ⌘↵ saves; after an answer focus moves to the next step: Preview again, Save, or Open in Activity). ChangeView gains `outcome: 'proposed'` ("This save breaks a reconciled balance." over the facts; "1 new ledger error. You can save anyway."). The plain sentence (D3) is not shown before a save: the `Proposal` has no `sense` (BL-0470). The change's link moved to `components/app/change/changeLink.ts` (`features/activity/changeRoute.ts` re-exports it), so `features/changes` needs no edge to Activity. The stale state adds "Nothing was saved."; the two plan codes say "This preview is no longer available.". The saved toast names no Undo until U2-10. The gallery's add form is `/dev/gallery/proposal/w/<ws>/transactions` (`ProposalPage.vue`, `proposalServer.ts`). **Fix round 1:** `proposalMachine.ts` is an XState v5 machine (ADR-0050 decision 13, EP-17; reference `design/generated/statecharts/window-save.md`), run by `useProposal` with xstate's `createActor` (an actor that outlives the caller while a call is in flight). After Cannot tell the plan is held (owner, 2026-12-08: "Check again, same plan"): the next Save re-sends it first ("Checking the last save…"; the server's repeat answers what that plan did and never writes twice), Saved, Not saved or stale clear the hold, and a check that still cannot tell (`outcomeOfRecheck`: only `PREVIEW_STALE` and `PLAN_EXPIRED` prove the plan was never claimed) opens the review of a new plan with "Check Activity before saving again." and saves only on a press. The workspace is read when the propose starts; the apply and its links go there. A 200 that is not an `Applied`, or a screen that throws, never leaves the dialog in Saving…. One warning count on the dialog (`warningsOf`: ChangeView lists the new errors that are not a broken balance's own). `PLAN_UNKNOWN` says "This preview is no longer available." with the registry's next step, never "Nothing was saved.". After a refusal that may pass, focus goes to the table, never to Save; a held ⌘↵ (key repeat) saves nothing.
- **`joined`** (T6 asked to declare `changes.list` joined): the operations kernel allows `joined` only for an operation with no input and one per registry (`app.ops.op`), so `changes.list` cannot be joined as the kernel stands. The window's own dedup and the trailing pause carry the burst case; the cost that remains is in B.8.

### B.5 Neighbours, per mechanism (PROCESS.md §3 step 2, IMP-0100)

| Mechanism | (1) Ways in | (2) What it shares | (3) What stays silent | Tests |
|---|---|---|---|---|
| Activity list | ⌘7, the sidebar, page search, a `/w/:ws/activity?…` URL, Show in Activity, the band's Review, Back from a detail; filter change while a page loads; a ledger version change (one, or a burst); another tab marking | `useCursorPages` (`maxListPages`), PeriodControl, the key registry (⌥R, ⌥N, ⌥Z refused if equal to a shell chord, O4), the shell's ⌘R, the stale strip | no toast for a next-page failure or `CURSOR_STALE`; no Undo or mark from a stale list; no read per change of a burst | unit: filters ↔ URL round trip, PeriodControl's presets turned into instants at a DST change (must-not-pass: a UTC day); the burst gives one read; component: each state; e2e keyboard-only (INV-33), both browsers |
| ChangeView | ProposalReview, Undo preview, detail page; 1,000 entries; entries null; a format-1 record; a 400 px window | DataTable (row mode, groups), PageTabs, MoneyText, the popup layer in a dialog | never a sum or a cross-commodity comparison; never an `UntrustedText` as HTML | must-not-pass: the reason rendered as markup; a group header taking focus; a page that scrolls sideways at 400 px; a pill order that differs from the server's; a sort that splits a group (ChangeView sorts within its groups or offers no sort: the table refuses a group in two runs; S0249 verifier F2) |
| `useProposal` and ProposalReview | lane A's ⌘S, Review…, Register; the gallery's add form; ⌘S while the dialog is open; a second ⌘S while applying; a switch or quit while applying; the window closed | the toasts, return focus, the unsaved guard, the engine's queue (an apply waits for its job; a switch waits for it: ADR-0063) | Enter and ⌘S never save in the dialog; Esc while applying does nothing; no "Not saved" for an unknown outcome | statechart tests over every answer of `changes.apply` (each registry code); must-not-pass: direct save with `ack_required`; direct save with rows not on screen; "Saved" for `unknown`; ⌘S confirming the dialog |
| Undo | the toast, ⌥Z on the list or detail, "this and every later change by" (one by one, newest first) | `useProposal`, the toasts (an Undo toast replaced by the Undone toast), Activity's keys, the workspace switch | an Undo of a not-applied, unknown, undone or cannot-tell-undone change, of an undo, or of a change a newer Finzytrack recorded is never proposed (`undo_refused`); ⌘Z on Activity does nothing | must-not-pass: acting at once when `exact` is false or the undo adds a warning; ⌥Z with focus in a filter field (T8); a second undo while one is in flight; a toast's Undo after a switch |
| Mark reviewed | ⌥R, the menu, the detail's button, Mark all; a change arriving while marking; a marker name of another kind | the trail folder with the save job (only the create batch takes the lock) | an agent cannot call it; Mark all never marks a flagged change not yet reviewed (S0254: one the user marked before, whose marker a failed trim took, is made again) | backend: `through` excludes a newer change; `skip_flagged`; an existing marker succeeds; a non-file name is `not_marked`; must-not-pass: an MCP `tools/list` that lists it. **For U2-7** (S0254 verifier F4): `not_marked` also counts a folder that cannot be written or a create the system refused, so the partial toast's "its review mark cannot be read" is not always the cause; U2-7 words it generically (IMP-0078: the cause is best effort), e.g. "1 could not be marked." |
| Band and bell | the app's open, a ledger version change, a mark, an undo, a switch | the notice band's ranks and cap, the bell's list, the workspace key | nothing from a failed or stale read; nothing for window changes | unit: shown only for kind agent and flagged and not reviewed; gone after a mark or an undo |
| Set aside | the damaged card only | the trail's lock, the list's read after | never offered when the list reads; a newer record never moved | component: confirm with Cancel focused (INV-16); each outcome text |
| Trail format 2 | every write of a pending record; every read (list, get, numbering, set-aside, trim) | the codec, the set-aside's damage rule, S0244's trim | a format-1 record never told damaged; a newer one never set aside or trimmed as damaged | fixtures per format; must-not-pass: a format-1 record answered `Unreadable`; a newer record moved |
| Change link | an agent's reply; a pasted URL; another workspace's link | the workspace card, the router guard | no read of another workspace (A-transactions B.1.3) | e2e: the link with B open shows the card |

**The two mechanism questions (IMP-0065):** the list, the marks and the record format are in the trail's family, which needed 3 and 5 fix rounds (S0238, S0240): each is its own slice, and the record format and the marks are Full. `useProposal` and the Undo outcomes tell save outcomes (INV-22's class): each is its own Full slice with a statechart. DataTable groups and the card layout touch focus and virtualization (S0198, S0207: two rounds): their own slice.

### B.6 Dependencies added
None. Lucide's `History` icon is in `@lucide/vue` 1.55.0, already a dependency.

### B.7 The slice plan (re-projected after T1-T10)
Shared-layer §8 row 9 says "frontend / Light, 4-6 d". Written out with the reviews, S-U2 needs backend pieces of three weights and two Full frontend slices, so it is re-projected (pace gates, not a schedule) at about **15 agent days in 13 slices** of at most two days, one lane and one kind each. Lane `be` is the backend track, `fe` the shared-fe lane. The undo fields of the list moved to S-W2 (T2, T5).

**Before S-W2** (can start now):

| # | Slice | Lane / kind / review | Rows | Depends on | Est. |
|---|---|---|---|---|---|
| U2-2a | `changes.list` by account subtree | be / product / Light (read) | BL-0414 | — | 0.5 d |
| U2-2b | `changes.list`: `kind`, `flagged`, `clients` + `clients_more`, the server's net-effect order with `account_kind` and the count of lines | be / product / Light (read) | BL-new | — | 1 d |
| U2-3 | `changes.mark_reviewed` (`through`, `skip_flagged`, T4's lock and sync rules, `agents=False`) | be / product / Full (new write) | CAP-ACT-REVIEWED | — | 1.5 d |
| U2-9 | BL-0411: `link`, `--ui-origin`, `MCP_WAIT` | be / product / Light | BL-0411 | — | 0.5 d |
| U2-4 | DataTable group header rows and the 400 px card layout | fe / UI / Light | shared-layer §6, EP-31 | — | 1.5 d |
| U2-5 | Activity route, sidebar ⌘7, the list with PeriodControl and the filters, outside rows, set-aside line, every state with "Set aside damaged records" | fe / UI / Light | CAP-ACT-PAGE | U2-2a, U2-2b, U2-4 | 2 d |
| U2-7 | Looks right, Mark all (skipping flagged), ⌥N; the band and the bell | fe / UI / Light | CAP-ACT-REVIEWED | U2-3, U2-5 | 1 d |
| U2-1 | Trail record format 2 and the versioned read, with the fixtures (named in S-W2's brief beside BL-0423) | be / product / Full (hardening) | BL-0401's record half, BL-new | right before S-W2 | 1.5 d |

**After U2-1 and with S-W2:**

| # | Slice | Lane / kind / review | Rows | Depends on | Est. |
|---|---|---|---|---|---|
| U2-6 | ChangeView and the detail page (format 1 and 2, not found with the settings, cannot tell with D10's link, 400 px), Show in Activity, Show transactions | fe / UI / Light | CAP-AI-PROPOSALS (UI), CAP-ACT-SHOW-IN | U2-1, U2-4, U2-5 | 2 d |
| U2-8 | `useProposal` and ProposalReview (direct-save rule, stale, failed, unknown, ⌘S swallowed) | fe / UI / Full (outcome texts) | CAP-TXN-SAVE (shared half) | U2-6 | 1.5 d |
| S-W2 | `propose_undo` with B.2 item 7, the "undone" rule, `undone` on the list, promotion | be / Full (S-W2's own row) | CAP-DATA-UNDO | BL-0423, U2-1 | (S-W2's estimate) |
| U2-10 | Undo: toast, ⌥Z, "this and every later change by" (one by one, newest first; the owner's scope of 2026-12-07), the preview, "undo the later change first", outcomes, in-flight and switch rules | fe / UI / Full (outcome texts) | CAP-DATA-UNDO (UI) | S-W2, U2-8 | 1.5 d |
| U2-11 | Agents may apply: remove `AGENT_APPLY_NOT_YET`, the MCP instructions' last lines | be / product / Security | CAP-MCP-SERVER, T2 | S-W2, U2-6, U2-7, U2-9, U2-10 | 0.5 d |

Order relative to S-W2: U2-2a, U2-2b, U2-3, U2-9, U2-4, U2-5 and U2-7 run beside the backend track's work now; U2-1 lands right before S-W2 (after BL-0423 or beside it); U2-6 and U2-8 follow U2-1; U2-10 follows S-W2; U2-11 is last.

### B.8 Risks
- **The list's cost at the bound.** Every `changes.list` reads the whole trail: 1.3 s at 103 MB, about 3.3 s at 256 MB (S0240, S0244). Handling: no free-text filter on Activity; on a version change only the first page and the band read again, after a 1 s trailing pause (a burst of agent saves gives one read); `clients` only on the first page. A burst while the user also changes filters still pays one scan per filter change. If the owner's use shows it slow, the in-memory index §3.2 allows (measured need first), which would also allow `joined`-style sharing.
- **The record format** (T1): if S-W2 promotes before U2-1, real records are written in format 1 and stay without diffs (readable, but the detail says so); U2-1 is named in S-W2's brief to avoid that. A Finzytrack downgrade after format 3 exists shows "newer" rows, by design.
- **S-W2's answer** (B.2 item 7) may differ; U2-10 then adapts the rule, not the screens.
- **Agent names are as claimed**: a hostile agent can call itself "You"; the window's "You" comes from `kind: window` only, and an agent named "You" shows as "You (an agent)" (test).
- **Times step back** (the trail orders by place, not by clock): a row may show an earlier time than the row below it; stated, never re-sorted. "This and every later change by" uses the place, so it is not affected.
- **Alt keys in browsers:** checked for Chrome, Edge and Firefox on Windows and Linux (Part A, keyboard map); another browser may take an Alt letter. Stated.
- **The estimate:** about 15 days against §8's 4-6.
- **Overflow not taken (later, if wanted):** a list of several accounts for "Show transactions" (lane A); "Open in Transactions" from ChangeView (lane A); taking back "Looks right" (Q3 (b)).

### B.9 Questions to the owner, answered
Owner, 2026-12-06, in session, to Q1-Q4 as recommended: "All recommended".
- **Q1. Where "Clear activity older than…" lives:** (a) the Settings lane (CAP-SET-ACTIVITY-CLEAR's row; shared-layer §3.2). Nothing of it in S-U2.
- **Q2. Undo from the Activity list:** (a) the same rule as the toast: at once when nothing touched those transactions since and there is no warning, else the preview.
- **Q3. "Looks right" taken back:** (a) no, one-way.
- **Q4. A window review of an agent's plan before it is applied:** (a) not in v0.4.0; the agent asks in the chat (§4.4), and Activity reviews after (ADR-0073: "No proposals inbox by default").

The technical reviewer's questions: `changes.mark_reviewed` is Full (B.3; T4 adopted); `clients` stays on the list's first page, never filtered (T10).

## Reviews

### UX and finance review (`.claude/agents/design-reviewer.md`, Part A)
2026-12-06, on `lane/shared-fe` at e703ddc2, Part A extracted with Q1-Q4. Ten proposals, all accepted; the overflow items taken where cheap (below).

| ID | What changes for the user | Owner's answer |
|---|---|---|
| D1 | Undo on Activity and the detail page is ⌥Z; ⌘Z does nothing there | Accepted |
| D2 | "Mark all reviewed (N)" skips changes that broke a reconciled balance and says so | Accepted |
| D3 | Plain words for which way a balance is off (from the account's root type, ADR-0024), and a one-line key under the pills | Accepted; amended 2026-12-07 after S0263's finance red team (below) |
| D4 | The undo preview names each later change it also undoes (who, when, what) | Accepted; superseded by the owner's scope of 2026-12-07 (one change at a time: a later change refuses the undo and is named in the refusal) |
| D5 | "Show transactions" opens the change's whole date range and its accounts | Accepted (accounts: their common parent when there is one; B.4) |
| D6 | ⌥N on the detail page | Accepted |
| D7 | The Activity list at 400 px as two-line cards; ⋯ and the checkbox always visible on touch (EP-31) | Accepted |
| D8 | "Undo this and every later change by <agent>" from a row's ⋯ menu replaces the date dialog | Accepted |
| D9 | "No balance changes: only text, dates or tags changed."; pills ordered broken-balance accounts first, then by account type | Accepted |
| D10 | "Cannot tell" links to D5's filtered view | Accepted |

The owner's answers, 2026-12-06, in session, verbatim:
1. To D1-D10: "All look good, but one question about D1: Are the "Today, 7 days 30 days, This year, All, More" filters consistent with what we had decided earlier? (I recall we had a YTD or Year To Date or something similar?). Any such filters should be consistent across the application, unless an exception makes sense". The orchestrator's resolution: Activity reuses the shared PeriodControl (S0227) with exactly its presets (segments All, Year to date, Month to date, Last 90 days; More: Last month, Last quarter, Last year, Last 30 days; "to date" periods end today, owner 2026-12-05: "Up to today, as v0.3 (Recommended)"); no Activity-only presets; the default period is All (the trail keeps at most 1,000 changes); the window turns civil days into the trail's instants. Applied in Part A and on board 1.
2. To Q1-Q4: "All recommended".
3. To the mock-up: "Approve (Recommended)". The eight boards with the accepted changes are the basis to build.

**D3 amended (S0263 fix round 1; the finance red team's F1-F3), the owner's answers, 2026-12-07, in session, verbatim:**
- Q "…The design (D3) treats Equity like Assets ('has 60 more'). But Beancount records equity with a minus sign, so the sentence comes out backwards… How should Equity read?" → "Neutral words (Cheapest, Recommended)", offered as: "Equity uses the neutral wording Income and Expenses already use: 'the balance is 60.00 higher/lower than the statement', which is literally true either way. One-line mapping change. Recommended: Equity assertions are rare, and the neutral sentence can't mislead."
- Q "Two smaller wording fixes from the same review. (1) The key under the amount pills… On a salary pill (Income -3,000.00) that key implies income went down when you earned 3,000. (2) The plain sentence names no currency… Apply both fixes?" → "Both (Cheapest, Cleanest, Recommended)", offered as: "The key gains 'On income, - means you earned more.' and the sentence names the unit ('you owe 100.35 EUR more'). Small, clearer for a non-expert, no new mechanism."

**Overflow taken:** the undo's own row on board 1; "Showing N of M changes" counts changes; one date format (`2026-12-02 14:32`, ADR-0023) everywhere; the Narration column on board 4; ⌘S never confirms ProposalReview; the "AI can make mistakes — review output carefully." line on an agent change's detail; the band's Dismiss dropped (the bell holds the entry; the band leaves on review or undo). **The reviewer's questions answered:** a `reviewed: null` change shows "Review mark unreadable" and is listed under "Not reviewed"; Alt keys checked in Chrome, Edge and Firefox, ⌥D dropped (Alt+D is the address bar); the not-found text reads the `TrailPolicy` settings from `CHANGE_NOT_FOUND`'s details; Dismiss's persistence is moot; Looks right is allowed on a "Cannot tell" change.

### Technical review (`.claude/agents/tech-reviewer.md`, Part B)
2026-12-06, on `lane/shared-fe` at e703ddc2. Ten findings; every one adopted (the orchestrator's relay, no owner question). The relay gave severities for T1 and T2 only; the others are left blank here rather than guessed.

| ID | Severity | Disposition |
|---|---|---|
| T1 | High | Adopted (B.2 item 6, B.3, B.7): U2-1 is the record's format 2 with a versioned read, on the backend track right before S-W2, named in S-W2's brief beside BL-0423; format 1 read with nulls, a newer format read as "newer", fixtures per format |
| T2 | High | Adopted (B.2 item 7): one pure "undone" rule owned by S-W2, used by the list and `propose_undo`; "Cannot tell whether undone"; property test over chains; `undo_of`/`undone_by` moved out of U2-2 |
| T3 | — | Adopted (B.7): U2-11 depends on U2-7 (the flag exists before the first agent write, ADR-0073 decision 3) |
| T4 | — | Adopted (B.2 item 3): scan without the lock, lock the create batch, no file sync and one folder sync, a non-file name "not marked", `{marked, not_marked}`, `TRAIL_UNAVAILABLE` declared, the partial text |
| T5 | — | Adopted (B.3, B.7): U2-8 and U2-10 Full; statecharts cite EP-17; U2-2 split (BL-0414 alone; kind, flagged and clients together; undo fields to S-W2) |
| T6 | — | Adopted in part (B.4): first page and band only, trailing pause, the burst stated; **not adopted:** declaring `changes.list` `joined`, which the kernel allows only for an input-less operation, one per registry (`app.ops.op`); the window's dedup and the pause carry it, the rest is in B.8 |
| T7 | — | Adopted (B.2 item 1, Part A): the server's order and line count; no comparison across commodities in the window |
| T8 | — | Adopted (Part A, B.5): ⌥Z only with focus in the table or header buttons; must-not-pass in a filter field |
| T9 | — | Adopted (Part A, B.2 item 7, B.4): Undo disabled while its undo runs; each toast's Undo bound to its workspace; `CHANGE_NOT_SETTLED` for an undo in flight |
| T10 | — | Adopted (B.2 item 1): `clients` newest first, `clients_more`, first page only, never filtered |

### The owner's scope for Undo (2026-12-07, in session; S0261)
- First, S0261 round 1 (superseded): asked: "S-W2 (Undo), slice W2a: the approved design (S-U2 B.2 item 7) decides 'is this change undone?' from the chain of undo records, and redo is 'undo the undo'. The red team found that after a redo followed by undoing the original again (add → undo → redo → undo the add again), that rule can say 'not undone' for a change whose effect is already gone. An Undo trusting it would then remove a transaction twice, or insert a duplicate. Nothing can write that yet: proposing and applying undos come in later slices (W2c, W2d). Which way?"; answered: "Limit redo by policy", offered as: "Also forbid the chain: once a change has been undone and redone, its original can't be undone again; you undo the redo instead. The rule stays exact. Removes one way to undo, and costs a design amendment plus one more refusal text."
- Then, superseding it: asked: "How much undo should v0.4 have? Undo itself must stay: it's the safety net for AI agents writing your ledger (INV-13, ADR-0073). The design added extras on top: redo ('undo the undo') and undoing several changes as one. Most of the edge cases and review rounds come from those two extras. Remaining work at the current scope is roughly 4-5 days. Which scope?"; answered: "Undo once, no redo (Recommended)", offered as: "Cheapest and Cleanest. Each change can be undone once, one change at a time; an undo itself can't be undone (to get it back, re-apply or ask the agent again). 'Undo everything this agent did' becomes undoing them one by one, newest first. The 'undone' rule becomes trivial and most edge cases disappear; saves about 1-2 days plus likely fix rounds. Recommended because the extras are what's costly and they aren't needed for agent safety; redo and sets can return in a later version if you miss them."
- Where it went: Part A "Undo" (one at a time; no Undo selected; D8 one by one, newest first; no Redo; "An undo cannot be undone"), B.2 item 7, shared-layer §3.3 and §8 (S-W2's split), the `data.undo` intent row, INV-13 and ADR-0073 (amendments of 2026-12-07). D5's sets and redo and D4's "Also undoes" list are dropped; redo and multi-change undo are parked after v0.4 (BL-0455).
