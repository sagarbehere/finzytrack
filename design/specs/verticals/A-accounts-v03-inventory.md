# A: Accounts and Reconciliation, appendix: the v0.3 inventory

The parity checklist of `A-accounts.md` Part A, for the v0.4 Accounts view (with Reconciliation): everything v0.3 offered for accounts and reconciliation, read from the legacy worktree (v0.3.0, last commit 2026-10-23) by an agent on 2026-12-11, and checked against the legacy app running on a copy of the synthetic demo ledger (`scripts/oracle/launch_legacy.py`; see "Observed in the running app" and the screenshot list at the end). Numbered so a slice or a review can cite "4.7". Mobile card layout is left out as in the Transactions inventory (it mirrors the table, `AccountsCardList.vue`). Section S lists the behaviours that look like bugs or traps, with evidence.

File references (frontend under `frontend/src/`, backend under `backend/app/`): AV = `views/AccountsView.vue`, AFP = `components/accounts/AccountsFilterPanel.vue`, AT = `components/accounts/AccountsTable.vue`, ATU = `composables/accountTreeUtils.ts`, UAT = `composables/useAccountsTree.ts`, UA = `composables/useAccounts.ts`, AUR = `utils/accountUpdate.ts`, TYP = `types/accounts.ts`, AFM = `components/accounts/AccountFormModal.vue`, ACM = `components/accounts/AccountCloseModal.vue`, ADM = `components/accounts/AccountDeleteModal.vue`, ADD = `components/accounts/AccountDetailDrawer.vue`, ASM = `components/accounts/AccountStatementModal.vue`, BBM = `components/accounts/BalanceBreakdownModal.vue`, BDM = `components/accounts/BalanceDirectivesModal.vue`, AD = `components/common/AccountDropdown.vue`; AR = `api/routers/accounts.py`, LM = `core/ledger_manager.py`, BE = `core/beancount_engine.py`, SR = `services/sqlite_reader.py`, SE = `services/sqlite_exporter.py`. They are evidence for reading the legacy code, not a template (ADR-0072).

**In one paragraph.** v0.3 has no reconciliation feature as such. "Reconciliation" is the Beancount `balance` directive, managed per account in a "Balance Assertions" dialog (add, edit, delete, optionally with a `pad`), each shown Pass or Fail. There is no statement-entry workflow, no difference display, no cleared/uncleared marking, no "find the missing transaction" help and no reconciliation history beyond the list of assertions. Failures surface as a red banner that calls them "parsing errors". The only true reconciliation is in Investments' CAS statement import (fund units against the statement). Account management is a tree table with a period selector, a detail drawer, create/edit/rename/close/reopen/delete dialogs and a per-account running-balance "statement".

## 1. Accounts view: page, filters, layout (22)

- **1.1** Route `/accounts`, nav item "Accounts" (4th, after Dashboards, Import, Transactions). `router/index.ts:58-62; components/layout/AppShell.vue:553-556`
- **1.2** Header "Accounts", subtitle "Manage your Beancount accounts". `AV:4-9`
- **1.3** A white card holds the filter panel: date range row on top, then search, Type, Status and "+ New Account" on one wrapping row. `AV:12-22; AFP:1-84`
- **1.4** Date range row is the shared `DatePresetSelector`: All Time, YTD, This Month, "More" (Last Month, Last Quarter, Last Year, Last 30 Days, Last 90 Days, "Last N Days" + Go), and From/To date boxes. Same control as Transactions inventory 7.13-7.14. `components/common/DatePresetSelector.vue:255-269`
- **1.5** Default on a fresh visit (no URL query): YTD, i.e. 1 January of this year to today. `AV:228-258, 285`
- **1.6** Choosing All Time loads unfiltered, then fills the From/To boxes with the earliest account open date and today (and writes them to the URL) without reloading. `AV:339-352`
- **1.7** The date range only changes the balances; it never hides accounts (an account with no activity in range still shows, with "—"). `AV:316-327; SR:295-392`
- **1.8** Search box "Search accounts..." (magnifier, `type=search`, so it has the browser's clear ×); 300 ms debounce; case-insensitive substring of the full account path. `AFP:15-27, 146-153; ATU:217-221`
- **1.9** Type listbox: All Types, Assets, Liabilities, Equity, Income, Expenses. `AFP:29-50, 114-121`
- **1.10** Status listbox: All Status, Open, Closed. `AFP:52-73, 123-127`
- **1.11** Filters, date range and preset live in the URL (`search`, `type`, `status`, `startDate`, `endDate`, `preset`), replaced rather than pushed (no history entry per change); Back/Forward re-applies them. `AV:241-274, 393-426`
- **1.12** `?expanded=1` opens the page with every node expanded (used by the setup wizard's "Go to Accounts"). `AV:382-385; views/SetupWizardView.vue:347`
- **1.13** Global search in the top bar ("Search transactions, accounts...") lists up to 6 matching account names; choosing one opens `/accounts?search=<full name>`. Arrow keys, Enter and Esc work there. `components/layout/GlobalSearch.vue:9, 86-127`
- **1.14** Above and below the table: a Refresh icon (spins while loading), "Expand All", "Collapse All", separated by bars, right-aligned; shown only when the tree is non-empty. `AV:31-54, 93-116`
- **1.15** Loading: a large spinner, only on the first load; later reloads keep the table and spin the Refresh icon. `AV:24-27`
- **1.16** Empty or no match: one row "No accounts found". `AT:212-217`
- **1.17** Errors: the list call's failure shows the global error toast (`errorHandler.display`); there is no inline error state, and the page then shows nothing below the filters. `UA:83-89, 134-140`
- **1.18** Expansion state is module-level: it survives leaving and returning to the page within a session; it is not saved across restarts. `UAT:18-19`
- **1.19** While a search is active, every matching branch is expanded automatically. `AV:398-403`
- **1.20** Below 768 px the table becomes a card list with the same actions (not covered). `AV:57, 75-90`
- **1.21** Balances and the tree reload after create, edit, close, reopen and delete, and when the Balance Assertions dialog closes. `AV:388-391, 495-578`
- **1.22** Document counts (paperclip badges) reload with the tree, by one SQL query on the documents mirror table. `AV:354-375`

## 2. The account tree table (28)

- **2.1** Columns: Account Name, Type, Status, Currencies, Balance (with ⓘ), Actions. No column chooser, no resizing, no sorting. `AT:5-33`
- **2.2** Account Name: indented 24 px per level; a chevron (rotates when open) on nodes with children, a blank 20 px spacer otherwise. `AT:42-58`
- **2.3** The name shows the last segment only ("Checking"), not the full path. `ATU:19-21; AT:66`
- **2.4** Clicking a real account's name opens the detail drawer (section 4). `AT:61-67`
- **2.5** Virtual (group) nodes, i.e. path prefixes with no `open` directive of their own, show in grey italics, are not clickable and have no actions ("—"). `AT:68-73, 208; ATU:74-105`
- **2.6** Paperclip badge with the document count after the name when an account has `document` entries; tooltip "N document(s)"; click opens the drawer. `AT:78-86`
- **2.7** Type: a coloured badge, green Assets, red Liabilities, purple Equity, blue Income, amber Expenses. `AT:91-98; TYP:49-55`
- **2.8** Status: green "Open" or grey "Closed". A virtual node is Closed only when all its children are closed. `AT:101-108; TYP:58-61; ATU:162-166`
- **2.9** Currencies: up to 3 grey chips, then "+N". The chips are the currencies that have postings in the selected range (not the declared constraint); for parents, the union of their children's. `AT:111-127; ATU:53, 153-160`
- **2.10** Balance: up to 2 currencies, largest absolute value first, formatted with 2 decimals in the currency's locale, as "1,234.56 USD, 7.00 EUR"; "—" when none. `AT:130-149; ATU:270-284`
- **2.11** Balance is a link (indigo, underline on hover, tooltip "View transactions for this account") to the Transactions page filtered to this account (2.13). `AT:132-139`
- **2.12** "+N more" after the balance opens the Balance Breakdown dialog (section 6). It shows on virtual nodes too. `AT:141-147`
- **2.13** "View transactions" navigates to `/transactions?accountContains=<full path>&dateTo=<end>`, adding `dateFrom=<start>` only for Income and Expenses. `AV:474-493`
- **2.14** ⓘ tooltip on the Balance header: "Balance sheet (Assets, Liabilities, Equity): cumulative balance up to end date. Income statement (Income, Expenses): balance within the date range." `AT:19-28`
- **2.15** Actions on real accounts, as grey icons coloured on hover, each with a tooltip: Pencil "Edit account", Document "Account statement", Scale "Balance assertions", X-circle "Close account" (open) or Circular arrows "Reopen account" (closed), Trash "Delete account". `AT:152-207`
- **2.16** Rows highlight grey on hover. No row selection, no multi-select, no bulk actions. `AT:39`
- **2.17** Tree built from the flat list: each real account becomes a node; every missing prefix becomes a virtual node. `ATU:64-117`
- **2.18** Account type = the first path segment if it is one of the five English roots, else "Assets" as a fallback. Beancount's `name_*` options (renamed roots) are not read. `ATU:9-15; TYP:5`
- **2.19** Children are sorted alphabetically by last segment (`localeCompare`); roots in the order Assets, Liabilities, Equity, Income, Expenses. `ATU:119-122, 180-182`
- **2.20** Roll-up: a parent's balance is its own balance plus all descendants', per currency (units only, no conversion to one currency, no market value). `ATU:124-168`
- **2.21** Default view: all collapsed, so only the five roots show. `UAT:19; AV:378-386`
- **2.22** Filtering keeps the ancestors of matching accounts; a real parent that does not match itself still shows when a child matches. Virtual nodes show only with matching children. `ATU:213-265`
- **2.23** The Status filter applied to a virtual node is ignored (its status is derived), so "Closed" shows the closed leaves under their (open-looking) parents. `ATU:242-249`
- **2.24** The Type filter compares the derived type, so it equals "root segment". `ATU:223-226`
- **2.25** Metadata keys `filename` and `lineno` are stripped from what the UI gets. `ATU:29-38`
- **2.26** Nothing marks an account whose balance assertion fails, a negative asset, a stale account (no recent activity) or an account with a non-zero balance that is closed.
- **2.27** No account count, no totals row, no net worth line on this page.
- **2.28** The table is plain HTML (`<table>`); no virtualisation; every node is drawn. `AT:3-219`

## 3. Balances: what each number means (16)

- **3.1** The page always asks the server for date-filtered balances (YTD by default), `GET /api/accounts?start_date&end_date`. `AV:317-322; AR:33-67`
- **3.2** Assets and Liabilities: the sum of posting units per currency for all postings dated on or before the end date (cumulative, "balance as of end date"). `SR:323-334`
- **3.3** Income, Expenses **and Equity**: the sum of posting units per currency for postings dated within start..end (a period flow). The ⓘ tooltip (2.14) and View transactions (2.13) both treat Equity as cumulative; the numbers do not. `SR:336-350`
- **3.4** No end date given: the end is today. So with a date preset, future-dated transactions never count. `SR:310`
- **3.5** Unfiltered (only reached transiently via All Time): balances come from Beancount's realization (`realize()`), units summed across cost lots, transaction count and last date per currency. `SR:193-239; SE:1096-1163`
- **3.6** Every number is in units of its own commodity: a brokerage account shows "10.00 VOO, 2,500.00 USD", never a value at cost or at market. `ATU:24-27, 280`
- **3.7** Signs are Beancount's raw signs: Liabilities and Income show negative when they hold the usual balance (a credit card you owe shows "-1,234.56 USD"; salary income shows negative). No sign flipping, no colour on the table's balance. `ATU:280; AT:138`
- **3.8** Padding entries count: Beancount turns each `pad` into a synthetic transaction (flag `P`), which is exported to the postings table, so pad amounts are part of every balance. `SE:115, 613-700`
- **3.9** Filtered sums use SQL `SUM(CAST(amount AS REAL))`, a float, then format to 2 decimals. `SR:322-347`
- **3.10** Display always shows exactly 2 decimals, whatever the currency's precision (JPY, BTC, fund units with 3-4 decimals are rounded on screen). `ATU:280`
- **3.11** Parent roll-ups add each child's (already period- or date-scoped) balance in exact decimal (`Money`). `ATU:133-151`
- **3.12** "Transaction count" per currency is a count of postings, not transactions; it feeds the delete dialog (8.4). `SR:325, 340; UA:201-205`
- **3.13** The detail drawer's Balance section lists every currency of the node's rolled-up balance with 2 decimals, green when ≥ 0 else red, with the note "For <start> to <end>" (or "From …", "Through …"). `ADD:92-111, 291-301`
- **3.14** The statement dialog's Balance column is a running sum of this account's own postings (exact account, not children), per currency, from the first posting in the ledger (section 5). `ASM:302-352`
- **3.15** The Balance Assertions dialog prefills the amount with the account's rolled-up balance from the current page range (including children, as of the page's end date), whatever date the assertion has (9.6). `BDM:426-431, 485-494`
- **3.16** The AI assistant's ledger context gets one all-time balance per account and currency (float, rounded to 2). `ai/tools/get_ledger_context.py:79-112`

## 4. Account detail drawer (20)

- **4.1** Opens from the right over a dimmed backdrop when you click an account name or its paperclip; X, Esc or a click outside closes it. `ADD:1-60`
- **4.2** Header: full account path, Type badge, Status badge. `ADD:33-53`
- **4.3** Core info: "Opened" date, "Closed" date or "—", "Currencies": the declared constraint as chips, or "Any" when the `open` has none. `ADD:67-90`
- **4.4** Balance: one line per currency (3.13), shown only when there is a balance; under the heading, the period note. `ADD:92-111`
- **4.5** Budget: heading with a "Manage" link to `/budgets?account=<path>`; per currency the budget in effect today "amount CCY · interval since date", or "CCY · ended date", with past budget directives muted below, newest first. `ADD:113-149, 323-366`
- **4.6** No budget: "No budget set. Add one." (link to Budgets). `ADD:146-148`
- **4.7** Banking Details (only when set): Account Number, IFSC Code, SWIFT / BIC. `ADD:151-168`
- **4.8** Custom Fields: every other metadata key except `description` and the banking keys, the key shown title-cased with underscores as spaces ("Branch Name"). `ADD:170-179, 399-408`
- **4.9** Notes: the `description` metadata. `ADD:181-185`
- **4.10** Documents: the account's `document` entries, file name with paperclip, click opens the in-app preview, X "Detach document". Empty: "No documents attached yet." `ADD:187-216`
- **4.11** Upload zone ("Drop a file here or browse files", several files): each file is stored, then attached by a `document` directive dated today, named after the account's last segment. `ADD:217, 376-385; LM:1202-1229`
- **4.12** Detach removes the `document` directive at once (not staged); the file stays until Settings' orphan sweep. `ADD:387-393; LM:1232-1259`
- **4.13** Empty-metadata line: "No additional details. Click Edit to add metadata." `ADD:221-226`
- **4.14** Footer: one button "Edit Account" (closes the drawer, opens the edit dialog). `AV:469-472; ADD:231-237`
- **4.15** The drawer is read-only apart from documents; it shows no transactions, no assertions, no last activity, no open/close history.
- **4.16** Investment metadata (account-type, interest_rate, …) appears among Custom Fields with raw keys. `ADD:399-404`
- **4.17** Document and budget lists load each time the drawer opens or changes account; load errors leave them empty silently. `ADD:311-336, 369-373`
- **4.18** Document upload errors show the global toast and attach nothing. `composables/useDocuments.ts`
- **4.19** The document preview is nested so Esc closes only the preview first. `ADD:247-249`
- **4.20** The drawer has no previous/next account navigation.

## 5. Account statement dialog (17)

- **5.1** Opens from the Document icon; title "Account Statement", subtitle the full path. `ASM:28-33`
- **5.2** Its own date range selector (same presets), starting at All Time; on load the From/To boxes fill with the first and last posting date. `ASM:35-44, 224-228, 286-292`
- **5.3** Search "Search payee or narration..." (case-insensitive substring). `ASM:46-57, 248-255`
- **5.4** With more than one currency: "Currencies:" toggle chips (teal when shown); the last visible one cannot be turned off. `ASM:59-76, 354-365`
- **5.5** "Showing N of M transactions" and a Refresh icon. `ASM:78-91`
- **5.6** Columns: #, Date (click toggles ↑/↓; newest first by default), Description ("payee | narration", or either, or "—", full text on hover), then per visible currency "Amount (CCY)" and "Balance (CCY)". `ASM:105-150, 372-375`
- **5.7** Amount: the sum of this account's postings in that currency in the transaction, 2 decimals, green positive, red negative, grey "—" when none. `ASM:377-411`
- **5.8** Balance: running balance after the transaction (3.14); it stays cumulative when the date range or search hides rows. `ASM:236-263, 314-345`
- **5.9** Loads up to 50,000 transactions whose postings match the path as a substring, then keeps postings of the exact account only. `ASM:278-300, 319-333`
- **5.10** Order within a day: by transaction id, not by ledger order. `ASM:307-312`
- **5.11** Only Transaction entries: `balance` and `note` directives never appear; pad entries do appear (they are transactions with flag `P`). `SE:115`
- **5.12** States: spinner on first load; "No transactions found for this account"; "No transactions match the current filters". `ASM:93-101, 152-157`
- **5.13** Read-only: rows are not clickable, no link to the transaction, no edit, no export, no print.
- **5.14** It does not show parents' roll-up: on a parent account it shows only postings to the parent itself.
- **5.15** Only "Close" button at the bottom. `ASM:162-171`
- **5.16** Load failure empties the dialog silently (shows the empty state). `ASM:294-299`
- **5.17** Not reachable for virtual nodes (no actions). `AT:153`

## 6. Balance Breakdown dialog (6)

- **6.1** Opens from "+N more"; title "Balance Breakdown", subtitle the path. `BBM:28-33`
- **6.2** Search "Search currencies...". `BBM:35-46, 168-172`
- **6.3** Two sortable columns, Currency and Balance (click toggles). `BBM:50-81, 188-195`
- **6.4** Balance green when ≥ 0, red otherwise, 2 decimals. `BBM:92-101`
- **6.5** Empty: "No currencies found"; one "Close" button. `BBM:103-120`
- **6.6** Default sort is meant to be largest first but lists the smallest absolute balance first (S.7). `BBM:151-185`

## 7. Create and edit an account (36)

- **7.1** "+ New Account" opens "Create Account"; the pencil (or the drawer's "Edit Account") opens "Edit Account". One component for both. `AFP:76-82; AFM:28-30; AV:119-130`
- **7.2** Account Name: text, placeholder "Full name, starting with Assets, Liabilities, Equity, Income or Expenses"; hint "Format: Type:Category:SubCategory (e.g., Assets:Bank:Checking)". `AFM:33-55`
- **7.3** Name rules (front end): required "Account name is required"; no spaces "Account name cannot contain spaces. Use colons to separate segments (e.g., Assets:BankOfAmerica)"; at least two segments, each starting uppercase, letters/digits/-/_ only "Invalid format. Use Type:Category:Name with each segment starting uppercase (e.g., Assets:Bank:Checking)". `AFM:555-568`
- **7.4** The root must be one of the five English roots; the server refuses others with "Invalid account format" (422). `BE:310-316; AR:91-101`
- **7.5** Duplicate name: "Account already exists" (409). `LM:980-982; AR:102-108`
- **7.6** Open Date: date picker, required, default today (UTC date, S.10). `AFM:57-72, 402-404, 570-573`
- **7.7** Close Date: shown only when editing an already-closed account. `AFM:74-89`
- **7.8** Currencies: chips with ×, a commodity dropdown "Add currency (e.g., USD)" that accepts new codes, and "Add" (upper-cases, no duplicates). Hint "Leave empty to allow any currency or security, for example in a brokerage account." `AFM:91-134, 530-540`
- **7.9** Description (optional): 2-line textarea "Account description or notes", stored as metadata `description`. `AFM:136-148; LM:986-987`
- **7.10** "Banking Details (optional)": Account Number, IFSC Code, SWIFT / BIC, stored as `account_number`, `ifsc_code`, `swift_bic`. `AFM:150-187, 591-595`
- **7.11** "Investment details (optional)" with "Each one adds detail to the investment dashboards.", shown for Income accounts and for Assets accounts holding only currencies. `AFM:189-268, 433-439`
- **7.12** Investment fields for Assets: Account type (checking, savings, cd, bond, cash), Interest rate (checking/savings/cd/bond), Maturity date (cd/bond), Interest income account (savings/cd/bond; Income accounts, closed allowed, free text allowed). `core/metadata_vocabulary.py:46, 102-124`
- **7.13** Investment fields for Income: Income type (interest, dividend, capital-gains, rental, royalty, business, salary, other), Dividend from (a commodity, dividend only). `core/metadata_vocabulary.py:47-50, 126-136`
- **7.14** Each field has a hint ("Adds: …"); a field that no longer applies but holds a value shows read-only with "Clear" and "Not used when account type is X." `AFM:194-266`
- **7.15** Recognized date fields are written as Beancount dates (`maturity_date: 2027-01-14`), others as strings. `core/metadata_vocabulary.py:163-178; AR:77-80, 235-238`
- **7.16** "Custom Fields (optional)" with "+ Add field": key/value rows with ×; hint "Keys start with a lowercase letter and use letters, numbers, '-' and '_'."; empty hint "Store arbitrary metadata like branch name, opening date, registered address, etc." `AFM:270-316`
- **7.17** Invalid key: "Fix the highlighted keys. …". A row with a key but no value is dropped silently. `AFM:583-600`
- **7.18** Buttons Cancel and Create / Save. Save is disabled while the edit form loads its metadata scope. `AFM:318-333`
- **7.19** Create writes one `open` directive: date, name, the currency list (empty = unconstrained), metadata. Booking method cannot be set. `BE:341-355; LM:974-1006`
- **7.20** After create: toast "Account Created / Account "X" created successfully." and the tree reloads. `AV:496-512`
- **7.21** Edit prefills the declared currencies; for an unconstrained account it prefills the currencies seen in the range, and sends currencies only if you changed them. `AFM:481-488; AUR:7-33`
- **7.22** Edit sends metadata as a change: only changed keys, plus `remove_metadata` for keys dropped; other keys on the `open` are kept. `AUR:1-43; BE:376-391`
- **7.23** Rename: a changed name shows "Renaming will update all transactions referencing this account." `AFM:49-51`
- **7.24** Rename rewrites every entry that names the account or a sub-account: postings, `open`/`close`, `balance`, `pad` (both sides), `note`, `document`, `custom` (budgets), and any metadata value equal to the account (e.g. `interest_account`). Sub-accounts move with it. `BE:376-414, 868-899`
- **7.25** Rename to an existing name is refused: "Account name already exists: X" (409). There is no merge. `AR:201-208`
- **7.26** After edit: "Account Renamed / Account renamed from "A" to "B"." or "Account Updated / Account "X" updated successfully." `AV:514-530`
- **7.27** Changing the open date rewrites the `open` date; postings earlier than it then become Beancount errors, which are written anyway (only booking errors block a write). `BE:385; LM:396-413, 442-463`
- **7.28** Editing a closed account's Close Date rewrites the `close` date; server check "Close date must be after open date". `AR:210-225; BE:393-397`
- **7.29** Every write is a full re-print of the affected files through the atomic write path, after an in-memory check that refuses only new booking errors ("This change can't be saved — it would put the ledger in an invalid state: …"). `LM:466-521`
- **7.30** No undo for any account action; backups exist only through the app's backup manager. `LM:176-180`
- **7.31** Errors show as toasts from the global error handler; the dialog stays open. `UA:145-165; AV:509-511`
- **7.32** The same dialog edits accounts from Investments → Setup & Metadata ("Edit" per account row), with that tab's known scope. `components/investments/SetupMetadataPanel.vue:229-235, 257, 418-437`
- **7.33** Create-mode reopening resets every field. `AFM:503-520`
- **7.34** "Saving..." on the button barely shows: the dialog emits and resets its flag before the server answers. `AFM:609-629`
- **7.35** No parent picker, no account templates or suggestions, no type picker separate from the name: the type is typed as the first segment.
- **7.36** New accounts land in the root file unless the ledger has Fava `insert-entry` rules, which v0.3 follows. `LM:201-260, 346-394`

## 8. Close, reopen, delete (17)

- **8.1** Close: "Close Account / You are about to close the account: <path>", Close Date (date picker, default today, min = open date, hint "Account opened on <date>"), "Reason (optional)" textarea "Why is this account being closed?", Cancel / "Close Account". `ACM:27-99`
- **8.2** Close validation: "Close date is required"; "Close date must be after open date" (front end and server); "Account is already closed" (409). `ACM:135-149; AR:282-303`
- **8.3** Close writes a `close` directive, with metadata `reason: "…"` when given. Toast "Account Closed / Account "X" closed successfully." `BE:416-429; AV:532-547`
- **8.4** Close does not check or warn about a non-zero balance, postings after the close date, or open sub-accounts; Beancount errors that follow are written and show in the banner.
- **8.5** Reopen: one click on the Reopen icon, no confirmation; deletes every `close` directive of the account (and its reason). Toast "Account Reopened". `AV:439-441, 549-558; BE:431-432`
- **8.6** Reopen of an open account: "Account is not closed" (409). `AR:336-343`
- **8.7** Delete: warning-icon dialog "Delete Account / Are you sure you want to delete this account? <path>". `ADM:27-45`
- **8.8** When the account has postings: "This account has N associated transactions." and a checkbox "Also delete N associated transactions", **ticked by default**. `ADM:47-66, 124-133`
- **8.9** "Warning: This action cannot be undone." plus "All N transactions will be permanently deleted." when ticked; red "Delete" ("Deleting..."). `ADM:68-95`
- **8.10** N is the number of postings to the account, in all currencies, within the page's date range (3.12), not the number of transactions; an account with no postings in range shows no checkbox. `AV:445; UA:201-205`
- **8.11** Delete removes the `open` and `close` directives and, when ticked, every transaction with a posting to the account. `BE:434-460; LM:1067-1076`
- **8.12** It leaves the account's `balance`, `pad`, `note`, `document` and budget entries in the ledger, now pointing at an unopened account. `BE:443-458`
- **8.13** Delete unticked with postings: "Account 'X' has N transaction(s). Either set delete_transactions=true or remove them manually first." (409). `AR:379-390`
- **8.14** Delete applies to the exact account only; sub-accounts stay. `BE:446-450`
- **8.15** Toast "Account Deleted / Account "X" deleted successfully. N transaction(s) also deleted." `AV:560-578`
- **8.16** Delete is offered for every account, including ones with history; there is no "archive" other than Close.
- **8.17** Closed accounts are hidden from most account dropdowns (open accounts only by default) but remain in the tree and reports. `AD:143, 200-206`

## 9. Balance assertions and pads ("reconciliation") (34)

- **9.1** Opens from the Scale icon "Balance assertions"; title "Balance Assertions", subtitle the path. `AT:172-179; BDM:28-33`
- **9.2** List columns: Date, Ccy, Balance (2 decimals), Pad ("Pad" badge or "—"), Pad Source (truncated, full on hover), Status, Actions. Oldest first. `BDM:128-212; SR:589`
- **9.3** Status: green ✓ "Pass", or a red ⚠ "Fail" button that expands a row with Beancount's error message. `BDM:165-209`
- **9.4** Fail = Beancount's `diff_amount` is set, or a ledger error mentioning "balance" sits on the same line number. The message comes only from the line match. `SR:569-603; SE:891-905`
- **9.5** Empty: "No balance assertions for this account". Loading: spinner. `BDM:120-126`
- **9.6** "+ Add Balance Assertion" opens "New Balance Assertion": Date (default today), Amount (number input, step 0.01, prefilled with the account's current balance in that currency from the page, 3.15), Currency (the first declared currency, else the first posted currency). `BDM:35-78, 414-431, 485-516`
- **9.7** Changing the currency re-prefills the amount with that currency's balance. `BDM:505-511`
- **9.8** Constrained account: the currency dropdown offers only the declared currencies. Unconstrained: any code, with the warning "Account has no postings in X. Existing currencies: …. The balance assertion will likely fail." `BDM:401-440`
- **9.9** "Include pad directive" checkbox; when ticked, "Pad Source Account" (any open account, no default, no suggestion of an Equity account) becomes required. `BDM:87-99, 447-452`
- **9.10** Add writes `YYYY-MM-DD balance <account> <amount> <CCY>` (no tolerance) and, with a pad, `pad <account> <source>` dated the day before. Toast "Balance Assertion Added / Added balance assertion for <date>". `BE:737-757; BDM:523-542`
- **9.11** Server checks: account exists ("Account not found"); pad source given and exists ("pad_source_account is required when include_pad is True", "Pad source account not found: X"). A failing assertion is written anyway (not a blocking error). `LM:1384-1405; LM:396-413`
- **9.12** Edit (pencil): an "Edit Balance Assertion (<date>)" form below the table with Date, Amount, Currency, "Include pad directive", Pad Source Account; Cancel / Save. `BDM:215-284, 544-584`
- **9.13** Edit finds the directive by account + date + currency + amount; it moves the paired pad to the new day-before, replaces it, adds one, or removes it per the checkbox. `BE:761-828`
- **9.14** Delete (trash): inline "Delete balance assertion for <date> (<amount> <CCY>)?" with "Also delete associated pad directive" (ticked when there is one); Cancel / red Delete. `BDM:286-315, 586-612`
- **9.15** Pad pairing follows Beancount: the latest unconsumed `pad` for the account before the `balance`. Read and write sides use the same rule. `BE:950-974; SE:848-862`
- **9.16** Toasts "Balance Assertion Updated" / "Balance Assertion Deleted"; failures show the server message as a toast. `BDM:576, 604; UA:219-253`
- **9.17** The Close button hides while an add, edit or delete form is open. `BDM:317-326`
- **9.18** Closing the dialog reloads the account tree (pads change balances). `AV:388-391`
- **9.19** One assertion = one currency on one date; no "assert all currencies at once".
- **9.20** No "difference" is shown before saving: the user cannot see "ledger says X, you typed Y, off by Z" until it is written and fails, and then only Beancount's message text.
- **9.21** The prefilled amount is the balance at the page's end date (today by default), not at the assertion's date, and includes children; Beancount checks the balance at the start of the assertion's day (before that day's postings). An unchanged prefill can therefore fail.
- **9.22** No statement input (closing balance, statement date, statement file), no checklist of transactions to tick, no cleared/uncleared state, no running difference, no "finish reconciliation" step.
- **9.23** No help finding a missing or duplicate transaction behind a failed assertion (no list of postings between the previous passing assertion and this one, no candidate matching).
- **9.24** Fixes offered: only "pad" (book the difference against a chosen account). No "add the missing transaction", no "adjust by a transaction", no tolerance setting.
- **9.25** "Reconciled" is not stored anywhere beyond the `balance` directive itself; no `reconciled` metadata, no last-reconciled date per account. `types/transactions.ts:83-84` declares a `reconciled` flag that nothing sets.
- **9.26** The Transactions table has a ✓ "Reconciled with bank statement" status symbol that no page feeds (Transactions inventory 3.9). `components/common/TransactionStatusIndicator.vue:118-127`
- **9.27** The Transactions bulk Flag menu labels `*` "Reconciled (*)" and `!` "Pending (!)". In Beancount `*` means "complete", the default flag of almost every entry, so this does not record reconciliation. `components/transactions/BulkActionBar.vue:76-91`
- **9.28** History = the list of assertions in this dialog (date, amount, pass/fail). No per-account "last reconciled", no timeline, no report of failing assertions across accounts.
- **9.29** A failing assertion anywhere raises the global red banner "Your ledger has N parsing error(s) that may affect app functionality." with "Open the details to see each error." listing "file:line — message". It does not say which account, nor link to the dialog. `core/notice_service.py:66-108`
- **9.30** The Accounts tree shows nothing about assertions (2.26).
- **9.31** Bank imports (CSV, XLS, OFX, email, AI) never write assertions: the OFX ledger balance is not read. `backend/app (no LEDGERBAL handling)`
- **9.32** The demo ledger ships pad + balance pairs as opening balances against `Equity:OpeningBalances`. `backend/scripts/generate_fake.py:327-342`
- **9.33** Investments' CAS statement import writes `balance` assertions (tolerance 0.001) for each holding account on the day after the statement period, tagged with the import id and removed by its Undo; an existing assertion on that date that disagrees is kept, with the warning "X already asserts … this statement says …". `services/statement_import/plan.py:51, 744-760; LM:945-969`
- **9.34** CAS import reconciles units per fund per year against the statement's running balance and at the end against closing units ("Funds matching the statement: N of M"; "<fund>: the ledger would hold X units, the statement says Y."), and matches cash legs to bank postings by amount within a day window ("unclaimed bank transactions"). This is the only statement-driven reconciliation in v0.3, and it is for fund units, not bank balances. `plan.py:1-21, 705-743, 845-875; utils/statementImport.ts:133-219; components/investments/StatementFundRow.vue:37`

## 10. Account creation and editing elsewhere in the app (12)

- **10.1** Setup wizard "Start fresh": a starter ledger (`one.beancount`) "with common expense accounts. You can add, rename, or remove these accounts later in the Accounts panel."; the last step's button "Go to Accounts" opens `/accounts?expanded=1`. `views/SetupWizardView.vue:100-109, 340-350`
- **10.2** OFX import: when the mapped account does not exist, a browser `confirm()` "Account X doesn't exist. Create it?" creates it with today's open date and the statement currency, then saves the OFX mapping. `composables/useAccountDetector.ts:139-166`
- **10.3** Other import pickers (CSV, XLS, AI, email, manual) accept a typed new account name, marked "(custom)" in the dropdown, but nothing creates it: registering refuses with "Account does not exist in ledger: X" (suggestion "Create the account first using the Accounts page"). `AD:55-75; helpers/transaction_validation.py:51-74`
- **10.4** The existence check ignores open/close dates: posting to a closed account, or before its open date, passes the app's check and becomes a Beancount error. `helpers/transaction_validation.py:65`
- **10.5** Transaction editing offers open accounts only, and no new names (Transactions inventory 4.6).
- **10.6** Investments → Open Deposit: "New account" (full name), type Savings/CD/Bond, Interest rate, Maturity date, optional new or existing interest income account, optional first deposit (From account, Amount, Date); a live preview "Will be written to your ledger" of the exact `open` directives and transfer, warnings, then "Create" in one write, refused if the preview went stale ("Your accounts changed since the preview. …"). `components/investments/OpenDepositForm.vue:6-153; services/deposit_opener.py; LM:746-785`
- **10.7** Open Deposit rules: "This account already exists.", "A savings account has no maturity date.", "The maturity date must be after the open date.", "Choose an existing Income account.", "This income account is closed.", "<acct> doesn't allow <CCY>.", "The first deposit can't be before the open date.", and more. `services/deposit_opener.py:72-164`
- **10.8** Investments → Setup & Metadata lists cash/deposit accounts and income accounts with their recognized keys, "Show only items not set", and "Edit" per row (the account dialog, 7.32). `components/investments/SetupMetadataPanel.vue:171-246`
- **10.9** CAS import refuses a holding account that does not exist: "X doesn't exist. Create it in the Accounts view." and "Need an account that doesn't exist yet? Create it in …". `services/statement_import/plan.py:1211; components/investments/StatementImportPanel.vue:212`
- **10.10** Budgets view links back to accounts by `?account=` and uses account dropdowns with group nodes. `views/BudgetsView.vue:88-199`
- **10.11** No account can be closed, reopened or deleted outside the Accounts view.
- **10.12** No place lets you edit an account's booking method, `note` directives, or price/commodity links to an account.

## 11. Metadata and settings (10)

- **11.1** Read and written by the account dialog: `description`, `account_number`, `ifsc_code`, `swift_bic`, any custom key, and the recognized investment keys (7.12-7.13). `AFM:358-359, 591-606`
- **11.2** Written by Close: `reason` on the `close` directive; Reopen deletes it. `BE:424-427`
- **11.3** Recognized account keys and their effects live in a vocabulary served to the front end; `account-type` drives Cash & Deposits, `income-type` the interest/dividend split, `interest_account` links interest to a deposit, `dividend_of` attributes dividends. `core/metadata_vocabulary.py:46-136`
- **11.4** Metadata keys must match Beancount's grammar; front-end rule `^[a-z][a-zA-Z0-9_-]*$`. `AFM:550-553`
- **11.5** `open` currencies (constraint) are read as `declared_currencies` and edited in the dialog; booking method is read (`booking`) but never shown. `SE:867-886`
- **11.6** Settings → General → "Accounts": "Default Currency" ("Currency code used when no currency is specified.", default USD) and "Default Unknown Account" ("Beancount account used when a transaction cannot be categorized.", default `Expenses:Unknown`). Free text, not checked against the ledger. `components/settings/GeneralSettingsTab.vue:34-55; config.py:36-37`
- **11.7** Settings → "Operating Currencies" decides which commodities count as currencies vs holdings (used by the dialog's investment scope, 7.11). `GeneralSettingsTab.vue:56-100`
- **11.8** Hard-coded constants: the five roots, balance-sheet types (Assets, Liabilities, Equity), source-account types (Assets, Liabilities) for imports. `core/constants.py:27-39`
- **11.9** Duplicate `open` directives: the earliest wins in the app, Beancount's error stays in the banner. `SE:835-846`
- **11.10** No account-level setting for "reconcile monthly", statement day, institution, or account number masking.

## 12. Keyboard and AI (10)

- **12.1** No page shortcuts: no keys to move between rows, expand/collapse, open the drawer, or start an action. Tab reaches the chevrons, names and icon buttons in DOM order. `AT:48-206`
- **12.2** Focus rings on chevrons and paperclips only (`focus-visible:outline`); icon buttons have tooltips via `title` but no accessible labels. `AT:51, 82, 155-205`
- **12.3** Dialogs and drawer: Esc closes, focus is trapped (Headless UI `Dialog`); Enter submits Create/Edit/Close forms (`<form @submit>`); the Balance Assertions forms do not submit on Enter (plain buttons). `AFM:32; ACM:41; BDM:101-114`
- **12.4** Listboxes and comboboxes (Type, Status, account and currency pickers) work with arrows and Enter (Headless UI). `AFP:30-73; AD:2-110`
- **12.5** Global search works with ↑/↓/Enter/Esc (1.13).
- **12.6** AI Assistant tool `list_accounts`: all account names, "to suggest or validate a Beancount account for a rule". Read-only. `ai/tools/list_accounts.py:9-40`
- **12.7** AI tool `get_ledger_context`: date range, account tree with all-time balances, default currency. `ai/tools/get_ledger_context.py:27, 79-112`
- **12.8** AI answer check "unknown_account": warns "Response mentions accounts not in your ledger: …". `ai/validation.py:70-89`
- **12.9** AI rule-writing (CSV/XLS) offers an Account picker limited to Assets/Liabilities that accepts new names. `views/AssistantView.vue:513-521`
- **12.10** No AI feature creates, renames, closes accounts or writes assertions; no AI help for reconciliation. The AI categorizer only picks among existing accounts ("you assigned X which does not exist"). `services/ai_categorizer.py:136`

## 13. What worked well (10)

- **13.1** One table that is both the chart of accounts and a balance sheet/income view for a chosen period, with the period's meaning explained (ⓘ).
- **13.2** URL-held filters: shareable, Back-friendly, used by global search and the wizard.
- **13.3** Balance → filtered Transactions in one click, with the right date logic for flows vs stocks (Equity aside).
- **13.4** Rename that rewrites everything consistently, sub-accounts and metadata references included (`BE:868-899`), with a clear warning in the form.
- **13.5** Metadata edited as a change (keeps unknown keys, never invents a currency constraint): written after real bugs (`AUR:1-11`, `AFM:481-488`).
- **13.6** Pads handled with Beancount's own pairing on both read and write sides (`BE:950-974`), including pads separated from their balance by other entries.
- **13.7** Per-currency running balance statement with currency toggles.
- **13.8** Drawer gathers budget, documents, banking details and notes in one place.
- **13.9** Open Deposit's "Will be written to your ledger" preview with a stale-preview guard is the clearest write UX in the app.
- **13.10** Investment metadata fields typed, explained ("Adds: …") and kept visible when they stop applying so they can be cleared.

## S. Confusing or broken, with evidence (16)

- **S.1** Equity balances are period flows in the numbers (`SR:336-350`) but cumulative in the tooltip (`AT:24`) and in View transactions (`AV:482`): "Equity:OpeningBalances" reads 0 for YTD even though it holds the opening balances.
- **S.2** Deleting an account defaults to deleting all its transactions (`ADM:124, 130`); the count is postings in the page's period, not transactions (`UA:201-205`), so the dialog can say "no transactions" for an account with years of history outside YTD and then refuse (409), or under-state what goes.
- **S.3** Delete leaves `balance`, `pad`, `note`, `document` and budget entries behind for an account that no longer exists (`BE:443-458`).
- **S.4** Clearing a currency constraint in Edit does nothing: the front end sends `[]`, the router turns `[]` into "unchanged" (`AR:234`: `request.currencies or None`) and the engine keeps the old list (`BE:381`).
- **S.5** Clearing a closed account's Close Date in Edit sends `close_date: ""` (`AUR:39`), which the date-typed schema rejects; Edit cannot reopen (no `reopen` path from the router, `AR:230-241`). Reopen exists only as the icon.
- **S.6** The assertion amount prefill uses the page's end-date, rolled-up balance, not the balance at the assertion date (`BDM:428-431`); assertion amounts are JS floats from a `type=number` input (`BDM:63-65`).
- **S.7** Balance Breakdown's default "balance, desc" sorts ascending by absolute value: the comparator is already descending and the desc branch negates it (`BBM:175-183`).
- **S.8** Failing balance assertions are announced as "parsing errors" in the global banner, with no account or link (`core/notice_service.py:96-104`).
- **S.9** A failing assertion's message is matched by line number alone across all files (`SR:575-586`), so in multi-file ledgers a message can attach to the wrong assertion or be missing.
- **S.10** Create, Close and OFX-create default dates use `new Date().toISOString()` (UTC), so before 05:30 IST the default is yesterday (`AFM:404, 479, 506; ACM:121, 129; useAccountDetector.ts:148`); the assertion dialog uses the local date (`BDM:418-424`).
- **S.11** OFX auto-create opens the account today (`useAccountDetector.ts:148`), so the older transactions being imported predate it.
- **S.12** "View transactions" uses a substring filter (`useTransactionQuery.ts:125-126`): `Assets:Bank` also matches `Assets:BankTwo`, and the statement dialog fetches by substring too (`ASM:282-285`).
- **S.13** Type comes from the English root name with a silent "Assets" fallback (`ATU:9-15`); renamed roots (`option "name_assets"`) are mis-typed.
- **S.14** Liabilities and Income show with Beancount's negative sign and no explanation (3.7); the drawer then colours a normal credit-card balance red (`ADD:103-107`).
- **S.15** The "Reconciled" vocabulary is used for three unrelated things: flag `*` in bulk edit, an unused ✓ status symbol, and CAS fund matching (9.25-9.27, 9.34).
- **S.16** Close and change-open-date never warn about consequences (balance left, postings outside the open period); the resulting Beancount errors appear only in the banner (8.4, 7.27).

## Observed in the running app (demo ledger copy, 2026-12-11)

Run: `scripts/oracle/launch_legacy.py` (via the harness's `generate_demo` + `stage_root`) on a fresh copy of the synthetic demo ledger under the scratchpad, port 18961, with the legacy `frontend/dist`; driven headless with Playwright; stopped afterwards. Writes below went to that copy only.

- **O.1** Default page shows the five roots collapsed, all virtual (grey italics, actions "—"); "Period:" label before the presets; INR in Indian grouping ("40,92,502.00 INR"). Screenshot 01.
- **O.2** Expanded, the Currencies column narrows and its chips stack vertically, so rows with securities grow to 4-5 lines tall. Screenshot 02.
- **O.3** Equity:OpeningBalances shows nothing for YTD (API: no currencies) but -722,250.85 USD and -485,000.00 INR all-time: S.1 confirmed.
- **O.4** Opening `/accounts?preset=All%20Time` directly leaves From/To blank ("mm/dd/yyyy"); they fill only when you click All Time. Screenshot 11.
- **O.5** The drawer's balance note read "For 2015-01-01 to 2026-12-11" after All Time; the custom field showed as "Account-Type: checking" (raw key title-cased). Screenshot 05.
- **O.6** Statement for a checking account: 738 rows, From/To filled with 12/30/2018 … 04/15/2026 (the first row is the pad entry dated the day before the opening assertion). Screenshot 06.
- **O.7** "New Balance Assertion" prefilled 12/11/2026 and 465471.83 (raw number, no grouping) for USD. Screenshot 08.
- **O.8** A wrong assertion (1.00 on 2025-06-01) was written without any warning; the row shows Fail, and expanding it shows "Balance failed for 'Assets:Liquid:Checking:ValleyCU': expected 1 USD != accumulated 409484.33 USD (409483.33 too much)". Screenshots 09-10.
- **O.9** The page then showed the red banner "Your ledger has 1 parsing error that may affect app functionality. / Open the details to see each error. / ▸ Show details", and the bell got a "1" badge: S.8 confirmed. Screenshot 11.
- **O.10** Delete dialog for a savings account: "This account has 34 associated transactions." with "Also delete 34 associated transactions" ticked. Screenshot 16.
- **O.11** Deleting the checking account (ticked) removed 738 transactions; the notices then listed 8 errors, "Invalid reference to unknown account …" for its leftover `pad`, `balance` lines and "Balance failed …": S.3 confirmed.
- **O.12** Closing an account holding 39,122.54 USD succeeded with no warning, and no Beancount error followed: 8.4 confirmed.
- **O.13** `PUT /accounts/<acct>` with `"currencies": []` answered success "Account '…' unchanged" and the constraint stayed `['USD']`; the UI would toast "Account Updated": S.4 confirmed.
- **O.14** `PUT` with `"close_date": ""` answered 422 "Request validation failed … input is too short": S.5 confirmed.
- **O.15** Balance Breakdown of Assets listed VOO 25.00, AAPL 25.00, VTI 30.00, … USD 1,799,461.67 last: S.7 confirmed; security units show with 2 decimals.
- **O.16** The legacy `/health` reports `app_version: 0.2.2` although the tree is v0.3.0 (cosmetic).
- **O.17** A "New demo content available" card (bottom right) overlaps the table on the demo ledger; it is demo-only.

## Screenshots (in the private archive)

Kept in the owner's private archive with the Accounts design session of 2026-12-11 (not in the repo):

- `01-accounts-default-ytd.png` default view (YTD, collapsed)
- `02-accounts-expanded-ytd.png` Expand All (YTD)
- `03-accounts-expanded-alltime.png` Expand All (All Time)
- `04-balance-tooltip.png` Balance ⓘ hover (tooltip may not have rendered)
- `05-detail-drawer.png` detail drawer, checking account
- `06-account-statement.png` Account Statement dialog
- `07-balance-assertions-list.png` Balance Assertions list
- `08-balance-assertion-add-form.png` New Balance Assertion form with prefill
- `09-balance-assertion-fail.png`, `10-balance-assertion-fail-expanded.png` a failing assertion and its message
- `11-banner-after-failing-assertion.png` the "parsing error" banner
- `12-create-account-empty.png`, `13-create-account-validation.png`, `13b-create-account-filled.png` Create Account
- `14-edit-account.png` Edit Account (savings, with investment details)
- `15-close-account.png` Close Account
- `16-delete-account.png` Delete Account with the default-ticked checkbox
- `17-balance-breakdown.png` Balance Breakdown (wrong default sort)
- `18-filter-closed.png` Status = Closed

## Screens not seen; screenshots wanted from the owner

From the owner's real v0.3 (they show states the demo cannot):

1. The Accounts page on the owner's own ledger at its usual zoom, expanded one or two levels (real depth, many currencies, closed accounts).
2. Dark mode of the Accounts page and of one dialog (only light mode was captured).
3. The Balance Assertions dialog in the edit state ("Edit Balance Assertion (date)") and the inline delete confirmation with "Also delete associated pad directive".
4. "Include pad directive" ticked, with the Pad Source Account dropdown open.
5. The drawer for an account with documents, banking details, a budget (current + past) and notes.
6. The Statement dialog for a multi-currency account (currency chips, two Amount/Balance pairs).
7. The banner's "Show details" expanded with real errors.
8. The OFX "Account X doesn't exist. Create it?" browser prompt, and an import refused with "Account does not exist in ledger".
9. Investments → Open Deposit with its "Will be written to your ledger" preview, and Setup & Metadata's account rows.
10. Any reconciliation workflow the owner actually used in v0.3 (e.g. editing assertions by hand in the file, or comparing with the bank in Fava), since the app itself has none: this matters more for the redesign than any screen.
