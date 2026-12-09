# A: Import, appendix: the v0.3 import inventory

The parity checklist of `A-import.md` Part A: what v0.3's import does, by behaviour, read from the legacy worktree's code (HEAD `0b2f855d`, read only) on 2026-12-09 for S0277, and checked by running it once on a copy of the synthetic demo ledger (`scripts/oracle/launch_legacy.py` through `harness.generate_demo` and `copies.stage_root`, port 18977, offline). The screenshots are in `assets/A-import/v03/` (invented data only: the legacy demo generator's ledger and an invented eight-line CSV and three-line OFX; INV-23). A slice brief of the import vertical cites the item numbers it builds. The review table itself is the shared transaction table, whose inventory is `A-transactions-v03-inventory.md` (cited as "T 3.12"); only what Import adds to it is listed here.

File references: IV = `frontend/src/views/ImportView.vue`, CSVP/XLSP/OFXP = `components/import/{CSV,XLS,OFX}FilePicker.vue`, FP = `composables/useFilePicker.ts`, CP = `composables/useCsvParser.ts`, XP = `useXlsParser.ts`, OP = `useOfxParser.ts`, AD = `useAccountDetector.ts`, TI = `useTransactionImporter.ts`, EP = `components/import/EmailImportPanel.vue`, AIP = `AIImportPanel.vue`, MP = `ManualEntryPanel.vue`, DCM = `DuplicateComparisonModal.vue`, TSI = `components/common/TransactionStatusIndicator.vue`, RT = `components/settings/RulesTab.vue`, TR = `backend/app/api/routers/importer/transaction.py`, DD = `backend/app/services/duplicate_detector.py`, LM = `backend/app/core/ledger_manager.py`. They are evidence for reading the legacy code, not a template (ADR-0072).

## 1. The page (8)

- **1.1** Title "Import Financial Data", helper "Import transactions from account statements in various configured formats, or use AI for quick import". `IV:3-7`; screenshot `02-csv-tab.png`.
- **1.2** Six tabs in one card: OFX, CSV, XLS, Email, Manual, AI; OFX is open first. `IV:12-73`
- **1.3** Each tab is its own picker; switching tabs keeps the review table below, but the picker's own state (file, rule) is lost when its tab is left (the component is re-created). `IV:76-119`
- **1.4** The review table appears under the tabs as soon as any source has been sent to it ("Proceed"), and the page scrolls to it. `IV:122, 348-356`
- **1.5** Rows from several files and sources pile up in one table (append, never replace). `IV:341, 428`
- **1.6** Nothing survives leaving the page or a restart: the staged rows live only in the page's memory (CAP-IMP-SESSION-PERSIST is new for v0.4). `IV:261-272`
- **1.7** Mouse only for the tabs, the pickers and the buttons; no page shortcuts beyond the table's own (T 8.x) and ⌘↵ in the Manual box. `IV`, `MP:20`
- **1.8** After a successful Register the toast "Transactions Committed / Successfully committed N transactions", the table clears, every picker resets, and the server notices are re-read (new ledger errors show in the bell). `IV:760-777`

## 2. Sources: OFX/QFX (11)

- **2.1** A drop zone "Upload OFX/QFX File", drop or "browse files"; only `.ofx` and `.qfx` names are taken. `OFXP:33`, `OP:47-51`
- **2.2** Parsed in the browser (`ofx-js`); only the first statement of a file is read (bank or credit-card block). `OP:94-99`
- **2.3** "File Details": Transactions (count), Date Range (DTSTART-DTEND, else the posted dates), Balance (LEDGERBAL, else AVAILBAL, else 0). `OFXP:122-139`; `07-ofx-details.png`
- **2.4** The balance is shown and used for nothing else.
- **2.5** Currency from CURDEF, else USD (a silent default, L4.M3). `OP:118`
- **2.6** The account is detected from the file's institution and account id through `ofx_mappings.yaml`; when none matches: "No matching account found. Please verify account details." with the account field pre-set to `Expenses:Unknown`. `AD`; `07-ofx-details.png`
- **2.7** "Learn Account" saves the mapping (institution, FID, type, account id, currency → Beancount account) into `ofx_mappings.yaml`, and offers to create the account when it does not exist (CAP-IMP-OFX-CREATE-ACCT, cut). `AD:113-175`
- **2.8** Each line: payee = NAME, else PAYEE, else "Unknown Payee"; memo = MEMO, else CHECKNUM; amount = TRNAMT with its sign as in the file; date = the first 8 digits of DTPOSTED through the browser's `Date` (a time zone can move it a day, L8.M-12). `IV:367-374`
- **2.9** No sign flip option (a card statement that writes charges as positive imports them backwards, L4.M4).
- **2.10** FITID is kept as `external_id` (type OFX) for duplicate matching. `IV:407-412`
- **2.11** "Proceed" sends the lines to the review table with the chosen account and currency.

## 3. Sources: CSV and XLS/XLSX with rules (22)

- **3.1** A "CSV Rule" (or "XLS Rule") select lists the rule files as "Name (default account)", with Reload (re-read the folder) and a cog to Settings → Import Rules. `CSVP:3-69`, `FP:76-84`; `02-csv-tab.png`
- **3.2** No rules: "No CSV rules found. Learn how to create CSV rule files" with Reload and the cog. `CSVP:13-31`
- **3.3** A rule file that fails to load is listed in a yellow box: "1 rule file could not be loaded: <file> — <reason>". `CSVP:71-90`
- **3.4** The drop zone shows only after a rule is chosen ("Upload CSV File … Using rule: <name>"). `CSVP:92-130`
- **3.5** Choosing a rule pre-fills the account (`default_account`) and currency (`default_currency`, else USD) and re-parses a file already chosen. `FP:118-133`
- **3.6** Only `.csv` names (CSV) or `.xls`/`.xlsx` (XLS) are taken. `CP:13`, `XP:15`
- **3.7** "File Details": Transactions, Date Range, Rule; a preview of the first five lines (Date, Payee, Narration, Amount, Memo) with "Showing first 5 of N transactions". `CSVP:205-248`; `10-csv-details.png`
- **3.8** Account (Assets and Liabilities only, typing allowed) and Currency (typing allowed); "Account not found in ledger. Create it first or select a different account." when the typed account is not open. `CSVP:250-270`, `FP:96-100`
- **3.9** "Proceed" is enabled once an account and a currency are set; the account need not exist (only the hint warns). `CSVP:272-279`
- **3.10** The rule format (YAML, one file per rule in `config/csv_rules/` or `config/xls_rules/`): `name`, `separator`, `encoding`, `skip_lines_start`, `skip_lines_end`, `date_format` (strftime tokens), `decimal_separator`, `columns` (1-based: `date`, `amount` or `amount_debit` + `amount_credit`, `payee`, `narration`, `memo`), `default_account`, `default_currency` (default USD), `negate_amounts`; XLS adds `sheet_index` or `sheet_name`. `backend/app/schemas/csv_schemas.py`, `templates/rules/*.yaml`
- **3.11** Shipped example rules for two Indian banks (CSV and XLS) and one US bank (CSV) (CAP-IMP-SEED-RULES).
- **3.12** CSV parsing in the browser (PapaParse) with the rule's separator and encoding. `CP:74-86`
- **3.13** A row is **silently skipped** when it is shorter than the date column, its date is empty or does not match the format, its amount is empty or unreadable, or both debit and credit are empty; nothing counts or lists the skipped rows (INV-14, L4-04). `CP:111-140`
- **3.14** Debit/credit columns: when the credit cell has any text it wins, so a row with `0.00` in the credit column and a real debit imports as +0.00 (L4-03). `CP:117-127`
- **3.15** Amount text: with a decimal comma every `.` is removed first; then every character except digits, `.` and `-` is dropped, so "1,234.50 Dr" reads as +1234.50 (the "Dr" sign is lost), and "(12.00)" is negative. `CP:151-165`
- **3.16** `negate_amounts` flips every amount (for card statements that print charges as positive).
- **3.17** XLS/XLSX read in the browser (SheetJS) as formatted cell text (`raw: false`), so a date cell is read as the spreadsheet shows it. `XP:81-104`
- **3.18** Payee, narration and memo are trimmed cell text; an empty payee becomes "Unknown Payee" in the table. `IV:445`
- **3.19** The narration column's text lands in Narration (CSV/XLS), while OFX leaves Narration empty. `IV:470`, `IV:392`
- **3.20** No reference column: CSV/XLS lines carry no external id, so duplicates are found only by date, amount and payee (§8).
- **3.21** The parse error card: "<file> Failed to parse file", with "Please ensure you selected a valid CSV file and the correct rule."; zero lines: "No transactions found in the CSV file with the selected rule." `CSVP:196-203`, `CP:22`
- **3.22** Changing the rule (in Settings) is not seen until Reload. `FP:135`

## 4. Sources: Email (14)

- **4.1** A profile select ("Select an account…": one email rule file per bank account), From and To dates (From defaults to today minus the profile's `lookback_days`, else 7), a Currency field pre-set from the profile, a Regex/AI switch, Test Connection, Reload, a cog, Fetch. `EP`; `04-email-tab.png`
- **4.2** "Email import is not enabled." with a link to Settings when the feature is off. `EP`
- **4.3** Profiles that fail to load are listed with their file and reason; "No email rules found." with a docs link. `EP`
- **4.4** Fetch streams progress ("progressState.message") and then shows: Emails fetched, Transactions parsed, Unmatched, Extraction errors, and a warning when the fetch was cut short (truncated). `EP:225-245`
- **4.5** Tables "Unmatched emails" (From, Subject, Date, Reason) and "Extraction errors" (Subject, Rule, Reason). `EP:247-290`
- **4.6** Lines found are sent to the review table at once ("Email fetch complete: N transactions parsed from M emails"); none: "No transactions found in the selected date range." `EP:436-452`
- **4.7** The account comes from the profile (`beancount_account`), the currency from the field. `IV:487-495`
- **4.8** The amount arrives signed by the rule's `amount_sign`. `IV:510`
- **4.9** Each line carries `source_rule` and, when found, an external id (a UPI/IMPS/NEFT reference or the message id) for matching. `IV:526-534`
- **4.10** Regex mode extracts with the rule's patterns; AI mode sends the email body to the configured model (CAP-IMP-EMAIL-AI).
- **4.11** IMAP credentials come from `${ENV}` references in the rule file. `backend/app/email_import/rule_parser.py`
- **4.12** Every email line is written as cleared (`*`); there is no pending state for card authorizations.
- **4.13** Reset with email rows clears the whole table and the email panel (no file to re-derive from). `IV:633-639`
- **4.14** Test Connection reports the server's answer in a line under the buttons. `EP`

## 5. Sources: Manual and natural language (10)

- **5.1** Helper: "Describe a transaction in plain language and let it be parsed automatically, or add a blank row to fill in manually." `15-manual-tab.png`
- **5.2** "Describe a transaction": "Use $ or ₹ to hint the currency, or select one below for the default. AI can make mistakes — review output carefully. Data shared with AI". `MP:13`
- **5.3** Without a model: "AI not configured. Set a model under AI in Settings to enable natural language parsing." and the box is disabled.
- **5.4** Placeholder "e.g. Paid $45 for dinner at Olive Garden on chase"; "Parse & Add" with ⌘↵. `MP`
- **5.5** One description may give several transactions (a transfer leaving and arriving on two dates) and investment events (assembled drafts). `IV:620-655`
- **5.6** Warnings from the parse are listed under the box with a heading; none returned: "The AI did not return a transaction. Try rephrasing." `MP:41-50, 126`
- **5.7** "or add a blank row": Source Account and Currency, then "Add Transaction" adds a two-posting row; the second posting is `Expenses:Unknown` (CAP-IMP-BLANK). `MP:52-75`, `IV:575-585`
- **5.8** An AI posting without an account takes the source account; a missing amount stays empty (null), never 0. `IV:560-566`
- **5.9** The new rows join the same review table and baselines. `IV:657-668`
- **5.10** The typed account may not exist (typing allowed).

## 6. Sources: AI file import (9)

- **6.1** "AI is not configured. Set a model under AI in Settings. Learn more." when no model is set. `06-ai-tab.png`
- **6.2** "Upload File for AI Parsing" with "Data shared with AI": CSV, TSV, XLS/XLSX, PDF, EML and images. `AIP`
- **6.3** A PDF password field: "(if the file has one)", "The PDF is opened on this computer. The password is not saved or sent to the AI." `AIP:151-161`
- **6.4** A mutual-fund CAS is recognised and handed to "Investments → Import statement" without being sent to the model. `AIP:113-118`
- **6.5** Account and Currency fields as in CSV.
- **6.6** "Parse with AI"; progress text while the model works. `AIP`
- **6.7** The answer holds cash lines and investment drafts; both join the review table. `IV:420-432`
- **6.8** When the model cannot read PDFs, text is extracted on this computer and sent instead (CAP-IMP-AI-PARSE).
- **6.9** No declared date order, period check or sign anchor (L4-09).

## 7. The review table in import mode (16, beyond T)

- **7.1** "Reset" (left) and "Autocategorize" (right, primary) above the table. `IV:125-145`; `11-review-table.png`
- **7.2** Each new row's second posting is the configured "unknown" account (`Expenses:Unknown` by default) with the opposite amount: an invented default (INV-15). `IV:376-384`, `TR:58`
- **7.3** The Info column: 📎 attach a document; ✨ new; 👥 possible duplicate (click to review); a confidence mark after Autocategorize: ✓ at 95% or more, a red ! at 50% or less, a medium mark between; ⚠️ unbalanced; ✏️ changed. `TSI:60-160`; `12-after-autocategorize.png`
- **7.4** The footer: Net Flow (sum of the source amounts), Potential duplicates, Edited, Unbalanced; then "Account Totals" per root (T 7.10). `14-register-confirm.png`
- **7.5** "Showing N transactions" and the column menu (T 2.x).
- **7.6** Reset re-derives the rows from the parsed files (every edit lost, without asking, T S.3) or, for manual and email rows, clears everything. `IV:630-653`
- **7.7** Autocategorize sends every row (payee, memo, narration, source account) to the classifier or the AI engine and **replaces the second posting's account on every row**, whatever the user had chosen and whatever the row is (L4-01). `IV:680-701`
- **7.8** The classifier ignores the amount's direction: on the demo run a salary credit was given an expense category (L4-08). `12-after-autocategorize.png`
- **7.9** With categorization off, every row gets the unknown account and no confidence. `TR:76-78`
- **7.10** Duplicates are checked **only** by Autocategorize: a table that was never autocategorized shows "Potential duplicates: 0" and registers duplicates without a word. `TR:111-127`; compare `11-review-table.png` and `12-after-autocategorize.png`
- **7.11** Autocategorize's toast: "Autocategorize complete: N transactions in Xs (classifier|AI|default)"; warnings in a dismissible yellow panel "Categorization warnings". `IV:149-168, 724-731`
- **7.12** A loading veil "Processing transactions..." covers the table while a request runs. `IV:172-181`
- **7.13** Removing rows asks "Remove Transactions?" (Remove), and only drops them from the import. `TT:682-701`
- **7.14** Clicking 👥 opens the duplicate dialog (§8).
- **7.15** "Register Transactions" (green, below the table). `IV:198-209`
- **7.16** Rows added mid-categorize can lose their result or fail the run (L8-12). `IV:665-678`

## 8. Duplicates (9)

- **8.1** Tier 1, external id: the same id and the exact same amount on any ledger transaction, whatever wrote it ("A UPI reference is the same transaction whether it came from email, CSV, or OFX"). `DD:45-78`
- **8.2** Tier 2, content hash of date, payee, amount, source account and narration against the legacy `content_hash` meta (only entries v0.3 itself wrote). `DD:150-178` (ADR-0027 rejects reviving it; I5)
- **8.3** Tier 3, fuzzy: the **exact** date, the exact amount, the same source account, and payee similarity above 80% (best of four rapidfuzz scores). A line posted a day later than the ledger's date is never matched. `DD:81-127`
- **8.4** The source account of an existing transaction is its `source_account` meta, so a hand-written entry without it is seen only by its account fallback (L4-05). `DD:96-100`
- **8.5** One match per line; two identical lines can both match the same existing entry (no one-to-one assignment). `DD:180-238`
- **8.6** Two identical lines in the same import are never compared with each other, and staging the same file twice is not noticed (L8-11).
- **8.7** The dialog "Potential Duplicate Found", "n of N": New Transaction (Date, Payee, Amount, Account) beside Existing Transaction (Date, Payee, Narration, Amount, Account, ID, Match: external_id|exact_content|fuzzy). `DCM`; `13-duplicate-modal.png`
- **8.8** "Keep This Transaction" keeps the row but leaves its mark (T S.8); "Remove as Duplicate" drops it from the import; the dialog walks to the next duplicate and closes after the last. `IV:930-955`
- **8.9** No "transfer counterpart" or "settles a pending entry" outcome (CAP-IMP-TRANSFER-PAIR is new).

## 9. Register (9)

- **9.1** With possible duplicates or unbalanced rows: the dialog "Issues Detected": "The following issues were detected: • N potential duplicate transaction(s) • N unbalanced transaction(s) Do you want to proceed with registering all transactions anyway?" with "Go Back" and "Register Anyway". `IV:225-236, 278-291`; `14-register-confirm.png`
- **9.2** Otherwise it registers at once; there is no preview of the change and no Undo.
- **9.3** The server checks every posting's account and date (`validate_postings`) and refuses the whole batch on the first bad one. `TR:168-176`
- **9.4** An integral amount is written with two decimals (`45` → `45.00`, FIX-L3-05); a `@@` total price is rounded to a unit price (FIX-L3-02). `TR:183-213`
- **9.5** Each transaction gets `id` (UUIDv7), `content_hash` and `source_account` meta, `external_id`/`external_id_type` when known, `memo` when not empty; client-supplied meta passes through (M28). `TR:240-262`
- **9.6** Tags and links typed in the table are sent in the request (`CommitTransaction.tags`, `.links`) but the router does not pass them to `create_transaction_with_ids`, so they are not written (L4-06). `TR:240-250`
- **9.7** The write rewrites the whole ledger from its parsed entries (`append_entries` → `_write_and_export`), with a backup. `LM:523-532`
- **9.8** New ledger errors refuse the write unless the request says `acknowledge` (the "Register anyway" path). `LM:523-528`
- **9.9** No re-check for duplicates at commit; registering the same file twice writes everything twice (L4-02).

## 10. Rules in Settings (8)

- **10.1** Settings → Import Rules, with sub-tabs CSV, XLS/XLSX, Email, OFX; "Manage import rule files for each format. View documentation. To rename a rule file, create a new one and delete the old." `RT`; `16-settings-rules.png`
- **10.2** A file list ("FILES", "+ New") and an editor pane ("Select a file from the list or create a new rule").
- **10.3** The editor is the raw YAML in a text area with Delete, Cancel, Save; New starts from a commented template. `18-rule-editor-sample.png`
- **10.4** An example file can be attached to the editor ("Change file", ×); a preview shows the file's rows with row and column numbers so the column indexes can be read off (CAP-IMP-RULE-EDITOR).
- **10.5** The preview shows the raw file, not what the rule makes of it (v04_note: the preview runs the rule and shows the resulting drafts).
- **10.6** OFX: the raw YAML of `ofx_mappings.yaml` (CAP-IMP-OFX-MAPPINGS, cut: bank ids move to the account's `open`).
- **10.7** Unsaved edits are guarded when leaving the route but not when switching the sub-tab (L9.M-1, L9.M-3).
- **10.8** The AI assistant can write CSV, XLS and email rules (`write_csv_rule` and siblings): it validates against the schema and saves the file after the user confirms a file name, with no preview of the result on the file and no Undo (CAP-AI-RULES).

## S. What the run showed (the evidence behind Part A's list)

- **S.1** 7.10: an exact duplicate of a ledger entry is invisible until Autocategorize runs ("Potential duplicates: 0" in `11-review-table.png`, "1" in `12-after-autocategorize.png`).
- **S.2** 7.7 and 7.8: Autocategorize put the salary credit on an expense account and gave seven of eight rows the same expense account (the salary among them), each with a low-confidence mark.
- **S.3** 7.2 and 2.6: every new row and the OFX account field start on `Expenses:Unknown`.
- **S.4** 2.3, 2.4: the OFX balance (5,261.40) is shown and then unused.
- **S.5** 9.1: "Register Anyway" registers the duplicate too; nothing records that the user chose it.
