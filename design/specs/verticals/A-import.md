# A: Import, design

- **Status:** draft (S0277, 2026-12-09, written on `lane/import` at 6fb1adc0). Step 1 of the owner's per-vertical routine (Reviews below): the orchestrator takes "Discussion points for the owner" to the owner first, then the persona reviews run on the amended draft. Nothing here is decided beyond what the cited ADRs decide; every choice the owner has not made is an improvement candidate (IC) or a discussion point (Q).
- **Name:** lane A's first vertical (roadmap §1, Phase L, Lane A: A1 `import.parse_file`, A3 `import.propose_commit`, then the import screens, AI-written parsing rules and natural-language entry). The file takes the lane's letter (README). Matching balances is the next vertical of the lane, Reconciliation (`reconcile.status`, `find_gaps`, `propose_fix`), with its own design; this one touches it only where the two share the matcher (Part B, B.3) and the statement's closing balance (Q8).
- **Capabilities built here:** CAP-IMP-OFX, CAP-IMP-CSV, CAP-IMP-XLS, CAP-IMP-RULES-TABULAR, CAP-IMP-RULE-EDITOR, CAP-IMP-SEED-RULES, CAP-IMP-REVIEW, CAP-IMP-SESSION-PERSIST, CAP-IMP-AUTOCAT, CAP-IMP-DEDUPE, CAP-IMP-TRANSFER-PAIR, CAP-IMP-BUCKETS, CAP-IMP-ANCHOR-CHECK, CAP-IMP-COMMIT, CAP-IMP-BLANK, CAP-IMP-OFX-DETECT; the AI path of CAP-AI-RULES (through MCP). **Placed by a discussion point:** CAP-IMP-EMAIL, CAP-IMP-EMAIL-RULES, CAP-IMP-EMAIL-AI, CAP-IMP-EMAIL-TRIAL, CAP-IMP-FX-PENDING (Q6); CAP-IMP-AI-PARSE, CAP-IMP-NL (Q5); CAP-RECON-IMPORT-CHECK, CAP-RECON-AUTO-ACCEPT (Q8). **Not here:** CAP-IMP-CAS-HANDOVER (the Investments lane), CAP-RECON-STATEMENT and CAP-RECON-THROUGH (Reconciliation), CAP-IMP-OFX-CREATE-ACCT and CAP-IMP-OFX-MAPPINGS (cut).
- **ADRs and invariants relied on:** ADR-0027 (the pipeline, anchor postings, matching, tiered categorization, rules), ADR-0026 (the metadata contract, `import-key`), ADR-0028 (reconcile mode of the same pipeline), ADR-0073 (operations first, MCP, the trail and Undo once), ADR-0072 (parity, one design pass, review weight), ADR-0067 (integrity blocks, accounting advises), ADR-0038 and its amendment of 2026-12-03 (direct save), ADR-0033 (untrusted content, plan binding), ADR-0017 (`.finzytrack/rules/`, machine-local `local/<key>/`), ADR-0021 (AI off until configured; secret names), ADR-0024 (account kinds from the backend), ADR-0023 (dates, number grouping), ADR-0071 (mock-up before build), ADR-0035 (the UI kit); INV-13, INV-14, INV-15, INV-16, INV-18, INV-22, INV-23, INV-33.
- **Reads with:** `verticals/A-transactions.md` (the review table is its import review mode, board 8, already approved: "Yes, you have my go-ahead on the table design.", 2026-12-03), `verticals/S-U2-changes-activity.md` (ChangeView, ProposalReview, Undo, Activity), `shared-layer.md` §2 (operations), §3 (trail, Undo), §4.3 (files), `write-path/intent-table.toml` (rows `import.commit`, `import.link-element`, `import.settle-pending`, `import.bank-id-migration`), `visual-language.md`.
- **v0.3 evidence:** the inventory `A-import-v03-inventory.md` (116 items in sections 1-10 and five notes from the run, cited "V 3.13"), and twelve screenshots of v0.3's import on the synthetic demo ledger in `assets/A-import/v03/` (taken with the oracle launcher on a copy; invented data).
- **Mock-up:** `assets/A-import/mockup.html`, one self-contained rendered page (no network), nine boards: faithful and re-imagined, identical content, and board 2b after the owner's discussion (Part A, "The mock-up").

## Part A: what the user can do, and how

### Jobs
Each with its capability row. "You" is the person at the window; "an agent" is an outside AI client over MCP (Claude Desktop and the like).

1. **Import a bank or card statement file** (CSV, XLS, XLSX, OFX, QFX) into the account it belongs to, and register its lines as transactions (CAP-IMP-CSV, CAP-IMP-XLS, CAP-IMP-OFX, CAP-IMP-COMMIT).
2. **See that every line of the file was read**: how many lines became transactions, which rows were not transactions (a header, a total), and which rows could not be read, with the row number and why (CAP-IMP-BUCKETS, INV-14).
3. **Know the file was read right**: when the statement states its opening and closing balance, opening + lines = closing is checked and shown (CAP-RECON-IMPORT-CHECK, its check half).
4. **Never register a line twice**: lines already in the ledger, whoever wrote them (an earlier import, your own typing, an email alert), are found and left out; a possible match waits for your decision; registering the same file twice adds nothing (CAP-IMP-DEDUPE, L4-02, L4-05).
5. **Recognise a transfer between your own accounts**: the second statement's line that is the other side of a transfer already in the ledger is not added again (CAP-IMP-TRANSFER-PAIR).
6. **Give each line its other side** (the category: an expense, an income, another of your accounts), by hand, in bulk, or from suggestions that say where they come from, never overwriting your choice (CAP-IMP-AUTOCAT, L4-01, L4-08).
7. **Import several files in one go** (checking and card for the same month) and register them as one change with one Undo (CAP-IMP-REVIEW).
8. **Stop and come back**: the import in progress survives leaving the page and restarting the app (CAP-IMP-SESSION-PERSIST).
9. **Undo a whole import** once, from the toast or Activity (CAP-DATA-UNDO; S-U2).
10. **Make or fix a parsing rule** for a bank's file layout, seeing what the rule makes of a sample file while editing it (CAP-IMP-RULES-TABULAR, CAP-IMP-RULE-EDITOR, CAP-IMP-SEED-RULES).
11. **Add a single transaction by hand** in the import's table (CAP-IMP-BLANK).
12. **Let an agent do all of it**: "import this statement" with a file path; the agent parses, settles categories, proposes, applies, and replies with the Activity link; you review and can undo (ADR-0073; CAP-AI-PROPOSALS).
13. **Let an agent write a rule** for a new bank layout from a sample file, tried on the file before it is saved, saved as a change you can undo (CAP-AI-RULES, AI path).
14. **Let an agent import what no rule reads** (a PDF statement, a screenshot, a pasted list, "I paid 45 for dinner on the card") by reading it itself and handing Finzytrack the lines (Part A "The AI path"; CAP-IMP-AI-PARSE, CAP-IMP-NL through MCP).
15. **Remember which bank account a file belongs to**: the OFX account id and the bank's account number live on the account's `open` line, so the next file picks its account by itself (CAP-IMP-OFX-DETECT).

Not jobs of this vertical: "my balance doesn't match, find what is missing" (Reconciliation, next); importing broker and mutual-fund statements (Investments lane); email alerts and the in-app AI tab (placed by Q5 and Q6).

### The parity list
`A-import-v03-inventory.md` lists what v0.3 does (sections 1-10). Each item is kept as v0.3 has it unless a fix below (F1-F14) or an improvement candidate the owner accepts (IC1-IC12) changes it. Items that move out of this vertical: §4 (email, Q6), §6 and 5.2-5.6 (AI tab and the natural-language box, Q5), 6.4 (CAS, Investments), 2.7's account creation and 10.6 (cut rows).

### What did not work well in v0.3
Fixes F1-F14 are the review's findings or the run's evidence; each is decided by an ADR, a capability row's v04_note or an invariant, so none is a question. They are listed so the reviewers and the owner see what changes.

| Fix | v0.3 (inventory item) | v0.4 | Decided by |
|---|---|---|---|
| F1 | Unreadable rows are silently skipped (V 3.13) | Every row lands in a bucket with counts; rejected rows listed with row number and reason | INV-14, CAP-IMP-BUCKETS |
| F2 | Duplicates checked only by Autocategorize (V 7.10, S.1); never at Register (V 9.9) | Checked when the file is read and again in the Register's plan; already-registered lines skipped and reported | ADR-0027, L4-02 |
| F3 | Fuzzy matching needs the exact date, sees only entries with `source_account` (V 8.3, 8.4), never assigns matches one to one (V 8.5) | Posting-level on the anchor account against every entry, a date window, one-to-one assignment | ADR-0027, L4-05 |
| F4 | New rows' other side is `Expenses:Unknown` (V 7.2, 2.6) | The other side is an empty slot that says "Choose a category"; nothing is invented (Q2 for what Register does with an empty slot) | INV-15 |
| F5 | Autocategorize overwrites every row's second posting (V 7.7) and ignores direction (V 7.8) | Only empty slots are filled; amount and direction are features; each suggestion shows its source | ADR-0027, L4-01, L4-08 |
| F6 | Debit/credit with `0.00` in the credit column imports as +0.00 (V 3.14); "Dr" and U+2212 signs lost (V 3.15) | One amount parser for every source, every sign form, exact Decimal, written scale kept | L4-03, L3-11 |
| F7 | OFX: first statement only, no sign flip, USD when CURDEF is missing, dates through the browser's time zone (V 2.2, 2.5, 2.8, 2.9) | Every statement of the file; a per-rule sign flip; no currency default (the source or the account's own currency, else the row asks); civil dates | L4-16, L4.M3, L4.M4, L8.M-12 |
| F8 | Accounts can be typed freely and need not exist (V 3.8, 3.9, 5.10) | The account must be an open Assets or Liabilities account over the lines' dates; chosen from the ledger's accounts | CAP-IMP-ANCHOR-CHECK, INV-15 |
| F9 | Staged rows are lost on leaving the page (V 1.6) | A persisted session on this computer | CAP-IMP-SESSION-PERSIST |
| F10 | Reset drops every edit without asking (V 7.6) | Per source: "Read again…" asks first; edits are kept unless the user says so | T S.3, L8-11 |
| F11 | Register rewrites the whole ledger (V 9.7), writes `id`, `content_hash`, `source_account` and client meta (V 9.5), drops tags and links (V 9.6), rewrites scale (V 9.4) | Inserts only, spliced into the routed file; meta only from ADR-0026 (`import-key` and the four optional keys); tags and links kept; amounts as written | ADR-0026, ADR-0009, L4-06, INV-06 |
| F12 | Register has no preview and no Undo (V 9.2); "Register Anyway" leaves no record of the choice (S.5) | Direct save with the review dialog when something needs a look; one change, one Undo, one entry in Activity with the acknowledged warnings | ADR-0073, ADR-0038 amendment, S-U2 |
| F13 | Duplicate "Keep" leaves the mark (V 8.8) | ⌥K keeps and clears it | A-transactions S.8 |
| F14 | The rule editor's preview shows raw cells only (V 10.5); unsaved guard misses sub-tabs (V 10.7) | The preview runs the rule and shows the resulting lines and buckets; one unsaved guard | CAP-IMP-RULE-EDITOR v04_note |

### Improvement candidates
Each is a plain choice the owner can accept or reject. "Value" is what the user gains; "cost" is agent days on top of the parity build, as a range. The discussion points (end of file) put the bigger ones as questions; the rest are accepted with the design unless the owner says otherwise.

| ID | Change | Value | Cost | In Q |
|---|---|---|---|---|
| IC1 | **One drop zone for every file**, in place of v0.3's OFX/CSV/XLS tabs; each file's four choices (format, rule, account, currency) are **pre-filled and always visible; manual selection is the fallback** (board 2b): what Finzytrack detects (by the rule's file-name pattern, its header line, or the OFX account id on an `open`) is filled in and says where it came from, what it cannot detect shows "Choose…", and any choice can be changed | One step fewer per file; no wrong-tab errors; daily import becomes drop, glance, Register; never stranded: the worst case is v0.3's form with nothing filled in | +1-2 d (rule matching and its tests) | Q1 |
| IC2 | **A source row per file** (board 2b; board 2's card in the first draft): the four choices, **pre-filled and always visible; manual selection is the fallback**, and one status sentence at normal size ("38 lines read · matches the statement's balance"), the counts and the statement check in its details (board 3), closed when green and opened by themselves on a problem; several rows in one import | Answers "was everything read?" at a glance (INV-14) and shows which account each row belongs to (L4-07) | included in the parity build (it is the buckets' face) | Q1 |
| IC3 | **Register with empty categories**: refuse until each line has its other side, with one bulk action "Put the remaining N in…" (you pick the account in that import) | Nothing invented, nothing guessed; still one step to clear a batch | +0.5 d | Q2 |
| IC4 | **Possible duplicates settled in the table** (Enter compares under the row, ⌥K keep, ⌫ leave out) instead of v0.3's dialog; Register with unsettled ones follows the review rule | Faster with the keyboard; already approved in A-transactions board 8 | included | Q3 |
| IC5 | **Stamp the match on the existing entry**: when you confirm a possible duplicate or a transfer's other side, the statement's reference is added to the existing transaction's `import-key` in the same change, so next month's overlapping statement recognises it at once | Overlapping statements stop asking the same question every month | +2-3 d (`import.link-element` in the commit's plan) | Q9 |
| IC6 | **Categories from your own history first** (ADR-0027 tiers): your explicit rules, then "last time this merchant went to …" from the ledger (a consistent merchant fills the slot; a mixed one offers ranked choices), then the classifier; each suggestion says its source | Fewer wrong suggestions than v0.3's classifier alone (S.2); explainable | +3-5 d over porting the classifier | Q4 |
| IC7 | **The agent reads what rules cannot** (PDF, screenshot, pasted text, a sentence) and hands Finzytrack the lines through one operation, `import.stage_rows`, into the same session, buckets and checks | The AI import and natural-language entry work through Claude Desktop now, without an AI setting in Finzytrack | +1.5-2 d | Q5 |
| IC8 | **Rules saved as changes**: a rule written or edited (by you or an agent) is saved through propose and apply, listed in Activity, and can be undone once | AI-written rules are safe (INV-13); a broken edit is one Undo away | +3-5 d (config writes in the trail, shared with dashboards) | Q7 |
| IC9 | **Bring in v0.3's rule files**: "Copy rules from Finzytrack 0.3…" reads a v0.3 `config/` folder you point at and copies its CSV and XLS rule files into this workspace, unchanged (the reader keeps v0.3's format) | The owner's working rules arrive in one step | +1 d | Q7 |
| IC10 | **The statement's closing balance recorded at Register**: when the source states it and the check passes, "Also record the statement balance (5,261.40 at the end of 2026-03-15)", written as a `balance` dated 2026-03-16 adds a Beancount `balance` line in the same change (ADR-0028's auto-accept rules) | Each import moves "reconciled through" forward; the daily job ends with matching balances | +2-3 d, after Reconciliation's A2 | Q8 |
| IC11 | **Read again with another rule** keeps the lines' edits where the line is the same (same date, amount, reference), and asks first | Fixing a rule mid-import does not throw away the categories already chosen | +1 d | — |
| IC12 | **The rule editor as a form with the YAML beside it** (columns picked by clicking the sample's header, date format chosen from what the sample's dates fit) | Writing a rule without reading the docs | +2-4 d | — (later, unless the owner wants it now) |

### Screens and flows
One page, **Import** (sidebar ⌘2, list-page template, visual-language §6), and the rule editor (Settings → Import rules, or "Edit rule…" from a source). The review table is the Transactions grid in its import review mode (A-transactions, board 8), with its own column settings. Boards 1-8 and 2b of the mock-up show every state below.

**Layout, re-imagined (boards 2-5; IC1, IC2):**
1. **Page header:** "Import", helper "Add statements, check every line, then register them." Main action on the right: "Register 37 transactions ⌘S" (disabled with its reason until there is something to register).
2. **Sources** (a row of cards, one per file or source, then an "Add" card): the "Add" card is the drop zone: "Drop statements here (CSV, XLS, XLSX, OFX, QFX) or choose files… ⌥F", and under it "Add a transaction by hand ⌥B". Dropping several files makes several cards.
3. **A source card** shows: the file name; the account it belongs to, as the account name with its type badge (from the backend, ADR-0024); the rule ("Rule: Demo checking", "OFX", or "Read by Claude Desktop"); the dates ("2026-03-02 to 2026-03-14"); the bucket line "8 lines · 2 not transactions · 0 could not be read"; the statement check when there is one ("Statement: 3,732.95 + 1,528.45 = 5,261.40 ✓" or "Statement says 5,261.40; the lines add up to 5,191.40: off by 70.00. A line may be missing."); its state ("Already in your ledger: 1 · Needs review: 2"); a ⋯ menu: Change account…, Change rule…, Edit rule…, Read again…, Remove from import…, Show rows that are not lines.
4. **The review table** (the grid, import mode): one row per posting, the anchor posting first (statement-sourced fields read-only: date, amount, the anchor account; ADR-0027), the other side under it. Columns: checkbox, Status, #, Date, Payee, Narration, Account, Amount, Currency; Memo, Tags and links, Source in the column menu. Above it: chips "All 37", "Needs review · 2", "Needs a category · 5", "Already in your ledger · 1", "Left out · 0". The bulk bar (A-transactions) adds "Put the remaining N in…" (IC3) and "Suggest categories" (IC6).
5. **Footer** (the grid's totals, D7): per source account and currency "In 2,400.00 · Out 871.55 · Net +1,528.45", then the per-root totals.

**Board 2b, the source rows** (after the owner's discussion of 2026-12-09; it replaces items 2-3's cards when the owner picks it; items 1, 4 and 5 stay). Each file gets one row: its name, Remove…, then v0.3's four choices as ordinary dropdowns, then one status sentence at normal size. **Format** (CSV, XLS/XLSX, OFX/QFX; detected from the file's contents). **Rule (bank)** (the workspace's rules for that format, each shown with its account, and "Make a rule…"; detected from the file name or the header line; "Not needed for OFX"). **Account** (open Assets and Liabilities accounts, F8; from the rule, or detected from the OFX account id; "Remember this bank account" when chosen by hand for an OFX file, job 15). **Currency** (the account's currencies first; from the account, or from the OFX file). Under each, where the value came from ("detected from the file name", "from the rule", "chosen by you"); what was not detected shows "Choose…" (v0.3's manual path). Choosing a format narrows the rules; choosing a rule fills account and currency, still changeable. A change reads the file again at once and keeps the categories of lines that stay the same (same date, amount and reference, IC11); when edited lines would read differently it asks first (IC11), and ⌘Z undoes the change. The status sentence: green "8 lines read · matches the statement's balance. Details"; amber "5 lines read · 1 line could not be read"; red "No rule fits this file: choose a rule to read it, or make a rule…" (with the file's first line to help choose) or "Which account is this statement for? Choose one to read its 3 lines.". **The file's details** (board 3: rows read, not transactions and not readable, and the statement check worked out; owner, 2026-12-09): closed when the status is green, with a "Details" link; when a line cannot be read or the statement check is off, they open by themselves under the file's row with the problem at the top (the row number, the raw line, the reason, how far the statement is off, and Edit rule…, Leave it out, or ⌥B to add it by hand), then the counts and the check; "Hide details" closes them. Nothing important hides behind a click. Above the chips, **one banner** when anything in the files needs you ("2 things need your attention before Register", one item per problem with "Go to it", which moves the focus to that control): a file not read yet, a line that could not be read, a statement that does not add up. Each is cleared by fixing it or by one explicit choice ("Leave it out"); Register is disabled with "2 things need your attention first" until then. Empty categories keep Register's own refusal (Q2 A) and an undecided possible duplicate stays a warning in the review (Q3 A). The table below is the preview of what was read, as in v0.3. Board 2b shows four states: (a) everything detected, (b) nothing detected, (c) detected wrong and fixed, (d) a line that could not be read and an OFX file with no known account.

**Layout, faithful (board 1):** v0.3's page in v0.4's look: the six tabs, the rule select with Reload, the file card with "File details" and a 5-row preview, Account and Currency, Proceed; under it Reset, Autocategorize, the table and Register. The same content as boards 2-5 so the owner can compare.

**Flow 1: a daily file import** (boards 2-5).
1. Drop `march.csv` on the Add card (or ⌥F, choose the file). The card appears at once with "Reading…".
2. Finzytrack sniffs the format and picks the rule: by the rule's `match` (file-name pattern or header line, IC1) for CSV/XLS; for OFX by the account id on an `open` (CAP-IMP-OFX-DETECT). One fits: the card fills in. None fits: "No rule fits this file." with "Choose a rule…" and "Make a rule…". Several fit: "2 rules fit this file. Choose one." The account comes from the rule's account or the OFX id; when none: "Which account is this statement for?" with the account picker (Assets and Liabilities, open over the lines' dates; F8).
3. The rows appear in the table; duplicates are already marked (F2): exact matches go to "Already in your ledger" and are left out; possible ones carry the duplicate status and "Needs review".
4. Settle what needs a look: ⌥N goes to the next row needing review; on a possible duplicate Enter opens the comparison under the row (the new line beside the match: date, payee, amount, account, "2 days apart, same amount, payee 91% alike, from your own entry of 2026-03-04"); ⌥K keeps it (imports it, clears the mark), ⌫ leaves it out.
5. Give categories: type in the Account cell (the account combobox; existing accounts first, a suggestion marked **new** only from the suggesting tiers, INV-15), fill down (⌘D), bulk Replace account, or "Suggest categories" (fills empty slots only, each suggestion with its source: "Your rule", "Last 6 times", "Classifier 82%").
6. ⌘S Register. Nothing needs a look: it saves at once, toast "Saved 37 transactions. 1 already in your ledger was left out. Undo" (the words of A-transactions board 8 and S-U2). Something needs a look (a possible duplicate kept unsettled, a new ledger error, a broken reconciled balance): the review dialog (ProposalReview) opens with ChangeView, saving only on "Save with 2 warnings ⌘↵" (S-U2's button).
7. After Register the sources and table clear, the session is deleted, and the page shows "Nothing to import. Drop statements here…" with a line "Last import: 37 transactions, 14:32. Show in Activity".

**Flow 2: two files in one import** (board 2): drop the checking CSV and the card OFX together. Two cards; the table shows both, each row's anchor account from its own card (L4-07). The card's payment "−500.00 PAYMENT THANK YOU" and the checking line "−500.00 CARD PAYMENT" are offered as one transfer (Payee: as in the checking file; Checking −500.00, Card +500.00) when both are in the same import and match one to one; ⌥K keeps them apart if they are not.

**Flow 3: a file no rule reads** (board 6). "No rule fits this file." → "Make a rule…" opens the rule editor with the file as the sample. Or ask an agent (the AI path).

**Flow 4: add one by hand** (CAP-IMP-BLANK): ⌥B adds an empty (blank) transaction at the top of the table with today's civil date, the account of the focused source (or the picker), two postings, focus in Payee. It is a line like the others; it has no statement source, so all its fields are editable.

**Flow 5: come back later** (board 7): leaving the page keeps the import; the sidebar's Import item shows a dot. After a restart, the page opens on it with a strip "Import in progress since 2026-03-15 at 14:02: 2 files, 37 lines. Continue editing below, or Discard import…". Sessions older than 14 days are deleted, and the page says so once ("An unfinished import from 2026-02-20 was removed after 14 days.").

**Flow 6: the rule editor** (board 6). Settings → Import rules lists the workspace's rules (valid ones, then the ones that cannot be read, each with its reason, V 3.3). Opening one shows the YAML on the left and, once a sample file is chosen (or the file that opened it), the result on the right: the bucket line, the first 20 lines as the table will show them, and the rejected rows with their reasons; it updates as you type (after a pause of 300 ms). Save (⌘S) saves the rule as a change (IC8, Q7); Cancel asks when there are unsaved edits. "New rule" starts from the commented template. The editor refuses to save a rule that does not parse, with the field and the reason.

**Discard and remove** (INV-16): "Remove from import…" on a source and "Discard import…" ask first ("Discard this import? 2 files and your edits to 37 lines will be lost. Your ledger has not been changed.", focus on Cancel). They touch only the session on this computer, never the ledger.

**States** (board 7):
- **Empty:** "Nothing to import. Drop statements here (CSV, XLS, XLSX, OFX, QFX) or choose files." and "Add a transaction by hand".
- **Reading a file:** the card says "Reading…" (after 300 ms), "Still reading…" after 2 s; the rest of the page stays usable.
- **A file that cannot be read at all:** the card in the error look: "This file could not be read: <reason>." (not a format Finzytrack knows; an OFX file with no statement; a spreadsheet with no sheet named "<name>"; larger than 50 MB) with "Remove". Nothing else changes.
- **Every row rejected:** "No line of this file could be read with rule <name>. 42 rows could not be read." with "Show the rows", "Choose another rule…", "Edit rule…".
- **The ledger changed while importing** (another save, an outside edit): the duplicate marks are checked again on their own; the strip "Your ledger changed. Duplicates were checked again: 1 more line is already in your ledger." Register always checks again in its plan (F2).
- **Register failed:** the dialog or the toast says "Not registered." with the reason; the import is kept.
- **Register cannot tell:** as ProposalReview's "Cannot tell", with the plan held (S-U2); the import is kept until the outcome is known, so registering again cannot double it (its plan re-checks duplicates anyway).
- **Agent import running:** nothing on this page; an agent's import appears in Activity when applied. An agent's session that was never registered is listed under the sources as "Claude Desktop's import (not registered)" with Open and Discard… (so it can be finished or thrown away by hand).

**Keyboard map** (INV-33; board 8). The page's letter shortcuts take ⌥, as the grid's (owner, 2026-12-04). Every key has a visible button or menu item.

| Keys | Where | Does |
|---|---|---|
| ⌥F | page | Choose files to import (the system file dialog) |
| ⌥B | page | Add a blank transaction by hand (⌥A stays the grid's "add a posting"; ⌥N in import mode is "next needing review", A-transactions) |
| ⌘S | page | Register (the review opens instead when something needs a look) |
| Tab | page | Sources → banner → chips → table → footer; the table is one Tab stop |
| Tab | a source row (board 2b) | Format → Rule → Account → Currency, then the status's link, then the next file (Rule is skipped for OFX); each an ordinary dropdown: ↓ or Space opens, typing filters, Enter picks, Esc closes unchanged |
| ← → | sources (board 2's cards) | Move between source cards; Enter opens the card's details; `.` or Shift+F10 its ⋯ menu |
| ⌥N | table | Next row needing review |
| Enter | table, on a duplicate | Open the comparison under the row |
| ⌥K | table | Keep (import it; clears the mark) |
| ⌫ | table | Leave out of this import (the row stays visible as "Left out", ⌥K brings it back) |
| ⌥C | table | Suggest categories for the selection (empty slots only) |
| everything else | table | As the Transactions grid (A-transactions keyboard map) |
| ⌘S, Esc | rule editor | Save the rule; Cancel (asks when edited) |
| ? | anywhere | All keys |

### The AI path
Through MCP (shared-layer §4), with the same operations the window calls (ADR-0073 decision 1). An agent never sees the review dialog (S-U2: "Agents never see this dialog"); it proposes, then applies by naming the plan (INV-13), and replies with the summary and the Activity link; it asks you in the chat first only when the proposal has warnings (shared-layer §4.4).

**A statement with a rule:**
1. You: "Import ~/Downloads/march.csv." The agent calls `import_parse_file {path}`. Finzytrack reads the file itself (by path, desktop and loopback only, at most 50 MB; §4.3), picks the rule and account, and answers the session id, the buckets, the statement check and the first page of lines. The file's raw text is never sent back (every text from the file is marked untrusted).
2. The agent reads `import_drafts_list {session_id, needs: review}`, decides possible duplicates (`import_drafts_update {keep | leave_out}`), fills categories (`import_categorize` for suggestions, then `import_drafts_update {account}` for the rest).
3. `import_propose_commit {session_id, reason}` returns the Proposal (summary, net effect, the transactions, skipped duplicates, warnings).
4. `changes_apply {plan_id, preview_hash}` registers it; the agent replies "Registered 37 transactions to Assets:Bank:Checking, 1 left out as already in your ledger. Review or undo: <link>".
5. You open the link: the change's page (S-U2) with Undo.

**A statement no rule reads** (IC7): the agent reads the PDF, screenshot or pasted text itself and calls `import_stage_rows {anchor_account, currency, date_order, rows: [{date, amount, payee?, narration?, memo?, reference?}], statement?: {opening?, closing?, as_of?}}`. Finzytrack checks every row with the same parsers and rules (a date that does not exist, an amount that is not a number, a sign that contradicts the declared statement direction: rejected with a reason, L4-09), buckets them, matches duplicates, and the flow continues at step 2. The source card says "Read by Claude Desktop" so you know no rule did it.

**A sentence** ("I paid 45.00 for dinner on the card yesterday"): the agent calls `transactions_add` (built, S0236) for one transaction, or `import_stage_rows` when it should be checked for duplicates against the card's statement lines.

**A new rule:** the agent calls `import_rules_try {path, rule}` until the buckets show every row read, then `import_rules_propose_save {name, rule}` and `changes_apply` (IC8). Without IC8 (Q7, option A) the agent returns the rule text and you save it in the editor.

**What the agent cannot do:** create an account (INV-15: it may suggest one, marked new, which you create in the Accounts lane's form or accept in a proposal that names it; Part B B.2), write any metadata of its own (ADR-0026), or apply before U2-11 lifts `AGENT_APPLY_NOT_YET` on real ledgers (Part B, risks).

### Finance meaning
Plain words first, then one worked example used across the mock-up. Every amount is exact `Decimal` in the currency's written scale (ADR-0023 formatting; INV-02).

- **The anchor posting and its sign.** Each statement line becomes one posting on the statement's own account (the anchor). The sign is the account's change as Beancount counts it: money into a bank account is +, out is −; on a card or loan (a Liabilities account) a purchase is − (you owe more) and a payment is + (you owe less). Many card statements print purchases as positive; the rule's sign flip (`negate_amounts`, and for OFX the same switch, F7) turns them the right way. Example: the card statement row "CORNER BAKERY 42.50" (a purchase) becomes `Liabilities:Card −42.50 EUR`; its other side `Expenses:Food +42.50 EUR`.
- **The other side** (the category) balances the anchor: the same amount with the opposite sign. "Needs a category" means that side is still empty.
- **Statement check** (when the source states balances): opening balance + the sum of the lines = closing balance. Example (board 3): opening 3,732.95 + (−42.50 −18.20 +2,400.00 −96.10 −12.00 −250.00 −63.75 −389.00 = +1,528.45) = 5,261.40, and the statement says 5,261.40: ✓. If it said 5,331.40, the card shows "off by 70.00: a line may be missing or misread". It checks the parse, not the ledger; whether the ledger's balance matches the statement is Reconciliation's. An OFX file gives the closing balance only, so the check is shown as "Statement closing balance: 5,261.40 on 2026-03-15" with nothing to add up.
- **Bucket counts** are counts of rows, not money: lines + not transactions + could not be read = rows in the file (after the rule's skipped header and footer rows, which are counted as "not transactions").
- **Already in your ledger / possible duplicate.** A line matches an existing posting on the same account with the same amount, dated within the window (default 3 days either side; a card purchase is often posted a day or two after it was made), one to one. Exact: the same reference (OFX id, UPI reference) or the same `import-key`. Possible: amount and window match, the reference is missing on one side; the comparison says how far apart the dates are and how alike the payees are. Example: the line "2026-03-04 −389.00 Honda Financial Services" matches your own entry of 2026-03-04 for −389.00 on the same account: possible duplicate, 0 days apart, payee 100% alike.
- **Transfer's other side.** Example: your savings statement was imported first and wrote `Assets:Bank:Savings +250.00 / Assets:Bank:Checking −250.00`. The checking statement's line "−250.00 TRANSFER TO SAVINGS" then matches the existing `Assets:Bank:Checking −250.00` posting: it is already in your ledger, as the other half of that transfer, and is left out.
- **Footer In / Out / Net** per source account and currency: In is the sum of positive anchor amounts, Out of negative ones, Net their sum. Example: In 2,400.00, Out −871.55, Net +1,528.45, which equals the statement check's sum of lines. Per-root totals as the Transactions footer (A-transactions "Finance meaning").
- **Net effect** in the review and in Activity: the change per account and currency that registering makes (ChangeView). Example: Assets:Bank:Checking +1,528.45; Expenses +... ; Income −2,400.00 (on income, − means you earned more, S-U2's sign line).
- **Suggestion confidence** ("Classifier 82%"): how sure the classifier is, not a money figure; "Last 6 times" counts your own earlier transactions with that merchant.
- **Oracles:** Beancount's own load for every registered amount and the net effect (the contract's candidate load); v0.3 on the same files for parsed amounts and dates (`scripts/oracle`, harness mutator `import_append`, inventory V 3.12-3.17 as characterised behaviour, with F6's fixes as recorded differences); hand-checked fixtures for each sign form, each date format and the debit/credit cases.

### Out of scope
- **Matching balances and finding what is missing** (CAP-RECON-STATEMENT, CAP-RECON-THROUGH, `reconcile.*`): Reconciliation, lane A's next vertical (roadmap §1). The import shows the statement check only (job 3); recording the balance is Q8.
- **Broker, mutual-fund and CAS statements** (CAP-IMP-CAS-HANDOVER, ADR-0032): the Investments lane, after the owner's investments discussion (ADR-0072 amendment).
- **Email alerts** and **the in-app AI tab and sentence box**: placed by Q6 and Q5; this draft designs their place on the page (a "From email" and "Type it" entry on the Add card) but no flow.
- **Creating an account from the import** (CAP-IMP-OFX-CREATE-ACCT, cut): an account is created in the Accounts lane; a suggested new account is shown marked new (INV-15) and created only there or by a proposal that names it.
- **The v0.3 `ofx_mappings.yaml` editor** (cut); its consented one-time migration to `open` metadata (`import.bank-id-migration`) belongs to workspace adoption, deferred by ADR-0072 decision 1; this vertical writes the bank id on one account when you choose "Remember this bank account" (job 15).
- **Splitting a line into several categories** in the import: the grid's Add posting (⌥A, in import mode too) already does it; no import-specific flow.
- **Saved column mappings per bank beyond rules**, scheduled imports, bank connections (none in v0.3; ADR-0072 decision 1).

## Part B: how it is built

### B.1 What exists and what is missing
- **Exists:** the operations kernel and registry (S-O), MCP exposure generated from it (S-M), the plan store with the binding and per-caller quotas, `changes.apply` and the trail (S-W1b), Undo of one change (S-W2, landing), `transactions.add` and the engine producer `txn.add` (S0235, S0236: one transaction, no metadata), the mirror's `posting_metadata_json` and `source_account` columns (surface.toml), the DataTable with cell mode, AccountCombobox, ProposalReview and `useProposal`, ChangeView, the toasts and dialogs.
- **Missing, built here:** the `importing/` slice (backend), the readers, the parsers' import half, the session store, the matcher, the categorizer, the RuleStore, the `import.commit` producer (engine), `files.upload`, the Import page and the rule editor (frontend).
- **Missing, outside this vertical but needed by it:** (1) **config writes through propose and apply** (the trail's records are `target: "ledger"` only, `app/platform/trail.py`; needed by IC8 and by lane B's dashboards); (2) **the Transactions grid's Part B** (A-transactions Part B "not written yet": the draft, bulk actions, the posting editor), which the import review mode reuses; (3) **agent apply on real ledgers** (U2-11 lifts `AGENT_APPLY_NOT_YET`) and **the promotion of `import.commit`** (the owner's one line, as W2e for `txn.add`).

### B.2 Operations (data and routes)
All in `backend/src/app/importing/operations.py` (shared-layer §2.1), served as HTTP and MCP tools by the registry. Kinds: `stage` writes only machine-local session state; `propose` makes a plan; the only apply is `changes.apply`. Every text that came from a file is `UntrustedText`.

| Operation | Kind | Input | Output | Errors (new codes in bold) |
|---|---|---|---|---|
| `files.upload` | HTTP only, multipart (`POST /api/w/{ws}/files`), `x-ft-writes: none` | one file, ≤ 50 MB | `{upload_id, name, size, sha256}` | **`FILE_TOO_LARGE`**, **`FILE_TYPE_UNKNOWN`** |
| `import.parse_file` | stage | `{file: {path} \| {upload_id}, session_id?, anchor_account?, rule?, reason?}` | `{session_id, source: {source_id, kind, rule, anchor_account, currency, dates, buckets, statement}, drafts_page}` | **`FILE_UNREADABLE {why}`**, **`RULE_NONE_FITS`**, **`RULE_SEVERAL_FIT {rules}`**, **`ANCHOR_NEEDED`**, **`ANCHOR_NOT_OPEN {account, dates}`**, `ACCOUNT_UNKNOWN`, **`SESSION_UNKNOWN`** |
| `import.stage_rows` | stage | `{session_id?, anchor_account, currency, date_order, rows[], statement?, reason?}` | as `parse_file` | as above, **`ROWS_TOO_MANY`** (10,000) |
| `import.add_blank` | stage | `{session_id?, anchor_account?, date?}` | the new draft | `ANCHOR_NOT_OPEN` |
| `import.drafts.list` | query | `{session_id, source_id?, needs?: review \| category \| duplicate \| left_out, cursor?}` | `Page[Draft]` | `SESSION_UNKNOWN`, `CURSOR_STALE` |
| `import.drafts.update` | stage | `{session_id, edits: [{draft_id, set: {account?, payee?, narration?, tags?, links?, flag?, decision?: keep \| leave_out}}]}` | the changed drafts | **`DRAFT_FIELD_READ_ONLY {field}`** (statement-sourced), `ACCOUNT_UNKNOWN` |
| `import.categorize` | stage | `{session_id, draft_ids?}` | `{filled, offered, left_empty, by_source}` | — |
| `import.sources.remove`, `import.sources.reread` | stage | `{session_id, source_id, rule?}` | the session | `SESSION_UNKNOWN` |
| `import.sessions.list`, `import.sessions.get` | query | `{}` / `{session_id}` | sessions with their owner (window or agent client), age, counts | — |
| `import.sessions.discard` | stage | `{session_id}` | `{}` | — |
| `import.propose_commit` | propose (mutator `import.commit`; with IC5 also `import.link-element`; with IC10 also `balance.add`) | `{session_id, reason?}` | `Proposal` plus `{skipped: [{draft_id, matched: {content_hash, date, account}}], left_out, empty_slots}` | **`DRAFTS_INCOMPLETE {draft_ids}`** (empty slot, Q2), `ACCOUNT_UNKNOWN`, `WORKSPACE_NOT_READY`, `PLAN_QUOTA` |
| `import.rules.list`, `import.rules.get` | query | `{}` / `{name}` | rules (valid, and unreadable with reason) | — |
| `import.rules.try` | query (`transport="post"`) | `{file, rule}` | buckets, first 20 drafts, rejected rows | **`RULE_INVALID {field, why}`** |
| `import.rules.propose_save`, `import.rules.propose_delete` | propose (target config; IC8) | `{name, rule}` / `{name}` | `Proposal` (the rule file's diff) | `RULE_INVALID`, **`RULE_NAME_TAKEN`** |
| `accounts.propose_bank_id` | propose (`account.update-meta` on the `open`; job 15) | `{account, ofx_bank_id?, account_number?}` | `Proposal` | as the intent row |

**The Draft** (one contract, generated to TypeScript, L4-15): `{draft_id, source_id, row (the file's row number), date, txn_date?, payee, narration, memo?, reference?, anchor: {account, amount, currency} (read-only when statement-sourced), other: [{account?, amount, currency, suggested?: {account, source: rule | history | classifier, confidence?, new?: bool}}], tags, links, flag, status: {needs: [category | review], duplicate?: {kind: exact | possible, matches: [{content_hash, date, payee, amount, account, days_apart, payee_likeness, written_by?}]}, transfer_of?, decision?: keep | leave_out}, original?: Amount (a foreign-currency line)}`. A suggested account marked `new` carries the closest existing accounts beside it (INV-15).

**The buckets** (INV-14): `{rows, lines, not_transactions: [{row, why: header | footer | blank | total | skipped_by_rule}], rejected: [{row, column?, why, cell?: UntrustedText}]}`, with `rows = lines + len(not_transactions) + len(rejected)` held by a property test on every adapter.

**The session** (backend table `importing.core.session`, ARCHITECTURE §7, pure transitions): `created → reading → reviewing ↔ revalidating → proposed → committed | discarded | expired`. Stored per workspace in `local/<key>/import-sessions/<session_id>/` (ADR-0017: machine-local): `session.json` (sources, drafts, decisions; replaced atomically per stage call) and the uploaded files (needed by Read again). One open window session at a time per workspace (a second Import page joins it); each agent client may hold its own (limit 4, oldest discarded first, as the plan quotas). A session whose plan was applied is marked committed when `changes.get` says `applied`, then deleted; `not_applied` returns it to reviewing; `unknown` keeps it held (the window's "Cannot tell").

**The import key** (ADR-0026): every anchor posting gets `import-key: "v1:<kind>:<ref>"`: `ofx:<FITID>` (hashed when outside `[A-Za-z0-9._/-]`), `upi`/`imps`/`neft`/`rrn` when a rule extracts a reference, else `h:<hash of date, amount, currency, normalized payee, row's ordinal among identical rows of the same source>` (no account in the hash). Two identical lines of one file get distinct keys by their ordinal; one-to-one matching keeps them from both matching one entry.

**Matching** (`importing/core/match.py`, pure; ADR-0027): candidates are the mirror's postings on the anchor account (any writer) from the earliest line's date minus the window to the latest plus the window, read from the session's pinned generation. Exact by an `import-key` element or a legacy exact key (`external_id`/`ofx_id`, read forever, INV-21); possible by amount and window. Assignment is one to one, exact first, then by date distance, then payee likeness (rapidfuzz), ties by file order. Runs at parse, after each ledger version change (revalidating), and inside `propose_commit` against the generation the plan pins (L4-02); a line forced to stay (⌥K on an exact match) is written with `~dup<n>` (ADR-0026).

**Categorization** (`importing/core/categorize.py`; tiers per Q4): only `other` postings with no account are targets (L4-01); amount sign and direction are features (L4-08); history is the mirror's own postings (merchant key: payee normalized, or the rule's reference field); the classifier, if Q4 keeps it, is batch-predicted on the worker thread, cached per `ledger_version` (L4-13), never on the event loop.

**Rules** (`importing/rules/`): the reader takes v0.3's YAML unchanged (V 3.10) as format 1 and adds optional keys: `match` (file-name glob or header text, IC1), `sign` (`as_written` | `flip`, the same as `negate_amounts`), `reference` column, `currency` per row column. Files live in `.finzytrack/rules/` (ADR-0017), CSV and XLS in one format (`sheet` only for spreadsheets, L4-12), round-tripped with ruamel.yaml so comments stay. Rules hold no account they create: `default_account` must be an open Assets or Liabilities account, else the rule is listed as unreadable with that reason.

### B.3 Write paths and the bytes they protect

| Write | Target | The bytes it protects | Review row |
|---|---|---|---|
| `import.commit` (engine producer, new; the intent row as decided) | the routed insert file(s) | every existing ledger byte (inserts only, spliced, ADR-0009); each inserted transaction exactly as the draft (amounts as written, INV-06; meta only from ADR-0026's list); the truthful outcome "Registered N, M left out" (class (a)) | Full: new write path and new outcome; verifier + data-safety red team + finance red team (amount parsing is money); mutants |
| `import.link-element` (IC5) | the matched entry's file | that entry's other bytes; its `import-key` line gains one element, never reordered | Full |
| `balance.add` in the same plan (IC10) | the routed insert file | as `import.commit`; the assertion's date and amount (closing + 1, ADR-0028) | Full (money) |
| `account.update-meta` (job 15) | the account's `open` | the `open`'s other lines; an existing key is never overwritten (intent row) | Full |
| Rule save (IC8) | `.finzytrack/rules/<name>.yaml` | the user's other rule files; the file's comments (round trip); a rule file is never half written (atomic replace) | Full (a new write path, config) |
| Session store | `local/<key>/import-sessions/` | the user's review work (categories, decisions); never half written (atomic replace per stage) | Light (machine-local working state, no ledger byte) |
| Upload spill | `local/<key>/import-sessions/<id>/files/` | nothing beyond the session; deleted with it | Security row (a new input) |

The parsers compute money (amounts from text): Full, with the finance red team, mutants on the amount and date parsers and the bucket accounting, and the v0.3 oracle on the shipped example files (L3-11, L4-03).

### B.4 Neighbours, per mechanism (PROCESS.md §3 step 2)
- **Parse (`parse_file`, `stage_rows`, `rules.try`):** ways in: the drop zone, ⌥F, a second drop while the first reads (each file its own call; the session's stage calls are serialised per session), an agent's call on the same workspace, a workspace switch mid-parse (the call ends on its own worker thread; its result is written only into the session of the workspace that started it, ADR-0063 "a write started in A completes in A"). Shares: the sidecar's worker pool (EP-25); a 50 MB file is read in a bounded stream, never whole into a JSON answer; the mirror read pins one generation. Silent: no toast for a parse the page did not start (an agent's).
- **Matcher:** ways in: parse, ledger change (the page's `ledger_version` notice; the session revalidates once per version), `propose_commit`. Shares: the mirror's postings index on account and date (check its query plan at 54k entries). Silent: a revalidation that changes nothing says nothing.
- **Session store:** ways in: every stage call, the page's restart restore, expiry at start (sessions older than 14 days), discard, an applied outcome. Shares: `local/<key>/` with the trail (separate folders). Stays per workspace; a switch shows the other workspace's session.
- **Register (window):** `useProposal` (the window-save machine) with `import.propose_commit` as its propose; the rule for opening the review is S-U2's, with one addition: an unsettled possible duplicate counts as one warning. Shares the plan store's window quota (4 plans). A second ⌘S while proposing does nothing (the machine).
- **Register (agent):** `changes.apply` waits `MCP_WAIT` then answers queued or pending (shared-layer §2.4); the session stays held until the outcome.
- **Rule editor:** `useUnsavedGuard` for leaving with edits; `rules.try` cancelled by a newer one (the same as the filter's newer-request rule).
- **After an internal error:** a parse that raises leaves the session as before the call and the card says "This file could not be read." with Copy diagnostics; a stage write that fails leaves the previous `session.json` (atomic replace).

### B.5 Frontend structure
`frontend/src/features/import/`: `ImportPage.vue` (route `/w/:ws/import`), `SourceCard.vue`, `AddCard.vue` (FileDropZone, shared-layer §6's lane A part), `useImportSession.ts` (reads and stage calls, debounced 300 ms for cell edits, one in flight per session), `importColumns.ts` (the grid's import mode), `DuplicateCompare.vue` (under the row), `features/import/rules/RuleEditor.vue` (Settings section). The table is `DataTable` in cell mode; the draft of the Transactions page is not used here (the session is the draft; Undo of a cell edit is the grid's ⌘Z over the session's stage calls, one step each).

### B.6 Dependencies (exact versions from ARCHITECTURE §10; each re-checked at the slice that adds it: at least 14 days old, licence-checked, IMP-0087)
- `ofxtools` 1.0.1 is `GPL-3.0-only` (its wheel's metadata), which `licences.allow.toml` does not list for the main sidecar (distributed under GPLv3, ADR-0042 as amended by ADR-0054); adding it needs an allowlist change reviewed like any rule change. **The cheaper choice is our own small OFX reader** on the stdlib (OFX 1.x SGML and 2.x XML; `xml.etree` without entity expansion), with v0.3's and ofxtools' test files as fixtures (risk IR7).
- `openpyxl` 3.1.5 (MIT) for XLSX; `xlrd` 2.0.2 (BSD) for XLS; with `defusedxml` (PSF) if openpyxl's XML parsing of untrusted files needs it (openpyxl uses `defusedxml` when installed).
- `rapidfuzz` 3.14.6 (MIT) for payee likeness.
- `ruamel.yaml` 0.19.1 (MIT) for the rules.
- `scikit-learn` 1.9.1 only if Q4 keeps the classifier tier (large: numpy and scipy join the sidecar; the packaged size grows by tens of MB; the classifier could be postponed to its own slice).
- Frontend: none new (FileDropZone on the browser's drag and drop).

### B.7 The slice plan
In ADR-0073's order: operations with tests, then MCP (automatic per op), then the UI. Weights by the review budget (PROCESS.md §3). Estimates are ranges of agent days.

| # | Slice | Rows | Kind / weight | Depends on | Estimate | The owner can then |
|---|---|---|---|---|---|---|
| I1 | Amount and date parsers for import, the bucket model, the tabular reader on v0.3's rule format (CSV) | CAP-IMP-CSV, CAP-IMP-RULES-TABULAR (read), CAP-IMP-BUCKETS, L3-11, L4-03, L4-04 | backend / Full (money) | none | 3-4 d | nothing visible |
| I2 | XLS/XLSX reader after characterising v0.3's SheetJS semantics on the shipped examples | CAP-IMP-XLS, L4.M5 | backend / Full (money) | I1 | 2-3 d | nothing visible |
| I3 | OFX reader (every statement, CURDEF, CHARSET, sign flip, LEDGERBAL) | CAP-IMP-OFX, L4-16, L4.M4 | backend / Full (money) + security (new input) | I1 | 2-3 d | nothing visible |
| I4 | Sessions, `files.upload`, `import.parse_file`, `drafts.list`, `sessions.*`, anchor checks, statement arithmetic, rule auto-match | CAP-IMP-SESSION-PERSIST, CAP-IMP-ANCHOR-CHECK, CAP-IMP-OFX-DETECT (read), CAP-RECON-IMPORT-CHECK (check) | backend / Light + security (path and upload input) | I1-I3 | 3-4 d | hand a statement to the agent and see it parsed (roadmap A1) |
| I5 | The matcher: import keys, posting-level match, window, one to one, transfer counterpart; at parse and on ledger change | CAP-IMP-DEDUPE, CAP-IMP-TRANSFER-PAIR, L4-05, L4.M8, I5 | backend / Full (decides what is written) | I4 | 3-4 d | the agent reports duplicates |
| I6 | `drafts.update`, `add_blank`, `stage_rows` (IC7) | CAP-IMP-REVIEW, CAP-IMP-BLANK, L4-09 | backend / Light; `stage_rows` Full (amounts from outside) | I4 | 2-3 d | the agent imports a PDF it read |
| I7 | Engine producer `import.commit`, D1 corpus rows, the v0.3 oracle (`import_append`) | CAP-IMP-COMMIT, L4-06, L8.M-11, BL-0014 (double commit) | engine / Full | none (beside I1-I6) | 3-4 d | nothing visible |
| I8 | `import.propose_commit`: re-match, skip and report, `~dup<n>`, empty slots (Q2), Proposal; session outcome; then the promotion line | CAP-IMP-COMMIT, L4-02, L4.M6 | backend / Full (new write outcome) | I5, I7 | 2-3 d | import through the agent, apply, review and undo (roadmap A3), after U2-11 and the promotion |
| I9 | Categorization tiers (per Q4) and `import.categorize` | CAP-IMP-AUTOCAT, L4-01, L4-08, L4-13, L4-14, L4.M2 | backend / Light (no money) | I4 | 3-6 d (by Q4) | the agent fills categories with sources |
| I10 | Import page: Add card, source cards, the grid's import mode, chips, duplicate comparison, Register through useProposal, restore and discard | CAP-IMP-REVIEW, CAP-IMP-DEDUPE (UI), BL-0068 | frontend / Light | I4-I8, the Transactions grid's Part B | 5-7 d | import by hand in v0.4 |
| I11 | RuleStore reads in `.finzytrack/rules/`, `rules.list/get/try`, seed rules as templates, "Copy rules from 0.3…" (IC9) | CAP-IMP-RULES-TABULAR, CAP-IMP-SEED-RULES, L4-12 | backend / Light | I1 | 1.5-2.5 d | use the v0.3 rules |
| I12 | Config writes in propose and apply (trail `target: config`, Undo of a config change) | shared with lane B; CAP-AI-RULES (write half) | backend / Full | S-W2 | 3-5 d | (shared) |
| I13 | `rules.propose_save/delete` and the rule editor with the live preview | CAP-IMP-RULE-EDITOR, CAP-AI-RULES, L8-13 | backend Light + frontend Light | I11, I12 (or Q7 option A) | 3-4 d | write a rule by hand or through the agent |
| I14 | "Remember this bank account" (`account.update-meta` on the `open`) | CAP-IMP-OFX-DETECT (write) | backend / Full + UI Light | I4 | 1.5-2 d | the next OFX picks its account |
| I15 | Stamp the match (IC5, Q9) | CAP-IMP-DEDUPE (link), CAP-IMP-TRANSFER-PAIR | engine + backend / Full | I8 | 2-3 d | overlaps stop asking |
| I16 | Record the statement balance at Register (IC10, Q8) | CAP-RECON-IMPORT-CHECK, CAP-RECON-AUTO-ACCEPT, L4.M7 | backend / Full + UI | I8, Reconciliation's A2 | 2-3 d | each import moves "reconciled through" |

Sum: about 40-55 agent days for I1-I16 (I12 shared). Re-projected at A3 (roadmap pace gate).

### B.8 Risks and open questions (cheapest option first)
- **IR1 The Transactions grid's Part B is not written**, and the import review mode depends on its draft, bulk bar and posting editor. Options: (a) build I10 on the DataTable's cell mode with import-only bulk actions (Cheapest; some duplication later); (b) write A-transactions Part B before I10 and build the grid's draft once (Cleanest). Recommended (b): the grid is lane A's anyway, and I1-I9 (about 22-32 d) give time. ADR-0072.
- **IR2 Agent apply is refused on real ledgers until U2-11**, and `import.commit` needs the owner's promotion line. The AI path works on test copies first. Shared-layer §8.
- **IR3 Config writes in the trail do not exist** (I12). Options: (a) rules saved by the RuleStore with a backup, no trail, by the window only; agents return rule text (Cheapest, Q7 A); (b) I12 (Cleanest, INV-13). ADR-0073, INV-13.
- **IR4 Bank statements stay on disk** in `local/<key>/import-sessions/` for up to 14 days (Read again needs the file). Options: (a) keep as designed, delete on commit, discard and expiry, say so in the docs (Cheapest); (b) keep only the parsed rows and drop Read again (privacy first). Recommended (a): the folder is the user's own app data; v0.3 kept rows in memory only. INV-23 does not apply (the user's machine, not the repo).
- **IR5 Fuzzy windows give false matches** (two 12.00 coffees two days apart). One-to-one assignment and "possible" needing a decision keep it visible; the window is a rule key (`match_window_days`, default 3).
- **IR6 Prompt injection through payees** reaching agents: every file text is `UntrustedText` (ADR-0033); `import_drafts_list` marks it.
- **IR7 `ofxtools` is `GPL-3.0-only`**, outside the sidecar's licence allowlist (`licences.allow.toml`; the sidecar itself is GPLv3, ADR-0054, so the combination is allowed in principle). Options: (a) our own small reader on the stdlib (Cheapest and Cleanest: OFX 1.x SGML and 2.x XML are small formats, about 1-1.5 d, no new dependency); (b) the allowlist change, reviewed by the owner. Recommended (a); the slice I3 records the choice. ADR-0042.
- **IR8 The classifier's size** (scikit-learn, numpy, scipy in the sidecar). Q4.
- **IR9 XLS dates** are read by SheetJS as formatted text in v0.3; openpyxl gives typed cells. I2 characterises the shipped examples first (L4.M5) and records each difference.
- **IR10 Speed:** parse of a 5,000-row file under 2 s; the matcher at 54k entries under 1 s per 500 lines (mirror index on account and date). Acceptance checks of I1 and I5.

## Reviews and process

**The owner's standing instruction** (2026-12-09, in session, verbatim): "Note that for each vertical, we need to have a good discussion on what the offered functionality would be, what the UX would be like, a consideration of applicable v0.3 screenshots and a round of discussion on what improvements could be done, and an implementation approach. This would then be reviewed by a team of UX and finance power user agent persona, and a technical implementer persona. Let's make sure that happens for each functionality being implemented. It is very important."

So this vertical's design pass runs in four steps:
1. **This draft** (S0277): functionality, UX, the v0.3 screenshots and inventory, improvement candidates, the implementation approach.
2. **The discussion with the owner**: the orchestrator brings "Discussion points for the owner" below; the answers are quoted here and the draft is amended.
3. **The persona reviews**, in parallel and blind to each other (PROCESS.md §3 "Vertical design review"): the design reviewer (UX and finance power user, Part A and the mock-up) and the technical reviewer (Part B). Their tables go below with the owner's answers.
4. **The owner's pick of the mock-up** (faithful or re-imagined, per board), quoted here; then the first slice starts.

- **Owner's discussion** (2026-12-09, in session, verbatim, on boards 1 and 2): "I liked most of what I saw in the re-imagined board 2, but 1) The "statement cards" at the top show 6 lines in tiny font, crammed with info. I believe that is not good UX and most users would not notice important info/issues in those cards. 2) It's not clear to me what happens once the user drops a statement in the dropzone and Finzytrack is unable to detect the financial institution and statement format (or, misdetects them and the user needs to fix them). The advantage of the v0.3 format was that it was dead simple: User picks file type, parsing rule, financial institution and currency, then gets shown a preview of what Finzytrack read, and has the choice to proceed with the import. While it would be nice to not make the user select all this (the one-click import as connoted by Board 2), I'm a bit wary that all that auto-detection should not leave the user stranded or unable to fix things when the automation makes an error or is incapable. If we can give a pleasant UX in the face of the two concerns above, show me the mock-up or make the argument and we'll go with the (potentially modified) Board 2. If not, we stick with Board 1 tabs and manual selection of rules and accounts and currency, but we pick everything else from Board 2 i.e. the chips filter, the Suggest categories and Put the remaining 5 in... button and everything below it."
  The orchestrator's proposal in reply (2026-12-09, verbatim): "keep v0.3's four choices, but pre-filled and always visible, not hidden behind a "magic" card. Each dropped file gets one plain row of v0.3's controls: Format · Rule (bank) · Account · Currency, each an ordinary dropdown. Detected ones come pre-filled, with a small "detected from file name" (or "header", or "OFX account id") note, so you can see why. Anything not detected shows an empty "Choose…", which is exactly v0.3's manual path. Changing any choice re-reads the file at once, keeping category edits on lines that stay the same. So you're never stranded: the worst case is v0.3's form with nothing filled in. One status sentence per file, at normal size, in place of six tiny lines: "38 lines read · matches the statement's balance" in green; "1 line could not be read: Show" in amber; "No rule fits this file: choose a rule to read it" in red. Above the table, a single banner when anything needs you: "2 things need your attention before Register". Register stays disabled until they're resolved, so nothing important can slip past unnoticed. The preview is the table below, as in v0.3: you see what was read before you Register."
  Drawn as board 2b (S0277); IC1 and IC2 now read "pre-filled and always visible; manual selection is the fallback". The owner's pick between board 2b and board 1's tabs (with everything below the cards from board 2) is pending.
  Asked (2026-12-09): "Import, Board 3 (a file's details: which rows were read, skipped or unreadable, and the statement check worked out). When should it appear?" Offered as: "Closed when everything is green (a 'Details' link if you want it); opens by itself under the file's row when a line can't be read or the statement check is off, with the problem at the top. Nothing important hides behind a click." Owner's answer (verbatim): "Open by itself on a problem (Recommended)". Board 2b (states a and d) and board 3 show it.
- **UX and finance review** (`.claude/agents/design-reviewer.md`, Part A): not yet.
- **Technical review** (`.claude/agents/tech-reviewer.md`, Part B): not yet.
- **Mock-up pick:** not yet.

### The mock-up
`assets/A-import/mockup.html`, a rendered, self-contained page (open it in any browser; no network, system fonts with Inter if installed), in the approved look (visual-language.md tokens, the Transactions boards' grid). Invented data only. Boards:
1. **Faithful:** v0.3's tabs, rule select, file details and preview, Account and Currency, Proceed; the table with Reset, Autocategorize, Register (same eight lines).
2. **Re-imagined, the page:** two source cards (checking CSV, card OFX), the Add card, chips, the grid in import mode with statuses, the footer.

   2b. **Re-imagined, revised (owner's discussion):** each file as a row of v0.3's four choices, pre-filled and always visible, with one status sentence; the banner; four states: everything detected, nothing detected, detected wrong and fixed, partly unreadable with an OFX file whose account is not known.
3. **A file's details:** buckets, the rows that are not lines and the one that could not be read, the statement check worked out. Closed when the file is green (a "Details" link); open by themselves under the row, problem first, when a line cannot be read or the check is off (owner, 2026-12-09; board 2b, state d).
4. **A possible duplicate opened under its row**, and a transfer's other side.
5. **Register:** the direct-save toast, and the review dialog with one kept possible duplicate ("Save with 1 warning ⌘↵").
6. **The rule editor** with the live preview, and the "No rule fits this file" card.
7. **States:** empty, reading, a file that cannot be read, the restore strip, an agent's unfinished import.
8. **Keyboard map.**

## Discussion points for the owner

Each option's mechanism is checked against v0.3's code or v0.4's (cited in Part A and B). Cheapest = least work and risk now; Cleanest = best design; Recommended = my judgement.

**Q1. One drop zone, or v0.3's tabs?** (IC1, IC2; boards 1 and 2)
- A. Keep v0.3's OFX / CSV / XLS tabs with a rule picker, in the new look. *Cheapest.*
- B. One "drop statements here" area: Finzytrack works out the format and the rule, and each file gets a card showing its account, dates and "38 lines · 1 could not be read". *Cleanest, Recommended:* daily import becomes drop, check, Register, and the card is where "every line was read" shows.
- After the owner's discussion (board 2b): B with each file's four choices pre-filled and always visible, manual selection the fallback, and one status sentence in place of the card's lines.

**Q2. A line with no category at Register?** v0.3 put such lines in "Expenses:Unknown" by itself.
- A. Register refuses until every line has a category; a button "Put the remaining 5 in…" lets you pick one account for all of them in one step. *Cheapest, Cleanest, Recommended:* nothing is invented, and it is still one step.
- B. A "holding account" you choose once in Settings fills empty lines at every Register. Closer to v0.3's habit, but lines get filled without you seeing it.

**Q3. A possible duplicate you have not decided at Register?** (exact matches are left out and listed, unless you choose "Import anyway")
- A. Imported, after one "Save with 1 warning" in the review, as v0.3's "Register anyway" (the approved Transactions board 8). *Cheapest, Recommended:* a missing line is your bigger pain than an extra one, and Reconciliation catches both.
- B. Left out, listed as "not registered: possible duplicate", with "Import anyway" afterwards.
- C. Register stays disabled until each is decided. *Cleanest* (no ambiguity reaches the ledger), but slower on busy days.

**Q4. How should categories be suggested?** On the demo run, v0.3's classifier gave seven of eight lines the same expense category, the salary among them.
- A. Port v0.3's classifier, fixed to fill empty lines only and to see in/out direction. *Cheapest* (3 d), adds tens of MB of maths libraries to the app.
- B. Your rules, then "last time this merchant went to …" from your own ledger, each suggestion saying where it came from; no classifier for now. *Recommended:* explainable, small, and most daily merchants repeat; the classifier can be added later if B misses too often.
- C. B plus the classifier as a last tier. *Cleanest* (ADR-0027's full tiers), about 5-6 d.

**Q5. AI inside the Import page (v0.3's AI tab and "Describe a transaction" box)?** Both need an AI model set in Finzytrack.
- A. In this vertical, AI works through your agent (Claude Desktop): it reads PDFs, screenshots and sentences and hands Finzytrack the lines, checked like a file. The in-page AI tab and box come with the built-in assistant lane, before release. *Cheapest, Cleanest, Recommended:* one AI path, no second AI setup now.
- B. Also build the in-page AI tab and box now (an AI provider setting first), about +5-7 d.

**Q6. Email import: when?** (IMAP profiles, regex or AI, card alerts as pending until the statement settles them)
- A. Next batch of lane A, after Reconciliation's first screens; v0.3 stays your daily app until the switch anyway. *Cheapest, Recommended.*
- B. In this vertical, after file import (+8-12 d before the Import page is done). *Cleanest* only in that the page is complete at once.

**Q7. Saving parsing rules, and your v0.3 rules.**
- A. You save rules in the editor; an agent can only draft a rule and show it to you. "Copy rules from Finzytrack 0.3…" brings your rule files over. *Cheapest.*
- B. Rules are saved as changes (in Activity, one Undo), by you or by an agent after it tried the rule on the file; plus the copy from 0.3. *Cleanest, Recommended:* AI-written rules are a priority you named, and this is the same machinery dashboards need (+3-5 d, shared).

**Q8. Record the statement's closing balance at Register?** When the file states it and the lines add up, Finzytrack can add the Beancount line `2026-03-16 balance Assets:Bank:Checking 5,261.40 EUR` (Beancount checks the balance at the start of the day after the statement's last day), which is what makes "reconciled through" move forward.
- A. Not in Import; Reconciliation's screen does it. *Cheapest.*
- B. A ticked box "Also record the statement balance" in Register, ticked only when the check passed and the day is fully over; built right after Reconciliation's balance checks (+2-3 d). *Cleanest, Recommended:* your daily job ends with balances that match, in one change and one Undo.

**Q9. When you confirm "this is the same as the one in my ledger", mark the existing transaction?** Finzytrack would add the statement's reference to that transaction's `import-key`, so the next overlapping statement recognises it without asking.
- A. Just leave the line out; next month's overlap asks again. *Cheapest.*
- B. Mark it, in the same Register change (one Undo). *Cleanest, Recommended* (ADR-0027 already decides the mechanism; this asks only whether it comes in the first build, +2-3 d).
