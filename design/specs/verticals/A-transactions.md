# A: Transactions, design

- **Status:** picked: Part A and its mock-up are approved (owner, 2026-12-03, in session: "Yes, you have my go-ahead on the table design."). This closes the vertical's one design pass (ADR-0072 decision 4; PROCESS.md §3 "One design pass per vertical"): no further mock-up rounds for this screen. Part B is not written yet (below).
- **Name:** lane A owns the Transactions page (`design/specs/shared-layer.md` §7.1). Since the re-plan of 2026-12-03 the work is ordered by lanes, not milestones, so the file takes the lane's letter in place of `<milestone>` (README).
- **Capabilities:** CAP-TXN-GRID, CAP-TXN-QUERY, CAP-TXN-DEEPLINK, CAP-TXN-QUICKFIND, CAP-TXN-INLINE-EDIT, CAP-TXN-SAVE, CAP-TXN-MODIFIED, CAP-TXN-SELECT, CAP-TXN-BULK, CAP-TXN-OPLOG, CAP-TXN-BULK-CATEGORIZE, CAP-TXN-DELETE, CAP-TXN-STATUS, CAP-TXN-SUMMARY, CAP-TXN-KEYBOARD, CAP-TXN-METADATA, CAP-DOC-TXN, CAP-DOC-PREVIEW, CAP-DATA-UNDO, CAP-UI-MONEY-FORMAT; the import review mode also serves CAP-IMP-REVIEW, CAP-IMP-DEDUPE, CAP-IMP-COMMIT, CAP-IMP-TRANSFER-PAIR; the single-account mode CAP-RECON-THROUGH.
- **ADRs and invariants relied on:** ADR-0072 (parity, decisions 1 and 4), ADR-0073 (operations, the trail and Undo), ADR-0038 (its amendment of 2026-12-03: direct save), ADR-0067 (integrity blocks, accounting advises), ADR-0035 (the UI kit, DataTable), ADR-0023 (dates and number grouping), ADR-0071 (mock-up before build); INV-02, INV-07, INV-13, INV-15, INV-16, INV-18, INV-33.
- **Mock-up:** https://claude.ai/artifact/FfacXVjYGpTHWnptRi85Ei, version 13, boards 1-10 (board 10 is the gridline reference; board 3's calendar is the DateField's dropdown, not a panel). **Inventory:** https://claude.ai/artifact/1qEQ8mADaFyVYMWqJTPPTx, copied as `A-transactions-v03-inventory.md`.

## Part A: what the user can do, and how

### Jobs
- Find transactions by period, text, account, amount, currency, flag, tag, link, documents or metadata, and see exact totals for the whole filter (CAP-TXN-QUERY, CAP-TXN-QUICKFIND, CAP-TXN-SUMMARY, CAP-TXN-DEEPLINK).
- Read one account like a bank statement: its running balance and its balance checks between the rows (CAP-TXN-GRID, CAP-RECON-THROUGH).
- Edit any cell from the keyboard, add or remove a posting, add a transaction (CAP-TXN-INLINE-EDIT, CAP-TXN-KEYBOARD).
- Change many transactions at once: replace an account, tags, links, flag, payee, narration, metadata, fill down, paste, delete (CAP-TXN-SELECT, CAP-TXN-BULK, CAP-TXN-BULK-CATEGORIZE, CAP-TXN-DELETE).
- Save every pending change as one change set with one Undo (CAP-TXN-SAVE, CAP-TXN-OPLOG, CAP-TXN-MODIFIED, CAP-DATA-UNDO).
- See and edit a transaction's metadata and documents beside the table, and preview a document (CAP-TXN-METADATA, CAP-DOC-TXN, CAP-DOC-PREVIEW).
- Review an import in the same table and register it (CAP-IMP-REVIEW, CAP-IMP-DEDUPE, CAP-IMP-COMMIT).
- From any row, open the change in Activity that wrote it (shared-layer §6, "Show in Activity").

### The parity checklist
The appendix `A-transactions-v03-inventory.md` lists the 249 things v0.3's table does (sections 1-10). Each item is kept as v0.3 has it unless one of the fixes S.1-S.10 or a proposal D1-D19 below changes it; the mock-up's boards each name the items they cover (board notes on the canvas). A slice brief of this vertical cites the item numbers it builds.

### The ten fixes (S.1-S.10)
Owner, 2026-12-03, in session: "The 10 behavior points you mentioned are all indeed and need to be fixed."

| Fix | v0.3 | v0.4 |
|---|---|---|
| S.1 | Running balance, reconciled and pending marks built, never fed | Fed in single-account mode (D6) |
| S.2 | Deletes write the ledger at once | Deletes wait in the draft, struck through (D1) |
| S.3 | Reset drops unsaved edits without asking | "Discard…" asks first, focus on Cancel (D1) |
| S.4 | Cost date and `@@` lost, so a saved row may rewrite them | Loaded and kept; an untouched row proposes nothing (D9) |
| S.5 | Add posting hard-codes USD | Uses the transaction's own currency |
| S.6 | Column settings shared by Transactions, Import and Investments | Per table and per workspace (D12) |
| S.7 | Quick-find skips memo and metadata; hidden selected rows are acted on | One server-side search (D4); "select all" means all matching, and the bar says how many are not on screen (D1) |
| S.8 | Duplicate "Keep" leaves the mark | `k` keeps and clears it (D8) |
| S.9 | Flag free text in the table, one character in bulk edit | One character, checked against Beancount's flags (D9) |
| S.10 | Uploaded files reach the disk before the edit is saved | Pending until the change is saved (D10) |

### Screens and flows
One page, Transactions, on the list-page template (visual-language §6), plus the same table in Import's review mode. Boards 1-10 of the mock-up show every state below.

**One table component, two modes** (orchestrator's addition, accepted with "All recommended."). The shared DataTable (shared-layer §6) has a **row mode** for read-only tables (Activity, Accounts, the review dialog's list: Enter opens the row, ← → unused, `R` = Looks right on Activity) and a **cell mode** for this table (Enter edits a cell, ← → move between columns). All other keys are the same in both.

**Layout and columns** (D2 as amended, D12; boards 1, 2, 10):
- One row per posting; the transaction's own cells span its postings (1.1); a transaction is never split by scrolling (1.2). The table fills the window under a sticky header; v0.3's 600 px box, its 130 px offset and the jump after a query go (1.7, 1.23, 10.3).
- **Ledger grid, variant B:** hairline lines between every column, a slightly stronger line between transactions (owner: "grid variant B"; visual-language §7).
- Default columns: checkbox, Status, #, Date, Payee, Narration, Account, Amount, Currency. Flag, Memo, Tags and links, cost and price, and Balance are in the column menu. Checkbox, Status and # stay put when the table scrolls sideways.
- **"#" is kept** (owner: "if the user is scrolling the table horizontally, they can use the number in the # column to quickly identify which row they need to look at"; this reverses D2's proposal to drop it).
- **Narration and Currency have their own columns** (owner's P2 and P3: one value per cell; long commodity names fit). Payee is the main text; an empty narration is blank, not a grey "Description".
- **Status column, problems first** (owner's P1a): unbalanced, possible duplicate, pending `!`, documents (with a count), reconciled, changed (a dot); a category-confidence pill only below 95%. Icons with accessible names, never emoji.
- Cells are plain text until edited; one cell edits at a time (D2, D3). Dates are ISO `YYYY-MM-DD`; amounts use MoneyText (v0.3's colours, the real minus sign).
- A posting with a cost or a price shows it under its amount in Beancount's terms ("−10 VTI {210.00 USD, 2024-01-03} @@ 2,300.00 USD"); cost and price can also be own columns (D9).
- **Density:** comfortable by default; a compact toggle for this table only, remembered per table (owner's pick on D2's question; visual-language §10).
- **Column menu** (board 2): show or hide (Space), reorder (⌥↑/↓), widths by dragging a header edge never below a minimum, "Reset this table". Settings are per table and per workspace; Import and Investments keep their own (S.6).
- **Sorting** by date, amount or payee, on the server for the whole filter, from the header (`aria-sort`); again reverses (D12; 2.25 had none).

**Row actions** (owner: "Yes to the ⋯ menu."; board 1): there is no ⋯ column. A ⋯ button appears at the right edge of the focused, clicked, tapped or hovered row, over the row. `.` or Shift+F10 and a right-click open the same menu: Add posting, Remove posting, Details, Show in Activity, Delete (it waits in the draft). Every item also has a key or a visible button, so nothing is reachable only by hover (EP-31).

**Filter bar** (D4; board 1): the Period control with the range beside it; one text field searching payee, narration, memo and metadata values on the server (it replaces v0.3's two searches); an Account combobox (the account and its sub-accounts); "+ Filter" chips for amount from/to (either sign), currency, flag, tag, link, account type, documents, metadata key = value. Results follow **live after a 150 ms pause**, with no Apply button; the old rows stay with "Updating…" meanwhile; a newer filter cancels the older request. The URL follows the filters under CAP-TXN-DEEPLINK's names, so Back and Forward step through them. Max Results goes: 100 rows a page, "Showing 100 of 4,213", more on scroll. One wording for flags: "* Cleared", "! Pending".

**Footer totals** (D7; boards 1, 2, 6; `transactions.totals`, shared-layer §5): exact totals over the whole filter, never a sum of the loaded rows; "computing…" while they load, never holding back the rows. The filters select **transactions**, as in v0.3 (the amount chip selects a transaction when any posting's absolute amount is in range, 7.18). The footer has two parts: **per top-level account and currency**, the sum of every posting of the selected transactions (v0.3's "Account Totals", 7.10; board 1); and, **only when an account is filtered**, a headline with the sum of that account's postings alone (exact or with sub-accounts), for example "Expenses and sub-accounts, matching postings, whole filter" (board 2). Under it: the transaction count and "N unbalanced" (a link that adds a chip). Board 1's sample rows are illustrative: its Metro Transit row (49.00) does not meet its own "Amount ≥ 50.00" chip under either reading; the rule is this text. Finance meaning below.

**Editing** (D3, D9, D15, D16; board 3):
- Enter, F2 or a typed character starts editing (typing replaces the text); in a cell Enter saves and moves down, Tab saves and moves right, Esc cancels; Esc again leaves the cell.
- **Account:** a combobox of the accounts open on the transaction's date; a closed account already on the transaction stays, marked closed; no new names are made here (INV-15).
- **Currency:** a list of existing commodities only.
- **Date:** the own DateField (F4c, BL-0360): ISO text, typed or picked from a calendar that drops down from the calendar icon or Alt+↓ and closes on a pick. Owner: "We want the UI to be super consistent and super nice". It is a popover of the field, not a panel.
- **Amount with cost or price:** Enter or ⌘E opens the posting editor (units, commodity, cost per unit `{}` or total `{{}}` with amount, currency and date, price none / `@` / `@@`), built from DateField and MoneyInput; it reads back the posting in Beancount's terms and keeps the cost date and `@@` (S.4).
- One missing amount shows Beancount's computed figure, muted and marked "auto" (fixes 4.12, which counted a blank as 0).
- **Flag:** one character, checked against Beancount's flags (S.9).
- **Tags and links:** chips; `#trip` or `^inv-12` then Space makes a chip; a word without `#` or `^` shows "Start a tag with # or a link with ^." instead of being dropped (4.5).
- **Add posting** (`a` or the ⋯ menu) uses the transaction's currency (S.5). Removing the last posting says "A transaction needs at least one posting." (D19).
- **New transaction** (D11, beyond parity, in on the owner's "All recommended."): `n` or the "New transaction" button inserts an empty transaction at the top with two postings and today's civil date (INV-07), focus in Payee; it joins the draft.

**The draft and saving** (D1 as amended by the direct-save answer; boards 4, 5):
- Hand edits, bulk steps, deletes and new attachments collect in one **draft**. A strip above the table: "Draft: 3 steps · 42 transactions changed · nothing is saved yet", with Show changes, Discard…, Review… and Save ⌘S. Each step has its own Undo (5.27-5.29); ⌘Z undoes the last step.
- **Deletes wait in the draft**, struck through with "will be removed when you save" and a Keep button (S.2; CAP-TXN-DELETE amended). **No confirm at the delete** (INV-16; a constraint for Part B): a delete only marks rows in the draft, Keep reverses it, and nothing is written until Save, which has Undo; this replaces CAP-TXN-DELETE's "confirm with Cancel focused" (owner, 2026-12-03: "All recommended.", D1: deletes wait in the draft). Discard… and the review dialog keep the safe focus INV-16 asks for (below).
- Changed cells show the old value struck through over the new (3.20, 3.22), also for metadata and documents (3.23).
- **⌘S saves at once** when nothing needs a look: the toast reads "Saved 3 transactions. Undo" (or "Saved 42 transactions. 2 removed. Undo"). One ⌘S is **one change set with one Undo**, one entry in Activity.
- **The review dialog opens instead** only when the save would break a balance that matched the statement (a reconciled balance), add a new ledger error (a warning that can be saved anyway, ADR-0067), or touch transactions not on screen (for example "all 412 matching"). **"Not on screen"** (a constraint for Part B) means rows the draft changes that are not in the pages loaded so far, such as "Select all N matching" beyond what has been loaded; a row that is loaded but scrolled out of view counts as seen. The dialog is ChangeView in ProposalReview (shared-layer §6): net effect first, the grouped posting rows of the same grid, focus on the list so Enter saves nothing, the save button labelled "Save with N warnings ⌘↵" (board 5: "Save with 1 warning ⌘↵"), Esc cancels.
- **Review…** is always there to look first; **Show changes** stays.
- A failed save keeps the draft and says why.
- **Discard…** asks "Discard the draft? 3 steps and 42 changed transactions will be lost. Your ledger has not been changed." with focus on Cancel (S.3, INV-16). Leaving the page or closing the window with a draft asks the same (the unsaved guard, `useUnsavedGuard`).

**Bulk edit** (D1, D14; board 4): selecting rows shows the bulk bar (Autocategorize, Replace account, Tag, Link, Flag, Payee, Narration, Metadata, Delete…, Clear selection Esc). **"Select all N matching"** means the whole filter, not the loaded rows; the bar says "40 selected (12 not on screen)" (S.7). Bulk actions never change amounts or currencies. ⌘D fills the focused or selected cells from the cell above and ⌘V pastes a column; each is one draft step ("Fill account · 12 txns"). Autocategorize reports once, with counts and "Show skipped" (D19).

**Details panel** (D10 as amended; board 7): `o` opens or closes a panel docked beside the table, with no dimmed backdrop; it follows the focused row (↓ shows the next transaction's details). It holds the metadata editor (6.3-6.9; reserved and system keys protected) and the documents: "Attach file…", or drop a file on any row, which highlights the whole transaction and attaches it without opening anything. **A new attachment is pending until the change is saved** (S.10; CAP-DOC-TXN amended). Clicking a document opens **v0.3's simple preview dialog** (image or PDF, Download, ×; other types say "Use Download to open it."); Esc closes only the preview. Owner: "Do we need a preview of the documents? I would say no unless it's fairly simple to add in", then "yes to keeping v0.3's simple preview": the in-panel ‹ › document viewer of D10 is dropped.

**One account: running balance and balance checks** (D6; board 6): with exactly one account filtered and date order, the Balance column shows the account's balance after each posting, and the account's `balance` directives appear between the rows on their dates: "Balance check (start of day): 6,609.60 EUR = statement. Everything above is reconciled." or "Balance check fails: statement says 6,401.31 EUR, the ledger has 6,341.31 · off by −60.00 EUR · Find what is missing". Postings up to the last passing check carry the reconciled mark; `!` shows as pending (S.1). The footer then reads Opening, In, Out, Closing and the statement's difference.

**Import review mode** (D8; board 8): Import uses the same table, with its own column settings. A "Needs review · 12" chip (possible duplicates, low confidence, unbalanced); Enter on a duplicate opens the comparison under its row (the new line beside its matches and why they matched); `k` keeps the row and clears its mark (S.8), ⌫ removes it from the import, `n` goes to the next row to review. "Register 38 transactions ⌘S" follows the same save rule: at once with "Saved 38 transactions. Undo" unless something needs a look, then the review with one acknowledgement for all warnings. One import is one entry in Activity with one Undo.

**Show in Activity** (D13): `h` or the row's ⋯ menu opens the change that wrote the transaction (shared-layer §6, `useShowInActivity`).

**States** (board 9; visual-language §6):
- Empty: "No transactions match these filters. Clear a filter or choose a longer period." with "Clear filters".
- Loading: nothing for 300 ms, then pulsing rows (still if motion is reduced), "Still working…" after 2 s; the footer shows "Totals · computing…" on its own.
- A re-read failed: "Could not update the transactions. Showing what was read at 14:32." with Try again; the rows stay readable and the draft is kept.
- Unbalanced, said exactly (D17): the status icon's name and the details panel read "Unbalanced: off by 0.10 INR (tolerance 0.005)"; `u` goes to the next unbalanced transaction.

**Keyboard map** (INV-33; board 9). The table is one Tab stop; shortcut letters never fire while typing in a cell; every key has a visible button or a ⋯ menu item.

| Keys | Cell mode (this table) |
|---|---|
| ↑ ↓ | Move by posting (posting columns) or by transaction |
| ← → | Move between columns (no Alt; fixes 8.5) |
| Home End · ⌘↑ ⌘↓ | Row start or end · first or last row |
| Enter, F2, a character | Edit the cell; in a cell Enter saves and moves down, Tab saves and moves right, Esc cancels |
| Space · ⇧↑↓ | Select transactions · extend the selection |
| ⌘C · ⌘V · ⌘D | Copy rows as text for a spreadsheet · paste a column into the selection · fill down |
| / | Go to the filter bar |
| o · a · n | Details panel · add a posting · new transaction (in Import's review mode `n` is "next row needing review" instead, and a new transaction there is the Manual tab's or `⇧N`, so the two never collide) |
| u · h | Next unbalanced · Show in Activity |
| . or Shift+F10 | The row's ⋯ menu (also right-click) |
| ⌘⌫ | Mark for removal (in the draft) |
| ⌘S · ⌘Z | Save the draft · undo the last draft step |
| Esc | Clear the selection, close a popup |
| ? | All keys |

Row mode differs only in: Enter opens the row; ← → are unused; `R` = Looks right (Activity).

**Speed budget** (D5; acceptance checks of the slices, not hopes): the first 100 rows on screen in under 300 ms at 54k entries; scrolling stays smooth, virtualized by transaction block with measured row heights; a keystroke paints in under 16 ms and never waits on the server or redraws other rows (1.21); totals load separately; a newer filter cancels the older request; draft rows stay drawn through a refetch (1.19); a stale cursor restarts quietly at the same scroll position; the save's preview (about 5 s at 54k, ADR-0008) runs only on ⌘S or Review…, with progress shown.

### Finance meaning
- **Footer totals** (D7; shared-layer §5). A posting is one line of a transaction (one account, one amount). Example: a card payment of 100.00 split as Groceries +70.00 and Household +30.00, with the filter "Account: Groceries". The transaction is selected. The **headline is 70.00**, the Groceries line alone, because that is what the user asked about, and it equals the number a dashboard showed when the user clicked through to this table. The **per-root totals** add every line of the selected transactions: Expenses +100.00 (Groceries and Household) and Liabilities −100.00 (the card); for balanced transactions they add up to zero per currency. v0.3 showed only the per-root figures, and only for the loaded rows (7.10, 7.11). Both are summed exactly in `Decimal` per currency over the whole filter; oracle: Beancount's own sum (BQL `SUM` over the same filter on the corpus, INV-02).
- **Running balance** (D6): the account's balance after each posting, in date order. Example (board 6): a statement balance of 5,000.00 EUR on 2026-11-01, salary +3,200.00 gives 8,200.00, the bakery −38.00 gives 8,162.00, and so on. Computed on the server in `Decimal` (Full weight, money), oracle Beancount's balances.
- **Balance check** (a Beancount `balance` directive): the balance the statement says the account had at the start of that day. "= statement" means the ledger agrees; "off by −60.00 EUR" means the ledger has 60.00 less than the statement, so a transaction is missing or wrong. **Reconciled** marks every posting up to the last passing check.
- **Unbalanced** (D17): a transaction whose postings do not add up to zero within Beancount's tolerance; the status says by how much and the tolerance.
- **Net effect** in the review: the change per account and currency that the save makes (shared-layer §6, ChangeView).

### Out of scope, and open for Part B
- **Saved views (D18): later** (the orchestrator's recommendation, accepted with "All recommended."); no row yet.
- The phone card list (CAP-TXN-CARDS, cut); the in-panel ‹ › document viewer (dropped above).
- Where "Find what is missing" (board 6) leads: the reconciliation view's place in the app is lane A's, to be agreed with the owner in that view's design.
- For Part B: how the window's direct save calls preview and confirm (ADR-0038 amendment); the task-level operation that turns one draft into exactly one plan (shared-layer §2.5).

## Part B: how it is built
To be written with S4's brief (roadmap §1: S-U1, the shared DataTable and its two modes) and lane A's first UI slice; the technical review (`.claude/agents/tech-reviewer.md`) then reviews it. Nothing is decided here yet.

## Reviews

### UX and finance review (`.claude/agents/design-reviewer.md`, Part A)
2026-12-03, on `next` at 243e18d2 (S0215 landed; recorded after the fact from the commit time and the review's run time). Inputs: the inventory, the owner's v0.3 screenshots (not kept; their data is not quoted), visual-language.md, INVARIANTS.md, shared-layer.md §5-§6, ADR-0072, ADR-0073. The orchestrator lifted the ten-proposal cap, so the review has 19 proposals, ranked by value to the owner (D1 first).

| ID | What changes for the user | Cost | Owner's answer |
|---|---|---|---|
| D1 | Edits, bulk steps, deletes and attachments collect in one draft, saved as one change set with one Undo; "select all" = all matching | L | Yes; saving made direct (answer 2) |
| D2 | Cells are text until edited; a status column of icons replaces the Info column; table fills the window; drop "#"; currency inside the amount | M | Yes, amended: "#" kept, Narration and Currency own columns, grid variant B, ⋯ on the row |
| D3 | A cell grid: one Tab stop, plain ←/→, Enter or typing edits, letter shortcuts | M | Yes (cell mode) |
| D4 | One filter bar with chips, live after 150 ms, URL in step, server paging, Max Results gone | M | Yes |
| D5 | A speed budget at 54k entries as acceptance checks | S | Yes |
| D6 | Running balance and balance checks when one account is filtered | M | Yes |
| D7 | Footer totals exact for the whole filter; with an account filter, that account's postings only | S | Yes; `transactions.totals` defined in shared-layer §5 (S0218 fix round 1) |
| D8 | Import uses the same table in review mode; duplicates settled in the row | M | Yes |
| D9 | Cost and price under the amount, a posting editor; "auto" for a computed amount; one-character flag | M | Yes |
| D10 | Docked details panel that follows the focused row; documents stepped with ←/→ | M | Yes, amended: v0.3's simple preview dialog, no ‹ › viewer |
| D11 | A new-transaction row (beyond parity) | S | Yes |
| D12 | Column settings per table and workspace; server-side sorting | S | Yes |
| D13 | "Show in Activity" on each row | S | Yes |
| D14 | Fill down and paste a column, each one draft step (beyond parity) | S | Yes |
| D15 | Account lists by the transaction's date; new accounts only as suggestions | S | Yes |
| D16 | Tags and links as chips, with an error for a bare word | S | Yes |
| D17 | An unbalanced transaction says by how much and the tolerance | S | Yes |
| D18 | Saved views | S | Later |
| D19 | Silent outcomes made explicit | S | Yes |

The owner's answers, 2026-12-03, in session, verbatim, in order:
1. To D1-D19 and the reviewer's five questions as the orchestrator recommended them (one ⌘S = one change set; deletes in the draft; a compact toggle for this table and dropping "#"; live filters; the docked panel; D11 and D14 in; D18 later): "All recommended."
2. To direct save (⌘S applies at once; the review only for a broken reconciled balance, a new ledger error or rows not on screen): "Yes to the direct save with one comment. The same rule should also apply for an AI agent. I don't foresee myself reviewing every single edit proposed by an AI agent." (ADR-0038 amendment; ADR-0073 note; shared-layer §4.4.) To the band and bell then showing only agent changes that broke a reconciled balance: "Yes, this is okay."
3. To the mock-up's picks: "grid variant B, yes to keeping v0.3's simple preview, P1a, P2 and P3 own columns"
4. On "#", reversing D2's drop: "if the user is scrolling the table horizontally, they can use the number in the # column to quickly identify which row they need to look at"
5. To no ⋯ column, ⋯ on the focused or hovered row, `.`/Shift+F10/right-click: "Yes to the ⋯ menu."
6. To the whole design, on the mock-up's version 13: "Yes, you have my go-ahead on the table design."

This closes the Transactions vertical's one design pass (ADR-0072 decision 4).

### Technical review (`.claude/agents/tech-reviewer.md`, Part B)
Not yet: it reviews Part B when Part B is written.
