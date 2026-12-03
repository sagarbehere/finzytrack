# A: Transactions, appendix: the v0.3 transaction table inventory

The parity checklist of `A-transactions.md` Part A: everything v0.3's transaction table does, read from its code at tag `legacy-final` (`frontend/src/`, about 45 files) by an agent on 2026-12-03, and shown to the owner as https://claude.ai/artifact/1qEQ8mADaFyVYMWqJTPPTx. Copied here unchanged, with its numbering, so a slice or a review can cite "3.12". The mobile card layout is left out (CAP-TXN-CARDS is cut). 249 items in sections 1-10; section S repeats ten of them as the behaviours the owner called bugs ("The 10 behavior points you mentioned are all indeed and need to be fixed.", 2026-12-03, in session). The owner checked the list for gaps: "I skimmed it. The list looks alright." (2026-12-03, in session).

File references: TT = `components/common/TransactionTable.vue`, TV = `views/TransactionsView.vue`, IV = `views/ImportView.vue`, INV = `views/InvestmentsView.vue`; others by file name. They are evidence for reading the legacy code, not a template (ADR-0072).

## 1. Layout and rows (24)

- **1.1** Each transaction is a block of rows, one row per posting; the transaction-level cells (Info, #, Date, Flag, Payee, Memo, Narration, Tags/Links, checkbox) span all its posting rows. `TT:766-779`
- **1.2** Each transaction is its own table body, so scrolling or virtualization never splits a transaction. `TT:112-124`
- **1.3** A thicker indigo line marks the top and bottom of each transaction block. `TT:949-958`
- **1.4** Thin grey dividers between posting rows; cells have right and bottom grid lines. `TT:122, 960`
- **1.5** "#" numbers transactions 1..N in display order on a grey background; it renumbers when the in-table search narrows the list. `TT:741, 1046; flattenTransactionRows.ts:23-38`
- **1.6** Display order is what the page passes; Transactions loads newest date first, then by id. `useTransactionQuery.ts:168-170`
- **1.7** The table scrolls inside its own box (at most 600 px high) both ways, with styled scrollbars in light and dark. `TT:1388-1448`
- **1.8** The header row stays visible while scrolling inside the box. `TT:1490-1499`
- **1.9** The leftmost columns stay fixed when scrolling sideways: checkbox (44 px, Transactions only), Info (60 px) and #. `TT:1580-1688`
- **1.10** Fixed column widths; long Payee/Memo/Narration text wraps, and the edit box fills the cell height. `TT:1483-1530`
- **1.11** Every resizable column has a drag handle on its header's right edge (mouse and touch), indigo on hover or drag, width updates live. `TT:100-107, 1199-1200, 1456-1475`
- **1.12** A column cannot be made narrower than its minimum. `useTableColumns.ts:98-103`
- **1.13** Column widths are remembered across sessions. `useTableColumns.ts:126-128`
- **1.14** Default widths (px): Info 60, # 50, Date 120, Flag 60, Payee 150, Memo 150, Narration 200, Tags/Links 150, Account 180, Amount 100, Currency 80, Cost Amount 120, Cost Currency 100, Cost Date 120, Price Amount 120, Price Currency 100, Price Type 90, Balance 120, Actions 100; checkbox 44. `useTableColumns.ts:15-35`
- **1.15** Amount, Cost Amount and Price Amount are right-aligned; Actions is centred. `TT:961-970`
- **1.16** Account, currency and price-type dropdown lists can spill out of their cell. `TT:1533-1539`
- **1.17** From 100 transactions, only those near the view are drawn; spacer rows keep the scrollbar right. `TT:1211, 1250, 1282-1303`
- **1.18** It guesses 46 px per posting row, then measures; 6 extra transactions are drawn above and below. `TT:1212, 1260-1278`
- **1.19** The transaction being edited stays drawn even when scrolled away, so an open edit or dropdown is never lost. `TT:1252-1258`
- **1.20** Below 100 transactions everything is drawn at once. `TT:1284-1286`
- **1.21** Typing in one transaction does not redraw the others. `TT:710-716`
- **1.22** Dark mode throughout: colours, sticky backgrounds, scrollbars. `TT:1435-1448`
- **1.23** "Scroll to table" lands below the fixed top bar (130 px offset). `TT:1478-1481`
- **1.24** Narrow screens (under 768 px) switch to a card list; not covered here. `TT:83, 174`

## 2. Columns and column visibility (25)

- **2.1** Info (status symbols + details badge): always shown, not in the column menu. `useTableColumns.ts:16`
- **2.2** #: on by default.
- **2.3** Date: on by default.
- **2.4** Flag: off by default.
- **2.5** Payee: on by default.
- **2.6** Memo: off by default.
- **2.7** Narration: on by default; its placeholder reads "Description". `TT:746`
- **2.8** Tags/Links: off by default.
- **2.9** Account (per posting): on by default.
- **2.10** Amount (per posting): on by default.
- **2.11** Currency (per posting): on by default.
- **2.12** Cost Amount, Cost Currency, Cost Date (per posting): off by default.
- **2.13** Price Amount, Price Currency, Price Type (per posting): off by default.
- **2.14** Balance (running balance per posting): built but disabled ("Coming Soon"), never in the menu. `TT:797-819`
- **2.15** Actions: always shown, not in the column menu.
- **2.16** Checkbox column: Transactions page only (bulk edit); not in the menu. `TT:859-890`
- **2.17** Column menu: an icon button (sliders + chevron, tooltip "Show/hide columns") beside "Showing N". `ColumnVisibilityControl.vue:3-10`
- **2.18** Panel "Show Columns / Choose which columns to display": names in two columns, a green check on visible ones, click toggles. `ColumnVisibilityControl.vue:22-52`
- **2.19** The panel stays open while you toggle several; closes on the button, Esc or a click outside.
- **2.20** "Reset to defaults" restores default visibility and default widths together. `ColumnVisibilityControl.vue:54-62`
- **2.21** The panel opens right-aligned on Transactions, left-aligned elsewhere. `TV:71`
- **2.22** Column visibility is remembered across sessions. `useTableColumns.ts:122-124`
- **2.23** Visibility and widths are one setting shared by Transactions, Import and Investments. `useTableColumns.ts:37-63`
- **2.24** Column order is fixed (no reordering): checkbox, Info, #, Date, Flag, Payee, Memo, Narration, Tags/Links, Account, Amount, Currency, Cost…, Price…, Balance, Actions. `TT:737-764`
- **2.25** No sorting or per-column filters (the props exist but do nothing). `TT:260-261`

## 3. Status symbols and indicators (25)

- **3.1** The Info cell shows the details badge on top and the status symbols under it. `TT:821-848`
- **3.2** ⚠️ red "Transaction is unbalanced": always checked, first in order. `TransactionStatusIndicator.vue:64-73`
- **3.3** 👥 yellow, clickable "Potential duplicate transaction (click to review)": opens the duplicate review (Import, Investments). `:75-85, 166-170`
- **3.4** Green check-circle "High confidence auto-categorization (NN%)", 95% or more. `:90-97`
- **3.5** Indigo minus-circle "Medium confidence auto-categorization (NN%)", 50-95%. `:106-114`
- **3.6** Red exclamation-circle "Low confidence auto-categorization (NN%)", 50% or less. `:98-105`
- **3.7** No confidence symbol when no score is given (the AI categorizer never gives one). `:87-89`
- **3.8** Confidence symbols also show on Transactions after a bulk Autocategorize; they go on undo, save, reset, re-query or Clear selection. `TT:485-492`
- **3.9** ✓ green "Reconciled with bank statement": built, but no page feeds it, so never shown. `:118-127`
- **3.10** ⏳ indigo "Has pending edits": built, never shown. `:129-138`
- **3.11** ✏️ indigo "Transaction has been modified": differs from its last-saved state. `:140-149`
- **3.12** ✨ grey "New transaction": an imported transaction with no other symbol. `:151-160`
- **3.13** Order: unbalanced, duplicate, confidence, reconciled, pending, modified, new. `:162-163`
- **3.14** Details badge on Transactions: a panel icon that opens the side sheet, plus the document count when above 0. `DetailsBadge.vue:9-20`
- **3.15** Details badge on Import and Investments: a paperclip plus the document count. `DetailsBadge.vue:19-20`
- **3.16** The badge is grey when empty, indigo with documents (on Transactions also with editable metadata). `DetailsBadge.vue:7, 43-47`
- **3.17** Badge tooltip on Transactions: "N documents, M metadata fields · edit details", or "Edit details (documents and metadata)". `:49-55`
- **3.18** Badge tooltip on Import: "N documents", or "Attach a document". `:56`
- **3.19** Amount colours: green positive, red negative, grey zero or empty (Amount column only). `TT:727-734`
- **3.20** Modified transactions get an amber tint on their cells (Transactions only). `TT:1048-1052`
- **3.21** Dragging a file over a row highlights all posting rows of that transaction in indigo. `TT:148-150`
- **3.22** "Show changes": each changed cell shows the old value struck through in red over the new one in green; empty shows "(empty)" (Transactions only). `TT:155-158, 1014-1038`
- **3.23** The diff covers date, flag, payee, memo, narration, tags/links, account, amount, currency, cost and price; not metadata or documents. `TT:986-990`
- **3.24** A focused input or button in a cell gets a blue outline drawn above its neighbours. `TT:1546-1577`
- **3.25** In the summary, "Unbalanced" turns red above 0; "Potential duplicates" turns orange and clickable above 0. `TransactionTableSummary.vue:19-38`

## 4. Inline editing (41)

- **4.1** Cells are editable in every page; a read-only mode exists but no page uses it. `TT:263, 276`
- **4.2** Date: the browser's date picker; applied on change. `useTransactionColumns.ts:141-153`
- **4.3** Flag: a one-line text box, any text (no one-character check); applied on blur or Enter. `TT:743`
- **4.4** Payee, Memo, Narration: multi-line boxes (Enter adds a line), fixed size, scroll inside; applied on blur. `useTransactionColumns.ts:125-139`
- **4.5** Tags/Links: one box, space-separated #tag and ^link (Mac dead-key ˆ works); words without a prefix are silently dropped. `TT:747-750; useTransactionStore.ts:93-104`
- **4.6** Account: a searchable dropdown of open accounts only (closed hidden), case-insensitive substring match, sorted; no new names; "No accounts found matching "x"". `AccountDropdown.vue:56-105, 174-231`
- **4.7** Account and currency dropdowns show a spinner and are disabled while their lists load. `AccountDropdown.vue:20, 33-41`
- **4.8** Dropdown lists float above the table; the account list is at least 320 px wide; at most 15 rows high, then scroll. `AccountDropdown.vue:44-54`
- **4.9** Changing a posting's account that equals the transaction's source\_account also updates source\_account. `useTransactionStore.ts:106-119`
- **4.10** Amount: decimal keypad; only digits, one leading minus and one decimal point; applied on every keystroke. `TT:447-478`
- **4.11** Amounts show at least 2 decimals and keep more if written; trailing dots and zeros are kept while typing. `TT:455-460`
- **4.12** Clearing an amount leaves it empty; the balance check counts empty as 0. `transactions.ts:40`
- **4.13** Currency: a searchable dropdown of known codes; no new codes. `CommodityDropdown.vue:93-126`
- **4.14** Cost Amount and Price Amount: same input rules as Amount, no colour. `TT:754, 757`
- **4.15** Setting a cost amount the first time fills Cost Date with the transaction date. `useTransactionStore.ts:121-137`
- **4.16** Cost Currency and Price Currency: code dropdown with "(none)" to clear. `CommodityDropdown.vue:55-70`
- **4.17** Cost Date: date picker. `TT:756`
- **4.18** Price Type: "(none)", "@ (per-unit)", "@@ (total)". `PriceTypeDropdown.vue:36-82`
- **4.19** First posting row's Actions: × Remove posting, + Add posting, − Remove transaction (tooltips name them). `TT:903-924`
- **4.20** Other posting rows' Actions: × Remove posting only. `TT:925-935`
- **4.21** Remove posting does nothing, silently, on the last posting. `useTransactionStore.ts:161-167`
- **4.22** Add posting appends an empty posting with currency hard-coded to USD. `useTransactionStore.ts:146-159`
- **4.23** Remove transaction asks "Delete Transaction?" with Date, Payee, Narration and "This action will immediately update the ledger and cannot be undone."; red Delete, Cancel. `TT:1128-1153`
- **4.24** On Transactions that delete writes the ledger at once (not staged): "Transaction Deleted / Transaction has been removed from the ledger"; the total drops. `TT:1157-1172`
- **4.25** On Import and Investments it reads "Remove Transaction? / This will only remove it from the current import list." and only drops the row. `TT:1129-1150`
- **4.26** A failed delete shows "Delete Failed" (or "Remove Failed") with the server's message. `TT:1173-1177`
- **4.27** Balance check per currency: cost × units if a cost, else the price (@ or @@), else the amount. `transactions.ts:24-74`
- **4.28** Tolerance: half the smallest written decimal per currency (Beancount's rule), plus a small allowance for priced or costed postings. `transactions.ts:6-22, 76-82`
- **4.29** Unbalanced transactions are flagged but editing is never blocked.
- **4.30** "Edited" = differs from the last save in date, flag, payee, memo, narration, tags, links (order ignored), postings or metadata (documents included); "190.00" equals "190"; zero cost or price counts as empty; parser keys ignored. `transactionModification.ts:1-78`
- **4.31** Typing the old value back clears the modified mark. `useTransactionStore.ts:85-87`
- **4.32** "Save Changes (n)" bottom right, n = modified transactions; disabled when none; "Saving..." while saving. `TV:87-93`
- **4.33** Save sends only modified transactions (date, flag, payee, narration, memo, tags, links, postings with cost and price, metadata minus parser keys). `TV:255-267`
- **4.34** No front-end check before save for unbalanced or incomplete cost/price; the server decides. `TV:255-292`
- **4.35** After save: "Changes Saved / Successfully updated N transactions."; marks, staged list and selection cleared; notices re-checked. `TV:269-284`
- **4.36** A failed save is reported and the edits stay. `TV:285-289`
- **4.37** "Reset" bottom left re-runs the query and drops unsaved edits without asking. `TV:79-85, 248-253`
- **4.38** Leaving with unsaved edits asks "Unsaved Changes / You have N unsaved edits that will be lost if you leave this page." with Leave and Stay. `TV:294-306`
- **4.39** Closing or reloading the window with unsaved edits triggers the browser's warning. `TV:308-321`
- **4.40** Every edit is passed to the page at once, so its counts stay current. `TT:312-323`
- **4.41** New data from the page (a query or import) replaces the table and clears the selection. `TT:401-410`

## 5. Bulk edit (Transactions page) (31)

- **5.1** One checkbox per transaction, spanning its postings, in a sticky first column. `TT:856-890`
- **5.2** The header checkbox selects or clears all shown (after in-table search); a dash when some are selected. `TT:559-566`
- **5.3** Shift-click selects a range from the last clicked checkbox. `TT:535-552`
- **5.4** Selected transactions hidden by the in-table search stay selected and are still acted on. `TT:568-571`
- **5.5** The bulk bar appears above the table while something is selected: "N selected". `BulkActionBar.vue:1-7`
- **5.6** Autocategorize: fills the single Expenses:Unknown posting (configurable) of each selected transaction; "Categorizing…" meanwhile. `BulkActionBar.vue:10-17; TT:617-674`
- **5.7** It skips transactions with no unknown posting or with several; sends payee, memo, narration and the other posting's account. `autocategorize.ts:23-46`
- **5.8** Messages: "Nothing to categorize"; "Autocategorize complete / Categorized N transactions — X had no description…; Y skipped… Review and Save."; or "No transactions were categorized…"; engine warnings as separate toasts. `TT:625-673`
- **5.9** Its results are staged as one undoable entry, "Autocategorize N transactions". `TT:646-653`
- **5.10** Replace account: "From (accounts in selection)" and "To" (open accounts), note "Only postings matching "From" change."; Apply disabled until both set and different. `BulkActionBar.vue:19-38`
- **5.11** Replace account also updates source\_account when it named the old account. `bulkOperations.ts:77-91`
- **5.12** Tag: Add (type; Enter applies) or Remove (pick from tags in the selection); a leading # is stripped. `BulkActionBar.vue:40-56`
- **5.13** Link: Add or Remove the same way; a leading ^ is stripped. `BulkActionBar.vue:58-74`
- **5.14** Flag: "Reconciled (\*)", "Pending (!)", or any single character with Apply. `BulkActionBar.vue:76-91`
- **5.15** Payee: Set or Append (adds a space, then the text); Enter applies. `BulkActionBar.vue:93-108`
- **5.16** Narration: Set or Append; Enter applies. `BulkActionBar.vue:110-125`
- **5.17** Metadata: Set key = value, Remove a key (from keys in the selection), Rename a key. `BulkActionBar.vue:127-156`
- **5.18** Key rule: lowercase letter first, then lowercase letters, digits, - or \_; errors "Invalid key…", "That key is system-managed", "Invalid target key", "Target key is system-managed". `BulkActionBar.vue:289-306`
- **5.19** Bulk edit never touches the system keys id, content\_hash, source\_account, filename, lineno, \_\_tolerances\_\_. `bulkOperations.ts:41-51`
- **5.20** Bulk operations never change amounts, currencies, cost or price (by design). `bulkOperations.ts:1-15`
- **5.21** Each popover has Cancel and Apply; Apply closes it and clears its inputs; switching Add/Remove clears the value. `BulkActionBar.vue:215-321`
- **5.22** Only transactions the operation changes are touched; if none: "No changes / No selected transactions matched that operation." `TT:601-609`
- **5.23** Bulk changes are staged, not saved, and count toward "Save Changes (n)". `useTransactionStore.ts:178-191`
- **5.24** The selection stays after an operation, so you can chain several. `TT:601-609`
- **5.25** Delete (red): "Delete Transactions? / Delete N selected transactions? This immediately updates the ledger and cannot be undone."; deletes at once; "Transactions Deleted / Removed N transactions from the ledger". `BulkActionBar.vue:159-166; TT:676-708`
- **5.26** "Clear selection" empties the selection. `BulkActionBar.vue:168-173`
- **5.27** The "STAGED BULK CHANGES" panel above the table lists each operation, newest first, with "· N txns" and an Undo link. `OperationSummary.vue:1-30`
- **5.28** Labels: "Replace account X → Y", "Add tag #t", "Remove tag #t", "Add link ^l", "Remove link ^l", "Set flag !", "Set payee", "Append to payee", "Set narration", "Append to narration", "Set metadata k = v", "Remove metadata k", "Rename metadata a → b". `bulkOperations.ts:185-214`
- **5.29** Undo restores the affected transactions to just before that operation, which also reverts later edits to them. `useTransactionStore.ts:264-278`
- **5.30** The staged list empties once nothing is modified, and on save, reset or re-query. `useTransactionStore.ts:284-292`
- **5.31** "Show changes" / "Hide changes" (amber when on) appears whenever anything is modified, by bulk or by hand. `TT:56-66`

## 6. Details and documents (side sheet) (23)

- **6.1** Clicking the details badge slides a sheet in from the right over a dimmed backdrop; X, Esc or a click outside closes it. `TransactionDocumentsDrawer.vue:1-41`
- **6.2** Header: "Details", then "date · payee" (or the narration, or "Transaction"). `:26-33`
- **6.3** Metadata (Transactions only): key and value boxes per field, X "Remove field", "+ Add field"; empty: "No metadata fields yet." `:46-106`
- **6.4** Metadata edits apply on every keystroke and are staged; rows with an empty or invalid key are ignored. `:270-286`
- **6.5** Errors under a row: "Invalid key…", "Reserved key" (system keys, memo, document\*), "Duplicate key". `:261-268`
- **6.6** Each field is compared with the last save: green "new", or amber "was: "; removed keys listed struck through "(removed)". `:84-97, 232-259`
- **6.7** Memo and document keys are not shown as raw metadata. `metadataEditor.ts:21-37`
- **6.8** A collapsible "System (read-only)" section shows id, content\_hash, source\_account; long values cut off, full on hover. `:145-156`
- **6.9** The parser keys filename, lineno, \_\_tolerances\_\_ are never shown. `metadataEditor.ts:4-9`
- **6.10** Documents list: file name with a paperclip; a click opens an in-app preview; X "Remove document". `:108-139`
- **6.11** Empty: "No documents attached yet." `:137-139`
- **6.12** Removing a document only unlinks it (staged); the file stays until Settings' orphan sweep. `:306-309`
- **6.13** Upload zone: dashed box "Drop a file here or browse files", hint "Images and PDFs work best; any file type is accepted."; several files at once; highlights on drag. `DocumentUploadZone.vue:1-69`
- **6.14** During upload: spinner "Uploading…", disabled. `DocumentUploadZone.vue:41-50`
- **6.15** Each file is uploaded at once; the transaction date sets the file-name prefix and folder, the payee (or narration) the readable part. `useDocuments.ts:36-64`
- **6.16** The file is attached (staged) as document, document2, document3… with no gaps, renumbered on removal (Fava-compatible). `documentMeta.ts:1-88`
- **6.17** Attaching or removing a document marks the transaction modified; saved by Save (Transactions) or Register (Import, Investments). `TT:346-357`
- **6.18** Dropping a file on any row of a transaction uploads and attaches it there, without opening the sheet; works in every editable page; drags with no file are ignored. `TT:365-399`
- **6.19** Upload errors are reported and nothing is attached. `useDocuments.ts:57-61`
- **6.20** Preview shows images (png, jpg, jpeg, gif, webp, bmp, svg, avif) and PDFs inline; other types: "This file type can't be previewed inline. Use Download to open it." `DocumentPreviewModal.vue:41-59`
- **6.21** Preview has Download and X; Esc closes only the preview. `DocumentPreviewModal.vue:25-38, 94-110`
- **6.22** Linux desktop: PDF previews hint to install a PDF viewer or use Download. `DocumentPreviewModal.vue:61-74`
- **6.23** The sheet follows the live transaction, so the badge count and list update at once. `TT:329-338`

## 7. Search, filters and the summary (33)

- **7.1** In-table search "Search all transactions..." with a magnifier (Transactions only). `TT:37-52`
- **7.2** It matches, ignoring case: date, payee, narration, tags, links, any posting's account, currency or amount; not memo or metadata. `TT:498-519`
- **7.3** It filters only loaded rows, instantly, no server call.
- **7.4** "Showing N transaction(s)" counts what is shown after it. `TT:68-70`
- **7.5** The summary sits under the table in every page; hidden when the list is empty. `TransactionTableSummary.vue:1-5`
- **7.6** "Edited: N". `:32-35`
- **7.7** "Unbalanced: N". `:36-39`
- **7.8** "Net Flow:" (import pages): sum of the source\_account postings per currency, or "—". `:6-16, 82-102`
- **7.9** "Potential duplicates: N" (import pages); a click opens the review at the first one. `:17-31, 139-150`
- **7.10** "Account Totals:" posting amounts summed per account type (Assets, Expenses, …) and per currency. `:42-55, 119-137`
- **7.11** The summary follows the in-table search: it sums what is shown. `TT:201-205`
- **7.12** The filter panel sits above the table on Transactions. `TV:11-18`
- **7.13** Date buttons All Time, YTD, This Month; "More": Last Month, Last Quarter, Last Year, Last 30 Days, Last 90 Days, "Last N Days" + Go. `DatePresetSelector.vue:80-98, 255-269`
- **7.14** From and To date boxes. `DatePresetSelector.vue:107-131`
- **7.15** The active preset is highlighted; the default is "Last 90 Days". `TransactionFilterPanel.vue:351`
- **7.16** A preset only fills the dates; the query runs on "Apply Filters". `:389-392`
- **7.17** Search: payee or narration. `:14-25`
- **7.18** Amount Greater Than / Less Than: absolute value of any posting. `:27-53`
- **7.19** Payee Contains, Narration Contains, Account Contains (any posting), Tags Contains, Links Contains. `:55-118`
- **7.20** Currency: exact code, any posting. `:120-131`
- **7.21** Flag: Any Flag, "\* (Cleared)", "! (Pending)". `:305-309`
- **7.22** Account Type: All, Assets, Liabilities, Expenses, Income, Equity (any posting). `:311-318`
- **7.23** Year (2000-2100) and Quarter (Q1 (Jan-Mar) … Q4 (Oct-Dec)). `:183-221`
- **7.24** Documents: Any, With, Without, At least…, At most… (count box prefilled 1). `:223-258`
- **7.25** Max Results: default 1000, allowed 1-50000; invalid becomes 1000, above 50000 becomes 50000. `:261-275, 394-406`
- **7.26** Text filters ignore case and match anywhere; %, \_ and quotes match literally. `useTransactionQuery.ts:43-63`
- **7.27** "Clear Filters" empties every field (dates too) without re-querying; "Apply Filters" runs it, "Querying..." while busy. `:278-293, 408-429`
- **7.28** Over the limit: "Showing X of Y transactions / Increase Max Results or refine filters to see more." `TV:45-63`
- **7.29** The page opens on the last 90 days with Max Results 1000. `TV:323-335`
- **7.30** URL parameters fill the filters and run them: dateFrom, dateTo, search, payeeContains, narrationContains, accountContains, tagsContain, linksContain, currency, flag, accountType, amountGreaterThan, amountLessThan, year, quarter. `TV:151-178`
- **7.31** Ways in: the global search (search=); Accounts' "view transactions" (accountContains + dates; balance-sheet accounts drop the start date); dashboard links. `GlobalSearch.vue:133; AccountsView.vue:474-493`
- **7.32** Data is read through a read-only SQL query on the postings table. `useTransactionQuery.ts:188-193`
- **7.33** Loaded data limits: cost date not loaded; price type always "@"; memo from memo or ofx\_memo metadata. `useTransactionQuery.ts:238-248, 286-299`

## 8. Keyboard and focus (14)

- **8.1** F2 anywhere jumps to the first editable column of the first transaction and selects its text. `TT:1333-1358`
- **8.2** ↑/↓ in a transaction column (date, flag, payee, memo, narration, tags/links) moves to the same column of the previous or next transaction. `useTableKeyboardNavigation.ts:117-127`
- **8.3** ↑/↓ in a posting column moves one posting at a time, across transactions. `:128-157`
- **8.4** Inside multi-line Payee/Memo/Narration, ↑/↓ also move between cells (the caret cannot move between lines). `TT:1057-1098`
- **8.5** Alt+←/→ moves to the previous or next visible column; plain ←/→ move the caret. `:162-211`
- **8.6** From a transaction column into a posting column lands on the first posting; between posting columns keeps the posting. `:183-208`
- **8.7** While a dropdown list is open, ↑/↓/Enter/Esc go to the list (Alt overrides). `TT:1060-1069`
- **8.8** Arriving in a cell focuses its input and selects its text; in Actions, the first button. `:87-113`
- **8.9** Clicking anywhere in an editable cell focuses its input and selects its text. `TT:1100-1125`
- **8.10** Moving by keyboard to a transaction not drawn yet scrolls it into view first. `TT:1309-1317`
- **8.11** Tab and Shift+Tab follow the browser's normal order. `TT:1056-1098`
- **8.12** In bulk popovers, Enter applies Tag, Link, Payee and Narration when the box is not empty. `BulkActionBar.vue:49, 67, 102, 119`
- **8.13** Esc closes the sheet, popovers and dialogs; in the preview only the preview. `DocumentPreviewModal.vue:94-110`
- **8.14** Rows show no focus ring; only inputs do. `TT:1541-1544`

## 9. Differences per page (20)

- **9.1** Three pages use the table: Transactions, Import (its OFX, CSV, XLS, Email, Manual and AI tabs share one table) and the Investments review; Accounts and global search only link to Transactions. `TV:65-75; IV:190-198; INV:79-86`
- **9.2** Transactions: in-table search and bulk edit on (checkbox column, bar, staged list, Show changes, amber tint, sheet with Metadata and System); column menu right-aligned.
- **9.3** Import and Investments: no search, no selection or bulk bar; the sheet holds documents only behind a paperclip; menu left-aligned. `TT:194, 839`
- **9.4** Import and Investments pass import context: duplicate and confidence symbols, Net Flow and Potential duplicates in the summary, "remove from import" wording. `TT:256`
- **9.5** Import "Reset" restores the rows as first imported (Manual and Email tabs clear instead); "Autocategorize" above the table sets every row's second posting with duplicate detection, then "N transactions in Xs (AI/classifier/default)". `IV:140-155, 735-761, 819-853`
- **9.6** Import's autocategorize makes its result the new baseline, so it is not counted as "Edited". `IV:812-815`
- **9.7** Import: a dismissible yellow "Categorization warnings" panel. `IV:159-175`
- **9.8** Import: a "Processing transactions..." overlay while busy; the table stays editable. `IV:178-187`
- **9.9** Import: rows from several files and tabs pile up in one table until Register or Reset. `IV:344, 460, 552, 702`
- **9.10** Import rows start with two postings (source account and Expenses:Unknown, opposite amounts), flag "\*", source\_account metadata and external ids. `IV:361-443`
- **9.11** Manual tab: AI-parsed or blank transactions keep at least two postings. `IV:624-677`
- **9.12** Duplicate review "Potential Duplicate Found (i of n)": the new transaction (Date, Payee, Amount, Account) beside existing matches (Date, Payee, Narration, Amount, Account, ID, Match type), with previous/next. `DuplicateComparisonModal.vue:42-116`
- **9.13** "Keep This Transaction" moves on but leaves the mark; "Remove as Duplicate" drops the row. `DuplicateComparisonModal.vue:247-264`
- **9.14** "Register Transactions" commits all rows; with duplicates or unbalanced rows it first asks "Issues Detected" with counts, "Register Anyway" / "Go Back". `IV:203-237, 855-899`
- **9.15** Checks before commit: source\_account required; cost amount needs cost currency and the reverse; price amount needs price currency and type and the reverse. `useTransactionImporter.ts:95-147`
- **9.16** After commit: "Transactions Committed / Successfully committed N transactions"; table and tabs reset; notices re-checked. `IV:873-895`
- **9.17** Investments: "Clear" above, "Register" below; confirms only for unbalanced rows; "Registered / Successfully registered N transactions". `INV:63, 92-98, 166-234`
- **9.18** Investment drafts carry cost, cost date, price and price type, so those columns matter there. `investmentDrafts.ts:21-43`
- **9.19** Transactions: Save Changes and Reset below, the unsaved-changes guard, deletes hit the ledger at once. `TV:77-94, 294-321`
- **9.20** Ledger context (running balance, reconciled, pending) is supported but no page provides it. `TT:257, 494-496`

## 10. Other (13)

- **10.1** Loading: an animated 8-row placeholder where the table will be. `TV:20-41`
- **10.2** Empty: "No transactions found / Try adjusting your filters or select a different date range." `TV:97-106`
- **10.3** After a query the page scrolls smoothly to the table. `TV:227-233`
- **10.4** Query errors go to the app's error handler. `TV:221-225`
- **10.5** Pages scroll the table into view when rows are staged. `TT:1324-1331`
- **10.6** Confirm dialogs share one style: icon by kind, title, message, confirm and cancel; closing counts as cancel. `ConfirmDialog.vue`
- **10.7** Success, warning and error toasts throughout. `useNotifications.ts:6`
- **10.8** Delete and save refresh the account list, so balances elsewhere update. `useTransactionDeleter.ts:41-42`
- **10.9** No permissions: anyone using the app can edit, delete and save.
- **10.10** Limits: Max Results 1-50000 (default 1000); virtualization from 100 transactions; table box 600 px high.
- **10.11** Flag wording differs: bulk bar "Reconciled (\*)", filter "\* (Cleared)".
- **10.12** Pages can tell the table to: reset to imported rows, set a new baseline, mark all saved, rebuild baselines, add rows to the baselines, clear, scroll into view. `TT:1360-1383`
- **10.13** The mobile card list offers the same edit, document and duplicate actions (not covered). `TransactionCardList.vue`

## S. Behaviour you may not expect: the ten fixes S.1-S.10 (already counted above)

- **S.1** Running balance, reconciled ✓ and pending ⏳ are built but never fed by any page.
- **S.2** Row delete and bulk delete write the ledger immediately; everything else waits for Save.
- **S.3** Reset on Transactions drops unsaved edits without asking.
- **S.4** The loaded data loses cost date and the "@@" price type, so editing and saving a row may rewrite them.
- **S.5** Add posting hard-codes USD.
- **S.6** Column visibility and widths are one setting shared by Transactions, Import and Investments.
- **S.7** The in-table search skips memo and metadata; selected rows it hides are still acted on by bulk operations.
- **S.8** Duplicate "Keep" does not clear the mark, so Register still warns about that row.
- **S.9** Flag is free text in the table but one character in bulk edit.
- **S.10** Uploaded files reach the disk at once, even if the edit is never saved.
