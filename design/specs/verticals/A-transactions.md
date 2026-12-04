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
- **Status:** B.1, the shared table and S4's other parts (roadmap §1 S4 = shared-layer §8 row 3, S-U1), written in S0219 (base 042d6844, revised on d706414b after S0218 landed), reviewed by the technical reviewer at bc44b73b and amended with every finding adopted (the Reviews section below; T1-T10, O1-O8); nothing in it is built yet. B.2, the Transactions page itself (the draft, the editors, saving, the details panel, import review mode, the running balance), is written with lane A's first UI slice.
- **Reads with:** shared-layer.md §5 (read conventions), §6 (the shared UI parts, D1-D10), §7.1 (ownership), §8 row 3; visual-language.md §5-§10, §15, §16; ADR-0018, ADR-0023, ADR-0035, ADR-0038 (amendment of 2026-12-03), ADR-0071; INV-06, INV-07, INV-12, INV-15, INV-18, INV-33; EP-23, EP-24, EP-30, EP-31.

### B.1 The shared table and the UI foundations (S4)

#### B.1.1 What S4 builds, and what waits

| Part | Built in S4 | Waits for |
|---|---|---|
| Workspace routes; Query leaves the sidebar | all (B.1.3) | nothing |
| Number family (D4) | `domain/money.ts`, `domain/format.ts`, the `Money` and `CivilDate` brands, MoneyText, MoneyCell, QuantityText, PriceText, PercentText, DateText (B.1.8) | MoneyInput and DateField (BL-0360, lane A's first form); the commodity → price-currency map for grouping a fund unit (a commodities read, not planned in S-Q); the compact form (lane B's KPI tiles) |
| DataTable (D7) | row mode; cell mode's navigation and edit lifecycle; blocks of posting rows; virtualization; sticky header and columns; resize; column menu, density, per-table settings; ⋯ menu; selection; ⌘C; sort headers; states; the gallery specimen (B.1.4-B.1.5) | the editors inside cells (lane A: the posting editor; DateField and MoneyInput, BL-0360); the draft and saving (lane A and S-U2) |
| FilterBar, `useFilters`, the period presets (D4) | all, against S-Q's input (B.1.6) | "Custom range…" (DateField, BL-0360) |
| The Transactions URL contract | `domain/transactionFilters.ts` (B.1.6) | S-Q's input names (SQ2, SQ6) |
| `useDrillLink`, the "From:" chip, focus return (D6) | all (B.1.7) | lane B's figures (B3) and lane A's page, its two users |
| TotalsFooter (D7) | the component (B.1.8) | S-Q's `transactions.totals` (SQ3) |
| AccountCombobox | over `catalog/accounts.ts` (B.1.9) | S-Q's `accounts.list` (SQ1); "New account…" (the accounts vertical, ADR-0035's pick); suggestions marked new (INV-15; the categorizer and the AI) |
| Direct save | nothing (B.1.10, fact 2) | S-U2's `useProposal` and lane A's draft |

#### B.1.2 Dependencies added (EP-24, IMP-0087)
Checked on 2026-12-03 in the npm registry; ages are days since publication.

| Package | Version | Published (age) | Licence | Why, and notes |
|---|---|---|---|---|
| `@tanstack/vue-table` | 9.3.1 | 2026-10-12 (52) | MIT | ADR-0035's TanStack Table v9; brings `@tanstack/table-core` 9.3.1 (MIT) and `@tanstack/store` `^0.11.2` (MIT; the 14-day rule resolves 0.11.2 of 2026-09-29 today, and 0.11.3 of 2026-11-22 from 2026-12-06; the lockfile records the one resolved). 9.x has been the stable line since 9.0.0 (2026-08-04). Replaces ARCHITECTURE.md §10's "candidate 9.2.8"; confirms shared-layer §10's version. |
| `@tanstack/vue-virtual` | 3.13.52 | 2026-11-03 (30) | MIT | **Already in the lockfile** as reka-ui 2.11.0's dependency (`^3.12.0`, with `@tanstack/virtual-core` 3.19.11, MIT), so the direct pin adds no code. 3.13.53 (2026-11-22) is not yet 14 days old. |
| `temporal-polyfill` | 1.0.8 | 2026-11-04 (29) | MIT | ADR-0023's `Temporal.PlainDate` for the period presets and `today(tz, clock)` (INV-07); the newest version 14 days old, replacing ARCHITECTURE.md §10's candidate 1.0.5. Brings `temporal-spec` 1.0.1 (Apache-2.0: the licence check passes it as "pending legal advice", as it does `class-variance-authority`) and `temporal-utils` 1.0.4 (MIT). Added by S0226 only. |

- **Vendored, no new package:** the shadcn-vue 2.9.0 registry items `dropdown-menu` (the ⋯ menu and the column menu) and `combobox` (AccountCombobox), copied as `components/ui/PATCHES.md` says (both exist at the tag; checked).
- **Not added:** `decimal.js` (BL-0226 pins it "when first used" for computing; S4 formats decimal strings and computes nothing); `zod` (stored settings and URL values are parsed by hand at the edge, EP-06).

#### B.1.3 Data and routes

**Workspace routes** (ADR-0018; BL-0102's routing part; CAP-UI-NAV, CAP-UI-ROUTER):
- `app/router.ts` serves `/w/:ws/<page>` for the seven pages and Settings, at today's paths under the prefix (`/w/:ws/dashboard`, `/w/:ws/transactions`, …). A feature exports its `routes` from `features/<x>/index.ts` and `router.ts` concatenates them, one line each (shared-layer §6); a page with no feature yet stays the empty page template. `:ws` must parse as a `WorkspaceKey`, else the path counts as having none.
- **The open workspace is the shell's** (the boot's or the switch's answer, `AppShell`'s `ready.key`), provided to pages by `provideOpenWorkspace` (app/). The route's `:ws` names what a page reads (ADR-0018: "the key comes from the route and flows into the query key and the API call together"); a page renders only when the two agree.
- **A path without a workspace** (`/`, `/transactions?search=…`, a v0.3-style link) renders `Rehome`, which, once the shell is ready, replaces it with `/w/<open>/<page>`, the query kept; `/`, an unknown page and the cut `/analyze` go to Dashboards. It is a replace, so Back never returns to it.
- **A path naming another workspace** (`/w/A/…` while B is open: a tab left behind by a switch elsewhere, a bookmark, later an agent's change link) shows the **workspace card**, never B's data under A's address: "This page belongs to the workspace “A”, which is not open." with **Open A** (the switcher's own press: the unsaved-edits question first, then `sw.open(A)`, and the page opens after the switch) and **Go to <page> in B**. An unregistered key: "This link names a workspace that is not on this computer." with Go to <page> in B only. Names come from `useWorkspaces` (S0196). Focus goes to the card's heading. No automatic switch from a link: a switch closes the current workspace, so the user presses for it.
- **After a switch** opens B, the shell replaces the URL with `/w/B/<same page>` without its query (A's filters name A's accounts).
- **Query leaves the sidebar** (visual-language §5; owner, 2026-12-03): `pages.ts` drops `query`, so the sidebar, page search and the `?` list follow; ⌘7 stays unbound until S-U2's Activity; `/analyze` rehomes to Dashboards.
- **The unsaved guard asks on a workspace change too** (technical review T1): `router.ts`'s one guard asks `confirmLeaveAll()` when `to.name !== from.name` **or** `to.params.ws !== from.params.ws` (a same-page move from `/w/A/transactions` to `/w/B/transactions`, Back or Forward across a switch included). Today's guard compares the route name only, and every page shares one component, so without this a dirty page would be replaced silently.
- **The RouterView is keyed by the open workspace** (`<RouterView :key="ready.key">` in `AppShell.vue`), so no page instance outlives the workspace it was mounted for.
- **Order when a switch ends** (T1; overflow O7): the switch's press already asked the unsaved question and its screen unmounted the page. When B is open, the shell (1) sets the open key, (2) replaces the URL with `/w/B/<same page>` while the main region draws nothing (a `rehoming` state, so the workspace card never flashes), (3) renders the RouterView once the replace has settled, (4) then moves focus as today (the workspace button after Stay, else the page heading). The workspace card focuses its own heading on mount only when focus is on the body or the main region, so the shell's hand-off is never overridden.
- Unchanged: the window title, the focus check, ⌘R.

**What S4 needs from S-Q** (shared-layer §5 as S0218 left it; the backend track's S3). S4 builds against these shapes with fakes. SQ3 and SQ4 restate what §5 already decides; SQ1, SQ2 and SQ5 are requirements for S-Q's brief to confirm or amend:
- **SQ1 `accounts.list`** (AccountCombobox): every declared account (an `open` directive) with `name`, `account_kind` (the mirror's canonical kind, ADR-0024; S0231's name), `open_date`, `close_date | null`; implicit parents are not choices; by name; paged with `limit` up to 1000 (a ledger has hundreds of accounts), and the combobox reads every page.
- **SQ2 `transactions.list`** pages by **transaction**, never by posting, so no transaction is split across pages (inventory 1.2): `Page[TransactionBlock]`, each `{id, date, flag, payee, narration, tags, links, postings: [{account, account_kind, amount, commodity, cost…, price…}], …}`, `total` = matching transactions. `id` is the mirror's `transaction_id`: stable for an unchanged entry, but an edit can change it (a hand-written entry's id is its content hash, `surface.toml`), hence B.1.5's focus rule. Each block also carries its `key_digest` (`entry_keys.digest`, the same digest protocol v3's `entries` carry), so a page can match a proposal's entries to its rows without the id (T8).
- **SQ3 `transactions.totals`** as §5 defines it: `{by_root: [{root, commodity, total}], account: [{commodity, total}] | null}` over the whole filter. `by_root` is every posting of the selected transactions per top-level account type and commodity, in the backend's order (the frontend never lists root names: ADR-0024, EP-23's lint); `account`, present only when an account is filtered, is that account's postings alone (the drill-down headline, equal to the clicked figure). S4 also asks for the footer's counts (`transactions`, `unbalanced`) in the same answer, unless lane A takes them from elsewhere.
- **SQ4 What the filters select**, as §5 decides: every filter selects whole transactions (the amount filter by any posting's absolute amount, inventory 7.18), and a result row keeps all its postings. The rows, `by_root` and the counts follow from that; only `account` sums a subset of postings.
- **SQ5 Sorting** by `date`, `amount` or `payee` with a `direction`, on the server over the whole filter (D12), keyset with the stable id. The `amount` key of a transaction is the largest absolute units amount among its postings that satisfy the posting filters (all its postings when there are none), compared as numbers whatever the commodity (stated limit: 100 USD and 100 INR sort together).
- **SQ6 The filter inputs and what each selects** (technical review T7). Every filter selects whole transactions (§5) and the filters combine with AND. v0.3's posting filters (account contains, amount, currency, account type) are tested **on one posting together**: a transaction matches when one of its postings satisfies all of them (v0.3's `transaction_id IN (SELECT … FROM postings WHERE <all posting filters>)`). Text matches ignore case and match anywhere, with `%` and `_` taken literally (bound parameters, `LIKE … ESCAPE`).

  | Op input | URL name | Selects a transaction when |
  |---|---|---|
  | `date_from`, `date_to` (CivilDate, inclusive) | `dateFrom`, `dateTo` (`year`, `quarter` are URL-only: the frontend turns them into these dates) | its date is in the range |
  | `text` | `search` | its payee, narration, a posting's memo (the `memo`, else `ofx_memo`, metadata; inventory 7.33) or any transaction or posting metadata value contains the text |
  | `payee_contains`, `narration_contains`, `tags_contain`, `links_contain` (v0.3's; B.1.16) | `payeeContains`, `narrationContains`, `tagsContain`, `linksContain` | that field contains the text; for tags and links, one of them contains it (the orchestrator's ruling under ADR-0072, shared-layer §5: v0.3 searched their joined text) |
  | `tag`, `link` | `tag`, `link` | it carries that exact tag or link |
  | `flag` | `flag` | its flag is exactly that character |
  | `account`, `account_match: exact \| subtree` | `account`, `accountMatch` | a posting's account is that account (or below it) |
  | `account_contains` (v0.3's; B.1.16) | `accountContains` | a posting's account contains the text |
  | `account_kind` | `accountType` | a posting's account has that canonical kind (the mirror's `account_kind`, ADR-0024; shared-layer §5) |
  | `currency` | `currency` | a posting's units commodity is exactly that (not a cost or price commodity) |
  | `amount_min`, `amount_max` | `amountGreaterThan`, `amountLessThan` | a posting's absolute units amount is above `amount_min` and below `amount_max` (strict, as v0.3's 7.18) |
  | `docs: with \| without \| at_least \| at_most`, `docs_count` | `docs`, `docsCount` | its document count matches |
  | `meta_key`, `meta_value` | `meta` (`key=value`) | it, or a posting, has that key with that value |
  | `unbalanced: true` | `unbalanced` | Beancount reports it as not balancing |

  **Where "unbalanced" comes from:** Beancount's own balance check, as the engine runs it (its error for the entry, with the residual and the tolerance; EP-03, and EP-23's home for the balance check is the engine's `ledger.grammar`); the mirror marks the transaction, and neither the sidecar's reads nor the frontend recompute it. The list's block carries `unbalanced: {commodity, residual, tolerance}[] | null` (Part A's "off by 0.10 INR (tolerance 0.005)", D17). If the mirror cannot mark it in S-Q, the `unbalanced` input and field move to lane A's first Transactions slice and the footer shows no unbalanced count until then.
- **SQ7 Paging both ways and a stale restart** (T5, T9): each page carries `prev_cursor` as well as `next_cursor` (keyset backwards is the same comparison reversed), and `CURSOR_STALE`'s details carry a `restart_cursor` at the same keys in the current generation. The list and the totals answer in one generation each, named by the envelope's `ledger_version`.
- **Amounts on the wire** (overflow O1): every `Money` is plain notation (`format(d, "f")`, ADR-0038's S7 amendment: no exponent, no grouping); the frontend's decoder refuses anything else (`CLIENT_DECODE`).

**The paging adapter** `api/pages.ts`: `useCursorPages(op, input)` over Vue Query's infinite query, the key from the op's input (generated keys):
- **Bounded** (INV-10; T5): `maxPages` = `CacheBounds.maxListPages` (a new setting beside `gcTimeMs` and `maxQueries`, desktop default 10 pages = 1,000 transactions), with `getPreviousPageParam` from `prev_cursor` (SQ7), so scrolling far down drops the first pages and scrolling back reads them again. DataTable keeps the scroll position when pages leave or return at the top (it shifts the offset by the measured height of the blocks removed or added above, B.1.4). An invalidation refetches the kept pages only: at most `maxListPages` reads, each retried at most once through its `restart_cursor` when it answers `CURSOR_STALE`.
- **Errors** (T9): the list and the totals queries declare `meta: { errors: 'state' }`, so their errors never also go to the toasts. `CURSOR_STALE` is handled inside the query function (it reads again from `restart_cursor`, and blocks seen twice are dropped by id), so it never reaches the error path or QueryState: D5's quiet restart at the same place. A failed **next or previous page** (`isFetchNextPageError` / `isFetchPreviousPageError`) shows only the line at that end of the table, "Could not load more." with Try again; it is not the stale strip, and the loaded rows stay. A failed first page or a failed refetch of what is shown is QueryState's, as today. `CURSOR_MISMATCH` is a bug and goes to the error path.
- The old pages stay while a new filter loads (`placeholderData`, so "Updating…" shows over the old rows), and the signal is passed, so a newer filter aborts the older read.
- **One generation, one count** (overflow O6): "Showing X of Y" and the footer's "N transactions" both take Y from the list's `total`; the totals answer gives the sums and the unbalanced count. The footer shows its sums only when the totals' `ledger_version` equals the list's, and "Totals · computing…" otherwise.

#### B.1.4 DataTable: structure

**Files**, in `components/app/table/`. `components/app` may import only `components/ui`, `catalog` and `domain` (`eslint.boundaries.js`), so the clipboard, browser storage and the `?` list arrive through ports the app provides, as `diagnostics.ts` does today.
- `DataTable.vue`: the one table component, markup only (INV-12).
- **As built (S0223):** the app's port is `tablePort.ts` (`provideTablePort`: the clipboard and the command key), not a clipboard-only port; the virtualizer leaves room for the sticky header with `paddingStart` and `scrollPaddingStart` (the header's measured height), not `scrollMargin`; the dev and test freeze of O3 is deep (every nested object of a block). TanStack Table holds the column model only (`useColumnModel.ts`: visibility, sizing, start pinning; its `data` stays empty), B.1.15's fallback taken from the start, since selection is the table's own pure module (`selection.ts`, bound to its read) and sorting is the server's. "A keystroke redraws no other block" is a component per block (`DataTableBlock.vue`, redrawn only when its props change) rather than `v-memo`; the column layout keeps its array while nothing in it changes, and the virtualizer's instance is read once outside the blocks' render, else every drawn block would redraw on each key (P3's test found it). The block holding the Tab stop (the active one, else the first) is the one always drawn, so scrolling never removes the table's Tab stop.
- `useDataTable.ts` (as designed): TanStack Table v9, `useTable({features, columns, data})` with `columnVisibilityFeature`, `columnOrderingFeature`, `columnSizingFeature`, `columnResizingFeature`, `columnPinningFeature`, `rowSelectionFeature` and `rowSortingFeature` with manual sorting (the server sorts; the feature holds `aria-sort`); no client filtering or pagination.
- `columns.ts`: `TableColumn<B, L>` = `id`, `header`, `scope: 'block' | 'line'`, `width {initial, min}`, `align`, `pinned` (sticky left), `hideable`, `sortKey?`, `cell` (a component), `copyText(block, line)`, `editor?` (cell mode).
- `blocks.ts`: `TableBlock<B, L> = {id, block, lines, group?}`; a read-only table's block has one line. TanStack's row is the block (`getRowId: b => b.id`).
- `gridKeys.ts`: **pure** `gridKey(state, key, geometry, mode) → {state, effect}` for the whole key map (B.1.5).
- `useGridFocus.ts`, `useBlockVirtualizer.ts`, `tableSettings.ts` (pure parse and write) with `useTableSettings`, `RowMenu.vue`, `ColumnMenu.vue`, `useKeyGroup.ts`; `TotalsFooter.vue` (B.1.8).

**Options** (one object per table): `tableId`, `label` (the accessible name), `mode: 'row' | 'cell'`, `columns`, `blocks`, `total: number | null` ("Showing X of Y"), `state` (`useQueryState`), `hasMore`, `loadMore()`, `sort` and `onSort`, `selection` (`{ids}` or `{all: true, except}`), `rowMenu(block)`, `keys` (the page's keys), `onOpen(block)` (row mode's Enter), `onCommit(edit)` (cell mode), `remapFocus?(oldId)`, `densityToggle` (the transaction grid only, visual-language §10), `gridLines: 'rows' | 'ledger'` (grid variant B on the transaction grid only, §7).

**Markup:** a scroll container (`role="region"` named by the label; `overflow: auto` both ways, inside the card; the page header, filter row and footer stay outside it, so the table fills the window under a sticky header, Part A) holding one `<table role="grid">` with `table-layout: fixed`, `border-collapse: separate` (sticky cells keep their borders), a `<colgroup>` of the visible widths, a sticky `<thead>`, and **one `<tbody role="rowgroup">` per block** (inventory 1.1-1.2): one `<tr>` per line; the block's own cells sit on its first line with `rowspan` and `aria-rowspan` = its lines; a group label (ChangeView's Added / Changed / Removed) is a `<tbody>` with one `<th scope="rowgroup" colspan>`, never a focus stop (shared-layer §6). ARIA: `aria-rowcount="-1"` (rows are paged, and Y counts transactions, not lines), `aria-rowindex` from each line's place among the loaded lines, `aria-colcount` and `aria-colindex` over the visible columns, `aria-selected` on a selected block's lines, `aria-multiselectable` when selection is on, `aria-sort` on the sorted header.

**Geometry goes through the CSSOM only** (Vue's `:style`): spacer heights, widths, sticky offsets. The CSP refuses a `style` attribute in markup and any `<style>` element (`scripts/tests/test_shell_config.py`); a CSSOM write is neither (as vue-sonner's per-toast styles, S0198).

**Virtualization by transaction block, with measured heights** (D5; inventory 1.17-1.19):
- `useVirtualizer` over the blocks: `estimateSize(i)` = lines × the density's row height + the block's border; every `<tbody>` measured (`measureElement`: wrapped text and a cost line under an amount change heights); `getItemKey` = the block id; `overscan` 6 blocks (v0.3's 6, 1.18); `scrollMargin` = the header's height.
- **Always virtualized:** v0.3 drew everything below 100 transactions (1.20); one path is kept (EP-30).
- **The active block and the block being edited are always drawn** (a `rangeExtractor` adds their indexes), so scrolling never unmounts focus, an open editor or an open menu (1.19). This removes the "focused element removed by scrolling" case instead of recovering from it (EP-30). Drawn items go in index order, with a spacer `<tbody>` (one `<tr>` of the gap's height) before, between and after them. Spacers are `role="presentation"` and `aria-hidden="true"` and take no `aria-rowindex` (overflow O5).
- **Paging:** when the last drawn index is within the overscan of the end, `hasMore` holds and no page is loading, `loadMore()`. A failed next page adds one line at the end, "Could not load more." with Try again; the loaded rows stay.
- **A keystroke redraws no other block** (1.21, D5): each block renders under `v-memo` on (the block object, its selected state, the active cell if it is in the block, the editing cell if it is in the block, the visible-columns version, the density). Vue Query's structural sharing keeps an unchanged entry's object across a refetch. **The input contract** (overflow O3): a page never changes a block in place; a changed row is a new block object. Development and test builds freeze every block they are given (`Object.freeze`), so a mutation throws instead of leaving a stale row on screen.

**Sticky header and left columns** (1.8-1.9): the `<thead>` is `position: sticky; top: 0`; pinned columns (checkbox, Status and # on the transaction grid) are `position: sticky; left: <the pinned widths before it>`, recomputed when a width changes, on the card's background so scrolled cells pass under them, in both themes (tokens only).

**Resize** (1.11-1.13): a grip on each resizable header's right edge, dragged with pointer events and pointer capture (EP-31: pen and touch too); the width follows live, never below its minimum (1.12), and is stored when the drag ends. **From the keyboard:** in the column menu, ⌥← and ⌥→ narrow or widen the focused column by 16 px (the sidebar edge's step), read out as "Payee, 150 pixels". The grip is not a Tab stop (the table is one Tab stop). Board 2 shows only the drag; the keyboard path is a small addition inside the approved design (ADR-0071 point 2) that INV-33 requires.

**Column menu** (board 2; inventory 2.17-2.24, S.6): a "Columns" button in the table's toolbar opens a menu: each hideable column with its check (↑/↓ move, Space shows or hides, ⌥↑/⌥↓ reorder, ⌥←/⌥→ width), columns that are always shown marked "always", the density control when `densityToggle` is on, and "Reset this table".

**Per-table settings in scoped storage** (S.6, D12): `{v: 1, order, hidden, widths, density}` under `ft/v1/ws/<workspace key>/table/<tableId>` (ARCHITECTURE.md §3.1's `ft/v1/app|ws/…`), one key per table per workspace, through a storage port the app provides. Read through a parser (EP-06): an unknown column id is dropped; a missing one takes its default place and visibility; a width below its column's minimum is raised to it; a value that is not JSON or not version 1 reads as the defaults. Written when a setting changes (a drag's end, a menu press); "Reset this table" removes the key and shows "Table settings reset." with Undo, which writes the previous value back (overflow O8). **The bytes it protects** (O2): only that one browser-storage key; never a ledger, config or app-folder byte. Missing or refused storage leaves the defaults and says nothing (as `platform/storage.ts` does today). Stated limits: the keys of a forgotten workspace stay in browser storage (a few hundred bytes each); two tabs on one table: the last write wins, and the other tab reads it at its next mount.

**Density** (visual-language §10): `density-compact` on the table's root redefines only the `--density-*` tokens (a new block in `app/theme.css` with the board's compact values); offered only with `densityToggle`.

**Row actions, the ⋯ menu** (owner: "Yes to the ⋯ menu."): no ⋯ column. A ⋯ `IconButton` ("Actions for <row>", `aria-haspopup="menu"`, not a Tab stop) is drawn at the right edge of the active block and of a hovered block (CSS `:hover`; never the only way in, EP-31). It opens one `RowMenu` (the vendored dropdown-menu) with the page's `rowMenu(block)` items, each with its key. `.` and Shift+F10 open it on the active block; a right-click (`contextmenu`) makes that block active and opens the same menu at its ⋯. Esc closes it, and focus returns to the cell (the opener is in the pinned block).

**Selection** (CAP-TXN-SELECT): by block. Space toggles the active block, Shift+↑/↓ extends from the anchor, the checkbox column toggles by pointer, Esc clears. `{all: true, except}` represents "Select all N matching" (S.7), which the page offers (lane A). **A selection is bound to the read it was made in** (technical review T2): it stores the op input it was taken under (the filters and the sort) with its ids or `{all, except}`. When the input changes, the selection is cleared and a polite status line says "Selection cleared: the filter changed." After a save that rewrites ids, the page maps the selected ids through `remapFocus`'s map (lane A, through the proposal's entries); an id it cannot map clears the whole selection with "Selection cleared after saving." Test: must-not-pass, a selection taken under one filter acted on under another.

**⌘C** copies the selected blocks, else the active block, as TSV (only blocks that are loaded; the rows are never read for a copy): a header line of the visible columns, then one line per posting with the block's own values repeated, so a spreadsheet gets whole rows; amounts as plain decimals (`-`, no grouping) so a spreadsheet reads numbers; tabs and line breaks inside text become spaces. Through a clipboard port the app provides (`platform/clipboard.ts`): "Copied 3 transactions." as an info toast. Under "Select all N matching" it copies the loaded selected blocks and says so: "Copied 100 of 4,213 selected transactions (only the loaded rows)." (technical review T3; test: must-not-pass, a count that claims the unloaded rows). A refused copy says "The system did not allow copying." as an error toast and claims nothing. **The bytes it protects** (O2): the system clipboard, written only on the user's ⌘C. **As built (S0223 round 1):** each column declares its `kind`, `text` or `number`; a text value that a spreadsheet would run as a formula (it starts with `=`, `+`, `-`, `@`, a tab or a carriage return) is written with a leading apostrophe, so it pastes as text, while number columns are written unchanged and a negative amount keeps its `-` (the orchestrator's ruling on verifier V2, under the untrusted-text stance, INV-09: an imported payee such as `=HYPERLINK(…)` never runs in the user's spreadsheet). Text the user selected in the table with the pointer survives the click, and ⌘C then copies that text, not the block (V1). **As built (S0233):** selected ids that leave the loaded rows under the same read stay selected (inventory 5.4; the Bulk board's "12 not on screen"; the S0223 verifier's Q1), so the toast names them for `{ids}` too: "Copied 28 of 40 selected transactions (only the loaded rows).".

**States** (S0203): DataTable sits in `QueryState` (header kept, skeleton rows, the empty slot, the stale strip, ErrorState); "Updating…" and the bar while a new filter loads over the old rows; "Showing X of Y" (or "Showing X" when `total` is null) in the toolbar slot. **As built (S0233):** QueryState's `table` mode draws the stale strip and ErrorState and, in every other state, its `#table` slot; the DataTable takes the same view (`state`) and draws, in its own card under its sticky header, five skeleton rows with a hidden "Loading <noun>…" and "Still working…" after the delay, the page's `#empty` slot as one row across the columns, and the bar while the rows are read again; "Showing" only with data. `readKey` is required on every DataTable (the S0223 verifier's Q2; a type error without it).

**As built (S0233), the ⋯ menu, the header checkbox and the page's keys:** the ⋯ sits in a zero-wide last column (header "Actions" for screen readers) that is sticky at the region's right edge, so it is drawn over the row's visible right edge whatever the horizontal scroll, and no width is added; it shows on the active or focused block and on hover. One `RowMenu` per table on the vendored dropdown menu (only its root, item and shortcut parts are copied), drawn in the popup layer, placed at the block's ⋯ through Reka's `reference`; opened by a key its first item takes focus, by the pointer the menu itself (Reka's menu); Esc or a choice gives focus back to the row's cell (a press outside leaves focus where it went); the ⋯ opens it through the block (`openMenu`), a right-click through `contextmenu`. The header checkbox (selectable tables) is a `role="checkbox"` button, `aria-checked` true, false or mixed, not a Tab stop; a press selects every loaded block, or clears the selection when every loaded block is selected; **⌘A** is its key. The page's keys (`keys`) and the table's own appear in the `?` list as "This table" through the key registry (`components/app/keyGroups.ts`), which the app provides with the shell's groups and chords (`app/shell/shellKeys.ts`); a page key equal to a table key or a shell chord throws in development and tests (O4) and is left out with a console error in a shipped build.

#### B.1.5 Keyboard and focus (INV-33; D7; Part A's keyboard map)
**One Tab stop, roving tabindex:** exactly one element of the grid has `tabindex="0"` (the active cell in cell mode, the active line's first cell in row mode, or the active header cell) and holds real DOM focus, so screen readers follow it. **In row mode the focused row is marked across the whole row** (owner, 2026-12-04, asked by the orchestrator: "Mark the whole row"): a 2 px line in the focus ring's colour (`ring` at 55%) around all the block's posting lines, distinct from the selected tint and held to 3:1 on a card and on the selected tint; the focused cell draws no ring of its own. `aria-activedescendant` (focus kept on the container) is not used: VoiceOver's grid support for it is weaker, and the pinned block removes the reason for it.

| Keys | Row mode | Cell mode |
|---|---|---|
| ↑ ↓ | previous or next block | by line in line columns, by block in block columns (8.2-8.3); from a block column into a line column, the first line (8.6) |
| ← → | not used | previous or next visible column (no Alt; fixes 8.5) |
| Home End | first or last loaded row | first or last column of the row |
| ⌘↑ ⌘↓ (Ctrl+ off Apple) | first or last loaded row | first or last loaded row |
| PageUp PageDown | one screen up or down | same |
| ↑ on the first row | the header row (sortable headers; Enter sorts, again reverses) | same |
| Enter | open the row (`onOpen`) | edit the cell, if editable |
| F2, a typed character | not used | edit the cell (a character replaces its text) |
| In an editor | | Enter: keep and move down; Tab: keep and move right; Shift+Tab: keep and move left; Esc: cancel, focus back on the cell |
| Space · Shift+↑/↓ · ⌘A | select · extend · select every loaded row (S0233, the header checkbox's key) | same |
| ⌘C | copy as TSV | same |
| / | the filter bar's text field | same |
| . · Shift+F10 | the ⋯ menu | same |
| Esc | close a popup, else clear the selection | same |
| The page's keys: letters (o a n u h k R …) and the draft's ⌘V ⌘D ⌘⌫ ⌘S ⌘Z | to the page, with the active cell and the selection | same |

- Row mode's Home and End go to the first and last row (shared-layer §6's row-mode map), since ← → are unused there: one more difference than Part A's "Enter, ← → and R" (agent; recorded in S0219's journal).
- **Letters never fire while typing** in an editor or any field (`isTypingTarget`, the shell's own function, moved to components/app so both use one). The table handles its keys on the grid and marks them handled; the shell's one window listener skips a handled key (`defaultPrevented`), so ⌘1-⌘8, ⌘K, ⌘O, ⌘R and `?` still work from the table and no table key reaches the shell. Esc is marked handled only when the table used it. A key during IME composition is ignored.
- **The page's keys** are declared by the page (`keys: [{key, label, run}]`). In development and tests DataTable refuses a page key that is one of its own **or one of the shell's** (overflow O4): the app registers the shell's chords (`keymap.ts`'s `CHORDS`, `?`, ⌥T) in the same `useKeyGroup` registry at start, so the check sees both. `useKeyGroup` adds the table's and the page's keys to the `?` list as a group "This table" while the table is mounted (ShortcutsDialog reads a registry instead of today's fixed list).
- **Focus is restored by row id** (shared-layer §6): the active position is `{blockId, line, columnId}`, never an index or an element.
  - A refetch, a sort, a new page: the same block id keeps the active cell. A block the new data no longer has: the block now at the old index, else the last one (the neighbour rule, as the notice band's, S0207); if focus was in the table, it moves there. The table finds the removal from the data, not from `focusout`: WebKit fires no `focusout` when the focused element is removed (S0198 F1).
  - A save that rewrites ids: the page passes `remapFocus(oldId)` (lane A maps through the proposal's entries); `null` falls back to the neighbour rule.
  - A menu or dialog opened from the table returns focus to its opener, which is in the pinned block; if that block went meanwhile, the table's close handler focuses the active cell.
  - A stale cursor's restart (B.1.3, SQ7) reads the kept pages again from their `restart_cursor`s, so the scroll offset and the active id stay; if the active id is no longer in them, the neighbour rule applies.
  - A background refetch while focus is elsewhere moves no focus.
- Moving by keyboard to a block not drawn scrolls it into view first (8.10), then focuses it.
- **Pointer and touch:** a click or tap makes a cell (cell mode) or a line (row mode) active; a double click edits in cell mode; `click` and `pointer*` events only (EP-31).

#### B.1.6 FilterBar and `useFilters` (D4; CAP-TXN-QUERY, CAP-TXN-DEEPLINK, CAP-UI-DATE-PRESETS)
- **`domain/filters.ts`**: a `FilterSchema` is a closed list of fields, each with its URL name, its kind (text, period, account, choice, amount range, tag, link, metadata key = value, documents), a pure `parse(raw) → value | invalid`, `format(value) → raw`, and its chip's words.
- **`domain/transactionFilters.ts`**: the Transactions page's schema and **the one home of the Transactions URL contract** (CAP-TXN-QUERY: "the URL parameter names stay as a public contract for recipe links"). Lane A's page and every drill-down link (lane B) build on it, so a link and the page never disagree. It keeps v0.3's names (7.30: `dateFrom`, `dateTo`, `search`, `currency`, `flag`, `accountType`, `amountGreaterThan`, `amountLessThan`, …) for what v0.3 had, adds names for what v0.4 adds (`account` with `accountMatch`, `tag`, `link`, `meta`, `docs`, `sort`, `dir`, `from`), and serves v0.3's contains-filters with v0.3's meaning (B.1.16). `search` keeps its name with v0.4's wider match (payee, narration, memo and metadata values, D4).
- **`useFilters(schema)`** (components/app) reads `route.query` into typed values; a value that does not parse is left out, and one info toast says so: "This link had a filter the page could not read: dateFrom. It was left out." (D19). It gives `values`, `input` (the op's flat input, which is the query key, so a new filter starts a new read and Vue Query aborts the older one), `set`, `clear` and `chips`. Writing: a settled change becomes a history entry after a 150 ms pause (`router.push`), so Back and Forward step through filters (Part A); while the text field keeps focus, further typing replaces that entry (`router.replace`), so one search is one Back step. Parameters the schema does not know are kept. A query change on the same page remounts nothing and asks nothing (`router.ts`).
- **`FilterBar.vue`**: the period control (segments All, Year, This month, Last 90 days, and More with Last month, Last quarter, Last year, Last 30 days, Last N days; the range in helper text, visual-language §8), the text field (`/` focuses it), the account field (AccountCombobox: the account and its sub-accounts), chips with ×, "+ Filter" (a menu of the schema's other fields). Presets are civil dates from `domain/dates.ts`, `today(tz, clock)` (INV-07; Temporal through temporal-polyfill; the time zone from a platform port reading the system's, as there is no time-zone setting). "Custom range…" waits for DateField (BL-0360).
- **Keyboard:** the bar's controls are ordinary Tab stops before the table; Enter in the text field moves focus to the table's first row; "Clear filters" moves focus to the text field (visual-language §15).

#### B.1.7 `useDrillLink`, the chip, focus return (D6)
- **`useDrillLink(filters, from)`** (components/app) turns a figure into a link to `/w/<ws>/transactions?<filters>&from=<label>` through `transactionFilters`, `ws` from the current route. It renders as `<a href tabindex="0">` (WebKit leaves links out of the Tab order otherwise, visual-language §15) with the neutral balance-link look (§7).
- **Before it navigates** it records the figure's element id in the current history entry (`history.replaceState({...history.state, ftReturnFocus: id})`, vue-router's own keys kept; **the bytes it protects** (O2): that one key of that history entry, nothing else). **Back** lands on the source page, which focuses that element once its data has loaded (`useReturnFocus()`), else its heading. The figure's id is stable by construction (`drill-<widget id>-<row key>`); that is the page's job.
- **The chip** "From: <label> ×" stands before the filters; `from` is a URL parameter, so a reload keeps it, and it is drawn as text (a recipe's title is user content). × removes only the chip; the filters stay.
- The target's footer equals the clicked figure when both come from the same filter (shared-layer §9's risk row; lane B's test).

#### B.1.8 The number family and TotalsFooter (D4; ADR-0023; CAP-UI-MONEY-FORMAT, L3-08)
- **`domain/money.ts`**: the `Money` brand, a decimal string the edge checked (`-?digits[.digits]`, the wire's plain notation; BL-0226), and `CivilDate` (`YYYY-MM-DD`), added to `BRANDS` and the generator's `x-ft-type` map with their first fields (S-Q's).
- **`domain/format.ts`**, the frontend's one amount formatter (`@concept` home, EP-23 and BL-0250), **one wrapper over `Intl.NumberFormat`** as ADR-0023 says (technical review T10): the integer part is formatted by `Intl.NumberFormat('en-IN')` (lakh: INR, NPR, PKR, BDT, LKR, `12,34,56,789`) or `Intl.NumberFormat('en-US')` (thousands), each made once, over `BigInt(integerPart)`, which is exact for any length (no float, INV-06); the digits after the decimal mark are appended as written (the written scale; derived numbers arrive quantized from the server, ADR-0023); both locales write `,` and `.`, which ADR-0023's amendment fixes; the real minus sign U+2212 replaces `-`; a value whose digits are all zero is drawn without a sign. `groupingFor(commodity, priceCurrency?)`: one of the five, or a commodity priced in one of them, is grouped by lakh; anything else by thousands. **The gap** (a dated note on ADR-0023 and **BL-0382**): until a commodities read exists, a fund unit priced in INR is grouped by thousands, and the reporting-currency fallback is not applied.
  - **Tests:** hand-checked fixtures (every lakh and thousands boundary, 30 digits, 8 decimals, zero, minus zero) and properties (the digits and the fraction are kept exactly; the separators sit where the grouping rule puts them); must-not-pass: a float, an already grouped string, an exponent.
- **Components** (`components/app/`): `MoneyText` (amount and commodity; green for positive, red for negative with the real minus sign, v0.3's colours: owner, "Keep v0.3 colours"; the sign is in the text too, WCAG 1.4.1), `MoneyCell` (right-aligned, tabular, no wrap, one line per currency), `QuantityText` (units, grouped like their price currency, no colour), `PriceText` (a per-unit price, no colour), `PercentText` (a decimal string the server computed, in percent units; it reuses the plain-decimal `Money` grammar and brand until the first server percent field brings its own brand), `DateText` (ISO as written). Two new tokens, `amount-positive` and `amount-negative`, with their contrast pairs in `theme.test.ts` in both modes. As built (S0222): v0.3's green-700 and red-700 (dark: green-400, red-400) pass 4.5:1 on the page, a card and a popover; green-700 is 4.44:1 on `muted` and `accent` (#eff1f5), so a hovered or selected row (S0223) takes a lighter tint or adds its own pair. **S0223:** a selected row takes the Bulk board's tint, the token `row-selected` (#f6f7ff; dark #1e2240), with its pairs in `theme.test.ts`; a hovered row draws no tint (the mock-up draws none; hover shows only the ⋯ button, BL-0394).
- **`TotalsFooter.vue`**: under the table, outside its scroll container; takes the totals answer (SQ3) and its own read state: "Totals · computing…" while it loads, never holding back the rows. When an account is filtered, first the headline from `account`, labelled "<account> and sub-accounts, matching postings, whole filter:" ("<account>, matching postings, whole filter:" for an exact match; board 2); then `by_root`, one line per top-level account type in the server's order with one `MoneyText` per currency (board 1); then the count line ("2,906 transactions · 1 unbalanced"; the count's link that adds the unbalanced chip is lane A's). A failed totals read: "Could not read the totals." with Try again; the rows stay. It has no arithmetic: every number comes from the server.

#### B.1.9 AccountCombobox (L9-08, L9-09, CAP-UI-PICKERS; INV-15)
- Over `catalog/accounts.ts`: `useAccounts(ws)` reads every page of `accounts.list` in one query function (one cache entry) through `readQuery` with the generated ledger-scoped key (`['ws', ws, 'ledger', …]`, never hand-built, ARCHITECTURE §3), so it is read again when `app/ledgerVersions.ts` invalidates ledger data on a new version; there is no cache of the catalog's own (`catalog/` is what components/app may read, ADR-0035). The vendored shadcn-vue `combobox` on Reka's Combobox; its list virtualized with Reka's `ComboboxVirtualizer` (the same TanStack Virtual).
- **Existing accounts only** (INV-15, ADR-0035): typing filters by any part of the name, case ignored; typed text is never the value; with no match the list says "No account matches “xyz”." and Enter does nothing.
- `openOn?: CivilDate` (D15): only accounts open on that date, plus the value already held, marked "closed". A filter's combobox also lists closed accounts (old transactions).
- `subtree` (filter use): the chip reads "Account: Expenses (and sub-accounts)".
- Keys: ↓ or Alt+↓ opens, ↑/↓ move, Enter picks, Esc closes (in a cell it cancels the edit, B.1.5).

#### B.1.10 The two facts S0218 left for Part B
1. **Footer totals per top-level account** (board 1): settled by S0218's fix round 1 in shared-layer §5 (`by_root`, and `account` when an account is filtered); S-Q builds it at Full weight before S4's footer. B.1.8's TotalsFooter draws exactly that answer.
2. **How the window's direct save calls preview and confirm** (ADR-0038 amendment of 2026-12-03): **two calls, no new server mode.** The window calls the draft's propose operation (lane A's task-level op: one plan, shared-layer §2.5), reads the `Proposal`, and calls `changes.apply {plan_id, preview_hash, acknowledged_error_keys: []}` straight away when a pure `decideSave(proposal, draft)` (S-U2's `useProposal`) finds nothing to look at; otherwise ProposalReview opens on the same plan and saves only on its button, "Save with N warnings ⌘↵" (shared-layer §6). **What `decideSave` checks** (technical review T8):
   - `ack_required` is empty and `breaks_reconciled` is empty;
   - **"not on screen" is decided from the draft, at the time of each step:** every draft step records whether it reached beyond the loaded pages: a step made under `{all: true}`, or one that touched an id that was not loaded when the step was made. One such step opens the review. A new transaction is on screen (it is a row of the draft), so an add alone never opens it;
   - **a cross-check against the server's plan**, for changed and removed entries only (an added entry has no existing row): each `entries[].key_digest` of kind changed or removed is the `key_digest` of a block the draft holds (SQ2). One that is not means the plan touches a row the user never saw, and the review opens.

   Why two calls: the server cannot know what is on screen; one apply path keeps the trail, Undo and the stale-plan check the same for the window, the review and agents. ADR-0038's "may combine both" is read as this client-side sequence; its cost is one round trip, small beside the preview's (about 5 s at 54k, ADR-0008). A `PREVIEW_STALE` between the two calls (the ledger changed in the gap) opens the review with "The ledger changed since this preview. Preview again."; nothing is saved. **S4 builds none of it** (S-U2 and lane A); the window applies to a real ledger only after S-W2's promotion.

#### B.1.11 Neighbours, per mechanism (PROCESS.md §3 step 2, IMP-0100)
Headings: after an internal error / stale or racing / keyboard only. Focus paths are tested in Chromium and WebKit: `e2e/gallery/*.spec.ts` on the gallery specimens, `e2e/*.spec.ts` on the built app with the harness. **Where a test needs the shell** (technical review T6): the gallery's table and filter specimens are mounted inside a small shell harness (a memory router with `/w/:ws/…` routes, the shell's `useShortcuts` and ShortcutsDialog, the unsaved guard), so the router and shortcut contracts (⌘1 leaves the page, `?` shows "This table", `/` reaches the filter bar, a query change asks nothing) are tested there; the workspace routes and the card are tested on the built app only.

| Mechanism | (1) Ways in | (2) What it shares | (3) What stays silent | Tests |
|---|---|---|---|---|
| Workspace routes and the card | a link with no workspace; `/w/A` while B is open; an unregistered key; a malformed key; a switch that ends (B open), fails (A stays) or is under way; Back across a switch; a second tab that switched (this tab's next read answers `WORKSPACE_NOT_OPEN`, the shell then shows B, and the URL is replaced) | the unsaved guard (Open A asks first, as the switcher does), the switch's press and refusal path (S0195-S0196) reused unchanged, the window title, the focus check, `LoadErrorsNotice` keyed by the open key | no read is sent for A while B is open (the card renders instead of the page); a rehome shows nothing | `tests/unit/app/router.test.ts` (rehome, card, unknown, malformed; must-not-pass: a page rendered under another workspace's key; must-not-pass (T1): a same-page move from `/w/A/x` to `/w/B/x` with a dirty guard that does not ask); `e2e/workspaceRoutes.spec.ts` must-not-pass (T1): Back across a switch with a dirty guard asks "Discard unsaved changes?" with Cancel focused, and Cancel keeps the page; `e2e/workspaceRoutes.spec.ts` keyboard only (Open A with unsaved edits asks first, focus on the heading; Back across a switch shows the card); shell and switch specs updated |
| DataTable keys and focus | every key of B.1.5; click, tap, double click; a key while a page loads; a refetch, sort or filter while focused; the active block removed by data; a dialog or menu opened from a row and closed; Esc twice; IME composition; the page left with a menu open; two tables on one page (each its own Tab stop) | the shell's window listener (the `defaultPrevented` contract), the `?` list, the popup layer (menus inside `main` and inside a dialog: ChangeView), Vue Query refetch and abort, the toasts (⌥T from the table) | no letter while typing; no focus move when data changes while focus is elsewhere; no scroll jump on a refetch | `gridKeys.test.ts` (key × mode × position; must-not-pass: a letter in a field, ← → in row mode, a page key equal to a table key or a shell chord); `selection.test.ts` (must-not-pass, T2: a selection kept across a filter or sort change; an unmapped id after a save kept); `copy.test.ts` (must-not-pass, T3: "Copied 4,213" when 100 were loaded); `dataTable.test.ts` (restore by id, the neighbour rule, `remapFocus`, render counts); `e2e/gallery/table.spec.ts` keyboard only, both browsers (Tab in, every key, `.` opens the menu and Esc gives focus back, a refetch that removes the active row moves focus to the neighbour, `?` shows "This table", ⌘1 still leaves the page) |
| Virtualization and paging | scroll; keyboard to an undrawn block; window resize; density switch; a column hidden; wrapped text; 10,000 blocks; pages dropped at the top and read again (T5); an invalidation; a next-page failure; a stale cursor | the scroll container, ResizeObserver, the page's layout, Vue Query's cache bound (`CacheBounds`) and the error path | the active row does not jump when a measured height arrives or pages leave above; a next-page failure shows no toast and no stale strip; `CURSOR_STALE` shows nothing (T9) | P1-P4, P7, P9, P13, P14 below; `pages.test.ts` (must-not-pass, T9: a toast or the stale strip for a next-page failure; an error state for `CURSOR_STALE`) |
| Column settings | drag; keyboard width; menu toggles, reorder, density, reset; corrupt or refused storage; a switch (another key); a column added by a later release | the storage port and the key space `ft/v1/ws/…` (the theme and sidebar keys under `ft/v1/app/` untouched) | nothing is shown for corrupt or refused storage | `tableSettings.test.ts` (must-not-pass: a width below the minimum kept, an unknown id kept, version 2 read as 1); gallery e2e: keyboard width and Reset |
| `useFilters` and the URL | typing; a chip added or removed; a preset; Back and Forward; a typed or linked URL; an invalid value; a filter change while a page loads; the same page re-entered from the global search (CAP-TXN-DEEPLINK) | the router (no question on a query change), Vue Query keys, the URL contract with `useDrillLink` | no history entry per keystroke; no toast for a valid link | `filters.test.ts` round trips (must-not-pass: an invalid date accepted); `useFilters.test.ts` (push and replace, the 150 ms pause on a fake clock, the abort seen by a fake api, the toast once); `e2e/gallery/filters.spec.ts` keyboard only |
| `useDrillLink` and return focus | click; Enter; ⌘-click (a new tab: no return needed); Back; Forward then Back; a reload of the target; the source slow to load on return; the figure gone | `history.state` with vue-router (its keys kept), the router's scrolling | no focus move on a Back with no recorded id; no error when the element is gone (the heading instead) | unit: the state merge keeps vue-router's keys; e2e both browsers |
| Number family | positive, negative, zero, minus zero, 30 digits, 8 decimals, no decimals, every lakh and thousands boundary, long commodity names, several currencies in a cell | every screen with an amount (one formatter: the EP-23 marker and lint) | it never rescales and never rounds | the BigInt property test; must-not-pass: a float, an already grouped string, `1e5`; the concept-counter check |
| AccountCombobox | typing; no match; a closed account held; `openOn` changing; the list loading or failing; Esc in a cell; inside a dialog; 1,000 accounts | the catalog's cache (a new ledger version reads again), the popup layer | never a free-text value; never a new name | unit and gallery e2e, keyboard only, both browsers; must-not-pass: Enter with unmatched text gives no value |
| TotalsFooter | loading, failed, no matching postings, an account filter, several currencies | its own read, aborted with the filter | never a sum of the loaded rows (EP-23's sum shapes are refused by lint) | component tests; must-not-pass: rows loaded and totals pending shows "computing…", no number |
| Query out of the sidebar | ⌘7, `/analyze`, page search | `PAGES`, the `?` list | — | the shell's tests updated |

#### B.1.12 The two mechanism questions (IMP-0065), per mechanism

| Mechanism | Which real setup needs it; can a policy forbid the rest? | Two or more fix rounds before (journal IDs)? |
|---|---|---|
| Workspace routes and the card (two slices since the review, T4) | every page (ADR-0018) and the change links (D9). Policy: another workspace's URL is never served, a link never switches by itself, and a page never outlives its workspace (the keyed RouterView, T1) | yes, the family: the switch screens (S0195) and the switcher (S0196) had two rounds each; the card reuses their press and refusal path unchanged |
| DataTable keys and focus | every table, the owner's daily grid. Policy: one Tab stop; the pinned block removes focus loss by scrolling; the neighbour rule is the only restore; nothing is restored across a switch | **yes**: focus after its element is removed needed rounds in S0198 (F1, WebKit) and S0207 (F1, SQ2-1, SQ2-3; BL-0369). The policy is decided: the neighbour row (B.1.16) |
| Virtualization | the owner's ledger size (the 54k tier, ADR-0008). Policy: always virtualized; no second path below 100 rows | no (new) |
| Column settings | S.6. Policy: per table and workspace; the last write wins across tabs; no sync | no (the sidebar width, S0175, one round) |
| `useFilters` and the URL | CAP-TXN-DEEPLINK, recipe links. Policy: only the schema's parameters; an invalid one left out with one toast | no (new) |
| Return focus | D6. Policy: by element id on Back only; nothing on Forward or in a new tab | yes, the same focus family as above; the same rule (element gone: the heading); built with focus restore in one slice of its own (T4) |
| Number formatting | every amount. Policy: fixed separators, no locale (ADR-0023 amendment) | no (S0200's grouping wording took one docs fix) |
| AccountCombobox | INV-15. Policy: existing accounts only | yes: the popup layer (S0200) had two rounds; the combobox draws in it unchanged, and is a slice of its own (T4) |
| TotalsFooter | D7. Policy: server numbers only | no (new) |

#### B.1.13 The speed budget (D5) as acceptance checks
Two kinds: **structural** checks run in every suite (deterministic); **timing** checks run in a separate Playwright project (`perf`, Chromium) only on a quiet machine (the load rule) by the integrator, never as a per-commit gate. **The timing checks run on a production build** (technical review T6: the dev gallery is not D5's shipped code): a perf specimen page with its own entry, built by `vite build --mode perf` into its own folder and served by `vite preview` on its own port under the app's CSP; the app's build leaves it out (as `galleryBuild.test.ts` holds for the gallery). The specimen's data is invented (INV-23). D5's numbers are absolute; a run made under load is rerun, never reported.

| ID | Check | Kind | Slice |
|---|---|---|---|
| P1 | with 10,000 blocks scrolled through, the DOM holds at most the blocks that fit the viewport + 2 × 6 overscan + 2 pinned, at the top, the middle and the end | structural (e2e) | S0223 |
| P2 | no block is split: at 50 random offsets every drawn `<tbody>` holds all its lines | structural (e2e) | S0223 |
| P3 | a key move or an edit in one block re-renders no other block (render counters in a test-only hook) | structural (unit) | S0223, S0225 |
| P4 | the active block stays drawn, with focus on its cell, after scrolling 5,000 blocks away (both browsers) | structural (e2e) | S0223 |
| P5 | 100 blocks painted within 100 ms of the data arriving (the client's share of D5's 300 ms) | timing (perf build) | S0223 |
| P6 | ↓ to the next painted frame: p95 ≤ 16 ms over 200 presses with 1,000 blocks loaded (the `maxListPages` window) | timing (perf build) | S0223 |
| P7 | no long task over 50 ms while scrolling through 10,000 blocks, pages leaving and returning (`longtask` entries) | timing (perf build) | S0223 |
| P8 | a newer filter aborts the older read (the fake api sees the abort) | structural (unit) | S0226 |
| P9 | a stale cursor restarts with no error state; scroll offset and active id kept | structural (unit) | S0224 |
| P10 | the rows render while the totals are pending | structural (unit) | S0226 |
| P11 | end to end: the first 100 rows of `transactions.list` on screen in under 300 ms at 54k entries | timing, the 54k tier | lane A's first Transactions slice, with S-Q (no page exists in S4) |
| P12 | draft rows stay drawn through a refetch (1.19) | structural | lane A (the draft) |
| P13 | after scrolling through 10,000 blocks, the infinite query holds at most `maxListPages` pages (T5, INV-10) | structural (unit) | S0223 |
| P14 | one invalidation makes at most `maxListPages` reads (plus at most one restart read each on `CURSOR_STALE`) | structural (unit) | S0223 |

#### B.1.14 The slice plan
S4's estimate in shared-layer §8 (3-4 days) predates the Transactions design, which made the shared table carry the grid's needs (cell mode, the column menu, density, the speed budget). Re-projected after the technical review (pace gates, not a schedule): about 10.5 agent days in eight slices of at most two days. Each is one lane (shared-fe) and one kind (product UI), with no loosening, and **no slice batches two mechanisms whose families needed two fix rounds** (IMP-0072; technical review T4): focus restore with return focus, the workspace card, and AccountCombobox (the popup layer) each stand alone. The IDs are confirmed by the orchestrator (2026-12-03); the backend track takes S0228 onward.

| ID | Slice | Rows | Kind / review row | Depends on | Estimate |
|---|---|---|---|---|---|
| S0220-workspace-routes | `/w/:ws/` routes, Rehome, the guard on a workspace change, the RouterView keyed by workspace, the order at a switch's end, the URL after a switch; Query leaves the sidebar | BL-0102 (routing part), CAP-UI-NAV, CAP-UI-ROUTER | product UI / Light | nothing | 1 d |
| S0221-workspace-card | the workspace card (Open A through the switcher's press, Go to the page in B, an unregistered key), its focus hand-off | BL-0102 (routing part) | product UI / Light | S0220 | 0.5 d |
| S0222-number-family | `Money` and `CivilDate` brands, `format.ts` over `Intl.NumberFormat` (the EP-23 home), MoneyText to DateText, the two colour tokens, the ADR-0023 note and BL-0382 | CAP-UI-MONEY-FORMAT (display), L3-08, BL-0226, BL-0250 | product UI / Light | nothing | 1 d |
| S0223-datatable-core | **Split by S0223 (agent, on the orchestrator's instruction): part 1 built the two packages, row mode's blocks, virtualization, sticky header and columns, the roving Tab stop (same id kept), selection bound to its read, ⌘C and "Showing X of Y", P1-P4; part 2 is BL-0394, slice S0233 (states, the ⋯ menu, the paging adapter with P13 and P14, the `?` group, the shell harness, the perf build with P5-P7). S0233 split it again (agent, on the orchestrator's instruction): part 2a, S0233, built the states, the ⋯ menu, the header checkbox with ⌘A, the `?` group with the key registry (O4), the shell harness (T6) and the S0223 verifier's Q1 and Q2; part 2b is BL-0396 (the paging adapter with `loadMore`, the scroll offset kept when pages leave at the top, P13, P14; the perf build with P5-P7).** As planned: the two TanStack packages; DataTable row mode: blocks, virtualization, sticky header and columns, roving focus (same id kept), selection bound to its read, ⌘C, the ⋯ menu, states, the paging adapter (`maxListPages`, both directions, errors as state), the `?` group with the shell's chords, the gallery shell harness, the perf build; P1-P7, P13, P14 | L9-15, CAP-TXN-GRID (shared half), D7 | product UI / Light | S0222 | 2 d |
| S0224-focus-restore | focus restore by id (the neighbour rule, `remapFocus`, the stale restart at the same place, a menu or dialog closing on a removed block) and return focus (`history.state`, `useReturnFocus`); P9 | D6, D7 (focus) | product UI / Light | S0223 | 1 d |
| S0225-datatable-columns-cells | the column menu (visibility, order, width by pointer and keyboard), density, per-table settings with Reset and Undo, sort headers; cell mode's navigation and edit lifecycle with a plain text editor | CAP-TXN-GRID, CAP-TXN-KEYBOARD (shared half), S.6, D12 | product UI / Light | S0223 | 2 d |
| S0226-filters-drilldown-totals | `domain/filters.ts`, `transactionFilters.ts`, `useFilters`, FilterBar with the presets (temporal-polyfill, `today()`), `useDrillLink`, the chip, TotalsFooter; P8, P10 | CAP-TXN-QUERY and CAP-TXN-DEEPLINK (link half), CAP-UI-DATE-PRESETS, D4, D6, D7's footer | product UI / Light | S-Q landed (SQ3, SQ6, SQ7), S0224 | 2 d |
| S0227-account-combobox | `catalog/accounts.ts`, AccountCombobox, the filter bar's account field | CAP-UI-PICKERS (account half), L9-08, L9-09 | product UI / Light | S-Q landed (SQ1), S0226 | 1 d |

S0220-S0225 need nothing from the backend track and can start now. S0226 and S0227 start when S-Q lands. Lane B needs S0223, S0224, S0226 and S0227 (row mode, return focus, links, the combobox); lane A needs all eight.

#### B.1.15 Risks
- **TanStack Table v9 is four months old** (9.0.0 on 2026-08-04), and its Vue adapter tracks state through store atoms, whose cost at 10,000 blocks is unknown. The table uses it for the column model only (no client row models), and P5-P7 measure it in S0223. If it costs too much, the column state stays in TanStack and the rows are drawn from the blocks directly, which the design already does.
- **`rowspan` with sticky cells and spacer bodies in WebKit:** the first hour of S0223 is a spike in both browsers before the component is written.
- **Roving focus with VoiceOver:** the e2e checks that the active cell has focus and a name; a listening check by the owner later.
- **`history.state` shared with vue-router:** a vue-router upgrade may change its keys; the unit test pins that ours are added beside them.
- **S-Q may not adopt SQ1, SQ2, SQ5, SQ6 or SQ7:** S0226 and S0227 would then rework their adapters; they start after S-Q for that reason. Without SQ7's `prev_cursor`, the page bound (T5) falls back to resetting to the first page on every invalidation, which loses the user's place.
- **Pages leaving at the top** (T5): the scroll offset is shifted by the measured height of the removed blocks; a wrong height makes the view jump. P7 and an e2e that keeps the active row's screen position within one row height check it.
- **The estimate:** about 10.5 days against 3-4 (above).

#### B.1.16 Decisions on the open questions (orchestrator, 2026-12-03)
The three questions this design first put to the owner were decided by the orchestrator under ADRs already accepted, so they are not owner questions:
- **v0.3's link filters keep v0.3's meaning** (Q1, option (a); ADR-0072 decision 1, parity): S-Q serves `accountContains`, `payeeContains`, `narrationContains`, `tagsContain`, `linksContain`, `currency` and `accountType` as SQ6 defines them; `year` and `quarter` become the period; a link that sets one shows it as a removable chip. Lane B's ported dashboards link with `account=…&accountMatch=subtree`, since only an `account` filter gives the footer the headline that equals the clicked figure (§5).
- **Focus goes to the neighbour row** when the focused row disappears (Q2, option (b)): the row now at the same place, else the last row (B.1.5).
- **No separate mock-up for S4** (Q3, option (a); ADR-0072 decision 4): the approved Transactions mock-up shows the table in both modes, the column menu, density, the filter bar, the footer and the key map (boards 1, 2 and 9; board 9 also settles shared-layer §9 Q6, `R` = Looks right); S-U2's mock-up still covers ChangeView, the review and Activity.

#### B.1.17 The technical reviewer's questions, answered
1. *"Does the RouterView or page key change with the open workspace, and in which order do `ready.key` and the URL replace happen (T1)?"* Yes: the RouterView is keyed by the open workspace (`ready.key`), so no page instance outlives it. At a switch's end: (1) the shell sets the open key; (2) it replaces the URL with `/w/B/<same page>` while the main region draws nothing; (3) the keyed RouterView renders once the replace has settled; (4) focus moves as today. When the URL changes first (Back to `/w/A/…` while B stays open), the guard asks before the move (T1), the open key does not change, and the workspace card shows instead of a page (B.1.3).
2. *"Is P11 (54k end to end, lane A) the only timing check on a production build?"* No. P5-P7 also run on a production build: the perf specimen built by `vite build --mode perf` and served by `vite preview` under the app's CSP (B.1.13, T6). P11 is the only timing check against the real sidecar at 54k entries; it belongs to lane A because S4 has no page that reads `transactions.list`.
3. *"`useAccounts(ws)` is 'cached per ledger version': through the generated `['ws', ws, 'ledger', …]` key (ARCHITECTURE §3, 'never hand-built'), or a catalog-owned cache?"* Through the generated key. `catalog/accounts.ts` reads every page in one query function with `readQuery` and the op's generated ledger-scoped key; a new ledger version invalidates it through `app/ledgerVersions.ts`, like every ledger read. There is no catalog-owned cache. B.1.9's wording "cached per ledger version" is replaced by this.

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
2026-12-03, head bc44b73b (`lane/shared-fe`), on Part B, B.1. Ten findings and eight overflow items; the orchestrator adopted every one, and Part B was amended in S0219 (step 1, amended).

| ID | Severity | Class | Cites | Disposition |
|---|---|---|---|---|
| T1 | High | a | `app/router.ts` guard (route name only), `AppShell.vue` RouterView; INV-16, ADR-0035's guard | Adopted (B.1.3): the guard also asks when the workspace in the URL changes; the RouterView is keyed by the open workspace; the order at a switch's end is fixed; must-not-pass e2e: Back across a switch with a dirty guard asks, Cancel focused |
| T2 | Medium | a | B.1.4 selection; SQ2 (ids change on edit) | Adopted (B.1.4): the selection stores the op input it was taken under and clears with a message when it changes; ids remapped after a save, else cleared; test |
| T3 | Medium | a | B.1.4 ⌘C under "select all" | Adopted (B.1.4): "Copied 100 of 4,213 selected transactions (only the loaded rows)."; test |
| T4 | Medium | e | IMP-0072; the slice plan | Adopted (B.1.14): eight slices; focus restore with return focus, the workspace card and AccountCombobox each alone; about 10.5 days |
| T5 | Medium | e | INV-10; the paging adapter | Adopted (B.1.3, SQ7): `maxPages` from `CacheBounds.maxListPages` with previous-page reads; an invalidation refetches only the kept pages; P13, P14 |
| T6 | Medium | c | P5-P7 on the dev gallery; shell contracts | Adopted (B.1.11, B.1.13): timing on a production-built perf specimen under `vite preview`; shell and router contracts in a gallery shell harness, the routes on the built app |
| T7 | Medium | e | SQ1-SQ5 incomplete | Adopted (SQ5, SQ6): every filter input with its semantics, `text`'s fields, the amount sort key, where "unbalanced" comes from; S0226 depends on SQ6; the text for shared-layer §5 handed to the orchestrator |
| T8 | Medium | e | B.1.10 fact 2 | Adopted (B.1.10): "not on screen" decided from the draft per step; the cross-check only for changed and removed entries; SQ2 carries `key_digest` |
| T9 | Medium | e | the paging adapter, QueryState, S0203 | Adopted (B.1.3): `meta.errors: 'state'` on the list and totals; next and previous page failures at the table's end only; `CURSOR_STALE` inside the query function; must-not-pass tests |
| T10 | Low | e | ADR-0023 ("one `format.ts` wraps `Intl.NumberFormat`") | Adopted (B.1.8): `Intl.NumberFormat` over `BigInt`; the fallback gap is a dated ADR-0023 note and BL-0382 |
| O1 | overflow | | ADR-0038 S7 amendment | Plain-notation Money on the wire; the decoder refuses an exponent (SQ list) |
| O2 | overflow | | PROCESS.md §3 step 2 | "The bytes it protects" for the table settings, `history.state` and the clipboard (B.1.4, B.1.7) |
| O3 | overflow | | `v-memo` | The block input contract: never mutated in place; frozen in development and tests (B.1.4) |
| O4 | overflow | | `keymap.ts` | Page keys checked against the shell's chords too (B.1.5) |
| O5 | overflow | | ARIA | Spacer rows `role="presentation"`, `aria-hidden` (B.1.4) |
| O6 | overflow | | totals and list | One generation (the footer waits for equal `ledger_version`s) and one source for the count (B.1.3) |
| O7 | overflow | | AppShell's switch focus | The card's focus never overrides the shell's hand-off; the order fixed (B.1.3) |
| O8 | overflow | | Reset this table | A toast with Undo (B.1.4) |

The reviewer's three questions are answered in Part B, B.1.17. The slice IDs S0220-S0227 were confirmed by the orchestrator.
